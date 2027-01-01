//! English text to the model's phonemes: the dictionary first, espeak-ng for what it lacks.

use std::collections::HashMap;
use std::ffi::{CStr, CString, c_char, c_int, c_void};
use std::fs::File;
use std::path::{Path, PathBuf};

/// Reads at a place in the file.
pub fn read_at(file: &File, buf: &mut [u8], at: u64) -> std::io::Result<usize> {
    #[cfg(unix)]
    return std::os::unix::fs::FileExt::read_at(file, buf, at);
    #[cfg(windows)]
    return std::os::windows::fs::FileExt::seek_read(file, buf, at);
}

/// espeak's phonemes and the model's, replaced in this order.
const ESPEAK: [(&str, &str); 19] = [
    ("a^ɪ", "I"), ("a^ʊ", "W"), ("d^ʒ", "ʤ"), ("e^ɪ", "A"), ("t^ʃ", "ʧ"), ("ɔ^ɪ", "Y"), ("ə^l", "ᵊl"), ("o^ʊ", "O"),
    ("ɜːɹ", "ɜɹ"), ("ɜː", "ɜɹ"), ("ɪə", "iə"), ("ɚ", "əɹ"), ("r", "ɹ"), ("ɐ", "ə"), ("ː", ""), ("o", "ɔ"), ("ɾ", "T"),
    ("ʔ", "t"), ("^", ""),
];

pub struct Phonemizer {
    dir: PathBuf,
    words: File,
    vocab: HashMap<char, i64>,
    espeak: Option<Espeak>,
}

impl Phonemizer {
    pub fn new(dir: &Path) -> Result<Phonemizer, String> {
        let vocab = std::fs::read_to_string(dir.join("vocab.tsv")).map_err(|e| format!("vocab.tsv: {e}"))?;
        let vocab = vocab.lines().filter_map(|l| l.split_once('\t')).filter_map(|(c, i)| Some((c.chars().next()?, i.parse().ok()?)));
        let words = File::open(dir.join("words.tsv")).map_err(|e| format!("words.tsv: {e}"))?;
        Ok(Phonemizer { dir: dir.into(), words, vocab: vocab.collect(), espeak: None })
    }

    pub fn ids(&self, phonemes: &[char]) -> Vec<i64> {
        phonemes.iter().map(|c| self.vocab[c]).collect()
    }

    /// Only characters the model knows, with single spaces.
    pub fn phonemes(&mut self, text: &str) -> Vec<char> {
        let mut out: Vec<char> = Vec::new();
        for token in tokens(&clean(text)) {
            let said = if token.starts_with(char::is_alphanumeric) { self.say(&token) } else { token };
            for c in said.chars().filter(|c| self.vocab.contains_key(c)) {
                if c != ' ' || out.last().is_some_and(|l| *l != ' ') {
                    out.push(c);
                }
            }
        }
        if out.last() == Some(&' ') {
            out.pop();
        }
        out
    }

    fn say(&mut self, word: &str) -> String {
        if let Some(ipa) = self.find(word).or_else(|| self.find(&word.to_lowercase())) {
            return ipa;
        }
        if self.espeak.is_none() {
            self.espeak = Espeak::load(&self.dir).inspect_err(|e| eprintln!("speak: {e}")).ok();
        }
        let mut ipa = self.espeak.as_ref().map(|e| e.say(word)).unwrap_or_default();
        for (from, to) in ESPEAK {
            ipa = ipa.replace(from, to);
        }
        ipa
    }

    /// Binary search in the sorted file, so the dictionary never sits in memory.
    fn find(&self, word: &str) -> Option<String> {
        let (mut lo, mut hi) = (0, self.words.metadata().ok()?.len());
        let mut buf = [0u8; 512];
        while lo < hi {
            let mid = (lo + hi) / 2;
            // the line that holds byte "mid" starts after the last newline before it
            let from = mid.saturating_sub(256).max(lo);
            let n = read_at(&self.words, &mut buf, from).ok()?;
            let at = (mid - from) as usize;
            let start = buf[..at].iter().rposition(|b| *b == b'\n').map_or(0, |i| i + 1);
            let end = at + buf[at..n].iter().position(|b| *b == b'\n')?;
            let line = &buf[start..end];
            let tab = line.iter().position(|b| *b == b'\t')?;
            match word.as_bytes().cmp(&line[..tab]) {
                std::cmp::Ordering::Equal => return String::from_utf8(line[tab + 1..].to_vec()).ok(),
                std::cmp::Ordering::Less => hi = from + start as u64,
                std::cmp::Ordering::Greater => lo = from + end as u64 + 1,
            }
        }
        None
    }
}

/// Symbols that are read as words.
fn clean(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    let (mut out, mut i) = (String::new(), 0);
    let word = |c: Option<&char>| c.is_some_and(|c| c.is_alphanumeric());
    while i < chars.len() {
        match chars[i] {
            '’' | '‘' => out.push('\''),
            '%' => out.push_str(" percent "),
            '&' => out.push_str(" and "),
            '+' => out.push_str(" plus "),
            '-' | '/' | '_' if i > 0 && word(chars.get(i - 1)) && word(chars.get(i + 1)) => out.push(' '),
            c @ ('$' | '€' | '£') if chars.get(i + 1).is_some_and(char::is_ascii_digit) => {
                let end = number(&chars, i + 1);
                out.extend(&chars[i + 1..end]);
                out.push_str(match c {
                    '$' => " dollars",
                    '€' => " euros",
                    _ => " pounds",
                });
                i = end;
                continue;
            }
            c => out.push(c),
        }
        i += 1;
    }
    out
}

/// The end of the number that starts at i: 1,250.50 or 10:30.
fn number(chars: &[char], mut i: usize) -> usize {
    loop {
        while chars.get(i).is_some_and(char::is_ascii_digit) {
            i += 1;
        }
        if matches!(chars.get(i), Some('.' | ',' | ':')) && chars.get(i + 1).is_some_and(char::is_ascii_digit) {
            i += 1;
        } else {
            return i;
        }
    }
}

/// Words, numbers (with a unit right after them), and every other character by itself.
fn tokens(text: &str) -> Vec<String> {
    let chars: Vec<char> = text.chars().collect();
    let (mut out, mut i) = (Vec::new(), 0);
    while i < chars.len() {
        let start = i;
        if chars[i].is_ascii_digit() {
            i = number(&chars, i);
            while chars.get(i).is_some_and(|c| c.is_alphanumeric()) {
                i += 1;
            }
        } else if chars[i].is_alphabetic() {
            while chars.get(i).is_some_and(|c| c.is_alphabetic())
                || (chars.get(i) == Some(&'\'') && chars.get(i + 1).is_some_and(|c| c.is_alphabetic()))
            {
                i += 1;
            }
        } else {
            i += 1;
        }
        out.push(chars[start..i].iter().collect());
    }
    out
}

type TextToPhonemes = unsafe extern "C" fn(*mut *const c_void, c_int, c_int) -> *const c_char;

/// espeak-ng, loaded only when a word needs it.
struct Espeak {
    to_phonemes: TextToPhonemes,
    _library: libloading::Library,
}

impl Espeak {
    fn load(dir: &Path) -> Result<Espeak, String> {
        let data = CString::new(dir.join("espeak-ng-data").to_string_lossy().as_bytes()).map_err(|e| e.to_string())?;
        let error = |e: libloading::Error| format!("espeak-ng: {e}");
        unsafe {
            let lib = libloading::Library::new(dir.join(crate::system::ESPEAK)).map_err(error)?;
            let init = *lib.get::<unsafe extern "C" fn(c_int, c_int, *const c_char, c_int) -> c_int>(b"espeak_Initialize\0").map_err(error)?;
            let voice = *lib.get::<unsafe extern "C" fn(*const c_char) -> c_int>(b"espeak_SetVoiceByName\0").map_err(error)?;
            let to_phonemes = *lib.get::<TextToPhonemes>(b"espeak_TextToPhonemes\0").map_err(error)?;
            // 2: no playback, 0x8000: do not exit on errors
            if init(2, 0, data.as_ptr(), 0x8000) < 0 || voice(c"en-us".as_ptr()) != 0 {
                return Err("espeak-ng cannot start".into());
            }
            Ok(Espeak { to_phonemes, _library: lib })
        }
    }

    fn say(&self, word: &str) -> String {
        let Ok(text) = CString::new(word) else { return String::new() };
        let mut next = text.as_ptr() as *const c_void;
        let mut out = Vec::new();
        while !next.is_null() {
            // text is UTF-8 (1); IPA (2) with a tie (0x80) character, ^
            let p = unsafe { (self.to_phonemes)(&mut next, 1, 2 | 0x80 | (b'^' as c_int) << 8) };
            if !p.is_null() {
                out.push(unsafe { CStr::from_ptr(p) }.to_string_lossy().trim().to_string());
            }
        }
        out.join(" ")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn symbols_become_words() {
        assert_eq!(clean("$12.50, or 45% side-by-side - it’s"), "12.50 dollars, or 45 percent  side by side - it's");
    }

    #[test]
    fn words_and_numbers() {
        assert_eq!(tokens("It's 250MB at 10:30."), ["It's", " ", "250MB", " ", "at", " ", "10:30", "."]);
    }
}

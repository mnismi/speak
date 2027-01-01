//! Kitten TTS 2 Pico on ONNX Runtime.

use std::fs::File;
use std::path::{Path, PathBuf};

use ort::session::{Session, builder::GraphOptimizationLevel};
use ort::value::Tensor;

use crate::system::ONNXRUNTIME;
use crate::text::{Phonemizer, read_at};

pub const RATE: u32 = 24000;
pub const VOICES: [&str; 4] = ["otis", "frank", "eleanor", "edith"];
/// The model takes 510 phonemes at most; longer sentences are cut.
const LONGEST: usize = 350;
/// Each voice is 510 rows of 256 numbers, one row per input length.
const ROWS: usize = 510;
const ROW: usize = 256;

pub struct Voice {
    text: Phonemizer,
    style: File,
    model: Session,
}

fn err(e: impl std::fmt::Display) -> String {
    e.to_string()
}

impl Voice {
    pub fn files(dir: &Path, name: &str) -> [PathBuf; 5] {
        [
            dir.join("pico.onnx"),
            dir.join(format!("{name}.voice")),
            dir.join("words.tsv"),
            dir.join("vocab.tsv"),
            dir.join(ONNXRUNTIME),
        ]
    }

    pub fn load(dir: &Path, name: &str) -> Result<Voice, String> {
        let [model, style, ..] = Voice::files(dir, name);
        // The model file is already optimized (tools/prepare.py); doing it here takes more time and memory. More threads
        // save little time and no memory.
        let env = ort::init_from(dir.join(ONNXRUNTIME)).map_err(err)?.with_name("speak").with_telemetry(false).build().map_err(err)?;
        let model = Session::builder(&env)
            .map_err(err)?
            .with_optimization_level(GraphOptimizationLevel::Disable)
            .map_err(err)?
            .with_intra_threads(1)
            .map_err(err)?
            .commit_from_file(model)
            .map_err(err)?;
        Ok(Voice { text: Phonemizer::new(dir)?, style: File::open(style).map_err(err)?, model })
    }

    pub fn phonemes(&mut self, text: &str) -> String {
        self.text.phonemes(text).iter().collect()
    }

    pub fn say(&mut self, text: &str, speed: f32) -> Result<Vec<f32>, String> {
        let phonemes = self.text.phonemes(text);
        let (mut rest, mut audio) = (&phonemes[..], Vec::new());
        while !rest.is_empty() {
            let (part, after) = rest.split_at(cut(rest));
            audio.extend(self.part(part, speed)?);
            rest = after;
        }
        Ok(audio)
    }

    fn part(&mut self, phonemes: &[char], speed: f32) -> Result<Vec<f32>, String> {
        let mut ids = vec![0];
        ids.extend(self.text.ids(phonemes));
        ids.extend([10, 0]);
        let mut row = [0u8; ROW * 4];
        let at = (ids.len() - 1).min(ROWS - 1) * row.len();
        if read_at(&self.style, &mut row, at as u64).map_err(err)? != row.len() {
            return Err("the voice file is too short".into());
        }
        let style: Vec<f32> = row.chunks_exact(4).map(|b| f32::from_le_bytes(b.try_into().unwrap())).collect();
        let out = self
            .model
            .run(ort::inputs![
                "input_ids" => Tensor::from_array(([1, ids.len()], ids)).map_err(err)?,
                "style" => Tensor::from_array(([1, ROW], style)).map_err(err)?,
                "speed" => Tensor::from_array(([1], vec![speed])).map_err(err)?,
            ])
            .map_err(err)?;
        let wav = out[0].try_extract_tensor::<f32>().map_err(err)?.1;
        let frames = out[1].try_extract_tensor::<i64>().map_err(err)?.1;
        // drop the silence of the end token, and fade both ends
        let per_frame = (wav.len() as f64 / frames.iter().sum::<i64>().max(1) as f64).round() as usize;
        let tail = (frames.last().copied().unwrap_or(0) - 1).max(0) as usize * per_frame;
        let mut wav = wav[..wav.len().saturating_sub(tail)].to_vec();
        let (n, fade) = (wav.len(), 120.min(wav.len() / 8));
        for i in 0..fade {
            let gain = i as f32 / (fade - 1).max(1) as f32;
            wav[i] *= gain;
            wav[n - 1 - i] *= gain;
        }
        Ok(wav)
    }
}

/// Where to cut phonemes that are too many: after a comma, else a space.
fn cut(p: &[char]) -> usize {
    if p.len() <= LONGEST {
        return p.len();
    }
    let last = |c: char| p[100..LONGEST].iter().rposition(|x| *x == c).map(|i| i + 101);
    last(',').or_else(|| last(' ')).unwrap_or(LONGEST)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cuts_long_sentences_between_words() {
        assert_eq!(cut(&['a'; 50]), 50);
        let mut p = vec!['a'; 400];
        p[300] = ' ';
        assert_eq!(cut(&p), 301);
        p[200] = ',';
        assert_eq!(cut(&p), 201);
        assert_eq!(cut(&['a'; 400]), LONGEST);
    }
}

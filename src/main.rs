//! speak: local text to speech, no network.

mod escape;
mod text;
mod voice;

use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio, exit};
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, channel};
use std::time::Duration;

use voice::{RATE, VOICES, Voice};

const USAGE: &str = "speak: local text to speech, no network.

  speak 'text'            or   echo text | speak
  speak -v frank -s 1.2 'text'
  speak -o out.wav 'text'     write a file instead of playing
  speak --stop | --faster | --slower | --set-speed 1.3

Voices: otis (default), frank, eleanor, edith.

While it talks, the Omarchy shell plugin nismi.speak shows a popup at the bottom of the screen
(slower / faster / stop) and pauses other media. A speed picked there is saved to
~/.local/state/speak/speed and becomes the default.
SPEAK_NO_POPUP=1 hides the popup, SPEAK_NO_DUCK=1 leaves other media playing.
Escape stops it (Hyprland only). A new speak replaces one that is still talking.";

/// How often the signals are looked at while waiting.
const TICK: Duration = Duration::from_millis(20);

static STOP: AtomicBool = AtomicBool::new(false);
static SPEED: AtomicBool = AtomicBool::new(false);

extern "C" fn on_signal(s: libc::c_int) {
    if s == libc::SIGUSR1 { SPEED.store(true, SeqCst) } else { STOP.store(true, SeqCst) }
}

fn die(e: impl std::fmt::Display) -> ! {
    eprintln!("speak: {e}");
    exit(1)
}

fn dir(var: &str, default: &str) -> PathBuf {
    let base = std::env::var_os(var).filter(|v| !v.is_empty()).map(PathBuf::from);
    base.unwrap_or_else(|| PathBuf::from(std::env::var_os("HOME").unwrap_or_default()).join(default)).join("speak")
}

fn state() -> PathBuf {
    dir("XDG_STATE_HOME", ".local/state")
}

fn limit(speed: f32) -> f32 {
    (speed.clamp(0.5, 2.0) * 100.0).round() / 100.0
}

fn read_speed() -> f32 {
    let saved = std::fs::read_to_string(state().join("speed")).ok().and_then(|s| s.trim().parse().ok());
    saved.filter(|s: &f32| s.is_finite()).map_or(1.0, limit)
}

/// The speak that is talking now.
fn talking() -> Option<i32> {
    let pid = std::fs::read_to_string(state().join("pid")).ok()?.trim().parse().ok()?;
    (pid > 0 && unsafe { libc::kill(pid, 0) } == 0).then_some(pid)
}

fn signal(pid: Option<i32>, s: libc::c_int) {
    if let Some(pid) = pid.filter(|p| *p != std::process::id() as i32) {
        unsafe { libc::kill(pid, s) };
    }
}

fn save_speed(speed: f32) {
    let speed = limit(speed);
    let _ = std::fs::create_dir_all(state());
    if let Err(e) = std::fs::write(state().join("speed"), format!("{speed}\n")) {
        die(e);
    }
    signal(talking(), libc::SIGUSR1); // it reads the file again
    println!("{speed}");
}

fn popup(method: &str, payload: &str) {
    if std::env::var_os("SPEAK_NO_POPUP").is_some_and(|v| !v.is_empty()) {
        return;
    }
    let child = Command::new("omarchy-shell").args(["nismi.speak", method, payload]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn();
    if let Ok(mut c) = child {
        std::thread::spawn(move || c.wait());
    }
}

/// A JSON string. Control characters are left out.
fn quote(s: &str) -> String {
    let mut out = String::from('"');
    for c in s.chars().filter(|c| !c.is_control()) {
        if c == '"' || c == '\\' {
            out.push('\\');
        }
        out.push(c);
    }
    out.push('"');
    out
}

/// Cuts after . ! ? ; : and a space.
fn sentences(text: &str) -> Vec<String> {
    let mut out = vec![String::new()];
    for word in text.split_whitespace() {
        let last = out.last_mut().unwrap();
        if !last.is_empty() {
            last.push(' ');
        }
        last.push_str(word);
        if word.ends_with(['.', '!', '?', ';', ':']) {
            out.push(String::new());
        }
    }
    out.retain(|s| !s.is_empty());
    out
}

fn write_wav(path: &Path, samples: &[f32]) -> std::io::Result<()> {
    let size = samples.len() as u32 * 2;
    let mut b = Vec::with_capacity(44 + size as usize);
    b.extend(b"RIFF");
    b.extend((36 + size).to_le_bytes());
    b.extend(b"WAVEfmt ");
    b.extend(16u32.to_le_bytes());
    b.extend(1u16.to_le_bytes());
    b.extend(1u16.to_le_bytes());
    b.extend(RATE.to_le_bytes());
    b.extend((RATE * 2).to_le_bytes());
    b.extend(2u16.to_le_bytes());
    b.extend(16u16.to_le_bytes());
    b.extend(b"data");
    b.extend(size.to_le_bytes());
    b.extend(samples.iter().flat_map(|s| ((s.clamp(-1.0, 1.0) * 32767.0) as i16).to_le_bytes()));
    std::fs::File::create(path)?.write_all(&b)
}

#[derive(Default)]
struct Args {
    text: Vec<String>,
    voice: Option<String>,
    speed: Option<f32>,
    out: Option<PathBuf>,
    phonemes: bool,
}

fn args() -> Args {
    let mut a = Args::default();
    let mut it = std::env::args().skip(1);
    while let Some(arg) = it.next() {
        // --speed=1.2 is the same as --speed 1.2
        let (name, joined) = match arg.split_once('=') {
            Some((n, v)) if n.starts_with("--") => (n.to_string(), Some(v.to_string())),
            _ => (arg.clone(), None),
        };
        let mut value = || joined.clone().or_else(|| it.next()).unwrap_or_else(|| die(format!("{name} needs a value")));
        let number = |v: String| v.parse::<f32>().ok().filter(|n| n.is_finite()).unwrap_or_else(|| die(format!("not a number: {v}")));
        match name.as_str() {
            "-v" | "--voice" => a.voice = Some(value()),
            "-s" | "--speed" => a.speed = Some(limit(number(value()))),
            "-o" | "--out" => a.out = Some(value().into()),
            "--stop" => {
                signal(talking(), libc::SIGTERM);
                exit(0);
            }
            "--faster" => {
                save_speed(read_speed() + 0.1);
                exit(0);
            }
            "--slower" => {
                save_speed(read_speed() - 0.1);
                exit(0);
            }
            "--set-speed" => {
                save_speed(number(value()));
                exit(0);
            }
            "--phonemes" => a.phonemes = true,
            "-h" | "--help" => {
                println!("{USAGE}");
                exit(0);
            }
            "--" => a.text.extend(it.by_ref()),
            n if n.starts_with("--") || (n.len() == 2 && n.starts_with('-')) => die(format!("unknown option {n}")),
            _ => a.text.push(arg),
        }
    }
    a
}

fn main() {
    let args = args();
    let name = args.voice.as_deref().unwrap_or("otis").to_lowercase();
    let data = dir("XDG_DATA_HOME", ".local/share").join("kitten-pico");
    if !VOICES.contains(&name.as_str()) {
        die(format!("no voice {name}; the voices are {}", VOICES.join(", ")));
    }
    if let Some(f) = Voice::files(&data, &name).iter().find(|f| !f.exists()) {
        die(format!("{} is missing: run install.sh in the speak project", f.display()));
    }
    let mut text = args.text.join(" ");
    if args.text.is_empty() {
        let _ = std::io::stdin().read_to_string(&mut text);
    }
    let parts = sentences(&text);
    if parts.is_empty() {
        return;
    }
    if args.phonemes || args.out.is_some() {
        let mut voice = Voice::load(&data, &name).unwrap_or_else(|e| die(e));
        if args.phonemes {
            return text.lines().for_each(|l| println!("{}", voice.phonemes(l)));
        }
        let speed = args.speed.unwrap_or_else(read_speed);
        let audio: Vec<f32> = parts.iter().flat_map(|p| voice.say(p, speed).unwrap_or_else(|e| die(e))).collect();
        if let Err(e) = write_wav(&args.out.unwrap(), &audio) {
            die(e);
        }
        return;
    }
    talk(&data, &name, parts, args.speed);
}

type Job = (usize, f32);
type Done = (Job, Result<Vec<f32>, String>);

/// Waits for the sentence; None when told to stop.
fn wait(job: Job, done: &Receiver<Done>) -> Option<Vec<f32>> {
    while !STOP.load(SeqCst) {
        match done.recv_timeout(TICK) {
            Ok((j, audio)) if j == job => match audio {
                Ok(a) => return Some(a),
                Err(e) => {
                    eprintln!("speak: {e}");
                    return None;
                }
            },
            Err(RecvTimeoutError::Disconnected) => return None,
            _ => {} // nothing yet, or a sentence made ahead at the old speed
        }
    }
    None
}

/// Waits for the player; false if it was cut short by a signal.
fn played(player: &mut Child) -> bool {
    while !STOP.load(SeqCst) && !SPEED.load(SeqCst) {
        if !matches!(player.try_wait(), Ok(None)) {
            return true;
        }
        std::thread::sleep(TICK);
    }
    let _ = player.kill();
    let _ = player.wait();
    false
}

fn talk(data: &Path, name: &str, parts: Vec<String>, fixed: Option<f32>) {
    let me = std::process::id();
    for s in [libc::SIGTERM, libc::SIGINT, libc::SIGUSR1] {
        unsafe { libc::signal(s, on_signal as *const () as libc::sighandler_t) };
    }
    signal(talking(), libc::SIGTERM); // one voice at a time
    let _ = std::fs::create_dir_all(state());
    let _ = std::fs::write(state().join("pid"), format!("{me}\n"));

    let (jobs, todo): (Sender<Job>, Receiver<Job>) = channel();
    let (ready, done) = channel();
    let (data, name, texts) = (data.to_path_buf(), name.to_string(), parts.clone());
    std::thread::spawn(move || match Voice::load(&data, &name) {
        Ok(mut voice) => {
            for job in todo {
                let _ = ready.send((job, voice.say(&texts[job.0], job.1)));
            }
        }
        Err(e) => eprintln!("speak: {e}"),
    });

    let wav = std::env::temp_dir().join(format!("speak-{me}.wav"));
    let duck = std::env::var_os("SPEAK_NO_DUCK").is_none_or(|v| v.is_empty());
    let (mut i, mut shown, mut asked) = (0, false, None);
    while i < parts.len() {
        SPEED.store(false, SeqCst);
        let speed = fixed.unwrap_or_else(read_speed);
        if asked != Some((i, speed)) {
            let _ = jobs.send((i, speed));
        }
        let Some(audio) = wait((i, speed), &done) else { break };
        if i + 1 < parts.len() {
            asked = Some((i + 1, speed)); // the next one is made while this one plays
            let _ = jobs.send((i + 1, speed));
        }
        if let Err(e) = write_wav(&wav, &audio) {
            eprintln!("speak: {e}");
            break;
        }
        let info = format!(
            r#"{{"pid": {me}, "speed": {speed}, "text": {}, "index": {i}, "count": {}, "duck": {duck}}}"#,
            quote(&parts[i]),
            parts.len()
        );
        popup(if shown { "update" } else { "show" }, &info);
        if !shown {
            escape::grab(me);
        }
        shown = true;
        match Command::new("pw-play").arg(&wav).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn() {
            Ok(mut player) => {
                if played(&mut player) {
                    i += 1;
                } // else the same sentence again at the new speed, or the end
            }
            Err(e) => {
                eprintln!("speak: cannot run pw-play: {e}");
                break;
            }
        }
        if STOP.load(SeqCst) {
            break;
        }
    }
    escape::release(me);
    let _ = std::fs::remove_file(&wav);
    if talking() == Some(me as i32) {
        let _ = std::fs::remove_file(state().join("pid"));
    }
    popup("hide", &me.to_string());
    // A sentence made ahead may still be in work, and a normal exit would pull ONNX Runtime from under it.
    unsafe { libc::_exit(0) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn splits_sentences() {
        assert_eq!(sentences("One. Two 3.5!  Three"), ["One.", "Two 3.5!", "Three"]);
        assert!(sentences(" \n").is_empty());
    }

    #[test]
    fn json_text() {
        assert_eq!(quote(r#"a "b" \ c"#), r#""a \"b\" \\ c""#);
    }

    #[test]
    fn speed_stays_in_range() {
        assert_eq!((limit(0.1), limit(1.2999), limit(9.0)), (0.5, 1.3, 2.0));
    }
}

//! Linux and macOS: signals between two speaks, and a player program.

use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::Ordering::SeqCst;
use std::time::Duration;

use crate::{SPEED, STOP};

pub const ONNXRUNTIME: &str = if cfg!(target_os = "macos") { "libonnxruntime.dylib" } else { "libonnxruntime.so" };
pub const ESPEAK: &str = if cfg!(target_os = "macos") { "libespeak-ng.dylib" } else { "libespeak-ng.so" };
const PLAYER: &str = if cfg!(target_os = "macos") { "afplay" } else { "pw-play" };

extern "C" fn on_signal(s: libc::c_int) {
    if s == libc::SIGUSR1 { SPEED.store(true, SeqCst) } else { STOP.store(true, SeqCst) }
}

/// From now on, other speaks can stop this one and change its speed.
pub fn listen() {
    for s in [libc::SIGTERM, libc::SIGINT, libc::SIGUSR1] {
        unsafe { libc::signal(s, on_signal as *const () as libc::sighandler_t) };
    }
}

pub fn alive(pid: i32) -> bool {
    unsafe { libc::kill(pid, 0) == 0 }
}

pub fn stop(pid: i32) {
    unsafe { libc::kill(pid, libc::SIGTERM) };
}

/// Tells it to read the speed again.
pub fn reload(pid: i32) {
    unsafe { libc::kill(pid, libc::SIGUSR1) };
}

pub struct Player(Child);

impl Player {
    pub fn start(wav: &Path, _length: Duration) -> Result<Player, String> {
        let child = Command::new(PLAYER).arg(wav).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn();
        child.map(Player).map_err(|e| format!("cannot run {PLAYER}: {e}"))
    }

    pub fn ended(&mut self) -> bool {
        !matches!(self.0.try_wait(), Ok(None))
    }
}

impl Drop for Player {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

/// Ends at once, without the cleanup of the loaded libraries.
pub fn quit() -> ! {
    unsafe { libc::_exit(0) }
}

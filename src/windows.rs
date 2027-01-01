//! Windows: named events between two speaks (it has no signals), and the system's own sound player.

use std::ffi::c_void;
use std::path::Path;
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicPtr, Ordering::SeqCst};
use std::time::{Duration, Instant};

use crate::{SPEED, STOP};

pub const ONNXRUNTIME: &str = "onnxruntime.dll";
pub const ESPEAK: &str = "espeak-ng.dll";

type Handle = *mut c_void;

#[link(name = "kernel32")]
unsafe extern "system" {
    fn CreateEventW(security: *const c_void, manual: i32, set: i32, name: *const u16) -> Handle;
    fn OpenEventW(access: u32, inherit: i32, name: *const u16) -> Handle;
    fn SetEvent(event: Handle) -> i32;
    fn CloseHandle(handle: Handle) -> i32;
    fn WaitForSingleObject(handle: Handle, ms: u32) -> u32;
    fn GetCurrentProcess() -> Handle;
    fn TerminateProcess(process: Handle, code: u32) -> i32;
}

#[link(name = "winmm")]
unsafe extern "system" {
    fn PlaySoundW(name: *const u16, module: Handle, flags: u32) -> i32;
}

const EVENT_MODIFY_STATE: u32 = 2;
const SND_ASYNC: u32 = 1;
const SND_NODEFAULT: u32 = 2;
const SND_FILENAME: u32 = 0x20000;

static STOP_EVENT: AtomicPtr<c_void> = AtomicPtr::new(null_mut());
static SPEED_EVENT: AtomicPtr<c_void> = AtomicPtr::new(null_mut());

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain([0]).collect()
}

fn event(what: &str, pid: i32) -> Vec<u16> {
    wide(&format!("Local\\speak-{what}-{pid}"))
}

/// From now on, other speaks can stop this one and change its speed.
pub fn listen() {
    let me = std::process::id() as i32;
    for (what, event_handle) in [("stop", &STOP_EVENT), ("speed", &SPEED_EVENT)] {
        event_handle.store(unsafe { CreateEventW(null(), 0, 0, event(what, me).as_ptr()) }, SeqCst);
    }
}

/// Looks whether another speak has set an event.
pub fn poll() {
    for (handle, flag) in [(&STOP_EVENT, &STOP), (&SPEED_EVENT, &SPEED)] {
        let handle = handle.load(SeqCst);
        if !handle.is_null() && unsafe { WaitForSingleObject(handle, 0) } == 0 {
            flag.store(true, SeqCst);
        }
    }
}

/// Whether the event is there, which is as long as its speak runs.
fn with_event(what: &str, pid: i32, set: bool) -> bool {
    unsafe {
        let handle = OpenEventW(EVENT_MODIFY_STATE, 0, event(what, pid).as_ptr());
        if handle.is_null() {
            return false;
        }
        if set {
            SetEvent(handle);
        }
        CloseHandle(handle);
        true
    }
}

pub fn alive(pid: i32) -> bool {
    with_event("stop", pid, false)
}

pub fn stop(pid: i32) {
    with_event("stop", pid, true);
}

/// Tells it to read the speed again.
pub fn reload(pid: i32) {
    with_event("speed", pid, true);
}

/// The sound plays inside this process; its end is known from its length.
pub struct Player(Instant);

impl Player {
    pub fn start(wav: &Path, length: Duration) -> Result<Player, String> {
        let name = wide(&wav.to_string_lossy());
        if unsafe { PlaySoundW(name.as_ptr(), null_mut(), SND_FILENAME | SND_ASYNC | SND_NODEFAULT) } == 0 {
            return Err("Windows cannot play the sound; is there a speaker?".into());
        }
        Ok(Player(Instant::now() + length + Duration::from_millis(100)))
    }

    pub fn ended(&mut self) -> bool {
        Instant::now() >= self.0
    }
}

impl Drop for Player {
    fn drop(&mut self) {
        unsafe { PlaySoundW(null(), null_mut(), 0) };
    }
}

/// Ends at once, without the cleanup of the loaded libraries.
pub fn quit() -> ! {
    unsafe { TerminateProcess(GetCurrentProcess(), 0) };
    std::process::exit(0)
}

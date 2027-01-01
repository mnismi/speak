//! Windows: a system-wide hot key, which ends with this process.

use std::ffi::c_void;
use std::ptr::null_mut;
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};

use crate::STOP;

#[repr(C)]
struct Message {
    window: *mut c_void,
    message: u32,
    wparam: usize,
    lparam: isize,
    time: u32,
    x: i32,
    y: i32,
}

#[link(name = "user32")]
unsafe extern "system" {
    fn RegisterHotKey(window: *mut c_void, id: i32, modifiers: u32, key: u32) -> i32;
    fn PeekMessageW(message: *mut Message, window: *mut c_void, min: u32, max: u32, remove: u32) -> i32;
}

const MOD_NOREPEAT: u32 = 0x4000;
const VK_ESCAPE: u32 = 0x1B;
const WM_HOTKEY: u32 = 0x312;

/// The key is wanted but not ours yet: a speak that is just ending can still have it.
static WANTED: AtomicBool = AtomicBool::new(false);

pub fn grab(_me: u32) {
    WANTED.store(true, SeqCst);
    poll();
}

/// Call it on the thread that called grab.
pub fn poll() {
    unsafe {
        if WANTED.load(SeqCst) && RegisterHotKey(null_mut(), 1, MOD_NOREPEAT, VK_ESCAPE) != 0 {
            WANTED.store(false, SeqCst);
        }
        let mut message = std::mem::zeroed::<Message>();
        while PeekMessageW(&mut message, null_mut(), WM_HOTKEY, WM_HOTKEY, 1) != 0 {
            STOP.store(true, SeqCst);
        }
    }
}

pub fn release(_me: u32) {}

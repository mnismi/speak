//! macOS: a Carbon hot key. It needs no permission from the user, and ends with this process.

use std::ffi::c_void;
use std::ptr::{null_mut, null};
use std::sync::atomic::Ordering::SeqCst;

use crate::STOP;

type Ref = *mut c_void;
type Handler = extern "C" fn(Ref, Ref, *mut c_void) -> i32;

#[repr(C)]
struct HotKeyId {
    signature: u32,
    id: u32,
}

#[repr(C)]
struct EventType {
    class: u32,
    kind: u32,
}

#[link(name = "Carbon", kind = "framework")]
unsafe extern "C" {
    fn GetEventDispatcherTarget() -> Ref;
    fn InstallEventHandler(target: Ref, handler: Handler, count: usize, types: *const EventType, data: *mut c_void, out: *mut Ref) -> i32;
    fn RegisterEventHotKey(key: u32, modifiers: u32, id: HotKeyId, target: Ref, options: u32, out: *mut Ref) -> i32;
    fn ReceiveNextEvent(count: usize, types: *const EventType, timeout: f64, pull: u8, out: *mut Ref) -> i32;
    fn SendEventToEventTarget(event: Ref, target: Ref) -> i32;
    fn ReleaseEvent(event: Ref);
}

const ESCAPE: u32 = 0x35;
const HOT_KEY_PRESSED: EventType = EventType { class: u32::from_be_bytes(*b"keyb"), kind: 5 };

extern "C" fn pressed(_: Ref, _: Ref, _: *mut c_void) -> i32 {
    STOP.store(true, SeqCst);
    0
}

pub fn grab(_me: u32) {
    let id = HotKeyId { signature: u32::from_be_bytes(*b"spek"), id: 1 };
    let (mut handler, mut key) = (null_mut(), null_mut());
    let error = unsafe {
        let target = GetEventDispatcherTarget();
        match InstallEventHandler(target, pressed, 1, &HOT_KEY_PRESSED, null_mut(), &mut handler) {
            0 => RegisterEventHotKey(ESCAPE, 0, id, target, 0, &mut key),
            e => e,
        }
    };
    if error != 0 {
        eprintln!("speak: cannot use Escape: error {error}");
    }
}

/// Hands waiting key events to the handler. Call it on the main thread.
pub fn poll() {
    unsafe {
        let mut event = null_mut();
        while ReceiveNextEvent(0, null(), 0.0, 1, &mut event) == 0 {
            SendEventToEventTarget(event, GetEventDispatcherTarget());
            ReleaseEvent(event);
        }
    }
}

pub fn release(_me: u32) {}

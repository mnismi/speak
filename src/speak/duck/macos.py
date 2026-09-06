"""Ducking on macOS.

macOS's counterpart to the Windows media-session API is MediaRemote, which is what
the keyboard's play/pause key drives. Apple has restricted reading now-playing
information from that framework, so this goes through the key instead - the same
route the physical key takes.

The catch is that the key is a toggle, not a discrete pause. Pressing it when
nothing is playing starts something. So we ask CoreAudio whether the output device
is actually running first, and if the press turns out to have started audio rather
than stopped it, we press again and abandon ducking for this run.
"""

import ctypes
import ctypes.util
import importlib
import time

NX_KEYTYPE_PLAY = 16
KEY_DOWN = 0xA
KEY_UP = 0xB
SETTLE = 0.15  # let the media app act on the key before re-reading the device

kAudioObjectSystemObject = 1
kAudioObjectPropertyElementMain = 0


def _fourcc(code):
    return int.from_bytes(code.encode("ascii"), "big")


kAudioHardwarePropertyDefaultOutputDevice = _fourcc("dOut")
kAudioObjectPropertyScopeGlobal = _fourcc("glob")
kAudioDevicePropertyDeviceIsRunningSomewhere = _fourcc("gone")


class _Address(ctypes.Structure):
    _fields_ = [("mSelector", ctypes.c_uint32),
                ("mScope", ctypes.c_uint32),
                ("mElement", ctypes.c_uint32)]


def _coreaudio():
    """The CoreAudio framework, or None when this is not a Mac."""
    try:
        path = ctypes.util.find_library("CoreAudio")
        return ctypes.CDLL(path) if path else None
    except OSError:
        return None


def _u32_property(lib, obj, selector):
    """Read a UInt32 CoreAudio property. Returns None on any failure."""
    address = _Address(selector, kAudioObjectPropertyScopeGlobal,
                       kAudioObjectPropertyElementMain)
    value = ctypes.c_uint32(0)
    size = ctypes.c_uint32(ctypes.sizeof(value))
    status = lib.AudioObjectGetPropertyData(
        ctypes.c_uint32(obj), ctypes.byref(address),
        ctypes.c_uint32(0), None, ctypes.byref(size), ctypes.byref(value))
    return None if status != 0 else value.value


def output_running():
    """True when the default output device is currently in use by something."""
    lib = _coreaudio()
    if lib is None:
        return False
    device = _u32_property(lib, kAudioObjectSystemObject,
                           kAudioHardwarePropertyDefaultOutputDevice)
    if not device:
        return False
    running = _u32_property(lib, device, kAudioDevicePropertyDeviceIsRunningSomewhere)
    return bool(running)


def _quartz():
    """(Quartz, AppKit) for posting system-defined events, or (None, None)."""
    try:
        import AppKit
        import Quartz
    except Exception:
        return None, None
    return Quartz, AppKit


def press_play_pause():
    """Post the play/pause media key. True if it went out."""
    quartz, appkit = _quartz()
    if quartz is None:
        return False

    event_type = getattr(appkit, "NSEventTypeSystemDefined", 14)
    try:
        for state in (KEY_DOWN, KEY_UP):
            data1 = (NX_KEYTYPE_PLAY << 16) | (state << 8)
            event = appkit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                event_type, (0, 0), state << 8, 0, 0, None, 8, data1, -1)
            quartz.CGEventPost(quartz.kCGHIDEventTap, event.CGEvent())
    except Exception:
        return False
    return True


def _ax_is_trusted():
    """AXIsProcessTrusted from wherever pyobjc exposes it, or None if nowhere."""
    for name in ("ApplicationServices", "HIServices", "Quartz"):
        try:
            module = importlib.import_module(name)
        except Exception:
            continue
        fn = getattr(module, "AXIsProcessTrusted", None)
        if fn is not None:
            return fn
    return None


def accessibility_ok():
    """True or False when we can tell, None when we cannot.

    AXIsProcessTrusted lives in ApplicationServices rather than Quartz, and which
    pyobjc package exposes it has moved around. Reporting "unknown" beats reporting
    a confident "no", which would have the installer nag about a permission that is
    already granted, with no way to tell the two apart.
    """
    fn = _ax_is_trusted()
    if fn is None:
        return None
    try:
        return bool(fn())
    except Exception:
        return None


def duck():
    """Pause whatever is playing. Returns True if we paused something, else None."""
    if not output_running():
        return None
    if not press_play_pause():
        return None

    time.sleep(SETTLE)
    if output_running():
        # We were wrong: the toggle started audio instead of stopping it. Undo and
        # skip ducking rather than leaving the user with music they did not ask for.
        press_play_pause()
        return None
    return True


def unduck(handle):
    """Resume what duck() paused."""
    if handle is None:
        return
    press_play_pause()

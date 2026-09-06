"""Pausing other audio for the duration of the speech.

Every backend exposes the same two functions:

    duck()   -> a handle, or None when it could not pause anything
    unduck(handle) -> restores whatever duck() paused

A backend that cannot work returns None rather than raising. Ducking is a
courtesy; it must never stop the user hearing the sentence.
"""

import importlib
import os
import sys

PROC_VERSION = "/proc/version"


def is_wsl():
    """True when this Linux is running under WSL, where Windows owns the audio."""
    try:
        with open(PROC_VERSION, "r", encoding="utf-8", errors="ignore") as handle:
            return "microsoft" in handle.read().lower()
    except OSError:
        return False


def backend_name():
    """Which ducking backend this machine will use. For --selftest."""
    if os.environ.get("SPEAK_NO_DUCK") == "1":
        return "noop"
    if sys.platform == "win32" or is_wsl():
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    return "noop"


def _backend():
    return importlib.import_module("speak.duck.%s" % backend_name())


def duck():
    """Pause other audio. Returns a handle for unduck(), or None."""
    try:
        return _backend().duck()
    except Exception:
        return None


def unduck(handle):
    """Resume whatever duck() paused. Never raises."""
    if handle is None:
        return
    try:
        _backend().unduck(handle)
    except Exception:
        pass

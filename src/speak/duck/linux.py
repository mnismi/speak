"""Ducking on desktop Linux via MPRIS.

playerctl talks to whatever registers on the MPRIS D-Bus interface - Spotify, VLC,
most browsers. It is not installed by default, and there is no fallback worth
having, so absence simply means no ducking.

Under WSL this backend is never selected; Windows owns the audio there.
"""

import shutil
import subprocess

TIMEOUT = 2.0


def _run(*args):
    """Run playerctl and return its stdout, or "" on any failure."""
    try:
        out = subprocess.run(["playerctl", *args], capture_output=True,
                             timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.decode("utf-8", "ignore").strip()


def duck():
    """Pause MPRIS players that are playing. Returns True if we paused, else None."""
    if not shutil.which("playerctl"):
        return None
    if _run("status") != "Playing":
        return None
    _run("pause")
    return True


def unduck(handle):
    """Resume what duck() paused."""
    if handle is None:
        return
    _run("play")

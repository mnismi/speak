"""One voice at a time, and changing it while it talks.

The speaking process holds a lock on a small state file that says who it is and how
fast it is going. Everything else - `speak --stop`, `speak --faster`, the popup's
buttons, the next `speak` - finds it there and signals it. The lock, not the file, is
what means "someone is speaking": it vanishes with the process, so a crash can never
leave us signalling whoever inherited its pid.

Native Windows has neither the lock nor the signals, so there a turn is always free
and a new speed only applies to the next speech.
"""

import json
import os
import pathlib
import signal
import time

try:
    import fcntl
except ImportError:
    fcntl = None

MIN_SPEED, MAX_SPEED, STEP = 0.5, 2.0, 0.1
RECORD = 64  # fixed length, so rewriting it is one write and never half a record


class Busy(Exception):
    """Another speak would not give up its turn."""


def state_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return pathlib.Path(base) / "speak"


def clamp(speed):
    return round(min(MAX_SPEED, max(MIN_SPEED, speed)), 2)


def saved_speed():
    """The speed last picked while something was speaking, or None."""
    try:
        return clamp(float((state_dir() / "speed").read_text()))
    except (OSError, ValueError):
        return None


def starting_speed(flag):
    """-s, then SPEAK_SPEED, then the saved speed, then normal."""
    if flag is not None:
        return flag
    if os.environ.get("SPEAK_SPEED"):
        return float(os.environ["SPEAK_SPEED"])
    return saved_speed() or 1.0


def speaking():
    """{"pid", "speed"} of the process speaking now, or None."""
    if fcntl is None:
        return None
    try:
        with open(state_dir() / "speaking", "rb") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
                return None  # nobody holds it
            except BlockingIOError:
                return json.loads(handle.read())
    except (OSError, ValueError):
        return None


def _signal(who, sig):
    try:
        os.kill(who["pid"], sig)
    except ProcessLookupError:
        pass


def stop():
    """Stop whoever is speaking. True if someone was."""
    who = speaking()
    if who is None:
        return False
    _signal(who, signal.SIGTERM)
    return True


def set_speed(speed):
    """Save a speed as the default and apply it to whoever is speaking now."""
    speed = clamp(speed)
    folder = state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "speed").write_text("%s\n" % speed)
    who = speaking()
    if who is not None:
        _signal(who, signal.SIGUSR1)  # it re-reads the saved speed
    return speed


def nudge(by):
    """Change speed relative to what is being heard, or to the default when idle."""
    who = speaking()
    return set_speed((who["speed"] if who else starting_speed(None)) + by)


class Turn:
    """The right to speak. Held until release() or until the process ends."""

    def __init__(self, fd, replaced):
        self._fd = fd
        self.replaced = replaced

    def update(self, speed):
        if self._fd is not None:
            record = json.dumps({"pid": os.getpid(), "speed": speed})
            os.pwrite(self._fd, record.ljust(RECORD).encode(), 0)

    def release(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def take_turn(speed, timeout=3.0):
    """Become the one speaking, stopping whoever was. Raises Busy if they will not."""
    if fcntl is None:
        return Turn(None, False)

    state_dir().mkdir(parents=True, exist_ok=True)
    fd = os.open(state_dir() / "speaking", os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + timeout
    asked = None
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            pass
        who = speaking()
        if who is not None and who["pid"] != asked:
            asked = who["pid"]
            _signal(who, signal.SIGTERM)
        if time.monotonic() > deadline:
            os.close(fd)
            raise Busy
        time.sleep(0.02)

    turn = Turn(fd, asked is not None)
    turn.update(speed)
    return turn

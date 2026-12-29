"""The card at the bottom of the screen while speak talks: slower, faster, stop.

It runs as its own process, because AppKit wants the main thread and the speech is
using it. We send it a JSON line per sentence; closing its stdin closes the card, so
it also goes away if speak dies without saying goodbye. Its buttons go through
speak.control, exactly like `speak --faster` typed in a terminal.

Like ducking, it is a courtesy: nothing here may stop the user hearing the sentence.
"""

import json
import os
import subprocess
import sys


def backend_name():
    """Which popup this machine will use. For --selftest."""
    if sys.platform == "darwin" and os.environ.get("SPEAK_NO_POPUP") != "1":
        return "macos"
    return "none"


class Popup:
    def __init__(self, proc):
        self.proc = proc

    def show(self, text, speed):
        """Show the sentence being spoken, opening the card if it is not up yet."""
        if self.proc is None:
            return
        try:
            self.proc.stdin.write(json.dumps({"text": text, "speed": speed}).encode() + b"\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def close(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
        except OSError:
            pass


def start(cmd):
    try:
        return Popup(subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL))
    except OSError:
        return Popup(None)


def launch():
    """A popup for this machine, invisible until the first show()."""
    if backend_name() == "none":
        return Popup(None)
    return start([sys.executable, "-m", "speak.popup.macos"])

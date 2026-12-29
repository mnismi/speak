import os
import subprocess
import sys
import time

import pytest

from speak import audio, control, talk


class Signals:
    """Stands in for the real signal flags."""

    def __init__(self):
        self.stop = False
        self.speed = None

    interrupted = talk.Signals.interrupted
    take_speed = talk.Signals.take_speed


class Player:
    """Records what was heard; on_write lets a test interrupt mid-sentence."""

    def __init__(self, on_write=None):
        self.heard = []
        self.drops = 0
        self.on_write = on_write

    def write(self, pcm):
        self.heard.append(pcm)
        if self.on_write:
            self.on_write(len(self.heard))

    def drop(self):
        self.drops += 1


def synth(text, speed):
    return ("<%s@%s>" % (text, speed)).encode()


def said(player):
    return b"".join(player.heard).replace(b"\0", b"").decode()


def test_sentences_split_on_end_punctuation():
    assert talk.sentences("One. Two!  Three?\nFour") == ["One.", "Two!", "Three?", "Four"]


def test_sentences_leave_decimals_alone():
    assert talk.sentences("Speed is 1.5 now.") == ["Speed is 1.5 now."]


def test_play_stops_part_way_and_drops_what_is_queued():
    player = Player()
    pcm = bytes(audio.BLOCK * 4)
    assert audio.play(player, pcm, lambda: len(player.heard) == 2) is False
    assert len(player.heard) == 2
    assert player.drops == 1


def test_play_reports_when_everything_was_heard():
    player = Player()
    assert audio.play(player, bytes(audio.BLOCK * 2 + 6), lambda: False) is True
    assert sum(map(len, player.heard)) == audio.BLOCK * 2 + 6
    assert player.drops == 0


def test_every_sentence_is_shown_and_spoken_in_order():
    player, shown = Player(), []
    talk.say(["a", "b"], synth, player, lambda t, s: shown.append((t, s)), 1.0, Signals())
    assert said(player) == "<a@1.0><b@1.0>"
    assert shown == [("a", 1.0), ("b", 1.0)]


def test_there_is_a_pause_between_sentences_but_not_after_the_last():
    player = Player()
    talk.say(["a", "b"], synth, player, lambda *a: None, 1.0, Signals())
    heard = b"".join(player.heard)
    assert b"\0" * 100 in heard
    assert heard.endswith(b">")


def test_a_first_clip_made_earlier_is_not_made_again():
    made = []
    player = Player()
    talk.say(["a"], lambda t, s: made.append(t) or b"x", player, lambda *a: None, 1.0,
             Signals(), first=b"ready")
    assert said(player) == "ready"
    assert made == []


def test_a_speed_change_repeats_the_current_sentence_and_sticks():
    signals = Signals()

    def change(writes):
        if writes == 1:
            signals.speed = 1.5

    long = lambda t, s: synth(t, s) + bytes(audio.BLOCK * 3)
    player, shown = Player(change), []
    talk.say(["a", "b"], long, player, lambda t, s: shown.append((t, s)), 1.0, signals)
    assert said(player) == "<a@1.0><a@1.5><b@1.5>"
    assert shown == [("a", 1.0), ("a", 1.5), ("b", 1.5)]
    assert player.drops == 1


def test_stop_ends_it_without_the_remaining_sentences():
    signals = Signals()

    def stop(writes):
        signals.stop = True

    player = Player(stop)
    talk.say(["a", "b"], lambda t, s: synth(t, s) + bytes(audio.BLOCK * 3), player,
             lambda *a: None, 1.0, signals)
    assert said(player) == "<a@1.0>"


def test_stop_does_not_wait_for_slow_synthesis():
    signals = Signals()

    def slow(text, speed):
        signals.stop = True
        time.sleep(1.0)
        return b"late"

    player = Player()
    started = time.monotonic()
    talk.say(["a"], slow, player, lambda *a: None, 1.0, signals)
    assert time.monotonic() - started < 0.6
    assert player.heard == []


def test_a_synthesis_error_is_not_swallowed():
    def broken(text, speed):
        raise ValueError("no voice")

    with pytest.raises(ValueError):
        talk.say(["a"], broken, Player(), lambda *a: None, 1.0, Signals())


SPEAKER = '''
import sys, time
from speak import control, talk

class Player:
    def write(self, pcm): time.sleep(0.02)
    def drop(self): pass

signals = talk.Signals(1.0)
signals.install()
signals.turn = control.take_turn(1.0)
def show(text, speed): print("show", speed, flush=True)
talk.say(["forever"], lambda t, s: bytes(24000 * 60), Player(), show, 1.0, signals)
signals.turn.release()
print("stopped cleanly", flush=True)
'''


@pytest.mark.skipif(sys.platform == "win32", reason="live controls need POSIX signals")
def test_a_real_process_obeys_faster_then_stop(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    proc = subprocess.Popen([sys.executable, "-c", SPEAKER], stdout=subprocess.PIPE,
                            text=True, env=dict(os.environ))
    try:
        assert proc.stdout.readline() == "show 1.0\n"
        assert control.nudge(control.STEP) == 1.1
        assert proc.stdout.readline() == "show 1.1\n"
        assert control.speaking() == {"pid": proc.pid, "speed": 1.1}
        control.stop()
        assert proc.stdout.readline() == "stopped cleanly\n"
        assert proc.wait(timeout=5) == 0
        assert control.speaking() is None
    finally:
        proc.kill()

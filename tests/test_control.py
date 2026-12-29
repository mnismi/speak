import os
import signal
import sys

import pytest

from speak import control

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="live controls need POSIX signals")


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("SPEAK_SPEED", raising=False)
    return tmp_path / "speak"


@pytest.fixture
def sent(monkeypatch):
    """Record signals instead of delivering them to the test process."""
    calls = []
    monkeypatch.setattr(control.os, "kill", lambda pid, sig: calls.append((pid, sig)))
    return calls


def test_speed_defaults_to_one():
    assert control.starting_speed(None) == 1.0


def test_a_saved_speed_becomes_the_default():
    control.set_speed(1.3)
    assert control.starting_speed(None) == 1.3


def test_the_environment_beats_the_saved_speed(monkeypatch):
    control.set_speed(1.3)
    monkeypatch.setenv("SPEAK_SPEED", "0.8")
    assert control.starting_speed(None) == 0.8


def test_the_flag_beats_everything(monkeypatch):
    control.set_speed(1.3)
    monkeypatch.setenv("SPEAK_SPEED", "0.8")
    assert control.starting_speed(1.7) == 1.7


def test_a_corrupt_saved_speed_is_ignored(state):
    control.set_speed(1.3)
    (state / "speed").write_text("fast please")
    assert control.starting_speed(None) == 1.0


@pytest.mark.parametrize("asked, kept", [(9, 2.0), (0.1, 0.5), (1.2000000000000002, 1.2)])
def test_set_speed_clamps_and_rounds(asked, kept):
    assert control.set_speed(asked) == kept


def test_nobody_is_speaking_at_first():
    assert control.speaking() is None


def test_a_turn_reports_who_is_speaking_and_how_fast():
    turn = control.take_turn(1.4)
    assert control.speaking() == {"pid": os.getpid(), "speed": 1.4}
    turn.update(0.9)
    assert control.speaking() == {"pid": os.getpid(), "speed": 0.9}
    turn.release()
    assert control.speaking() is None


def test_a_state_file_left_by_a_crash_does_not_count_as_speaking(state):
    # The pid may belong to somebody else by now; signalling it would be a disaster.
    state.mkdir(parents=True)
    (state / "speaking").write_text('{"pid": 1, "speed": 1.0}')
    assert control.speaking() is None


def test_stop_does_nothing_when_nobody_is_speaking(sent):
    assert control.stop() is False
    assert sent == []


def test_stop_terminates_the_speaker(sent):
    turn = control.take_turn(1.0)
    assert control.stop() is True
    turn.release()
    assert sent == [(os.getpid(), signal.SIGTERM)]


def test_set_speed_tells_the_speaker(sent):
    turn = control.take_turn(1.0)
    control.set_speed(1.5)
    turn.release()
    assert sent == [(os.getpid(), signal.SIGUSR1)]


def test_nudge_starts_from_the_speed_being_spoken_not_the_saved_one(sent):
    control.set_speed(1.0)
    turn = control.take_turn(1.6)
    assert control.nudge(control.STEP) == 1.7
    turn.release()


def test_nudge_starts_from_the_saved_speed_when_idle():
    control.set_speed(1.2)
    assert control.nudge(-control.STEP) == 1.1


def test_a_new_turn_asks_the_old_speaker_to_stop_and_waits_for_it(monkeypatch):
    old = control.take_turn(1.0)
    calls = []

    def kill(pid, sig):
        calls.append(sig)
        old.release()

    monkeypatch.setattr(control.os, "kill", kill)
    new = control.take_turn(1.0)
    assert calls == [signal.SIGTERM]
    assert new.replaced is True
    new.release()


def test_a_turn_with_nobody_before_it_replaced_nobody():
    turn = control.take_turn(1.0)
    assert turn.replaced is False
    turn.release()


def test_taking_a_turn_gives_up_on_a_speaker_that_will_not_stop(sent):
    old = control.take_turn(1.0)
    with pytest.raises(control.Busy):
        control.take_turn(1.0, timeout=0.1)
    old.release()

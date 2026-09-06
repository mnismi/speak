from speak.duck import macos


def test_duck_does_nothing_when_no_audio_is_playing(monkeypatch):
    monkeypatch.setattr(macos, "output_running", lambda: False)
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    assert macos.duck() is None
    assert pressed == []


def test_duck_presses_the_key_when_audio_is_playing(monkeypatch):
    states = iter([True, False])  # playing, then stopped: the press worked
    monkeypatch.setattr(macos, "output_running", lambda: next(states))
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    assert macos.duck() is True
    assert len(pressed) == 1


def test_duck_undoes_itself_when_the_press_starts_playback(monkeypatch):
    # False positive from CoreAudio: we thought audio was playing, the toggle
    # actually started something. Press again and give up rather than leave it on.
    states = iter([True, True])
    monkeypatch.setattr(macos, "output_running", lambda: next(states))
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    monkeypatch.setattr(macos.time, "sleep", lambda s: None)
    assert macos.duck() is None
    assert len(pressed) == 2


def test_duck_returns_none_when_the_key_cannot_be_posted(monkeypatch):
    monkeypatch.setattr(macos, "output_running", lambda: True)
    monkeypatch.setattr(macos, "press_play_pause", lambda: False)
    assert macos.duck() is None


def test_unduck_presses_once(monkeypatch):
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    macos.unduck(True)
    assert len(pressed) == 1


def test_unduck_ignores_a_none_handle(monkeypatch):
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    macos.unduck(None)
    assert pressed == []


def test_output_running_is_false_off_macos(monkeypatch):
    monkeypatch.setattr(macos, "_coreaudio", lambda: None)
    assert macos.output_running() is False


def test_press_is_false_without_pyobjc(monkeypatch):
    monkeypatch.setattr(macos, "_quartz", lambda: (None, None))
    assert macos.press_play_pause() is False

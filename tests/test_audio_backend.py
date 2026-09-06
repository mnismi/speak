from speak import audio


def test_player_cmd_prefers_paplay(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "paplay" else None)
    assert audio.player_cmd()[0] == "paplay"


def test_player_cmd_falls_back_to_aplay(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "aplay" else None)
    assert audio.player_cmd()[0] == "aplay"


def test_player_cmd_falls_back_to_ffplay(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "ffplay" else None)
    assert audio.player_cmd()[0] == "ffplay"


def test_player_cmd_is_none_when_nothing_is_installed(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: None)
    assert audio.player_cmd() is None


def test_backend_name_prefers_sounddevice(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: object())
    assert audio.backend_name() == "sounddevice"


def test_backend_name_reports_the_subprocess_player(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: None)
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "aplay" else None)
    assert audio.backend_name() == "aplay"


def test_backend_name_is_none_when_there_is_no_output(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: None)
    monkeypatch.setattr(audio.shutil, "which", lambda n: None)
    assert audio.backend_name() == "none"


def test_open_player_raises_when_there_is_no_output(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: None)
    monkeypatch.setattr(audio.shutil, "which", lambda n: None)
    try:
        audio.open_player()
    except RuntimeError as exc:
        assert "no audio output" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")

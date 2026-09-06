from speak.duck import linux


def test_duck_is_none_without_playerctl(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: None)
    assert linux.duck() is None


def test_duck_is_none_when_nothing_is_playing(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: "/usr/bin/playerctl")
    monkeypatch.setattr(linux, "_run", lambda *a: "Paused")
    assert linux.duck() is None


def test_duck_pauses_when_something_is_playing(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: "/usr/bin/playerctl")
    calls = []

    def fake_run(*args):
        calls.append(args)
        return "Playing"

    monkeypatch.setattr(linux, "_run", fake_run)
    assert linux.duck() is True
    assert ("pause",) in calls


def test_unduck_plays_again(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: "/usr/bin/playerctl")
    calls = []
    monkeypatch.setattr(linux, "_run", lambda *a: calls.append(a) or "")
    linux.unduck(True)
    assert ("play",) in calls


def test_unduck_ignores_a_none_handle(monkeypatch):
    calls = []
    monkeypatch.setattr(linux, "_run", lambda *a: calls.append(a) or "")
    linux.unduck(None)
    assert calls == []

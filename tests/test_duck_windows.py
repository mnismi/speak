from speak.duck import windows


def test_powershell_prefers_the_wsl_mount_path(monkeypatch):
    monkeypatch.setattr(windows.os.path, "exists", lambda p: p == windows.WSL_POWERSHELL)
    assert windows.powershell() == windows.WSL_POWERSHELL


def test_powershell_falls_back_to_path_lookup(monkeypatch):
    monkeypatch.setattr(windows.os.path, "exists", lambda p: False)
    monkeypatch.setattr(windows.shutil, "which", lambda n: r"C:\ps.exe")
    assert windows.powershell() == r"C:\ps.exe"


def test_powershell_is_none_when_there_is_no_powershell(monkeypatch):
    monkeypatch.setattr(windows.os.path, "exists", lambda p: False)
    monkeypatch.setattr(windows.shutil, "which", lambda n: None)
    assert windows.powershell() is None


def test_duck_returns_none_without_powershell(monkeypatch):
    monkeypatch.setattr(windows, "powershell", lambda: None)
    assert windows.duck() is None


def test_unduck_tolerates_none():
    windows.unduck(None)


def test_the_script_pauses_only_what_is_playing():
    # The guard that stops us resuming a tab the user paused themselves.
    assert "PlaybackStatus -eq 'Playing'" in windows.DUCK_PS
    assert "TryPauseAsync" in windows.DUCK_PS
    assert "TryPlayAsync" in windows.DUCK_PS

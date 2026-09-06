from speak import duck


def test_no_duck_env_wins_over_everything(monkeypatch):
    monkeypatch.setenv("SPEAK_NO_DUCK", "1")
    monkeypatch.setattr(duck.sys, "platform", "darwin")
    assert duck.backend_name() == "noop"


def test_native_windows_uses_the_windows_backend(monkeypatch):
    monkeypatch.delenv("SPEAK_NO_DUCK", raising=False)
    monkeypatch.setattr(duck.sys, "platform", "win32")
    monkeypatch.setattr(duck, "is_wsl", lambda: False)
    assert duck.backend_name() == "windows"


def test_wsl_uses_the_windows_backend(monkeypatch):
    monkeypatch.delenv("SPEAK_NO_DUCK", raising=False)
    monkeypatch.setattr(duck.sys, "platform", "linux")
    monkeypatch.setattr(duck, "is_wsl", lambda: True)
    assert duck.backend_name() == "windows"


def test_macos_uses_the_macos_backend(monkeypatch):
    monkeypatch.delenv("SPEAK_NO_DUCK", raising=False)
    monkeypatch.setattr(duck.sys, "platform", "darwin")
    monkeypatch.setattr(duck, "is_wsl", lambda: False)
    assert duck.backend_name() == "macos"


def test_plain_linux_uses_the_linux_backend(monkeypatch):
    monkeypatch.delenv("SPEAK_NO_DUCK", raising=False)
    monkeypatch.setattr(duck.sys, "platform", "linux")
    monkeypatch.setattr(duck, "is_wsl", lambda: False)
    assert duck.backend_name() == "linux"


def test_is_wsl_reads_proc_version(tmp_path, monkeypatch):
    proc = tmp_path / "version"
    proc.write_text("Linux version 6.6.87.2-microsoft-standard-WSL2")
    monkeypatch.setattr(duck, "PROC_VERSION", str(proc))
    assert duck.is_wsl() is True


def test_is_wsl_false_on_a_normal_kernel(tmp_path, monkeypatch):
    proc = tmp_path / "version"
    proc.write_text("Linux version 6.6.87.2-generic")
    monkeypatch.setattr(duck, "PROC_VERSION", str(proc))
    assert duck.is_wsl() is False


def test_is_wsl_false_when_proc_version_is_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(duck, "PROC_VERSION", str(tmp_path / "nope"))
    assert duck.is_wsl() is False


def test_noop_backend_ducks_nothing():
    from speak.duck import noop

    assert noop.duck() is None
    noop.unduck(None)


def test_facade_returns_none_when_the_backend_fails(monkeypatch):
    class Boom:
        @staticmethod
        def duck():
            raise OSError("no media control here")

    monkeypatch.setattr(duck, "_backend", lambda: Boom)
    assert duck.duck() is None

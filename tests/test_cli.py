import pytest

from speak import cli


def test_parser_defaults():
    args = cli.parser().parse_args(["hello"])
    assert args.text == ["hello"]
    assert args.voice == "af_heart"
    assert args.speed is None  # resolved later: flag, environment, saved, 1.0
    assert args.lang == "a"
    assert args.out is None
    assert args.selftest is False


def test_parser_reads_env_defaults(monkeypatch):
    monkeypatch.setenv("SPEAK_VOICE", "am_michael")
    monkeypatch.setenv("SPEAK_LANG", "b")
    args = cli.parser().parse_args(["hi"])
    assert args.voice == "am_michael"
    assert args.lang == "b"


def test_read_text_joins_arguments():
    assert cli.read_text(["one", "two"], lambda: "") == "one two"


def test_read_text_falls_back_to_stdin():
    assert cli.read_text([], lambda: "  piped in \n") == "piped in"


def test_read_text_rejects_empty_input():
    with pytest.raises(SystemExit):
        cli.read_text([], lambda: "   ")


def test_selftest_reports_both_backends(capsys, monkeypatch):
    monkeypatch.setattr(cli.audio, "backend_name", lambda: "sounddevice")
    monkeypatch.setattr(cli.duck, "backend_name", lambda: "macos")
    cli.selftest()
    out = capsys.readouterr().out
    assert "playback: sounddevice" in out
    assert "ducking: macos" in out


def test_main_runs_selftest_without_synthesising(monkeypatch):
    monkeypatch.setattr(cli.sys, "argv", ["speak", "--selftest"])
    called = []
    monkeypatch.setattr(cli, "selftest", lambda: called.append(1))
    monkeypatch.setattr(cli, "speak", lambda *a, **k: pytest.fail("should not synthesise"))
    cli.main()
    assert called == [1]


def test_install_claude_md_writes_the_block(tmp_path, monkeypatch, capsys):
    target = tmp_path / "CLAUDE.md"
    monkeypatch.setattr(cli.sys, "argv",
                        ["speak", "--install-claude-md", "--claude-md-path", str(target)])
    cli.main()
    assert cli.claude_md.BEGIN in target.read_text()
    assert "created" in capsys.readouterr().out


def test_install_claude_md_does_not_synthesise(tmp_path, monkeypatch):
    target = tmp_path / "CLAUDE.md"
    monkeypatch.setattr(cli.sys, "argv",
                        ["speak", "--install-claude-md", "--claude-md-path", str(target)])
    monkeypatch.setattr(cli, "speak", lambda *a, **k: pytest.fail("should not synthesise"))
    cli.main()


def test_selftest_reports_accessibility_on_macos(capsys, monkeypatch):
    monkeypatch.setattr(cli.audio, "backend_name", lambda: "sounddevice")
    monkeypatch.setattr(cli.duck, "backend_name", lambda: "macos")
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    monkeypatch.setattr(cli, "_accessibility_ok", lambda: False)
    cli.selftest()
    assert "accessibility: no" in capsys.readouterr().out


def test_selftest_omits_accessibility_off_macos(capsys, monkeypatch):
    monkeypatch.setattr(cli.audio, "backend_name", lambda: "sounddevice")
    monkeypatch.setattr(cli.duck, "backend_name", lambda: "windows")
    monkeypatch.setattr(cli.sys, "platform", "linux")
    cli.selftest()
    assert "accessibility" not in capsys.readouterr().out


def test_selftest_reports_unknown_accessibility(capsys, monkeypatch):
    monkeypatch.setattr(cli.audio, "backend_name", lambda: "sounddevice")
    monkeypatch.setattr(cli.duck, "backend_name", lambda: "macos")
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    monkeypatch.setattr(cli, "_accessibility_ok", lambda: None)
    cli.selftest()
    assert "accessibility: unknown" in capsys.readouterr().out


def test_selftest_reports_granted_accessibility(capsys, monkeypatch):
    monkeypatch.setattr(cli.audio, "backend_name", lambda: "sounddevice")
    monkeypatch.setattr(cli.duck, "backend_name", lambda: "macos")
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    monkeypatch.setattr(cli, "_accessibility_ok", lambda: True)
    cli.selftest()
    assert "accessibility: yes" in capsys.readouterr().out


@pytest.mark.parametrize("argv, call", [
    (["--stop"], ("stop",)),
    (["--faster"], ("nudge", 0.1)),
    (["--slower"], ("nudge", -0.1)),
    (["--set-speed", "1.3"], ("set_speed", 1.3)),
])
def test_control_flags_do_not_synthesise(argv, call, monkeypatch):
    calls = []
    monkeypatch.setattr(cli.sys, "argv", ["speak", *argv])
    monkeypatch.setattr(cli, "speak", lambda *a, **k: pytest.fail("should not synthesise"))
    monkeypatch.setattr(cli.control, "stop", lambda: calls.append(("stop",)))
    monkeypatch.setattr(cli.control, "nudge", lambda by: calls.append(("nudge", by)) or 1.0)
    monkeypatch.setattr(cli.control, "set_speed", lambda s: calls.append(("set_speed", s)) or s)
    cli.main()
    assert calls == [call]


def test_selftest_reports_the_popup(capsys, monkeypatch):
    monkeypatch.setattr(cli.audio, "backend_name", lambda: "sounddevice")
    monkeypatch.setattr(cli.popup, "backend_name", lambda: "macos")
    cli.selftest()
    assert "popup: macos" in capsys.readouterr().out

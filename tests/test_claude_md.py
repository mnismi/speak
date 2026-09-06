import pathlib

from speak import claude_md

OTHER = "# graphify\n\nSome unrelated rule the user wrote.\n"


def test_apply_to_empty_returns_just_the_block():
    out = claude_md.apply("")
    assert out.startswith(claude_md.BEGIN)
    assert out.rstrip().endswith(claude_md.END)


def test_apply_appends_and_preserves_existing_content():
    out = claude_md.apply(OTHER)
    assert out.startswith(OTHER)
    assert claude_md.BEGIN in out
    assert claude_md.END in out


def test_apply_replaces_only_between_markers():
    first = claude_md.apply(OTHER)
    stale = first.replace("Kokoro", "STALE-CONTENT")
    out = claude_md.apply(stale)
    assert "STALE-CONTENT" not in out
    assert out.startswith(OTHER)
    assert out.count(claude_md.BEGIN) == 1


def test_apply_is_idempotent():
    once = claude_md.apply(OTHER)
    twice = claude_md.apply(once)
    assert once == twice


def test_apply_adopts_an_unmarked_speak_section():
    legacy = OTHER + "\n# speak\n\nOld hand-written speak rules.\n\n# release\n\nKeep me.\n"
    out = claude_md.apply(legacy)
    assert "Old hand-written speak rules." not in out
    assert out.count(claude_md.BEGIN) == 1
    assert out.startswith(OTHER)
    assert out.rstrip().endswith("Keep me.")


def test_install_creates_missing_file(tmp_path):
    target = tmp_path / "CLAUDE.md"
    assert claude_md.install(target) == "created"
    assert claude_md.BEGIN in target.read_text()


def test_install_backs_up_before_modifying(tmp_path):
    target = tmp_path / "CLAUDE.md"
    target.write_text(OTHER)
    assert claude_md.install(target) == "appended"
    backups = list(tmp_path.glob("CLAUDE.md.speak-backup-*"))
    assert len(backups) == 1
    assert backups[0].read_text() == OTHER


def test_install_reports_updated_on_second_run(tmp_path):
    target = tmp_path / "CLAUDE.md"
    target.write_text(OTHER)
    claude_md.install(target)
    assert claude_md.install(target) == "updated"

import json
import sys

import pytest

from speak import popup


def test_popup_is_macos_only(monkeypatch):
    monkeypatch.delenv("SPEAK_NO_POPUP", raising=False)
    monkeypatch.setattr(popup.sys, "platform", "linux")
    assert popup.backend_name() == "none"
    monkeypatch.setattr(popup.sys, "platform", "darwin")
    assert popup.backend_name() == "macos"


def test_no_popup_env_turns_it_off(monkeypatch):
    monkeypatch.setattr(popup.sys, "platform", "darwin")
    monkeypatch.setenv("SPEAK_NO_POPUP", "1")
    assert popup.backend_name() == "none"


def test_a_missing_popup_can_still_be_used():
    nothing = popup.Popup(None)
    nothing.show("hi", 1.0)
    nothing.close()


def test_show_sends_one_json_line_each_and_close_ends_the_stream(tmp_path):
    out = tmp_path / "out"
    copy = "import sys; open(sys.argv[1], 'w').write(sys.stdin.read())"
    card = popup.start([sys.executable, "-c", copy, str(out)])
    card.show("Line\nbreak", 1.0)
    card.show("Two", 1.1)
    card.close()
    card.proc.wait(timeout=5)
    assert [json.loads(line) for line in out.read_text().splitlines()] == [
        {"text": "Line\nbreak", "speed": 1.0}, {"text": "Two", "speed": 1.1}]


def test_a_popup_that_died_never_stops_the_speech():
    card = popup.start([sys.executable, "-c", "pass"])
    card.proc.wait(timeout=5)
    card.show("hi", 1.0)
    card.show("hi again", 1.0)
    card.close()


def test_a_popup_that_cannot_start_never_stops_the_speech():
    card = popup.start(["/nonexistent/popup"])
    card.show("hi", 1.0)
    card.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="needs AppKit")
class TestMacCard:
    @pytest.fixture
    def card(self):
        from speak.popup import macos

        self.calls = []
        return macos.Card(set_speed=lambda s: self.calls.append(s) or s,
                          stop=lambda: self.calls.append("stop"))

    def test_it_shows_the_sentence_and_speed(self, card):
        card.update("Fixed the parser.", 1.3)
        assert card.sentence.stringValue() == "Fixed the parser."
        assert card.speed_label.stringValue() == "1.3x"

    def test_buttons_step_the_speed_and_stop(self, card):
        card.update("Hi.", 1.0)
        card.faster.performClick_(None)
        card.faster.performClick_(None)  # before speak has answered the first
        card.slower.performClick_(None)
        card.stop.performClick_(None)
        assert self.calls == [1.1, 1.2, 1.1, "stop"]

    def test_buttons_are_disabled_at_the_limits(self, card):
        card.update("Hi.", 2.0)
        assert not card.faster.isEnabled() and card.slower.isEnabled()
        card.update("Hi.", 0.5)
        assert card.faster.isEnabled() and not card.slower.isEnabled()

    def test_it_never_takes_the_keyboard(self, card):
        assert not card.panel.canBecomeKeyWindow()
        assert not card.panel.canBecomeMainWindow()

    def test_a_long_sentence_wraps_instead_of_widening(self, card):
        card.update("Short.", 1.0)
        short = card.panel.frame().size
        card.update("word " * 60, 1.0)
        long = card.panel.frame().size
        assert long.height > short.height
        assert long.width < 700

    def test_a_long_sentence_keeps_clear_of_the_edges(self, card):
        card.update("word " * 60, 1.0)
        back = card.panel.contentView()
        back.layoutSubtreeIfNeeded()
        text = card.sentence.convertRect_toView_(card.sentence.bounds(), back)
        assert text.origin.y >= 10
        assert text.origin.y + text.size.height <= back.bounds().size.height - 10

"""speak - read text aloud with Kokoro TTS.

    speak "hello there"
    echo "hello there" | speak
    speak -v am_michael -s 1.2 "faster, different voice"
    speak -o out.wav "save instead of playing"
    speak --stop | --faster | --slower | --set-speed 1.3
    speak --selftest

While it talks, macOS shows a card at the bottom of the screen with slower, faster
and stop buttons. A speed picked there, or with the flags above, is remembered. A new
speak replaces one that is still talking. Set SPEAK_NO_POPUP=1 to hide the card.

Pauses whatever else is playing for the duration of the speech and resumes it
after. Set SPEAK_NO_DUCK=1 to leave other audio alone.
"""

import argparse
import glob
import os
import sys
import time
import warnings

from speak import audio, claude_md, control, duck, popup, talk

REPO = "hexgrad/Kokoro-82M"
HANDOVER = 0.3  # lets music the last speak resumed start up, so we can see to pause it

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
warnings.filterwarnings("ignore")


def parser():
    p = argparse.ArgumentParser(prog="speak", description="Speak text aloud with Kokoro TTS.")
    p.add_argument("text", nargs="*", help="text to speak; reads stdin when omitted")
    p.add_argument("-v", "--voice", default=os.environ.get("SPEAK_VOICE", "af_heart"))
    p.add_argument("-s", "--speed", type=float,
                   help="default: SPEAK_SPEED, else the last speed picked, else 1.0")
    p.add_argument("-l", "--lang", default=os.environ.get("SPEAK_LANG", "a"),
                   help="language code: a=US, b=UK, e=es, f=fr, h=hi, i=it, j=ja, p=pt-br, z=zh")
    p.add_argument("-o", "--out", metavar="WAV", help="write a WAV file instead of playing")
    live = p.add_mutually_exclusive_group()
    live.add_argument("--stop", action="store_true", help="stop whatever is being spoken")
    live.add_argument("--faster", action="store_true", help="speed up, now and from now on")
    live.add_argument("--slower", action="store_true", help="slow down, now and from now on")
    live.add_argument("--set-speed", type=float, metavar="SPEED",
                      help="use this speed, now and from now on")
    p.add_argument("--selftest", action="store_true",
                   help="report which playback, ducking and popup backends this machine uses")
    p.add_argument("--install-claude-md", action="store_true",
                   help="write the speak instruction into the global CLAUDE.md")
    p.add_argument("--claude-md-path", default=os.path.expanduser("~/.claude/CLAUDE.md"),
                   help="where that file lives")
    return p


def read_text(words, stdin_read):
    """The text to speak, from arguments or stdin. Exits if there is none."""
    text = " ".join(words).strip() if words else stdin_read().strip()
    if not text:
        sys.exit("speak: no text given")
    return text


def _accessibility_ok():
    from speak.duck import macos

    return macos.accessibility_ok()


def selftest():
    print("playback: %s" % audio.backend_name())
    print("ducking: %s" % duck.backend_name())
    print("popup: %s" % popup.backend_name())
    if sys.platform == "darwin":
        ok = _accessibility_ok()
        print("accessibility: %s" % ("unknown" if ok is None else "yes" if ok else "no"))


def _prefer_cache(voice):
    """Skip the Hub round-trip when the model and this voice are already cached.

    It shaves startup time and silences the unauthenticated-request warning.
    """
    hub = os.environ.get("HF_HOME") or os.path.expanduser("~/.cache/huggingface")
    snaps = os.path.join(hub, "hub", "models--hexgrad--Kokoro-82M", "snapshots")
    if glob.glob(os.path.join(snaps, "*", "voices", voice + ".pt")):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")


def speak(text, voice, speed, lang, out):
    _prefer_cache(voice)
    speed = control.starting_speed(speed)

    # Started before the slow imports, so it is ready by the time there is speech.
    card = popup.Popup(None) if out else popup.launch()
    try:
        import numpy as np
        from kokoro import KPipeline

        pipeline = KPipeline(lang_code=lang, repo_id=REPO)

        def synth(part, speed):
            chunks = [audio.as_float(c.audio, np)
                      for c in pipeline(part, voice=voice, speed=speed)]
            return np.concatenate(chunks) if chunks else np.zeros(0, dtype="float32")

        if out:
            audio.write_wav(out, synth(text, speed), np)
            return

        def pcm(part, speed):
            return audio.to_pcm(audio.trim(synth(part, speed), np, head=True, tail=True), np)

        # Synthesise the first sentence BEFORE interrupting anyone. It is the slow one
        # (~1.4s), and running it with the music already paused is most of the gap.
        parts = talk.sentences(text)
        _perform(parts, pcm, pcm(parts[0], speed), speed, card)
    finally:
        card.close()


def _perform(parts, pcm, first, speed, card):
    """Take the floor, speak, and give everything back however it ends."""
    signals = talk.Signals(speed)
    signals.install()
    try:
        signals.turn = turn = control.take_turn(speed)
    except control.Busy:
        sys.exit("speak: another speak is still talking and will not stop")
    try:
        if turn.replaced:
            time.sleep(HANDOVER)
        handle = duck.duck()
        try:
            player = audio.open_player()
            talk.say(parts, pcm, player, card.show, speed, signals, first=first)
            card.close()
            player.close()
        finally:
            duck.unduck(handle)
    finally:
        turn.release()


def main():
    args = parser().parse_args()
    if args.selftest:
        selftest()
        return
    if args.install_claude_md:
        action = claude_md.install(args.claude_md_path)
        print("CLAUDE.md %s: %s" % (action, args.claude_md_path))
        return
    if args.stop:
        control.stop()
        return
    if args.faster or args.slower or args.set_speed is not None:
        if args.set_speed is not None:
            print(control.set_speed(args.set_speed))
        else:
            print(control.nudge(control.STEP if args.faster else -control.STEP))
        return
    text = read_text(args.text, sys.stdin.read)
    speak(text, args.voice, args.speed, args.lang, args.out)

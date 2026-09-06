"""speak - read text aloud with Kokoro TTS.

    speak "hello there"
    echo "hello there" | speak
    speak -v am_michael -s 1.2 "faster, different voice"
    speak -o out.wav "save instead of playing"
    speak --selftest

Pauses whatever else is playing for the duration of the speech and resumes it
after. Set SPEAK_NO_DUCK=1 to leave other audio alone.
"""

import argparse
import glob
import os
import sys
import warnings

from speak import audio, claude_md, duck

REPO = "hexgrad/Kokoro-82M"

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
warnings.filterwarnings("ignore")


def parser():
    p = argparse.ArgumentParser(prog="speak", description="Speak text aloud with Kokoro TTS.")
    p.add_argument("text", nargs="*", help="text to speak; reads stdin when omitted")
    p.add_argument("-v", "--voice", default=os.environ.get("SPEAK_VOICE", "af_heart"))
    p.add_argument("-s", "--speed", type=float, default=float(os.environ.get("SPEAK_SPEED", "1.0")))
    p.add_argument("-l", "--lang", default=os.environ.get("SPEAK_LANG", "a"),
                   help="language code: a=US, b=UK, e=es, f=fr, h=hi, i=it, j=ja, p=pt-br, z=zh")
    p.add_argument("-o", "--out", metavar="WAV", help="write a WAV file instead of playing")
    p.add_argument("--selftest", action="store_true",
                   help="report which playback and ducking backends this machine uses")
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

    import numpy as np
    from kokoro import KPipeline

    pipeline = KPipeline(lang_code=lang, repo_id=REPO)
    chunks = pipeline(text, voice=voice, speed=speed)

    if out:
        joined = np.concatenate([audio.as_float(c.audio, np) for c in chunks])
        audio.write_wav(out, joined, np)
        return

    # Synthesise the first chunk BEFORE ducking. It is the slow one (~1.4s), and
    # running it with the music already paused is most of the leading gap.
    stream = (audio.as_float(c.audio, np) for c in chunks)
    first = next(stream, None)
    if first is None:
        return
    first = audio.trim(first, np, head=True)

    handle = duck.duck()
    try:
        player = audio.open_player()
        # One chunk of lookahead, so the final chunk can have its tail padding trimmed.
        pending = first
        for nxt in stream:
            player.write(audio.to_pcm(pending, np))
            pending = nxt
        player.write(audio.to_pcm(audio.trim(pending, np, tail=True), np))
        player.close()
    finally:
        duck.unduck(handle)


def main():
    args = parser().parse_args()
    if args.selftest:
        selftest()
        return
    if args.install_claude_md:
        action = claude_md.install(args.claude_md_path)
        print("CLAUDE.md %s: %s" % (action, args.claude_md_path))
        return
    text = read_text(args.text, sys.stdin.read)
    speak(text, args.voice, args.speed, args.lang, args.out)

"""Speaking sentence by sentence, so it can be stopped or change speed part way."""

import concurrent.futures
import re
import signal

from speak import audio, control

POLL = 0.05  # how long a stop or speed change can go unnoticed during synthesis
PAUSE = 0.2  # between sentences; Kokoro's own padding is trimmed off


def sentences(text):
    """Split after end punctuation, which is where a change of speed can take hold."""
    text = " ".join(text.split())
    return [part for part in re.split(r"(?<=[.!?;:])\s+", text) if part]


class Signals:
    """What the outside world has asked for. The handlers only ever set flags."""

    def __init__(self, speed):
        self.stop = False
        self.speed = None  # a new speed not yet acted on
        self.turn = None
        self._current = speed

    def install(self):
        for name in ("SIGTERM", "SIGINT"):
            signal.signal(getattr(signal, name), self._on_stop)
        if hasattr(signal, "SIGUSR1"):
            signal.signal(signal.SIGUSR1, self._on_speed)

    def _on_stop(self, *_):
        self.stop = True

    def _on_speed(self, *_):
        speed = control.saved_speed()
        if speed is None or speed == self._current:
            return
        self._current = self.speed = speed
        if self.turn is not None:
            self.turn.update(speed)

    def interrupted(self):
        return self.stop or self.speed is not None

    def take_speed(self):
        speed, self.speed = self.speed, None
        return speed


def say(parts, synth, player, show, speed, signals, first=None):
    """Speak each part. `synth(text, speed)` returns PCM; `show(text, speed)` is told
    what is about to be heard. `first` is parts[0] already synthesised at `speed`.

    One part is synthesised ahead. A speed change starts the current part again.
    """
    # A single worker: Kokoro's pipeline is not something to call from two threads.
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    clips = {}
    if first is not None:
        clips[0] = concurrent.futures.Future()
        clips[0].set_result(first)

    def clip(i):
        if i not in clips:
            clips[i] = pool.submit(synth, parts[i], speed)
        return clips[i]

    def ready(future):
        while not signals.interrupted():
            if concurrent.futures.wait([future], timeout=POLL).done:
                return True
        return False

    try:
        i = 0
        while i < len(parts) and not signals.stop:
            if signals.speed is not None:
                speed = signals.take_speed()
                for old in clips.values():
                    old.cancel()
                clips.clear()
            show(parts[i], speed)
            current = clip(i)
            last = i + 1 == len(parts)
            if not last:
                clip(i + 1)
            if not ready(current):
                continue
            pcm = current.result() + (b"" if last else audio.silence(PAUSE))
            if audio.play(player, pcm, signals.interrupted):
                clips.pop(i)
                i += 1
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

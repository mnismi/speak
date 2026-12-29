"""Audio output: PCM conversion and playback.

`numpy` is passed in rather than imported at module level. Importing it drags in
torch on some installs, and the CLI defers that cost until after argument parsing.
"""

import shutil
import subprocess
import time

RATE = 24000
BLOCK = RATE // 20 * 2  # bytes in 50 ms, the most that is written between interruptions


def as_float(audio, np):
    """Flatten a torch tensor or array to a 1-D float32 array."""
    a = audio.detach().cpu().numpy() if hasattr(audio, "detach") else audio
    return np.asarray(a, dtype="float32").reshape(-1)


def trim(a, np, head=False, tail=False, thresh=0.01, pad=int(0.02 * RATE)):
    """Drop Kokoro's silent padding.

    It runs ~0.3s at the front and ~0.5s at the end, which is dead air with the
    music paused. Leaves a little room either side so nothing is clipped.
    """
    loud = np.flatnonzero(np.abs(a) > thresh)
    if loud.size == 0:
        return a
    lo = max(0, int(loud[0]) - pad) if head else 0
    hi = min(len(a), int(loud[-1]) + 1 + pad) if tail else len(a)
    return a[lo:hi]


def to_pcm(a, np):
    """Clipped little-endian signed 16-bit PCM, ready for a sound device."""
    a = as_float(a, np)
    return (np.clip(a, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def silence(seconds):
    """PCM silence."""
    return bytes(int(seconds * RATE) * 2)


def play(player, pcm, interrupted):
    """Write `pcm` in small blocks. False, with the rest dropped, once interrupted."""
    for start in range(0, len(pcm), BLOCK):
        if interrupted():
            player.drop()
            return False
        player.write(pcm[start:start + BLOCK])
    return True


def _sounddevice():
    """The sounddevice module if it has a usable output device, else None."""
    try:
        import sounddevice
    except Exception:
        return None
    try:
        sounddevice.query_devices(kind="output")
    except Exception:
        return None
    return sounddevice


def player_cmd():
    """A subprocess player that reads raw PCM on stdin. Linux fallback only."""
    if shutil.which("paplay"):
        return ["paplay", "--raw", "--format=s16le", "--rate=%d" % RATE, "--channels=1"]
    if shutil.which("aplay"):
        return ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"]
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet",
                "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-"]
    return None


def backend_name():
    """Which playback path this machine will use. For --selftest."""
    if _sounddevice() is not None:
        return "sounddevice"
    cmd = player_cmd()
    return cmd[0] if cmd else "none"


class _StreamPlayer:
    """sounddevice. Available on all three platforms; ships PortAudio on mac/Windows."""

    def __init__(self, sd, rate):
        self._stream = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16")
        self._stream.start()

    def write(self, pcm):
        self._stream.write(pcm)

    def drop(self):
        """Forget what is queued but not yet heard."""
        self._stream.abort()
        self._stream.start()

    def close(self):
        # stop() waits for the buffer to drain; close() releases the device.
        self._stream.stop()
        self._stream.close()


class _SubprocessPlayer:
    """paplay/aplay/ffplay reading raw PCM on stdin. Linux fallback."""

    def __init__(self, cmd, rate):
        self._cmd = cmd
        self._rate = rate
        self._start()

    def _start(self):
        self._played = 0
        self._started = time.monotonic()
        self._proc = subprocess.Popen(self._cmd, stdin=subprocess.PIPE)

    def write(self, pcm):
        try:
            self._proc.stdin.write(pcm)
            self._proc.stdin.flush()
        except BrokenPipeError:
            return
        self._played += len(pcm) // 2

    def drop(self):
        """Forget what is queued but not yet heard."""
        self._proc.kill()
        try:
            self._proc.stdin.close()
        except (OSError, BrokenPipeError):
            pass
        self._proc.wait()
        self._start()

    def close(self):
        try:
            self._proc.stdin.close()
        except (OSError, BrokenPipeError):
            pass
        self._proc.wait()
        # paplay can hand a short clip to the sink and exit well before it has been
        # heard, so wait out whatever is still in flight rather than trusting its exit.
        left = self._played / self._rate - (time.monotonic() - self._started)
        if left > 0:
            time.sleep(min(left, 5.0))


def open_player(rate=RATE):
    """A started player for this machine. Raises RuntimeError if there is no output."""
    sd = _sounddevice()
    if sd is not None:
        return _StreamPlayer(sd, rate)
    cmd = player_cmd()
    if cmd is not None:
        return _SubprocessPlayer(cmd, rate)
    raise RuntimeError(
        "no audio output found. On Linux install one with:\n"
        "  sudo apt install -y libportaudio2\n"
        "or:\n"
        "  sudo apt install -y pulseaudio-utils\n"
        'or write a file instead: speak -o out.wav "..."'
    )


def write_wav(path, audio, np, rate=RATE):
    """Write float audio to a WAV file. Used by -o."""
    import soundfile as sf

    sf.write(path, as_float(audio, np), rate)

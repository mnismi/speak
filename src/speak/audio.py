"""Audio output: PCM conversion and playback.

`numpy` is passed in rather than imported at module level. Importing it drags in
torch on some installs, and the CLI defers that cost until after argument parsing.
"""

RATE = 24000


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

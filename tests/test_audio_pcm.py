import numpy as np

from speak import audio


def test_as_float_flattens_and_casts():
    out = audio.as_float(np.array([[0.5, -0.5]], dtype="float64"), np)
    assert out.dtype == np.float32
    assert out.shape == (2,)


def test_trim_head_drops_leading_silence():
    a = np.concatenate([np.zeros(5000, dtype="float32"), np.full(100, 0.5, dtype="float32")])
    out = audio.trim(a, np, head=True)
    assert len(out) < len(a)
    assert len(out) >= 100


def test_trim_head_does_not_touch_the_tail():
    a = np.concatenate([np.zeros(5000, dtype="float32"),
                        np.full(100, 0.5, dtype="float32"),
                        np.zeros(5000, dtype="float32")])
    out = audio.trim(a, np, head=True)
    assert len(out) > 5000


def test_trim_tail_drops_trailing_silence():
    a = np.concatenate([np.full(100, 0.5, dtype="float32"), np.zeros(5000, dtype="float32")])
    out = audio.trim(a, np, tail=True)
    assert len(out) < len(a)
    assert len(out) >= 100


def test_trim_returns_all_silence_unchanged():
    a = np.zeros(1000, dtype="float32")
    out = audio.trim(a, np, head=True, tail=True)
    assert len(out) == 1000


def test_to_pcm_clips_and_is_little_endian_int16():
    pcm = audio.to_pcm(np.array([2.0, -2.0, 0.0], dtype="float32"), np)
    assert np.frombuffer(pcm, dtype="<i2").tolist() == [32767, -32767, 0]

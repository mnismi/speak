# Cross-platform `speak` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the single-file WSL-only `speak` script into a `uv`-installable package that works on Linux, WSL, macOS, and native Windows, installed by one command that also writes the Claude Code instruction.

**Architecture:** A small Python package under `src/speak/`, installed with `uv tool install git+https://github.com/mnismi/speak`. Playback goes through `sounddevice` on all platforms with a subprocess fallback on Linux. Ducking — pausing other audio while speaking — is a per-platform backend behind a two-function interface, so a change to one platform cannot break another. Two installer scripts (`install.sh`, `install.ps1`) install `uv`, install the package, and write a marker-delimited block into `~/.claude/CLAUDE.md`.

**Tech Stack:** Python 3.12, uv, hatchling, kokoro (TTS), torch (CPU wheels), sounddevice/PortAudio, numpy, soundfile, pytest. pyobjc on macOS only. PowerShell for Windows media control.

**Spec:** `docs/superpowers/specs/2026-09-06-cross-platform-speak-design.md`

## Global Constraints

- Python floor and ceiling: `requires-python = ">=3.12,<3.13"`. Carried from the current script; kokoro and torch are pinned to this range.
- Repo is `github.com/mnismi/speak`. Install URL is `git+https://github.com/mnismi/speak`; the no-git fallback is `https://github.com/mnismi/speak/archive/refs/heads/main.tar.gz`.
- torch MUST resolve from `https://download.pytorch.org/whl/cpu`. The CUDA build is multiple gigabytes against roughly 200 MB for CPU.
- Ducking MUST never prevent or delay speech. Every ducking failure path returns `None` and speaking continues.
- `SPEAK_NO_DUCK=1` disables ducking before any platform detection runs.
- Nothing outside the `<!-- speak:begin -->` / `<!-- speak:end -->` markers in `~/.claude/CLAUDE.md` may ever be rewritten.
- The installer runs under `curl ... | sh`, where stdin is the script itself. No step may prompt for input.
- Sample rate is 24000 Hz, mono, `int16` little-endian for playback. Kokoro's native output rate.
- **Do not commit this plan file or the spec file.** They stay untracked until the commit that lands the whole feature. Task commits stage only the code files they name.

## Notes for the executor

- The repo at `~/projects/speak` is already `git init`ed and has no commits yet. Task 1 makes the first commit.
- The first `uv run pytest` will download torch, kokoro and friends — several hundred MB, a few minutes. This is expected and happens once.
- Reference implementation for the pieces being ported: the current script at `~/.local/bin/speak`. Read it before Task 2. Where this plan quotes code from it, the quote is authoritative — it has been adjusted.
- Run all commands from the repo root, `~/projects/speak`.

---

### Task 1: Package scaffold and the CLAUDE.md managed-block writer

Establishes the package, the build config, and the test harness, and delivers the one component that is pure logic with no audio dependencies.

**Files:**
- Create: `pyproject.toml`
- Create: `src/speak/__init__.py`
- Create: `src/speak/claude_md.py`
- Create: `tests/test_claude_md.py`
- Create: `.gitignore`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `speak.claude_md.BEGIN: str` and `speak.claude_md.END: str` — the marker strings.
  - `speak.claude_md.render() -> str` — the full marked block, no trailing newline.
  - `speak.claude_md.apply(text: str) -> str` — pure; takes existing file content, returns new content.
  - `speak.claude_md.install(path: pathlib.Path) -> str` — writes the file plus a backup; returns one of `"created"`, `"appended"`, `"updated"`, `"adopted"`.

- [ ] **Step 1: Write `.gitignore` and `pyproject.toml`**

`.gitignore`:

```
__pycache__/
*.pyc
.venv/
.pytest_cache/
dist/
```

`pyproject.toml`:

```toml
[project]
name = "speak"
version = "0.1.0"
description = "Local Kokoro TTS with cross-platform audio ducking"
requires-python = ">=3.12,<3.13"
dependencies = [
    "kokoro>=0.9.4",
    "soundfile",
    "numpy",
    "torch",
    "sounddevice",
    "pyobjc-framework-Cocoa; sys_platform == 'darwin'",
    "pyobjc-framework-Quartz; sys_platform == 'darwin'",
]

[project.scripts]
speak = "speak.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/speak"]

[[tool.uv.index]]
name = "pytorch-cpu"
url = "https://download.pytorch.org/whl/cpu"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cpu" }

[dependency-groups]
dev = ["pytest"]
```

- [ ] **Step 2: Write the failing test**

`tests/test_claude_md.py`:

```python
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
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/test_claude_md.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'speak.claude_md'`.

- [ ] **Step 4: Write the implementation**

`src/speak/__init__.py`:

```python
"""Local Kokoro TTS with cross-platform audio ducking."""

__all__ = []
```

`src/speak/claude_md.py`:

```python
"""Writes the speak instruction into the user's global CLAUDE.md.

Everything lives between two markers so that re-running the installer replaces
only our block and never touches the rest of the user's rules.
"""

import pathlib
import re
import time

BEGIN = "<!-- speak:begin -->"
END = "<!-- speak:end -->"

BLOCK = '''# speak
- **speak** - local Kokoro TTS, no network. `speak "text"` or `echo text | speak`.
  Flags: `-v` voice (default `af_heart`), `-s` speed, `-o out.wav` to write a file
  instead of playing. Takes ~6s to start talking. Pauses whatever else is playing
  for the duration and resumes it after; `SPEAK_NO_DUCK=1` leaves other audio alone.

At the end of every response, call `speak` once with a one-sentence spoken summary
of that response:

    speak "Fixed the price parser and added a test for the empty list case."

- One plain sentence, under about 25 words. It is read aloud, so no paths, code,
  flags, or symbols that do not survive being spoken.
- Make it the last tool call of the turn, after the work is done. Never speak the
  whole response.
- When the response ends in a question for the user, summarise the question instead
  so they know input is needed.
- Skip it if the user asks for quiet.'''

# A "# speak" heading, up to the next top-level heading or end of text. This is how
# a hand-written section from before the installer existed gets adopted rather than
# duplicated.
_LEGACY = re.compile(r"^# speak\b.*?(?=^# |\Z)", re.MULTILINE | re.DOTALL)


def render():
    """The block as it should appear in the file, markers included."""
    return "%s\n%s\n%s" % (BEGIN, BLOCK, END)


def apply(text):
    """Return `text` with our block inserted, replaced, or adopted. Pure."""
    block = render()

    start = text.find(BEGIN)
    end = text.find(END)
    if start != -1 and end != -1 and end > start:
        return text[:start] + block + text[end + len(END):]

    match = _LEGACY.search(text)
    if match:
        return text[:match.start()] + block + "\n" + text[match.end():]

    if not text.strip():
        return block + "\n"
    return text.rstrip("\n") + "\n\n" + block + "\n"


def _action(text):
    if not text.strip():
        return "created"
    if BEGIN in text:
        return "updated"
    if _LEGACY.search(text):
        return "adopted"
    return "appended"


def install(path):
    """Write the block into `path`, backing the file up first. Returns the action."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    text = path.read_text(encoding="utf-8") if path.exists() else ""
    action = "created" if not path.exists() else _action(text)

    if path.exists():
        backup = path.with_name("%s.speak-backup-%d" % (path.name, time.time()))
        backup.write_text(text, encoding="utf-8")

    path.write_text(apply(text), encoding="utf-8")
    return action
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/test_claude_md.py -v`
Expected: 8 passed.

- [ ] **Step 6: Commit**

```bash
git add .gitignore pyproject.toml src/speak/__init__.py src/speak/claude_md.py tests/test_claude_md.py
git commit -m "feat: package scaffold and CLAUDE.md managed-block writer"
```

---

### Task 2: PCM helpers

The pure numeric parts of playback, split out because they are fully testable without a sound card.

**Files:**
- Create: `src/speak/audio.py`
- Create: `tests/test_audio_pcm.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `speak.audio.RATE: int` — 24000.
  - `speak.audio.as_float(audio, np) -> np.ndarray` — flattens a torch tensor or array to 1-D float32.
  - `speak.audio.trim(a, np, head=False, tail=False, thresh=0.01, pad=480) -> np.ndarray`
  - `speak.audio.to_pcm(a, np) -> bytes` — clipped little-endian int16.

- [ ] **Step 1: Write the failing test**

`tests/test_audio_pcm.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_audio_pcm.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'speak.audio'`.

- [ ] **Step 3: Write the implementation**

`src/speak/audio.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_audio_pcm.py -v`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add src/speak/audio.py tests/test_audio_pcm.py
git commit -m "feat: PCM conversion and silence trimming"
```

---

### Task 3: Playback backends

**Files:**
- Modify: `src/speak/audio.py` (append to the file from Task 2)
- Create: `tests/test_audio_backend.py`

**Interfaces:**
- Consumes: `speak.audio.RATE` from Task 2.
- Produces:
  - `speak.audio.player_cmd() -> list[str] | None` — the Linux subprocess fallback command.
  - `speak.audio.open_player(rate=RATE) -> Player` — raises `RuntimeError` when there is no output.
  - `speak.audio.backend_name() -> str` — one of `"sounddevice"`, `"paplay"`, `"aplay"`, `"ffplay"`, `"none"`. Used by `--selftest`.
  - `Player.write(pcm: bytes) -> None` and `Player.close() -> None`. `close()` blocks until the audio has actually been heard.
  - `speak.audio.write_wav(path, audio, np, rate=RATE) -> None`

- [ ] **Step 1: Write the failing test**

`tests/test_audio_backend.py`:

```python
from speak import audio


def test_player_cmd_prefers_paplay(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "paplay" else None)
    assert audio.player_cmd()[0] == "paplay"


def test_player_cmd_falls_back_to_aplay(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "aplay" else None)
    assert audio.player_cmd()[0] == "aplay"


def test_player_cmd_falls_back_to_ffplay(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "ffplay" else None)
    assert audio.player_cmd()[0] == "ffplay"


def test_player_cmd_is_none_when_nothing_is_installed(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda n: None)
    assert audio.player_cmd() is None


def test_backend_name_prefers_sounddevice(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: object())
    assert audio.backend_name() == "sounddevice"


def test_backend_name_reports_the_subprocess_player(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: None)
    monkeypatch.setattr(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "aplay" else None)
    assert audio.backend_name() == "aplay"


def test_backend_name_is_none_when_there_is_no_output(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: None)
    monkeypatch.setattr(audio.shutil, "which", lambda n: None)
    assert audio.backend_name() == "none"


def test_open_player_raises_when_there_is_no_output(monkeypatch):
    monkeypatch.setattr(audio, "_sounddevice", lambda: None)
    monkeypatch.setattr(audio.shutil, "which", lambda n: None)
    try:
        audio.open_player()
    except RuntimeError as exc:
        assert "no audio output" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_audio_backend.py -v`
Expected: FAIL — `AttributeError: module 'speak.audio' has no attribute 'shutil'`.

- [ ] **Step 3: Write the implementation**

Add these imports at the top of `src/speak/audio.py`, below the docstring and above `RATE`:

```python
import shutil
import subprocess
import time
```

Then append to `src/speak/audio.py`:

```python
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

    def close(self):
        # stop() waits for the buffer to drain; close() releases the device.
        self._stream.stop()
        self._stream.close()


class _SubprocessPlayer:
    """paplay/aplay/ffplay reading raw PCM on stdin. Linux fallback."""

    def __init__(self, cmd, rate):
        self._rate = rate
        self._played = 0
        self._started = time.monotonic()
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def write(self, pcm):
        try:
            self._proc.stdin.write(pcm)
            self._proc.stdin.flush()
        except BrokenPipeError:
            return
        self._played += len(pcm) // 2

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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/ -v`
Expected: 22 passed (8 + 6 + 8).

- [ ] **Step 5: Commit**

```bash
git add src/speak/audio.py tests/test_audio_backend.py
git commit -m "feat: sounddevice playback with Linux subprocess fallback"
```

---

### Task 4: Ducking contract, platform selection, and the no-op backend

Defines the interface every backend implements and the logic that picks one. No platform-specific behaviour yet — Tasks 5-7 fill those in.

**Files:**
- Create: `src/speak/duck/__init__.py`
- Create: `src/speak/duck/noop.py`
- Create: `tests/test_duck_select.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - Every backend module exposes `duck() -> object | None` and `unduck(handle) -> None`.
  - `speak.duck.is_wsl() -> bool`
  - `speak.duck.backend_name() -> str` — `"windows"`, `"macos"`, `"linux"`, or `"noop"`.
  - `speak.duck.duck() -> object | None` and `speak.duck.unduck(handle) -> None` — the module-level facade the CLI calls.

- [ ] **Step 1: Write the failing test**

`tests/test_duck_select.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_duck_select.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'speak.duck'`.

- [ ] **Step 3: Write the implementation**

`src/speak/duck/noop.py`:

```python
"""The backend for platforms with no media control, and for SPEAK_NO_DUCK=1."""


def duck():
    return None


def unduck(handle):
    return None
```

`src/speak/duck/__init__.py`:

```python
"""Pausing other audio for the duration of the speech.

Every backend exposes the same two functions:

    duck()   -> a handle, or None when it could not pause anything
    unduck(handle) -> restores whatever duck() paused

A backend that cannot work returns None rather than raising. Ducking is a
courtesy; it must never stop the user hearing the sentence.
"""

import importlib
import os
import sys

PROC_VERSION = "/proc/version"


def is_wsl():
    """True when this Linux is running under WSL, where Windows owns the audio."""
    try:
        with open(PROC_VERSION, "r", encoding="utf-8", errors="ignore") as handle:
            return "microsoft" in handle.read().lower()
    except OSError:
        return False


def backend_name():
    """Which ducking backend this machine will use. For --selftest."""
    if os.environ.get("SPEAK_NO_DUCK") == "1":
        return "noop"
    if sys.platform == "win32" or is_wsl():
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    return "noop"


def _backend():
    return importlib.import_module("speak.duck.%s" % backend_name())


def duck():
    """Pause other audio. Returns a handle for unduck(), or None."""
    try:
        return _backend().duck()
    except Exception:
        return None


def unduck(handle):
    """Resume whatever duck() paused. Never raises."""
    if handle is None:
        return
    try:
        _backend().unduck(handle)
    except Exception:
        pass
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_duck_select.py -v`
Expected: 10 passed.

- [ ] **Step 5: Commit**

```bash
git add src/speak/duck/__init__.py src/speak/duck/noop.py tests/test_duck_select.py
git commit -m "feat: ducking backend contract and platform selection"
```

---

### Task 5: Windows ducking backend

A near-verbatim lift of the PowerShell block from the current script. The only change is how the PowerShell executable is located, so it works both from WSL and from native Windows.

**Files:**
- Create: `src/speak/duck/windows.py`
- Create: `tests/test_duck_windows.py`

**Interfaces:**
- Consumes: the `duck()` / `unduck(handle)` contract from Task 4.
- Produces:
  - `speak.duck.windows.powershell() -> str | None` — path to the executable.
  - `speak.duck.windows.duck() -> subprocess.Popen | None`
  - `speak.duck.windows.unduck(proc, drain=0.05) -> None`

- [ ] **Step 1: Write the failing test**

`tests/test_duck_windows.py`:

```python
from speak.duck import windows


def test_powershell_prefers_the_wsl_mount_path(monkeypatch):
    monkeypatch.setattr(windows.os.path, "exists", lambda p: p == windows.WSL_POWERSHELL)
    assert windows.powershell() == windows.WSL_POWERSHELL


def test_powershell_falls_back_to_path_lookup(monkeypatch):
    monkeypatch.setattr(windows.os.path, "exists", lambda p: False)
    monkeypatch.setattr(windows.shutil, "which", lambda n: r"C:\ps.exe")
    assert windows.powershell() == r"C:\ps.exe"


def test_powershell_is_none_when_there_is_no_powershell(monkeypatch):
    monkeypatch.setattr(windows.os.path, "exists", lambda p: False)
    monkeypatch.setattr(windows.shutil, "which", lambda n: None)
    assert windows.powershell() is None


def test_duck_returns_none_without_powershell(monkeypatch):
    monkeypatch.setattr(windows, "powershell", lambda: None)
    assert windows.duck() is None


def test_unduck_tolerates_none():
    windows.unduck(None)


def test_the_script_pauses_only_what_is_playing():
    # The guard that stops us resuming a tab the user paused themselves.
    assert "PlaybackStatus -eq 'Playing'" in windows.DUCK_PS
    assert "TryPauseAsync" in windows.DUCK_PS
    assert "TryPlayAsync" in windows.DUCK_PS
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_duck_windows.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'speak.duck.windows'`.

- [ ] **Step 3: Write the implementation**

`src/speak/duck/windows.py`:

```python
"""Ducking on Windows, whether reached from WSL or running natively.

Windows exposes one API that every well-behaved media app registers with, so we
can pause "whatever is playing" without knowing which app it is.
"""

import base64
import os
import select
import shutil
import subprocess
import time

WSL_POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
DRAIN = 0.05

# Pauses every Windows media session that is currently playing, says READY, then
# waits on stdin. A newline or EOF resumes those same sessions - holding the live
# objects rather than looking them up again by name means we resume exactly what
# we paused, and never a tab the user had paused themselves. EOF also means the
# music comes back if speak dies without closing down cleanly.
DUCK_PS = '''
$ErrorActionPreference = 'Stop'
$paused = @()
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime -ErrorAction SilentlyContinue
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  function Await($op, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
    if (-not $task.Wait(3000)) { throw 'media control timed out' }
    $task.Result
  }
  $mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
  $mgr = Await ($mgrType::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
  foreach ($s in $mgr.GetSessions()) {
    try {
      if ($s.GetPlaybackInfo().PlaybackStatus -eq 'Playing') {
        if (Await ($s.TryPauseAsync()) ([bool])) { $paused += $s }
      }
    } catch { }
  }
} catch { }
[Console]::Out.WriteLine('READY')
[Console]::Out.Flush()
[void][Console]::In.ReadLine()
foreach ($s in $paused) { try { [void](Await ($s.TryPlayAsync()) ([bool])) } catch { } }
'''


def powershell():
    """The PowerShell to drive: the WSL mount path if present, else whatever is on PATH."""
    if os.path.exists(WSL_POWERSHELL):
        return WSL_POWERSHELL
    return shutil.which("powershell.exe") or shutil.which("powershell")


def duck():
    """Pause other Windows audio. Returns the helper process, or None."""
    exe = powershell()
    if not exe:
        return None

    encoded = base64.b64encode(DUCK_PS.encode("utf-16-le")).decode("ascii")
    try:
        # Its own session, so a Ctrl-C or a kill aimed at speak's process group cannot
        # take the helper down with it before it has resumed anything. It notices we are
        # gone by the EOF on stdin.
        proc = subprocess.Popen(
            [exe, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=True)
    except OSError:
        return None

    # Never let a media-control hiccup keep the user from hearing the speech.
    if _wait_ready(proc):
        return proc
    unduck(proc, drain=0)
    return None


def _wait_ready(proc, timeout=4.0):
    """True once the helper reports it has paused what it is going to pause."""
    if hasattr(select, "select") and os.name != "nt":
        if not select.select([proc.stdout], [], [], timeout)[0]:
            return False
        return proc.stdout.readline().strip() == b"READY"
    # No select() on pipes on native Windows; the helper answers promptly or not at all.
    return proc.stdout.readline().strip() == b"READY"


def unduck(proc, drain=DRAIN):
    """Let the paused sessions play again."""
    if proc is None:
        return
    time.sleep(drain)  # the sink is still draining when the player exits; don't clip the tail
    try:
        proc.stdin.close()
    except OSError:
        pass
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_duck_windows.py -v`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add src/speak/duck/windows.py tests/test_duck_windows.py
git commit -m "feat: Windows ducking backend for WSL and native Windows"
```

---

### Task 6: macOS ducking backend

The new work. macOS's play/pause key is a **toggle**, so pressing it blindly starts playback when nothing was playing. The backend therefore checks whether audio is actually running first, and self-corrects if the press has the opposite effect.

**Files:**
- Create: `src/speak/duck/macos.py`
- Create: `tests/test_duck_macos.py`

**Interfaces:**
- Consumes: the `duck()` / `unduck(handle)` contract from Task 4.
- Produces:
  - `speak.duck.macos.output_running() -> bool` — CoreAudio; no permissions needed.
  - `speak.duck.macos.press_play_pause() -> bool` — True if the key was posted.
  - `speak.duck.macos.duck() -> bool | None` and `speak.duck.macos.unduck(handle) -> None`
  - `speak.duck.macos.accessibility_ok() -> bool` — used by the installer and `--selftest`.

- [ ] **Step 1: Write the failing test**

These tests run on any platform; the CoreAudio and pyobjc calls are stubbed. The real behaviour can only be confirmed on a Mac — that is Step 6.

`tests/test_duck_macos.py`:

```python
from speak.duck import macos


def test_duck_does_nothing_when_no_audio_is_playing(monkeypatch):
    monkeypatch.setattr(macos, "output_running", lambda: False)
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    assert macos.duck() is None
    assert pressed == []


def test_duck_presses_the_key_when_audio_is_playing(monkeypatch):
    states = iter([True, False])  # playing, then stopped: the press worked
    monkeypatch.setattr(macos, "output_running", lambda: next(states))
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    assert macos.duck() is True
    assert len(pressed) == 1


def test_duck_undoes_itself_when_the_press_starts_playback(monkeypatch):
    # False positive from CoreAudio: we thought audio was playing, the toggle
    # actually started something. Press again and give up rather than leave it on.
    states = iter([True, True])
    monkeypatch.setattr(macos, "output_running", lambda: next(states))
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    monkeypatch.setattr(macos.time, "sleep", lambda s: None)
    assert macos.duck() is None
    assert len(pressed) == 2


def test_duck_returns_none_when_the_key_cannot_be_posted(monkeypatch):
    monkeypatch.setattr(macos, "output_running", lambda: True)
    monkeypatch.setattr(macos, "press_play_pause", lambda: False)
    assert macos.duck() is None


def test_unduck_presses_once(monkeypatch):
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    macos.unduck(True)
    assert len(pressed) == 1


def test_unduck_ignores_a_none_handle(monkeypatch):
    pressed = []
    monkeypatch.setattr(macos, "press_play_pause", lambda: pressed.append(1) or True)
    macos.unduck(None)
    assert pressed == []


def test_output_running_is_false_off_macos(monkeypatch):
    monkeypatch.setattr(macos, "_coreaudio", lambda: None)
    assert macos.output_running() is False


def test_press_is_false_without_pyobjc(monkeypatch):
    monkeypatch.setattr(macos, "_quartz", lambda: (None, None))
    assert macos.press_play_pause() is False
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_duck_macos.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'speak.duck.macos'`.

- [ ] **Step 3: Write the implementation**

`src/speak/duck/macos.py`:

```python
"""Ducking on macOS.

macOS's counterpart to the Windows media-session API is MediaRemote, which is what
the keyboard's play/pause key drives. Apple has restricted reading now-playing
information from that framework, so this goes through the key instead - the same
route the physical key takes.

The catch is that the key is a toggle, not a discrete pause. Pressing it when
nothing is playing starts something. So we ask CoreAudio whether the output device
is actually running first, and if the press turns out to have started audio rather
than stopped it, we press again and abandon ducking for this run.
"""

import ctypes
import ctypes.util
import time

NX_KEYTYPE_PLAY = 16
KEY_DOWN = 0xA
KEY_UP = 0xB
SETTLE = 0.15  # let the media app act on the key before re-reading the device

kAudioObjectSystemObject = 1
kAudioObjectPropertyElementMain = 0


def _fourcc(code):
    return int.from_bytes(code.encode("ascii"), "big")


kAudioHardwarePropertyDefaultOutputDevice = _fourcc("dOut")
kAudioObjectPropertyScopeGlobal = _fourcc("glob")
kAudioDevicePropertyDeviceIsRunningSomewhere = _fourcc("gone")


class _Address(ctypes.Structure):
    _fields_ = [("mSelector", ctypes.c_uint32),
                ("mScope", ctypes.c_uint32),
                ("mElement", ctypes.c_uint32)]


def _coreaudio():
    """The CoreAudio framework, or None when this is not a Mac."""
    try:
        path = ctypes.util.find_library("CoreAudio")
        return ctypes.CDLL(path) if path else None
    except OSError:
        return None


def _u32_property(lib, obj, selector):
    """Read a UInt32 CoreAudio property. Returns None on any failure."""
    address = _Address(selector, kAudioObjectPropertyScopeGlobal,
                       kAudioObjectPropertyElementMain)
    value = ctypes.c_uint32(0)
    size = ctypes.c_uint32(ctypes.sizeof(value))
    status = lib.AudioObjectGetPropertyData(
        ctypes.c_uint32(obj), ctypes.byref(address),
        ctypes.c_uint32(0), None, ctypes.byref(size), ctypes.byref(value))
    return None if status != 0 else value.value


def output_running():
    """True when the default output device is currently in use by something."""
    lib = _coreaudio()
    if lib is None:
        return False
    device = _u32_property(lib, kAudioObjectSystemObject,
                           kAudioHardwarePropertyDefaultOutputDevice)
    if not device:
        return False
    running = _u32_property(lib, device, kAudioDevicePropertyDeviceIsRunningSomewhere)
    return bool(running)


def _quartz():
    """(Quartz, AppKit) for posting system-defined events, or (None, None)."""
    try:
        import AppKit
        import Quartz
    except Exception:
        return None, None
    return Quartz, AppKit


def press_play_pause():
    """Post the play/pause media key. True if it went out."""
    quartz, appkit = _quartz()
    if quartz is None:
        return False

    event_type = getattr(appkit, "NSEventTypeSystemDefined", 14)
    try:
        for state in (KEY_DOWN, KEY_UP):
            data1 = (NX_KEYTYPE_PLAY << 16) | (state << 8)
            event = appkit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                event_type, (0, 0), state << 8, 0, 0, None, 8, data1, -1)
            quartz.CGEventPost(quartz.kCGHIDEventTap, event.CGEvent())
    except Exception:
        return False
    return True


def accessibility_ok():
    """True when this process may post synthesised events. For the installer."""
    quartz, _ = _quartz()
    if quartz is None:
        return False
    try:
        return bool(quartz.AXIsProcessTrusted())
    except Exception:
        return False


def duck():
    """Pause whatever is playing. Returns True if we paused something, else None."""
    if not output_running():
        return None
    if not press_play_pause():
        return None

    time.sleep(SETTLE)
    if output_running():
        # We were wrong: the toggle started audio instead of stopping it. Undo and
        # skip ducking rather than leaving the user with music they did not ask for.
        press_play_pause()
        return None
    return True


def unduck(handle):
    """Resume what duck() paused."""
    if handle is None:
        return
    press_play_pause()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_duck_macos.py -v`
Expected: 8 passed.

- [ ] **Step 5: Commit**

```bash
git add src/speak/duck/macos.py tests/test_duck_macos.py
git commit -m "feat: macOS ducking via CoreAudio activity check and media key"
```

- [ ] **Step 6: Record the R1 verification as unfinished**

This backend cannot be confirmed from Linux. Add to `README.md` under a heading `## Unverified`:

```markdown
## Unverified

- **macOS ducking** has not yet been run on a real Mac. Two things to confirm there:
  that `speak --selftest` reports `ducking: macos`, and that with music playing,
  `speak "testing"` pauses it and resumes it. If the key is ignored, check
  System Settings > Privacy & Security > Accessibility for the terminal running
  Claude Code. If it is still ignored with permission granted, macOS has restricted
  synthesised media keys and the fallback is dipping system output volume instead.
```

```bash
git add README.md
git commit -m "docs: note the macOS ducking verification still owed"
```

---

### Task 7: Linux ducking backend

**Files:**
- Create: `src/speak/duck/linux.py`
- Create: `tests/test_duck_linux.py`

**Interfaces:**
- Consumes: the `duck()` / `unduck(handle)` contract from Task 4.
- Produces: `speak.duck.linux.duck() -> bool | None` and `speak.duck.linux.unduck(handle) -> None`

- [ ] **Step 1: Write the failing test**

`tests/test_duck_linux.py`:

```python
from speak.duck import linux


def test_duck_is_none_without_playerctl(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: None)
    assert linux.duck() is None


def test_duck_is_none_when_nothing_is_playing(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: "/usr/bin/playerctl")
    monkeypatch.setattr(linux, "_run", lambda *a: "Paused")
    assert linux.duck() is None


def test_duck_pauses_when_something_is_playing(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: "/usr/bin/playerctl")
    calls = []

    def fake_run(*args):
        calls.append(args)
        return "Playing"

    monkeypatch.setattr(linux, "_run", fake_run)
    assert linux.duck() is True
    assert ("pause",) in calls


def test_unduck_plays_again(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda n: "/usr/bin/playerctl")
    calls = []
    monkeypatch.setattr(linux, "_run", lambda *a: calls.append(a) or "")
    linux.unduck(True)
    assert ("play",) in calls


def test_unduck_ignores_a_none_handle(monkeypatch):
    calls = []
    monkeypatch.setattr(linux, "_run", lambda *a: calls.append(a) or "")
    linux.unduck(None)
    assert calls == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_duck_linux.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'speak.duck.linux'`.

- [ ] **Step 3: Write the implementation**

`src/speak/duck/linux.py`:

```python
"""Ducking on desktop Linux via MPRIS.

playerctl talks to whatever registers on the MPRIS D-Bus interface - Spotify, VLC,
most browsers. It is not installed by default, and there is no fallback worth
having, so absence simply means no ducking.

Under WSL this backend is never selected; Windows owns the audio there.
"""

import shutil
import subprocess

TIMEOUT = 2.0


def _run(*args):
    """Run playerctl and return its stdout, or "" on any failure."""
    try:
        out = subprocess.run(["playerctl", *args], capture_output=True,
                             timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.decode("utf-8", "ignore").strip()


def duck():
    """Pause MPRIS players that are playing. Returns True if we paused, else None."""
    if not shutil.which("playerctl"):
        return None
    if _run("status") != "Playing":
        return None
    _run("pause")
    return True


def unduck(handle):
    """Resume what duck() paused."""
    if handle is None:
        return
    _run("play")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/ -v`
Expected: 51 passed (8 + 6 + 8 + 10 + 6 + 8 + 5).

- [ ] **Step 5: Commit**

```bash
git add src/speak/duck/linux.py tests/test_duck_linux.py
git commit -m "feat: Linux ducking via playerctl/MPRIS"
```

---

### Task 8: The CLI

Orchestration. Everything above is wired together here, in the order that keeps latency down: synthesise the first chunk *before* ducking, because that chunk is the slow one and running it with the music already paused is most of the audible gap.

**Files:**
- Create: `src/speak/cli.py`
- Create: `tests/test_cli.py`

**Interfaces:**
- Consumes: `speak.audio` (Tasks 2-3), `speak.duck` (Tasks 4-7).
- Produces: `speak.cli.main() -> None` — the `[project.scripts]` entry point declared in Task 1.

- [ ] **Step 1: Write the failing test**

`tests/test_cli.py`:

```python
import pytest

from speak import cli


def test_parser_defaults():
    args = cli.parser().parse_args(["hello"])
    assert args.text == ["hello"]
    assert args.voice == "af_heart"
    assert args.speed == 1.0
    assert args.lang == "a"
    assert args.out is None
    assert args.selftest is False


def test_parser_reads_env_defaults(monkeypatch):
    monkeypatch.setenv("SPEAK_VOICE", "am_michael")
    monkeypatch.setenv("SPEAK_SPEED", "1.4")
    monkeypatch.setenv("SPEAK_LANG", "b")
    args = cli.parser().parse_args(["hi"])
    assert args.voice == "am_michael"
    assert args.speed == 1.4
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_cli.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'speak.cli'`.

- [ ] **Step 3: Write the implementation**

`src/speak/cli.py`:

```python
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

from speak import audio, duck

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
    return p


def read_text(words, stdin_read):
    """The text to speak, from arguments or stdin. Exits if there is none."""
    text = " ".join(words).strip() if words else stdin_read().strip()
    if not text:
        sys.exit("speak: no text given")
    return text


def selftest():
    print("playback: %s" % audio.backend_name())
    print("ducking:  %s" % duck.backend_name())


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
    text = read_text(args.text, sys.stdin.read)
    speak(text, args.voice, args.speed, args.lang, args.out)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/ -v`
Expected: 58 passed.

- [ ] **Step 5: Verify it actually speaks on this machine**

```bash
uv run speak --selftest
uv run speak "The package build works."
```

Expected: `--selftest` prints a playback backend that is not `none` and `ducking: windows` (this development machine is WSL). The second command is audible, and any music playing pauses and resumes.

- [ ] **Step 6: Commit**

```bash
git add src/speak/cli.py tests/test_cli.py
git commit -m "feat: CLI wiring synthesis, playback and ducking"
```

---

### Task 9: `install.sh` for Linux, WSL and macOS

The installer needs a way into the package to write the CLAUDE.md block, and a way to report macOS Accessibility state. Both are added to the CLI here, because the installer is their only consumer.

**Files:**
- Modify: `src/speak/cli.py` (the `parser()`, `selftest()` and `main()` functions from Task 8)
- Modify: `tests/test_cli.py` (append)
- Create: `install.sh`

**Interfaces:**
- Consumes: `speak.claude_md.install` (Task 1), `speak.duck.macos.accessibility_ok` (Task 6), `speak.cli` (Task 8).
- Produces:
  - `speak --install-claude-md` — writes the block, prints the action taken.
  - `speak --claude-md-path PATH` — overrides the target, for testing.
  - `speak --selftest` gains an `accessibility:` line on macOS, printing `yes` or `no`.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_cli.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_cli.py -v`
Expected: FAIL — `AttributeError: module 'speak.cli' has no attribute 'claude_md'`.

- [ ] **Step 3: Modify `src/speak/cli.py`**

Change the import line from Task 8:

```python
from speak import audio, claude_md, duck
```

Add these two arguments inside `parser()`, immediately after the `--selftest` line:

```python
    p.add_argument("--install-claude-md", action="store_true",
                   help="write the speak instruction into the global CLAUDE.md")
    p.add_argument("--claude-md-path", default=os.path.expanduser("~/.claude/CLAUDE.md"),
                   help="where that file lives")
```

Replace `selftest()` with:

```python
def _accessibility_ok():
    from speak.duck import macos

    return macos.accessibility_ok()


def selftest():
    print("playback: %s" % audio.backend_name())
    print("ducking:  %s" % duck.backend_name())
    if sys.platform == "darwin":
        print("accessibility: %s" % ("yes" if _accessibility_ok() else "no"))
```

Replace `main()` with:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/ -v`
Expected: 62 passed.

- [ ] **Step 5: Write `install.sh`**

```sh
#!/bin/sh
# Install speak and wire it into Claude Code. Linux, WSL and macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/mnismi/speak/main/install.sh | sh
#
# Re-running updates an existing install. Nothing here prompts: under `curl | sh`
# stdin is the script itself, so there is no terminal to ask on.
set -eu

GIT_SRC="git+https://github.com/mnismi/speak"
TAR_SRC="https://github.com/mnismi/speak/archive/refs/heads/main.tar.gz"
BIN="$HOME/.local/bin"

say() { printf '==> %s\n' "$*"; }
warn() { printf '!!! %s\n' "$*" >&2; }

# 1. uv
if ! command -v uv >/dev/null 2>&1; then
    say "Installing uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi
PATH="$BIN:$PATH"
export PATH
command -v uv >/dev/null 2>&1 || { warn "uv is still not on PATH; aborting"; exit 1; }

# 2. Move a hand-placed speak out of the way. uv installs its executable to the
#    same path, and on the machine this was developed on there is already a plain
#    file there. uv-managed executables are symlinks, so a regular file is ours to
#    back up rather than clobber.
if [ -e "$BIN/speak" ] && [ ! -L "$BIN/speak" ]; then
    say "Backing up the existing $BIN/speak to $BIN/speak.pre-install-backup"
    mv "$BIN/speak" "$BIN/speak.pre-install-backup"
fi

# 3. Install the package. git if available, source tarball if not.
if command -v git >/dev/null 2>&1; then SRC="$GIT_SRC"; else SRC="$TAR_SRC"; fi

# torch must come from the CPU wheel index: the CUDA build is gigabytes against
# roughly 200 MB for CPU. Older uv has no --torch-backend, hence the probe.
TORCH_FLAG=""
if uv tool install --help 2>/dev/null | grep -q -- "--torch-backend"; then
    TORCH_FLAG="--torch-backend=cpu"
fi

say "Installing speak from $SRC"
# shellcheck disable=SC2086
uv tool install --force $TORCH_FLAG "$SRC"
uv tool update-shell >/dev/null 2>&1 || true

# 4. The Claude Code instruction.
if [ "${SPEAK_NO_CLAUDE_MD:-}" = "1" ]; then
    say "Skipping CLAUDE.md (SPEAK_NO_CLAUDE_MD=1)"
else
    "$BIN/speak" --install-claude-md
fi

# 5. macOS needs Accessibility permission to post the play/pause key.
if [ "$(uname -s)" = "Darwin" ]; then
    if "$BIN/speak" --selftest | grep -q "accessibility: no"; then
        warn "Ducking is off until you grant Accessibility permission."
        warn "System Settings > Privacy & Security > Accessibility >"
        warn "  add the terminal you run Claude Code in, then restart it."
    fi
fi

# 6. Warm the model (~314 MB on first run) and prove the whole chain works.
say "Downloading the voice model and testing playback; this takes a minute the first time"
"$BIN/speak" "Speech is set up."

say "Done. Run: speak --selftest"
say "If 'speak' is not found, restart your shell or add $BIN to PATH."
```

Make it executable:

```bash
chmod +x install.sh
```

- [ ] **Step 6: Test the installer end to end on this machine**

```bash
./install.sh
speak --selftest
```

Expected: it backs up the existing `~/.local/bin/speak`, installs the package, reports `CLAUDE.md adopted: /home/nismi/.claude/CLAUDE.md` (the hand-written section gets wrapped in markers), and speaks. `--selftest` reports `ducking: windows`.

Then confirm nothing else in the file moved:

```bash
diff ~/.claude/CLAUDE.md.speak-backup-* ~/.claude/CLAUDE.md
```

Expected: the only difference is the speak section being replaced by the marked block. The `graphify`, `specs and plans stay uncommitted` and `do a release` sections must be untouched.

- [ ] **Step 7: Verify R2 — that torch came from the CPU index**

```bash
du -sh ~/.local/share/uv/tools/speak
uv tool run --from speak python -c "import torch; print(torch.__version__)"
```

Expected: the tool directory is well under 1 GB, and the torch version string ends in `+cpu`. If it is multiple gigabytes or has no `+cpu` suffix, the pin did not hold — add `--index pytorch-cpu=https://download.pytorch.org/whl/cpu` to the `uv tool install` line and reinstall.

Record the measured size in `README.md` under `## Install size`.

- [ ] **Step 8: Commit**

```bash
git add src/speak/cli.py tests/test_cli.py install.sh README.md
git commit -m "feat: install.sh for Linux, WSL and macOS"
```

---

### Task 10: `install.ps1`, README, and cross-platform acceptance

**Files:**
- Create: `install.ps1`
- Modify: `README.md`

**Interfaces:**
- Consumes: everything above.
- Produces: nothing further.

- [ ] **Step 1: Write `install.ps1`**

```powershell
# Install speak and wire it into Claude Code. Native Windows.
#
#   irm https://raw.githubusercontent.com/mnismi/speak/main/install.ps1 | iex
#
# Re-running updates an existing install.

$ErrorActionPreference = 'Stop'

$GitSrc = 'git+https://github.com/mnismi/speak'
$TarSrc = 'https://github.com/mnismi/speak/archive/refs/heads/main.tar.gz'
$Bin = Join-Path $env:USERPROFILE '.local\bin'

function Say($m) { Write-Host "==> $m" }
function Warn($m) { Write-Host "!!! $m" -ForegroundColor Yellow }

# 1. uv
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Say 'Installing uv'
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
}
$env:Path = "$Bin;$env:Path"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Warn 'uv is still not on PATH; aborting'
    exit 1
}

# 2. Install the package. git if available, source tarball if not.
$src = if (Get-Command git -ErrorAction SilentlyContinue) { $GitSrc } else { $TarSrc }

# torch must come from the CPU wheel index. Older uv has no --torch-backend.
$torchFlag = @()
if ((uv tool install --help 2>$null) -match '--torch-backend') {
    $torchFlag = @('--torch-backend=cpu')
}

Say "Installing speak from $src"
uv tool install --force @torchFlag $src
uv tool update-shell 2>$null | Out-Null

# 3. The Claude Code instruction.
if ($env:SPEAK_NO_CLAUDE_MD -eq '1') {
    Say 'Skipping CLAUDE.md (SPEAK_NO_CLAUDE_MD=1)'
} else {
    speak --install-claude-md
}

# 4. Warm the model (~314 MB on first run) and prove the whole chain works.
Say 'Downloading the voice model and testing playback; this takes a minute the first time'
speak 'Speech is set up.'

Say 'Done. Run: speak --selftest'
Say "If 'speak' is not found, restart your shell or add $Bin to PATH."
```

- [ ] **Step 2: Write `README.md`**

Keep the `## Unverified` and `## Install size` sections added in Tasks 6 and 9, and put this above them:

````markdown
# speak

Local Kokoro TTS on the command line, with ducking — it pauses whatever else is
playing for the duration of the speech, then resumes exactly what it paused.

Installs itself into Claude Code, so the assistant speaks a one-sentence summary
at the end of every response.

## Install

Linux, WSL, macOS:

```sh
curl -fsSL https://raw.githubusercontent.com/mnismi/speak/main/install.sh | sh
```

Windows:

```powershell
irm https://raw.githubusercontent.com/mnismi/speak/main/install.ps1 | iex
```

Re-run either one to update. Nothing is published to PyPI; both install straight
from this repository.

## Use

```sh
speak "hello there"
echo "hello there" | speak
speak -v am_michael -s 1.2 "faster, different voice"
speak -o out.wav "write a file instead of playing"
speak --selftest
```

`SPEAK_VOICE`, `SPEAK_SPEED` and `SPEAK_LANG` set the defaults.
`SPEAK_NO_DUCK=1` leaves other audio alone.
`SPEAK_NO_CLAUDE_MD=1` makes the installer skip the CLAUDE.md step.

## What ducking does per platform

| Platform | How | Notes |
|---|---|---|
| Windows, and WSL | Windows media-session API via PowerShell | Pauses only what was playing; resumes exactly those |
| macOS | CoreAudio activity check, then the play/pause media key | Needs Accessibility permission for the terminal |
| Desktop Linux | `playerctl` over MPRIS | No-op when `playerctl` is not installed |

## The Claude Code instruction

The installer writes a block into `~/.claude/CLAUDE.md` between
`<!-- speak:begin -->` and `<!-- speak:end -->`. Nothing outside those markers is
ever touched, and a timestamped backup is written before every change. An existing
hand-written `# speak` section is adopted into the markers rather than duplicated.

## Development

```sh
uv run pytest -v
```

The first run downloads torch and kokoro — several hundred MB, once.
````

- [ ] **Step 3: Push the repo so the install URLs resolve**

```bash
gh repo create mnismi/speak --public --source=. --remote=origin --push
```

Then confirm the raw URL is live:

```bash
curl -fsSL https://raw.githubusercontent.com/mnismi/speak/main/install.sh | head -3
```

Expected: the first three lines of the script.

- [ ] **Step 4: Commit**

```bash
git add install.ps1 README.md
git commit -m "feat: install.ps1 for native Windows, and README"
git push
```

- [ ] **Step 5: Acceptance on macOS — verifies R1 and R3**

On the Mac, run the one-liner, then:

```sh
speak --selftest
```

Expected: `playback: sounddevice`, `ducking: macos`, `accessibility: yes` once granted.

Then, with music playing in Spotify or a browser tab, run `speak "testing one two"`.
Expected: the music pauses, the sentence is spoken, the music resumes.

If synthesis fails with a phonemiser or espeak error, R3 has bitten — the espeak
data wheel is not available for macOS. Fix by adding to `install.sh`, before the
package install:

```sh
if [ "$(uname -s)" = "Darwin" ] && ! command -v espeak-ng >/dev/null 2>&1; then
    command -v brew >/dev/null 2>&1 && brew install espeak-ng
fi
```

Update the `## Unverified` section in `README.md` to record what was confirmed, and
commit.

- [ ] **Step 6: Acceptance on native Windows — verifies R3 on Windows**

Run the PowerShell one-liner, then from both PowerShell and Git Bash:

```
speak --selftest
speak "testing one two"
```

Expected: `speak` resolves in both shells — Git Bash matters because that is what
Claude Code's Bash tool uses on Windows. `ducking: windows`. Music pauses and
resumes.

If synthesis fails with a phonemiser error, install espeak-ng and add to
`install.ps1` before the package install:

```powershell
if (-not (Get-Command espeak-ng -ErrorAction SilentlyContinue)) {
    winget install --id eSpeak-NG.eSpeak-NG --silent --accept-package-agreements
}
```

Update `## Unverified` in `README.md`, commit and push.

- [ ] **Step 7: Confirm Claude Code actually speaks**

On each machine, start a Claude Code session and ask it anything trivial. The
response should end with a spoken one-sentence summary. That is the real
acceptance test — everything else is a proxy for it.

---

## Plan self-review

Checked after writing, fixed inline:

- **Spec coverage.** Every spec section maps to a task: repository layout → Task 1;
  `cli.py` → Tasks 8-9; `audio.py` → Tasks 2-3; `duck/windows.py` → Task 5;
  `duck/macos.py` → Task 6; `duck/linux.py` → Task 7; `duck/__init__.py` → Task 4;
  `claude_md.py` → Task 1; install flow → Tasks 9-10; testing → distributed through
  every task; R1 → Task 6 Step 6 and Task 10 Step 5; R2 → Task 9 Step 7; R3 → Task 10
  Steps 5-6.
- **Gap found and closed.** The spec's install flow says the installer writes the
  CLAUDE.md block, but nothing in the package exposed a way to do that. Added
  `--install-claude-md` and `--claude-md-path` in Task 9.
- **Gap found and closed.** The spec's macOS step checks Accessibility permission,
  with no stated mechanism. Added `accessibility_ok()` in Task 6 and the
  `accessibility:` line in `--selftest` in Task 9, which is what `install.sh` greps.
- **Type consistency.** `duck()` / `unduck(handle)` is identical across all four
  backends and the facade. `backend_name()` exists on both `audio` and `duck` with
  the same meaning. `as_float`, `trim`, `to_pcm` keep the names they have in the
  current script. `open_player()` replaces the inline `subprocess.Popen` from the
  original, and `Player.write` / `Player.close` are used only in `cli.speak`.
- **Placeholder scan.** No TBD, TODO, or "add error handling" steps. Every code step
  carries the code.

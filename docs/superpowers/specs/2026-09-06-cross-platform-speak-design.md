# Cross-platform `speak` — design

Date: 2026-09-06
Status: approved, not yet implemented

## Problem

`speak` is a local Kokoro TTS command living at `~/.local/bin/speak` on one WSL
machine. A rule in the global `~/.claude/CLAUDE.md` tells Claude Code to call it
once at the end of every response with a one-sentence spoken summary.

Both halves — the command and the rule — were set up by hand. Reproducing them on
a second machine currently means remembering what was done. The goal is a single
command that sets up both on a fresh Linux, macOS, or Windows machine and leaves
it behaving exactly as it does today.

## Goals

- One command installs everything on Linux, WSL, macOS, and native Windows.
- Re-running that command updates an existing install rather than duplicating it.
- Ducking — pausing whatever is playing for the duration of the speech, then
  resuming it — works on all three platforms, not just WSL.
- The `~/.claude/CLAUDE.md` rule is written by the installer, and re-running never
  disturbs the user's other rules in that file.

## Non-goals

- Publishing to PyPI. Installing from the GitHub URL is sufficient and the name
  `speak` on PyPI is neither available nor needed.
- Replacing the CLAUDE.md instruction with a `Stop` hook. A hook fires
  deterministically but has no summary to speak; the value here is that the model
  writes one sentence about what it just did. The instruction stays an instruction.
- Voice or model configuration UI. Flags and `SPEAK_*` environment variables as today.

## Decisions

### D1. A `uv`-installed package, not a single script

`speak` today is a single PEP 723 file whose shebang is
`#!/usr/bin/env -S uv run --script`. Shebangs do not exist on native Windows, so a
single-file design requires a hand-written `speak.cmd`, plus separate care that
Claude Code's Bash tool — Git Bash on Windows — can also resolve it.

Restructuring as a package installed with `uv tool install` removes that problem
rather than working around it: uv creates the environment, installs the
dependencies, and places a real `speak` executable on PATH on every platform,
including a `speak.exe` that PowerShell, cmd, and Git Bash all resolve.

Cost: the "one file you can copy anywhere" property is lost, and the torch CPU pin
needs explicit handling (see R2).

### D2. Installed from git, never published

`uv tool install git+https://github.com/mnismi/speak` builds and installs from the
repository. Requirements in the repo are a `pyproject.toml` with a build backend and
a `[project.scripts]` entry point. No PyPI account, no release process, no versioning
discipline.

Update and install are the same command — `uv tool install --force git+...` — so
re-running `install.sh` upgrades in place.

Fallback for a machine without `git`:
`uv tool install https://github.com/mnismi/speak/archive/refs/heads/main.tar.gz`.

### D3. One playback path, with a Linux fallback

`sounddevice` streams raw PCM on all three platforms and ships PortAudio binaries
for macOS and Windows. On Linux PortAudio is a system package (`libportaudio2`), so
`audio.py` retains the current `paplay` / `aplay` / `ffplay` subprocess path as a
fallback there. The existing machine keeps working whether or not PortAudio lands.

The chunked streaming and silence-trimming behaviour carries over unchanged. It is
what lets speech begin before synthesis finishes, and it is load-bearing for the
perceived latency.

### D4. Ducking is a per-platform backend behind a two-function interface

`duck() -> handle | None` and `unduck(handle)`. A backend returning `None` means
ducking was not possible; speech proceeds regardless. Ducking must never be able to
prevent or delay the voice.

## Repository layout

```
speak/
  pyproject.toml            # deps, [project.scripts] speak = "speak.cli:main"
  install.sh                # Linux, WSL, macOS
  install.ps1               # native Windows
  src/speak/
    cli.py                  # arg parsing, synthesis, orchestration
    audio.py                # sounddevice stream; subprocess fallback; WAV output
    claude_md.py            # managed-block writer
    duck/__init__.py        # platform detection and backend selection
    duck/windows.py         # PowerShell media-session control (WSL and native)
    duck/macos.py           # CoreAudio activity check + synthesised media key
    duck/linux.py           # playerctl/MPRIS when present, else no-op
  tests/
  README.md
```

## Component design

### `cli.py`

Same surface as today: positional text or stdin, `-v/--voice`, `-s/--speed`,
`-l/--lang`, `-o/--out`, honouring `SPEAK_VOICE`, `SPEAK_SPEED`, `SPEAK_LANG`,
`SPEAK_NO_DUCK`. Adds `--selftest`, which reports the playback path and ducking
backend chosen on this machine and exits — the diagnostic for "installed but silent".

Retains the existing `HF_HUB_OFFLINE` optimisation: when the model snapshot and the
requested voice are already cached, skip the Hub round-trip.

Retains the ordering that matters for latency: synthesise the first chunk *before*
ducking, because that chunk is the slow one (~1.4s) and running it with the music
already paused is most of the audible gap.

### `audio.py`

```
play(chunks, rate)   # streams; picks sounddevice, else subprocess player
write(path, audio)   # soundfile, for -o
available()          # what --selftest reports
```

Selection order: `sounddevice` if importable and a default output device exists;
otherwise on Linux `paplay`, `aplay`, `ffplay` as today; otherwise an error naming
the fix for that platform.

Keep the existing post-playback drain wait. `paplay` can exit before the sink has
finished, so the code waits out the remaining sample count rather than trusting the
process exit.

### `duck/windows.py`

The existing `DUCK_PS` PowerShell block, lifted as-is. It enumerates
`GlobalSystemMediaTransportControlsSession`s, pauses only those reporting `Playing`,
holds the live objects, and resumes exactly those on EOF — so a tab the user paused
themselves is never resumed. Runs in its own session so a Ctrl-C aimed at `speak`
cannot kill it before it restores.

Only change: the executable path. WSL uses
`/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe`; native Windows uses
`powershell.exe` from PATH. Same code otherwise.

### `duck/macos.py`

macOS's counterpart to the Windows media-session API is MediaRemote, which is what
the keyboard's play/pause key drives. The key is a *toggle*, not a discrete pause,
so pressing it blindly would start playback when nothing was playing.

Sequence:

1. Read `kAudioDevicePropertyDeviceIsRunningSomewhere` on the default output device
   via ctypes against CoreAudio. No special permission required. If false, do not
   duck.
2. Post `NX_KEYTYPE_PLAY` (16) as an `NSSystemDefined` event, subtype 8, with
   `data1 = (16 << 16) | (state << 8)` for keyDown `0xA` then keyUp `0xB`, via
   `CGEventPost(kCGHIDEventTap, ...)`. Needs `pyobjc-framework-Cocoa` and
   `pyobjc-framework-Quartz`, declared `; sys_platform == "darwin"`.
3. Re-read the device state. If audio *started* instead of stopping, press once more
   to undo it and return `None` — ducking is abandoned for this run rather than
   leaving music playing.
4. `unduck` posts the same key again.

Posting a synthesised key requires the terminal running Claude Code to be granted
Accessibility permission. This cannot be scripted; the installer detects and
instructs (see R1).

### `duck/linux.py`

`playerctl pause` / `playerctl play` against MPRIS when `playerctl` is on PATH,
guarded by `playerctl status` so nothing is started that was not playing. No-op
otherwise. Native desktop Linux only — under WSL the Windows backend is selected.

### `duck/__init__.py`

Selection: WSL (detected by `/proc/version` containing `microsoft`, or the
PowerShell path existing) → windows; `sys.platform == "win32"` → windows;
`"darwin"` → macos; otherwise linux. `SPEAK_NO_DUCK=1` short-circuits to a no-op
backend before any of this.

### `claude_md.py`

Writes into `~/.claude/CLAUDE.md` between sentinel markers:

```
<!-- speak:begin -->
...block...
<!-- speak:end -->
```

Behaviour by starting state:

| State | Action |
|---|---|
| File absent | Create it containing the block |
| File present, no markers, no speak text | Append the block |
| File present, markers present | Replace only what is between them |
| File present, unmarked existing speak section | Wrap the existing section in markers in place, then update it |

Nothing outside the markers is ever rewritten. A timestamped backup —
`~/.claude/CLAUDE.md.speak-backup-<epoch>` — is written before any modification.

The adoption case must not prompt. Under `curl ... | sh` the script itself occupies
stdin, so there is no terminal to ask on. Wrapping an existing unmarked section is
therefore automatic: the content being written is the same content, so adopting it
is safe and silent. `--no-claude-md` skips the file entirely for anyone who wants to
manage the rule by hand.

## Install flow

`install.sh` (Linux, WSL, macOS) and `install.ps1` (native Windows) perform the same
steps:

1. Install `uv` if absent (`astral.sh` install script; `irm | iex` on Windows).
2. `uv tool install --force` the package, with torch resolved from the CPU wheel
   index (see R2).
3. `uv tool update-shell` so the tool bin directory is on PATH; report if a shell
   restart is needed.
4. Write the CLAUDE.md managed block.
5. Migration: if `~/.local/bin/speak` exists and is not a uv-managed executable —
   which is exactly the state of the machine this was developed on — move it to
   `~/.local/bin/speak.pre-install-backup` before installing, so uv's executable is
   not shadowed by, and does not silently clobber, the hand-placed script.
6. macOS only: check Accessibility permission. If missing, print the exact
   System Settings path and state that ducking is disabled until granted — install
   still succeeds.
7. Run `speak "Speech is set up."` once. This warms the ~314 MB model download so
   the first real use is not a long pause, and serves as the end-to-end acceptance
   test.

One-liners:

```
curl -fsSL https://raw.githubusercontent.com/mnismi/speak/main/install.sh | sh
irm https://raw.githubusercontent.com/mnismi/speak/main/install.ps1 | iex
```

## The CLAUDE.md block

Written verbatim, matching current behaviour:

```markdown
# speak
- **speak** — local Kokoro TTS, no network. `speak "text"` or `echo text | speak`.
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
- Skip it if the user asks for quiet.
```

The path reference `~/.local/bin/speak` is dropped, since uv decides the location
and it differs by platform.

## Testing

Unit-testable without a speaker, and where the real risk of silent breakage lies:

- `claude_md.py` against all four starting states in the table above, asserting
  unrelated content is byte-identical afterwards.
- `duck/__init__.py` platform selection, including WSL detection and the
  `SPEAK_NO_DUCK` short-circuit.
- Silence trimming: head-trim only on the first chunk, tail-trim only on the last,
  and an all-silence input returned unchanged.
- `audio.py` backend selection with `sounddevice` present and absent.
- The migration check: a hand-placed `~/.local/bin/speak` is backed up, a
  uv-managed one is left alone.

Audio output and ducking can only be verified on real hardware. `speak --selftest`
reports the chosen paths, and the final step of the installer is the acceptance test.

## Risks

**R1 — macOS media key permission and API availability.** Apple restricted the
MediaRemote framework for reading now-playing information in a recent release. This
design deliberately uses the synthesised media key rather than calling MediaRemote
directly, on the expectation that the key path is unaffected, but that is unverified.
Posting the key also requires Accessibility permission for the host terminal.
*Verify on a real Mac before the macOS backend is considered done.* If the key path
is also restricted, fall back to dipping system output volume, which pauses nothing
but at least makes the speech audible.

**R2 — torch resolving to the CUDA build.** The current script pins torch to
`https://download.pytorch.org/whl/cpu` via inline `[tool.uv.sources]`. As a package
dependency that pin is less reliably honoured. On Linux the PyPI wheel bundles CUDA
and is multiple gigabytes against roughly 200 MB for CPU; macOS and Windows PyPI
wheels are already CPU-only, so this bites Linux hardest. Installer pins it
explicitly. *Verify by measuring the download size on a clean Linux install* — the
number goes in the README.

**R3 — espeak data on macOS and Windows.** This machine has no system `espeak-ng`
yet Kokoro works, because the phonemiser dependency ships espeak data as a wheel.
Whether those wheels exist for macOS and Windows is unconfirmed. *Verify on each
platform;* if absent, the installer must install `espeak-ng` via Homebrew and
winget respectively.

## Open items for implementation

None blocking. R1–R3 are verification tasks scheduled within implementation, not
unresolved design questions.

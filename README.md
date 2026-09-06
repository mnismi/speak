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

## Playback

`sounddevice` streams on all three platforms and ships PortAudio binaries for macOS
and Windows. On Linux PortAudio is a system package, so `speak` falls back to
`paplay`, `aplay` or `ffplay` when it is missing. `speak --selftest` reports which
path is in use.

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

## Unverified

The package builds, its 62 tests pass, and it speaks on WSL, where it reports
`playback: paplay` and `ducking: windows`. These are not yet confirmed:

- **The installer has not been run.** `install.sh` passes `sh -n` and `install.ps1`
  has not been executed at all. First run of either is still the real test.
- **torch resolving to the CPU wheels.** After the first `uv tool install`, check
  with `uv tool run --from speak python -c "import torch; print(torch.__version__)"`.
  The version must end in `+cpu`. If it does not, add
  `--index pytorch-cpu=https://download.pytorch.org/whl/cpu` to the install line —
  the CUDA build is gigabytes against roughly 200 MB.
- **macOS ducking** has not been run on a real Mac. Confirm `speak --selftest`
  reports `ducking: macos` and `accessibility: yes`, then check that music pauses
  and resumes. If the key is ignored, grant the terminal Accessibility permission in
  System Settings > Privacy & Security > Accessibility. If it is still ignored with
  permission granted, macOS has restricted synthesised media keys, and the fallback
  is dipping system output volume instead.
- **espeak data on macOS and Windows.** Kokoro's phonemiser ships espeak data as a
  wheel on Linux, which is why no system `espeak-ng` is needed there. If synthesis
  fails on the other platforms with a phonemiser error, install `espeak-ng` via
  Homebrew or winget and add that step to the installer.
- **Git Bash on Windows.** Claude Code's Bash tool uses Git Bash, so `speak` must
  resolve there and not only in PowerShell. Check both.

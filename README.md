# speak

Local Kokoro TTS on the command line, with ducking — it pauses whatever else is
playing for the duration of the speech, then resumes exactly what it paused.

Installs itself into Claude Code, so the assistant speaks a one-sentence summary
at the end of every response.

## Install

Linux, WSL, macOS:

```sh
curl -fsSL https://raw.githubusercontent.com/mnismi/speak/python/install.sh | sh
```

Windows:

```powershell
irm https://raw.githubusercontent.com/mnismi/speak/python/install.ps1 | iex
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

While it talks:

```sh
speak --faster            # or --slower; 0.1 at a time, between 0.5 and 2.0
speak --set-speed 1.3
speak --stop
```

A new speed takes hold straight away, by starting the current sentence again, and is
remembered in `~/.local/state/speak/speed`. `-s` and `SPEAK_SPEED` win over the
remembered speed. A new `speak` replaces one that is still talking.

On macOS a card at the bottom of the screen shows the sentence, with slower, faster and
stop buttons. `SPEAK_NO_POPUP=1` hides it. On native Windows the flags can only change
the speed of the next speech, and `--stop` does nothing.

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

## Verified

Native Windows 11, PowerShell 5.1, from a machine with no `uv` and no `speak`:

- `install.ps1` runs clean from the published one-liner.
- `speak --selftest` reports `playback: sounddevice`, `ducking: windows` — PortAudio
  ships with the wheel, so no system audio package is needed.
- `speak` resolves in **Git Bash** as well as PowerShell. That matters: Claude Code's
  Bash tool uses Git Bash on Windows.
- torch resolves to `2.14.0+cpu`, not the CUDA build.
- Kokoro's espeak data (`espeakng-loader`, `phonemizer-fork`) installs from wheels;
  no system `espeak-ng` needed.
- Installed size is about 900 MB, plus a 314 MB voice model in the Hugging Face cache.

WSL, development checkout: 62 tests pass, `playback: paplay` (PortAudio is absent, so
the subprocess fallback is used), `ducking: windows`.

## Unverified

- **macOS, entirely.** Nothing has been run on a Mac. Confirm `speak --selftest`
  reports `ducking: macos` and `accessibility: yes`, then check that music pauses and
  resumes. If the key is ignored, grant the terminal Accessibility permission in
  System Settings > Privacy & Security > Accessibility. If it is still ignored with
  permission granted, macOS has restricted synthesised media keys, and the fallback
  is dipping system output volume instead.
- **Which pyobjc package exposes `AXIsProcessTrusted`.** It is an ApplicationServices
  symbol; the code tries ApplicationServices, HIServices and Quartz in turn and
  reports `accessibility: unknown` if none of them has it. If you see `unknown` on a
  Mac, find the right import and pin it.
- **espeak data on macOS.** It ships as a wheel on Linux and Windows. If synthesis
  fails on the Mac with a phonemiser error, `brew install espeak-ng` and add that to
  `install.sh`.
- **Desktop Linux ducking.** The `playerctl` path has unit tests but has never run
  against a real MPRIS player; WSL uses the Windows backend instead.

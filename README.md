# speak

Local text to speech for the command line: `speak "Hello"`. It uses the Kitten TTS 2 Pico voices, needs about 75-85 MB
while it talks, and nothing the rest of the time.

## Install

For Linux on x86-64, macOS on Apple silicon, and Windows. It needs Rust and `uv` (only to prepare the voice files), and
on Linux also `pw-play` (PipeWire). On Windows, run `speak\install.ps1` instead of `install.sh`.

```sh
git clone https://github.com/mnismi/speak
speak/install.sh
```

This builds `bin/speak`, links it to `~/.local/bin/speak` if nothing is there yet, and downloads the voice files to
`~/.local/share/speak/kitten-pico`.

The older Python version with Kokoro voices, which also pauses other media on macOS and Windows, is on the
[`python` branch](https://github.com/mnismi/speak/tree/python).

## Use

`speak --help` lists the options. The voices are otis (default), frank, eleanor and edith.

A popup with slower, faster and stop buttons shows if the Omarchy shell plugin `nismi.speak` is installed.

Escape stops the voice (on Linux, only under Hyprland). The focused app does not see that key press; the next Escape goes to the app.

## How it works

- `src/text.rs`: words to phonemes, from a dictionary file, and espeak-ng for names and numbers.
- `src/voice.rs`: phonemes to sound, with ONNX Runtime 1.32. Version 1.31 takes 1.5 s longer to load this model.
- `src/escape/`: the Escape key on each system.
- `src/unix.rs`, `src/windows.rs`: playing the sound, and stop and speed messages from another `speak`.
- `src/main.rs`: options, playback, the popup and the speed.

Kitten TTS 2 is by KittenML, Apache-2.0. The dictionary is from misaki (Apache-2.0) and CMUdict.

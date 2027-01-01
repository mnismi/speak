#!/bin/bash
# Linux and macOS: build speak, and download the voice the first time. Run it again after changing the code.
set -eu
case "$(uname -s)" in
  Linux | Darwin) ;;
  *) echo "On Windows, run install.ps1" >&2; exit 1 ;;
esac
cd "$(dirname "$(readlink -f "$0")")"
if [ ! -f tools/prepare.py ]; then
  echo "Run this from a copy of the repository: git clone https://github.com/mnismi/speak" >&2
  exit 1
fi
data="${XDG_DATA_HOME:-$HOME/.local/share}/speak/kitten-pico"
ls "$data"/libonnxruntime.* >/dev/null 2>&1 || # the last file it writes
  uv run --script --quiet tools/prepare.py "$data"
cargo build --release
mkdir -p bin
install -m755 target/release/speak bin/speak
echo "Built $PWD/bin/speak"
if [ ! -e ~/.local/bin/speak ] && [ ! -L ~/.local/bin/speak ]; then
  mkdir -p ~/.local/bin
  ln -s "$PWD/bin/speak" ~/.local/bin/speak
  echo "Linked ~/.local/bin/speak to it"
fi

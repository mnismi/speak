#!/bin/bash
# Build speak, and download the voice the first time. Run it again after changing the code.
set -eu
if [ "$(uname -s)" != Linux ]; then
  echo "This version is for Linux. For macOS and Windows: https://github.com/mnismi/speak/tree/python" >&2
  exit 1
fi
cd "$(dirname "$(readlink -f "$0")")"
if [ ! -f tools/prepare.py ]; then
  echo "Run this from a copy of the repository: git clone https://github.com/mnismi/speak" >&2
  exit 1
fi
data="${XDG_DATA_HOME:-$HOME/.local/share}/speak/kitten-pico"
[ -f "$data/pico.onnx" ] || uv run --script --quiet tools/prepare.py "$data"
cargo build --release
mkdir -p bin
install -m755 target/release/speak bin/speak
echo "Built $PWD/bin/speak"
if [ ! -e ~/.local/bin/speak ] && [ ! -L ~/.local/bin/speak ]; then
  mkdir -p ~/.local/bin
  ln -s "$PWD/bin/speak" ~/.local/bin/speak
  echo "Linked ~/.local/bin/speak to it"
fi

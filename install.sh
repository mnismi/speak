#!/bin/sh
# Install speak and wire it into Claude Code. Linux, WSL and macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/mnismi/speak/python/install.sh | sh
#
# Re-running updates an existing install. Nothing here prompts: under `curl | sh`
# stdin is the script itself, so there is no terminal to ask on.
set -eu

GIT_SRC="git+https://github.com/mnismi/speak@python"
TAR_SRC="https://github.com/mnismi/speak/archive/refs/heads/python.tar.gz"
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

# --python because `uv tool install` was seen taking the newest Python on the machine,
# outside the range pyproject.toml asks for.
say "Installing speak from $SRC"
# shellcheck disable=SC2086
uv tool install --force --python 3.12 $TORCH_FLAG "$SRC"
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

# Install speak and wire it into Claude Code. Native Windows.
#
#   irm https://raw.githubusercontent.com/mnismi/speak/python/install.ps1 | iex
#
# Re-running updates an existing install.

$ErrorActionPreference = 'Stop'

$GitSrc = 'git+https://github.com/mnismi/speak@python'
$TarSrc = 'https://github.com/mnismi/speak/archive/refs/heads/python.tar.gz'
$Bin = Join-Path $env:USERPROFILE '.local\bin'

function Say($m) { Write-Host "==> $m" }
function Warn($m) { Write-Host "!!! $m" -ForegroundColor Yellow }

# uv writes progress and notices to stderr. PowerShell 5.1 turns a redirected
# native stderr into an error record, which $ErrorActionPreference = 'Stop' then
# makes terminating - so a line as harmless as "already in PATH" kills the script.
# Native commands therefore run with 'Continue' and are judged on their exit code.
function Invoke-Native {
    param([scriptblock]$Command, [switch]$IgnoreExit)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Command
        if (-not $IgnoreExit -and $LASTEXITCODE -ne 0) {
            throw "command failed with exit code $LASTEXITCODE"
        }
    } finally {
        $ErrorActionPreference = $old
    }
}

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
$help = ''
Invoke-Native -IgnoreExit { $script:help = (uv tool install --help 2>&1 | Out-String) }
if ($help -match '--torch-backend') { $torchFlag = @('--torch-backend=cpu') }

Say "Installing speak from $src"
Invoke-Native { uv tool install --force --python 3.12 @torchFlag $src }
Invoke-Native -IgnoreExit { uv tool update-shell 2>&1 | Out-Null }

# 3. The Claude Code instruction.
if ($env:SPEAK_NO_CLAUDE_MD -eq '1') {
    Say 'Skipping CLAUDE.md (SPEAK_NO_CLAUDE_MD=1)'
} else {
    Invoke-Native { & (Join-Path $Bin 'speak.exe') --install-claude-md }
}

# 4. Warm the model (~314 MB on first run) and prove the whole chain works.
Say 'Downloading the voice model and testing playback; this takes a minute the first time'
Invoke-Native { & (Join-Path $Bin 'speak.exe') 'Speech is set up.' }

Say 'Done. Run: speak --selftest'
Say "If 'speak' is not found, restart your shell or add $Bin to PATH."

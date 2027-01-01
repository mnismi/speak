# Windows: build speak, and download the voice the first time. Run it again after changing the code.
# It needs Rust and uv.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# Windows PowerShell stops on any text a program writes to stderr, so only the exit code is judged.
function Invoke-Program {
    $ErrorActionPreference = 'Continue'
    $program, $rest = $args
    & $program @rest
    if ($LASTEXITCODE -ne 0) { throw "$program failed with exit code $LASTEXITCODE" }
}

$base = if ($env:XDG_DATA_HOME) { $env:XDG_DATA_HOME } else { Join-Path $env:USERPROFILE '.local\share' }
$data = Join-Path $base 'speak\kitten-pico'
if (-not (Test-Path (Join-Path $data 'onnxruntime.dll'))) { # the last file it writes
    Invoke-Program uv run --script --quiet tools/prepare.py $data
}
Invoke-Program cargo build --release
New-Item -ItemType Directory -Force bin | Out-Null
Copy-Item target\release\speak.exe bin\speak.exe -Force
Write-Host "Built $PSScriptRoot\bin\speak.exe"

$link = Join-Path $env:USERPROFILE '.local\bin\speak.exe'
if (Test-Path $link) {
    Write-Host "$link is already there and was not changed"
} else {
    New-Item -ItemType Directory -Force (Split-Path $link) | Out-Null
    Copy-Item bin\speak.exe $link
    Write-Host "Copied it to $link"
}

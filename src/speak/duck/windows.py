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


def _wait_ready(proc, timeout=4.0):
    """True once the helper reports it has paused what it is going to pause."""
    if os.name != "nt":
        if not select.select([proc.stdout], [], [], timeout)[0]:
            return False
        return proc.stdout.readline().strip() == b"READY"
    # No select() on pipes on native Windows; the helper answers promptly or not at all.
    return proc.stdout.readline().strip() == b"READY"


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

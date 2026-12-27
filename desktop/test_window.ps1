# Open the FIT window (built and installed app), wait for its JavaScript bridge, and check that Quit
# closes it. Used by the Windows builds (x64 and ARM64).
#   pwsh desktop/test_window.ps1 -Exe dist\FIT\FIT.exe -Installer dist\FIT-Setup-2.6.0.exe
#   pwsh desktop/test_window.ps1 -Source        (from source: python desktop/fit_desktop.py)
param([string]$Exe, [string]$Installer, [switch]$Source)
$ErrorActionPreference = "Stop"

function Test-Window($exe, $dataHome, $arguments = $null) {
  $env:FIT_DESKTOP_HOME = $dataHome
  $env:FIT_WINDOW_TEST_QUIT = "1"
  if ($arguments) { $app = Start-Process $exe -ArgumentList $arguments -PassThru } else { $app = Start-Process $exe -PassThru }
  $log = "$dataHome\fit.log"
  $loaded = $false
  for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 1
    if ((Test-Path $log) -and (Select-String -Path $log -Pattern "JS bridge ready" -Quiet)) { $loaded = $true; break }
    if ($app.HasExited) { Write-Host "FIT exited with code $($app.ExitCode)"; break }
  }
  $quit = $false
  if ($loaded) {   # FIT_WINDOW_TEST_QUIT: the app chooses Quit itself – it must close on its own
    for ($i = 0; $i -lt 30; $i++) { if ($app.HasExited) { $quit = $true; break }; Start-Sleep -Seconds 1 }
  }
  Write-Host "---- $log"; if (Test-Path $log) { Get-Content $log -Tail 25 | Out-Host }
  if (-not $app.HasExited) { Stop-Process -Id $app.Id -Force }
  Remove-Item Env:FIT_WINDOW_TEST_QUIT
  if ($loaded -and -not $quit) { Write-Host "Quit did not close FIT" }
  if ((Test-Path $log) -and (Select-String -Path $log -Pattern "using the web browser" -Quiet)) {
    Write-Host "The window could not open (FIT fell back to the browser)"; return $false
  }
  return ($loaded -and $quit)
}

if ($Source) {
  $py = (Get-Command python).Source
  $ok = Test-Window $py "$env:RUNNER_TEMP\fit-window-source" @("desktop\fit_desktop.py")
  Write-Host "window from source: $ok"
  if (-not $ok) { throw "The FIT window did not open from source" }
  exit 0
}
$ok1 = Test-Window (Resolve-Path $Exe).Path "$env:RUNNER_TEMP\fit-window-dist"
$p = Start-Process (Resolve-Path $Installer).Path -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/TASKS=" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Installer failed (exit $($p.ExitCode))" }
$installed = "$env:LOCALAPPDATA\Programs\FIT\FIT.exe"
if (-not (Test-Path $installed)) { throw "FIT.exe was not installed" }
$ok2 = Test-Window $installed "$env:RUNNER_TEMP\fit-window-installed"
# FIT 4.0 Install now: the installer runs over the installed FIT with /SILENT /FITSTART and starts FIT again
Get-Process FIT -ErrorAction SilentlyContinue | Stop-Process -Force
# (not -Wait: in PowerShell 7 that also waits for FIT, which the installer starts)
$p = Start-Process (Resolve-Path $Installer).Path -ArgumentList "/SILENT","/SUPPRESSMSGBOXES","/NORESTART","/CLOSEAPPLICATIONS","/FITSTART" -PassThru
if (-not $p.WaitForExit(300000)) { throw "The update-style install did not finish in 5 minutes" }
if ($p.ExitCode -ne 0) { throw "Update-style install failed (exit $($p.ExitCode))" }
$started = $false
for ($i = 0; $i -lt 60 -and -not $started; $i++) {
  if (Get-Process FIT -ErrorAction SilentlyContinue) { $started = $true } else { Start-Sleep 1 }
}
Get-Process FIT -ErrorAction SilentlyContinue | Stop-Process -Force
Write-Host "installer with /FITSTART started FIT again: $started"
if (-not $started) { throw "After an update-style install (/FITSTART) FIT did not start again" }
Start-Process "$env:LOCALAPPDATA\Programs\FIT\unins000.exe" -ArgumentList "/VERYSILENT" -Wait
Write-Host "built app window: $ok1   installed app window: $ok2"
if (-not ($ok1 -and $ok2)) { throw "The FIT window did not open, load the app, connect its JavaScript bridge and close with Quit" }

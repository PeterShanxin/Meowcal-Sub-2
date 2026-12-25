$bad = 0
foreach ($run in @(@(0,'plain'), @(1,'plain'), @(2,'plain'), @(4,'plain'), @(0,'maximized'), @(0,'topmost'), @(4,'maximized'))) {
  "::group::steps $($run[0]) $($run[1])"
  python tools/evidence/hover.py repo "$env:OUT/hover-$($run[0])-$($run[1])" $run[0] $run[1]
  if ($LASTEXITCODE) { $bad++ }
  Stop-Process -Name meowcal-sub-2-shell,msedgewebview2 -Force -ErrorAction SilentlyContinue
  if ($run[0]) { python -c "import ctypes; ctypes.WinDLL('user32').SystemParametersInfoW(0x9F, 0, None, 1)" }
  Start-Sleep 3
  "::endgroup::"
}
"failed runs: $bad"
exit 0

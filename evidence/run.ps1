$bad = 0
foreach ($run in @(@(0,'plain'), @(1,'plain'), @(2,'plain'), @(4,'plain'), @(0,'maximized'), @(0,'topmost'), @(4,'maximized'))) {
  "::group::steps $($run[0]) $($run[1])"
  python -c "import ctypes; print('scale', ctypes.WinDLL('user32').SystemParametersInfoW(0x9F, $($run[0]), None, 1))"
  Start-Sleep 3
  python tools/evidence/hover.py repo "$env:OUT/hover-$($run[0])-$($run[1])" $run[0] $run[1]
  if ($LASTEXITCODE) { $bad++ }
  Stop-Process -Name meowcal-sub-2-shell,msedgewebview2 -Force -ErrorAction SilentlyContinue
  Start-Sleep 3
  "::endgroup::"
}
"failed runs: $bad"
exit 0

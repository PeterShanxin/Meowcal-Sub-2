$bad = 0
foreach ($run in (Get-Content tools/evidence/runs.txt | Where-Object { $_ })) {
  $steps, $script, $case = $run -split ' '
  "::group::$run"
  python -c "import ctypes; print('scale', ctypes.WinDLL('user32').SystemParametersInfoW(0x9F, $steps, None, 1))"
  Start-Sleep 3
  Stop-Process -Name wsl -Force -ErrorAction SilentlyContinue
  python tools/evidence/$script.py repo "$env:OUT/$script-$steps-$case" $steps $case
  if ($LASTEXITCODE) { $bad++ }
  Stop-Process -Name meowcal-sub-2-shell,msedgewebview2,meowcal-core -Force -ErrorAction SilentlyContinue
  Start-Sleep 2
  "::endgroup::"
}
"failed runs: $bad"
exit 0

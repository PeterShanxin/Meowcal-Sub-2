$ErrorActionPreference = 'Continue'
reg add HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock /t REG_DWORD /f /v AllowDevelopmentWithoutDevLicense /d 1 | Out-Null
$py = Split-Path (Get-Command python).Source
foreach ($cap in '<uap7:Capability Name="globalMediaControl"/>', '', '<uap7:Capability Name="globalMediaControl"/>', '') {
  $n = if ($cap) { 'With' } else { 'Without' }
  $dir = "$env:RUNNER_TEMP\layout$n"; robocopy $py $dir /E /NFL /NDL /NJH /NJS /XD test __pycache__ | Out-Null
  Copy-Item src-tauri\icons\128x128@2x.png "$dir\logo.png"
  $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'x64' }
  @"
<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10" xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10" xmlns:uap7="http://schemas.microsoft.com/appx/manifest/uap/windows10/7" xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities" IgnorableNamespaces="uap uap7 rescap">
<Identity Name="Evidence.Media$n" Publisher="CN=Evidence" Version="1.0.0.0" ProcessorArchitecture="$arch"/>
<Properties><DisplayName>Evidence</DisplayName><PublisherDisplayName>Evidence</PublisherDisplayName><Logo>logo.png</Logo></Properties>
<Dependencies><TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19045.0" MaxVersionTested="10.0.26100.0"/></Dependencies>
<Resources><Resource Language="en-us"/></Resources>
<Applications><Application Id="App" Executable="python.exe" EntryPoint="Windows.FullTrustApplication"><uap:VisualElements DisplayName="Evidence" Description="Evidence" BackgroundColor="transparent" Square150x150Logo="logo.png" Square44x44Logo="logo.png"/></Application></Applications>
<Capabilities>$cap<rescap:Capability Name="runFullTrust"/></Capabilities></Package>
"@ | Set-Content "$dir\AppxManifest.xml" -Encoding utf8
  powershell -NoProfile -Command "Add-AppxPackage -Register '$dir\AppxManifest.xml'; `$p = Get-AppxPackage Evidence.Media$n; Invoke-CommandInDesktopPackage -PackageFamilyName `$p.PackageFamilyName -AppId App -Command '$dir\python.exe' -Args '$PWD\evidence\msix_read.py $env:RUNNER_TEMP\$n.txt' -PreventBreakaway; Start-Sleep 9; Get-Content '$env:RUNNER_TEMP\$n.txt'; Remove-AppxPackage `$p"
  "---- $n"
}

<#
.SYNOPSIS
    Answers one question: is this checkout ready for review?

.DESCRIPTION
    Every gate this repository enforces, in one place, so CI and a developer run
    the same checks rather than two drifting lists. CI calls this script; it does
    not restate the policy in YAML.

    Needs no credentials, no private paths, and no state from an earlier run. A
    clean checkout plus the prerequisites in docs/AGENT_GUIDE.md is enough.

    What this cannot prove: OCR, WebView2 rendering, the capture selector, and
    the overlay plate. Those need a real Windows run of the app.

.PARAMETER Stage
    Run only these stages. Omit to run all of them, which is the authoritative
    result. Order is fixed regardless of how they are listed.

.PARAMETER List
    Print the stages and exit.

.PARAMETER CoreCandidateSource
    Use the exact source candidate pinned in config/meowcal-core.candidate.json
    for development verification. Omit to require the reviewed release lock.

.EXAMPLE
    .\scripts\verify.ps1
    .\scripts\verify.ps1 -Stage python, ratchets
#>
[CmdletBinding()]
param(
    [ValidateSet('setup', 'format', 'python', 'typescript', 'rust', 'smoke', 'ratchets')]
    [string[]]$Stage,
    [switch]$List,
    [string]$CoreCandidateSource
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$RepoRoot = Split-Path -Parent $PSScriptRoot
$UiDir = Join-Path $RepoRoot 'src/meocosub2/overlay/ui'
$Biome = Join-Path $UiDir 'node_modules/.bin/biome.cmd'
$ReportPath = Join-Path $RepoRoot '.verify-report.json'
$CorePackageTest = Join-Path $RepoRoot 'scripts/tests/core-package.Tests.ps1'
$CoreCandidateTest = Join-Path $RepoRoot 'scripts/tests/core-candidate.Tests.ps1'
$CoreUpgradeTest = Join-Path $RepoRoot 'scripts/tests/core-upgrade.Tests.ps1'
$UpdaterSigningTest = Join-Path $RepoRoot 'scripts/tests/updater-signing.Tests.ps1'
$CoreFetch = Join-Path $RepoRoot 'scripts/fetch-meowcal-core.ps1'
$CoreCandidatePrepare = Join-Path $RepoRoot 'scripts/prepare-core-candidate.ps1'
$CoreCandidateConfig = Join-Path $RepoRoot 'config/meowcal-core.candidate.json'
$CoreResource = Join-Path $RepoRoot 'src-tauri/resources/core/meowcal-core.exe'
$AllStages = @('setup', 'format', 'python', 'typescript', 'rust', 'smoke', 'ratchets')

if ($List) {
    $AllStages | ForEach-Object { Write-Host $_ }
    exit 0
}

$Wanted = if ($Stage) { $AllStages | Where-Object { $Stage -contains $_ } } else { $AllStages }
$Failures = [System.Collections.Generic.List[string]]::new()
$Report = @{}
$LintCounts = @{}

function Start-Stage([string]$Name) {
    Write-Host ''
    Write-Host "== $Name " -NoNewline
    Write-Host ('=' * [Math]::Max(0, 60 - $Name.Length))
}

function Invoke-Check([string]$Label, [scriptblock]$Body) {
    Write-Host "-- $Label"
    try {
        $global:LASTEXITCODE = 0
        & $Body
        if ($LASTEXITCODE -ne 0) { throw "exit code $LASTEXITCODE" }
    }
    catch {
        $Failures.Add("$Label`: $_")
        Write-Host "   FAILED: $_" -ForegroundColor Red
    }
}

Push-Location $RepoRoot
try {
    Invoke-Check 'Core package contract' { & $CorePackageTest }
    Invoke-Check 'Core source candidate contract' { & $CoreCandidateTest }
    Invoke-Check 'Core upgrade automation' { & $CoreUpgradeTest }
    Invoke-Check 'Updater signing modes' { & $UpdaterSigningTest }

    if ($Wanted -contains 'setup') {
        Start-Stage 'setup'
        if (-not (Test-Path $Biome)) {
            $Failures.Add('setup: studio dependencies are missing. Run: npm --prefix src\meocosub2\overlay\ui install')
            Write-Host '   FAILED: studio dependencies are missing' -ForegroundColor Red
        }
        Invoke-Check 'python imports the package' { python -c "import meocosub2" }
    }

    if ($Wanted -contains 'format') {
        Start-Stage 'format'
        Invoke-Check 'ruff format' { python -m ruff format --check src tests scripts }
        Invoke-Check 'biome format' { & $Biome format }
        Invoke-Check 'cargo fmt' { cargo fmt --manifest-path src-tauri\Cargo.toml -- --check }
    }

    if ($Wanted -contains 'python') {
        Start-Stage 'python'
        Invoke-Check 'app manifest versions' { python scripts\check_app_version.py }
        Invoke-Check 'banner PNG export' { python scripts\update_branding.py --check }
        # Ruff is gated at zero, so passing is the count the ratchet records.
        Invoke-Check 'ruff lint' { python -m ruff check src tests scripts }
        if ($Failures.Count -eq 0) { $LintCounts['ruff'] = 0 }
        # Resolution evaluates markers with the running interpreter, so only the
        # packaged Python can judge the lock; the ARM64 CI job runs that version.
        $PackagedPython = (Get-Content config\python-runtime.lock.json -Raw | ConvertFrom-Json).version -replace '^(\d+\.\d+).*', '$1'
        if ((python -c "import sys; print('%d.%d' % sys.version_info[:2])") -eq $PackagedPython) {
            Invoke-Check 'backend release lock' { python scripts\lock_backend_requirements.py --check }
        }
        else {
            Write-Host "-- backend release lock (skipped: needs Python $PackagedPython)" -ForegroundColor Yellow
        }
        Invoke-Check 'pytest' {
            python -m pytest -q --cov=src/meocosub2 --cov-report=json:.coverage.json
        }
        if (Test-Path '.coverage.json') {
            # -AsHashtable because the report carries a property with an empty
            # name, which ConvertFrom-Json refuses to turn into an object.
            $Coverage = Get-Content '.coverage.json' -Raw | ConvertFrom-Json -AsHashtable
            $Report['pythonCoverage'] = $Coverage['totals']['percent_covered']
            Remove-Item '.coverage.json' -ErrorAction SilentlyContinue
        }
    }

    if ($Wanted -contains 'typescript') {
        Start-Stage 'typescript'
        Invoke-Check 'tsc' { npm --prefix $UiDir run typecheck }
        # The served bundle is committed, so a source or lockfile change must ship
        # with a rebuild. Vite output is byte-reproducible from the same inputs.
        Invoke-Check 'served studio bundle is current' {
            $Built = Join-Path ([IO.Path]::GetTempPath()) "meowcal-studio-$([guid]::NewGuid().ToString('N'))"
            try {
                npx --prefix $UiDir vite build $UiDir --outDir $Built --emptyOutDir --logLevel warn
                if ($LASTEXITCODE -ne 0) { throw "vite build failed: $LASTEXITCODE" }
                $Static = Join-Path $RepoRoot 'src/meocosub2/overlay/static'
                $Expected = @(Get-ChildItem -LiteralPath $Built -File -Recurse |
                    ForEach-Object { [IO.Path]::GetRelativePath($Built, $_.FullName) })
                $Committed = @('index.html') + @(Get-ChildItem -LiteralPath (Join-Path $Static 'assets') -File |
                    ForEach-Object { Join-Path 'assets' $_.Name })
                $Stale = @(Compare-Object $Expected $Committed | ForEach-Object InputObject) + @(
                    $Expected | Where-Object {
                        (Test-Path -LiteralPath (Join-Path $Static $_)) -and
                        (Get-FileHash -LiteralPath (Join-Path $Built $_)).Hash -ne
                        (Get-FileHash -LiteralPath (Join-Path $Static $_)).Hash
                    })
                if ($Stale.Count -gt 0) {
                    throw "stale: $($Stale -join ', '). Run: npm --prefix src\meocosub2\overlay\ui run build"
                }
            }
            finally {
                Remove-Item -LiteralPath $Built -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
        # Biome carries a budget of pre-existing findings rather than a zero
        # gate, so its count goes to the ratchet instead of failing here.
        $BiomeSummary = (& $Biome lint --reporter=json 2>$null | ConvertFrom-Json).summary
        $LintCounts['biome'] = $BiomeSummary.errors + $BiomeSummary.warnings
        Write-Host "-- biome lint ($($LintCounts['biome']) findings, budgeted)"
        Invoke-Check 'vitest' {
            npm --prefix $UiDir test --silent -- --coverage --coverage.reporter=json-summary
        }
        $Summary = Join-Path $UiDir 'coverage/coverage-summary.json'
        if (Test-Path $Summary) {
            # Handed over whole. Which modules the floors describe, and how their
            # figures combine, is the ratchet's business - the baseline names the
            # scope, so the aggregation belongs next to it.
            $Report['frontendCoverageSummary'] =
            Get-Content $Summary -Raw | ConvertFrom-Json -AsHashtable
        }
    }

    if ($Wanted -contains 'rust') {
        Start-Stage 'rust'
        if ($CoreCandidateSource) {
            Invoke-Check 'prepare pinned Core source candidate' {
                & $CoreCandidatePrepare -SourcePath $CoreCandidateSource `
                    -ConfigPath $CoreCandidateConfig | Out-Null
            }
        }
        else {
            Invoke-Check 'prepare pinned Core release resource' { & $CoreFetch | Out-Null }
        }
        Invoke-Check 'real Core consumer handshake' {
            if (-not (Test-Path -LiteralPath $CoreResource -PathType Leaf)) {
                throw "Pinned Core resource is missing: $CoreResource"
            }
            $PreviousCoreExe = $env:MEOWCAL_CORE_EXE
            $PreviousPythonPath = $env:PYTHONPATH
            try {
                $env:MEOWCAL_CORE_EXE = $CoreResource
                $env:PYTHONPATH = Join-Path $RepoRoot 'src'
                python -m pytest -q `
                    tests/test_core_client.py::test_real_core_process_handshake_and_status `
                    tests/test_ppocr.py::test_real_pinned_ppocr_reads_a_caption_and_rejects_a_blank_frame
            }
            finally {
                $env:MEOWCAL_CORE_EXE = $PreviousCoreExe
                $env:PYTHONPATH = $PreviousPythonPath
            }
        }
        Invoke-Check 'cargo clippy' {
            cargo clippy --manifest-path src-tauri\Cargo.toml --all-targets -- -D warnings
        }
        if ($Failures.Count -eq 0) { $LintCounts['clippy'] = 0 }
        # tauri-build rewrites these during the lint above. A stale copy leaves the
        # checkout dirty, and a signed release build refuses a dirty checkout.
        Invoke-Check 'generated Tauri schemas are current' {
            git diff --stat --exit-code -- src-tauri/gen/schemas
            if ($LASTEXITCODE -ne 0) { throw 'stale: commit the regenerated src-tauri/gen/schemas files' }
        }
        Invoke-Check 'cargo clippy (Microsoft Store)' {
            cargo clippy --manifest-path src-tauri\Cargo.toml --features microsoft-store --all-targets -- -D warnings
        }
        Invoke-Check 'cargo test' { cargo test --manifest-path src-tauri\Cargo.toml }
    }

    if ($Wanted -contains 'smoke') {
        Start-Stage 'smoke'
        Invoke-Check 'served dashboard' { python scripts\run_dashboard_smoke.py }
    }

    if ($Wanted -contains 'ratchets') {
        Start-Stage 'ratchets'
        # Only the tools that actually ran this time; a budget cannot be judged
        # from a stage that was skipped.
        if ($LintCounts.Count -gt 0) { $Report['lint'] = $LintCounts }
        $Report | ConvertTo-Json -Depth 5 | Set-Content $ReportPath -Encoding utf8
        Invoke-Check 'maintainability' {
            python scripts\check_maintainability.py --report $ReportPath
        }
        Remove-Item $ReportPath -ErrorAction SilentlyContinue
    }

    Write-Host ''
    if ($Failures.Count -gt 0) {
        Write-Host "$($Failures.Count) check(s) failed:" -ForegroundColor Red
        $Failures | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
        exit 1
    }
    if ($Stage) {
        Write-Host "Stages passed: $($Wanted -join ', '). A full run is the authoritative result."
    }
    else {
        Write-Host 'Ready for review.' -ForegroundColor Green
    }
    exit 0
}
finally {
    Pop-Location
}

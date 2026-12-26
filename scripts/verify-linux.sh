#!/usr/bin/env bash
# The part of scripts/verify.ps1 that runs on Linux, for cloud agents and CI.
#
# It installs the Python and studio dependencies itself; the system packages are
# in docs/developer-guide.md#linux-checks, with what a pass here does not prove.
set -uo pipefail

stages=(python browser frontend rust)
usage="Usage: bash scripts/verify-linux.sh [${stages[*]}]
Runs every stage when none is named."

wanted=()
for stage in "$@"; do
  case "$stage" in
    python | browser | frontend | rust) wanted+=("$stage") ;;
    -h | --help)
      echo "$usage"
      exit 0
      ;;
    *)
      printf 'Unknown stage: %s\n%s\n' "$stage" "$usage" >&2
      exit 2
      ;;
  esac
done
[[ ${#wanted[@]} -gt 0 ]] || wanted=("${stages[@]}")
if [[ "$(uname -s)" != Linux ]]; then
  echo 'This is the Linux entry point. On Windows, run scripts/verify.ps1.' >&2
  exit 2
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." || exit 1
ui=src/meocosub2/overlay/ui
static=src/meocosub2/overlay/static
biome="$ui/node_modules/.bin/biome"
python=.venv/bin/python
# These start Chromium. Everything else in tests/ belongs to the python stage, so
# a browser test missing from this list still runs.
browser_tests=(
  tests/test_branding.py
  tests/test_language_change_browser.py
  tests/test_live_panels_browser.py
  tests/test_studio_browser.py
  tests/test_subtitle_editor_browser.py
  tests/test_watch_history_browser.py
)
scratch="$(mktemp -d)" || exit 1
trap 'rm -rf -- "$scratch"' EXIT
failures=()

check() {
  local label="$1"
  shift
  printf '\n-- %s\n' "$label"
  if ! "$@"; then
    failures+=("$label")
    echo "   FAILED: $label"
    return 1
  fi
}

# A stage without its tools is a failure of its own, and the others still run.
require() {
  check "$@" || {
    echo '   See docs/developer-guide.md#linux-checks for the prerequisites.'
    return 1
  }
}

install_python() {
  # Without python3-venv, a failed attempt leaves an environment that has no pip.
  "$python" -m pip --version >/dev/null 2>&1 || python3 -m venv .venv || return
  "$python" -m pip install --quiet --disable-pip-version-check -e '.[dev]'
}

bundle_is_current() {
  npx --prefix "$ui" vite build "$ui" --outDir "$scratch/built" --emptyOutDir --logLevel warn || return
  mkdir "$scratch/committed"
  cp -r "$static/index.html" "$static/assets" "$scratch/committed"
  diff -rq "$scratch/built" "$scratch/committed" || {
    echo "Stale bundle. Run: npm --prefix $ui run build"
    return 1
  }
}

# Biome follows the links in .venv, so both of its checks name the source tree.
# It has a budget of known findings, so the ratchet judges the count.
count_biome_findings() {
  "$biome" lint --reporter=json src >"$scratch/biome.json" 2>/dev/null
  [[ -s "$scratch/biome.json" ]]
}

lint_shell() {
  # The bundled Core is a Windows download that linting does not need.
  TAURI_CONFIG='{"bundle":{"resources":null}}' \
    cargo clippy --manifest-path src-tauri/Cargo.toml --locked \
    --target x86_64-pc-windows-gnu --all-targets "$@" -- -D warnings
}

test_shell_modules() {
  # Start from the dependency versions that the shell ships with.
  cp src-tauri/Cargo.lock scripts/linux-shell-tests/Cargo.lock
  cargo test --manifest-path scripts/linux-shell-tests/Cargo.toml
}

maintainability() {
  "$python" - "$scratch" >"$scratch/report.json" <<'PYTHON' || return
import json
import sys
from pathlib import Path

scratch = Path(sys.argv[1])
report = {}
if (coverage := scratch / "python-coverage.json").exists():
    report["pythonCoverage"] = json.loads(coverage.read_text())["totals"]["percent_covered"]
if (biome := scratch / "biome.json").exists():
    summary = json.loads(biome.read_text())["summary"]
    report["lint"] = {"biome": summary["errors"] + summary["warnings"]}
if (coverage := scratch / "studio-coverage/coverage-summary.json").exists():
    report["frontendCoverageSummary"] = json.loads(coverage.read_text())
print(json.dumps(report))
PYTHON
  "$python" scripts/check_maintainability.py --report "$scratch/report.json"
}

verify_python() {
  check 'ruff format' "$python" -m ruff format --check src tests scripts
  check 'ruff lint' "$python" -m ruff check src tests scripts
  check 'app manifest versions' "$python" scripts/check_app_version.py
  check 'banner PNG export' "$python" scripts/update_branding.py --check
  check 'pytest' "$python" -m pytest -q -rs "${browser_tests[@]/#/--ignore=}" \
    --cov=src/meocosub2 --cov-report="json:$scratch/python-coverage.json"
}

verify_browser() {
  require 'Chromium' "$python" -m playwright install --only-shell chromium || return
  check 'browser tests' "$python" -m pytest -q "${browser_tests[@]}"
  check 'served dashboard' "$python" scripts/run_dashboard_smoke.py
}

verify_frontend() {
  require 'studio dependencies' npm --prefix "$ui" ci --no-audit --no-fund || return
  check 'biome format' "$biome" format biome.json src
  check 'biome lint count' count_biome_findings
  check 'tsc' npm --prefix "$ui" run typecheck
  check 'served studio bundle is current' bundle_is_current
  check 'vitest' npm --prefix "$ui" test --silent -- \
    --coverage --coverage.reporter=json-summary --coverage.reportsDirectory="$scratch/studio-coverage"
}

verify_rust() {
  export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/src-tauri/target}" CARGO_PROFILE_DEV_DEBUG=0
  require 'Rust target for Windows' rustup target add x86_64-pc-windows-gnu || return
  require 'mingw-w64 compiler' command -v x86_64-w64-mingw32-gcc || return
  require 'WebKitGTK and OpenSSL headers' pkg-config --exists --print-errors webkit2gtk-4.1 openssl || return
  check 'cargo fmt' cargo fmt --manifest-path src-tauri/Cargo.toml -- --check
  check 'cargo fmt (Linux shell tests)' cargo fmt --manifest-path scripts/linux-shell-tests/Cargo.toml -- --check
  check 'cargo clippy' lint_shell
  check 'cargo clippy (Microsoft Store)' lint_shell --features microsoft-store
  check 'cargo test (portable shell modules)' test_shell_modules
}

require 'Python dependencies' install_python
for stage in "${stages[@]}"; do
  if [[ " ${wanted[*]} " == *" $stage "* ]]; then
    "verify_$stage"
  fi
done
check 'maintainability' maintainability

echo
if [[ ${#failures[@]} -gt 0 ]]; then
  echo "${#failures[@]} check(s) failed on Linux:"
  printf '  %s\n' "${failures[@]}"
  exit 1
fi
echo "Linux checks passed: ${wanted[*]}. Windows verification is still required."

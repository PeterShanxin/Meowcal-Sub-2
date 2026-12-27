"""Fail when the Tauri schemas a build just wrote differ from the committed ones.

tauri-build rewrites them whenever the shell is compiled. Stale copies leave the
checkout dirty, and a signed release build refuses a dirty checkout.
"""

import subprocess
import sys
from pathlib import Path

SCHEMAS = "src-tauri/gen/schemas"


def stale_schemas(root: Path) -> list[str]:
    """Return the tracked schema files that no longer match the index."""
    result = subprocess.run(
        ["git", "diff", "--name-only", "--", SCHEMAS],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.stdout.splitlines()


def main(root: Path) -> int:
    stale = stale_schemas(root)
    if stale:
        print("Stale generated schemas. Commit these files as the build wrote them:")
        print("\n".join(f"  {name}" for name in stale))
    return bool(stale)


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1]))

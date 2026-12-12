from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/collect-third-party-notices.py"
SPEC = importlib.util.spec_from_file_location("collect_notices", SCRIPT)
assert SPEC and SPEC.loader
notices = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(notices)


class SelectorsNoticeTests(TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.package = {
            "name": "selectors",
            "version": "0.41.0",
            "license": "MPL-2.0",
            "repository": "https://github.com/servo/stylo",
        }
        self.revision = "a" * 40
        (self.root / ".cargo_vcs_info.json").write_text(
            json.dumps({"git": {"sha1": self.revision}, "path_in_vcs": "selectors"})
        )
        self.notice = b"/* Mozilla Public License, v. 2.0 */"
        (self.root / "lib.rs").write_bytes(self.notice + b"\r\n\r\nmod parser;")

    def test_published_notice_and_license_are_both_collected(self) -> None:
        text = b"Mozilla Public License Version 2.0\n"
        with patch.object(notices, "urlopen", return_value=io.BytesIO(text)):
            notice, license_file = notices.upstream_licenses(self.package, self.root)
        self.assertEqual(notice["data"], self.notice + b"\n")
        self.assertEqual(
            notice["source"],
            f"https://github.com/servo/stylo/blob/{self.revision}/selectors/lib.rs",
        )
        self.assertEqual(license_file["data"], text)

    def test_missing_grant_is_rejected_before_download(self) -> None:
        (self.root / "lib.rs").write_bytes(b"mod parser;")
        with (
            patch.object(notices, "urlopen") as download,
            self.assertRaisesRegex(RuntimeError, "verified MPL-2.0 grant"),
        ):
            notices.upstream_licenses(self.package, self.root)
        download.assert_not_called()

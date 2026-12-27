import subprocess

import pytest

from scripts.check_generated_schemas import SCHEMAS, main


@pytest.fixture
def checkout(tmp_path):
    schema = tmp_path / SCHEMAS / "windows-schema.json"
    schema.parent.mkdir(parents=True)
    schema.write_text("{}\n", encoding="utf-8")
    for command in (["init", "-q"], ["add", "."]):
        subprocess.run(["git", *command], cwd=tmp_path, check=True, timeout=30)
    return tmp_path, schema


def test_schemas_that_match_the_index_pass(checkout):
    root, _schema = checkout
    (root / "elsewhere.json").write_text("{}", encoding="utf-8")
    assert main(root) == 0


def test_a_schema_rewritten_by_the_build_fails_and_is_named(checkout, capsys):
    root, schema = checkout
    schema.write_text('{"new": true}\n', encoding="utf-8")
    assert main(root) == 1
    assert "windows-schema.json" in capsys.readouterr().out

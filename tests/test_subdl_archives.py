import io
import zipfile
from pathlib import Path

import httpx
import pytest

from meocosub2.config import AppConfig
from meocosub2.subtitle_sources.subdl import SubdlProvider
from meocosub2.subtitle_sources.types import ProviderSubtitleResult
from meocosub2.subtitle_sources.utils import extract_zip_bytes


def _pack(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("first", "second", "language"),
    [
        ("CHS/E01.ass", "CHT/E01.ass", "zh"),
        ("ja/E01.srt", "zh/E01.srt", "ja"),
        ("season/ja/E01.srt", "season/zh/e01.SRT", "ja"),
    ],
)
async def test_subdl_keeps_both_files_and_returns_the_first_on_a_tie(
    tmp_path: Path, respx_mock, first: str, second: str, language: str
) -> None:
    provider = SubdlProvider(AppConfig())
    provider._cache_dir = tmp_path
    result = ProviderSubtitleResult(
        id="pack",
        match_id="series",
        provider="subdl",
        provider_label="SubDL",
        title="Moon Ferry",
        year=None,
        imdb_id=None,
        media_type="episode",
        language=language,
        download_count=0,
        file_name="pack.zip",
        download_ref="pack.zip",
    )
    content = _pack({first: b"first", second: b"second"})
    respx_mock.get("https://dl.subdl.com/subtitle/pack.zip").mock(
        return_value=httpx.Response(200, content=content)
    )

    selected = await provider.download(result)

    assert selected.read_bytes() == b"first"
    files = [path for path in selected.parent.rglob("*") if path.is_file()]
    assert sorted(path.read_bytes() for path in files) == [b"first", b"second"]


def test_unpacking_again_repairs_a_flattened_cache(tmp_path: Path) -> None:
    (tmp_path / "E01.srt").write_bytes(b"second")
    content = _pack({"ja/E01.srt": b"first", "zh/E01.srt": b"second"})

    for _ in range(2):
        selected = extract_zip_bytes(content, tmp_path)
        assert selected.read_bytes() == b"first"
        assert sorted(path.read_bytes() for path in tmp_path.rglob("*.srt")) == [
            b"first",
            b"second",
        ]


def test_one_folder_keeps_names_and_prefers_format_then_shortest_name(tmp_path: Path) -> None:
    files = {"a.ass": b"ass", "long.srt": b"long", "ep.srt": b"short"}
    content = _pack({f"season/{name}": data for name, data in files.items()})

    assert extract_zip_bytes(content, tmp_path) == tmp_path / "ep.srt"
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == files


def test_nested_zips_survive_as_files_without_unpacking_their_contents(tmp_path: Path) -> None:
    first = _pack({"E01.srt": b"first"})
    second = _pack({"E01.srt": b"second"})
    content = _pack({"ja/sub.zip": first, "zh/sub.zip": second, "outer.ass": b"outer"})

    assert extract_zip_bytes(content, tmp_path) == tmp_path / "outer.ass"
    assert sorted(path.read_bytes() for path in tmp_path.rglob("*.zip")) == sorted([first, second])
    assert not list(tmp_path.rglob("*.srt"))


def test_three_members_with_the_same_path_keep_their_own_bytes(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ja/E01.srt", b"one")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("ja/E01.srt", b"two")
            archive.writestr("ja/E01.srt", b"three")

    selected = extract_zip_bytes(buffer.getvalue(), tmp_path)
    assert selected.read_bytes() == b"one"
    assert sorted(path.read_bytes() for path in tmp_path.rglob("*.srt")) == [
        b"one",
        b"three",
        b"two",
    ]


def test_unsafe_names_cannot_escape_or_claim_a_duplicate_directory(tmp_path: Path) -> None:
    destination = tmp_path / "pack"
    files = {
        "../x.srt": b"one",
        r"..\..\x.srt": b"two",
        "folder/.member-1": b"three",
        "NUL.srt": b"four",
        "C:/bad/x?.srt": b"five",
    }
    selected = extract_zip_bytes(_pack(files), destination)
    assert selected == destination / "x.srt"
    assert not (tmp_path / "x.srt").exists()
    assert (destination / "subtitle-3.srt").read_bytes() == b"four"
    assert sorted(path.read_bytes() for path in destination.rglob("*") if path.is_file()) == sorted(
        files.values()
    )

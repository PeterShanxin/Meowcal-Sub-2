"""Subtitle files in the encodings used before UTF-8."""

import random
import unicodedata
from dataclasses import replace
from itertools import zip_longest
from pathlib import Path
from unittest.mock import AsyncMock

import pysubs2
import pytest

from meocosub2.subtitle_encoding import decode_subtitle
from meocosub2.subtitles import UnknownEncodingError, load_subtitle_file
from tests.dialogue_samples import DIALOGUE, ENGLISH
from tests.test_controller import _pair_controller
from tests.test_subtitle_editor import TARGET, editor_server
from tests.test_subtitle_editor_lifecycle import request_for

SECOND_ENCODINGS = [
    ("zht", "gb18030"),
    ("ja", "euc_jp"),
    ("ja", "iso2022_jp"),
    ("ru", "koi8_r"),
    ("ru", "cp866"),
    ("ru", "iso8859_5"),
    ("ru", "mac_cyrillic"),
    ("uk", "koi8_u"),
    ("ar", "iso8859_6"),
    ("fr", "iso8859_15"),
    ("he", "cp862"),
    ("el", "iso8859_7"),
    ("pl", "iso8859_2"),
    ("cs", "iso8859_2"),
    ("hu", "iso8859_2"),
]
CASES = [(language, encoding) for language, (encoding, _) in DIALOGUE.items()] + SECOND_ENCODINGS
UNICODE = ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be"]


def lines_of(language: str) -> list[str]:
    return DIALOGUE[language][1].splitlines()


def srt(lines: list[str]) -> str:
    return "".join(
        f"{i}\r\n{i // 3600:02}:{i // 60 % 60:02}:{i % 60:02},000 --> "
        f"{i // 3600:02}:{i // 60 % 60:02}:{i % 60:02},900\r\n{line}\r\n\r\n"
        for i, line in enumerate(lines, start=1)
    )


def encoded(text: str, encoding: str) -> bytes:
    if encoding != "cp1258":
        return text.encode(encoding)
    # cp1258 has the vowels, and writes the tones as separate characters.
    parts = []
    for char in unicodedata.normalize("NFC", text):
        base, *marks = unicodedata.normalize("NFD", char)
        tones = [mark for mark in marks if mark in "\u0300\u0301\u0303\u0309\u0323"]
        vowel = "".join([base, *(mark for mark in marks if mark not in tones)])
        parts += [unicodedata.normalize("NFC", vowel), *tones]
    return "".join(parts).encode(encoding)


@pytest.mark.parametrize(("language", "encoding"), CASES)
@pytest.mark.parametrize("bilingual", [False, True])
def test_a_film_reads_correctly_without_a_language_hint(
    language: str, encoding: str, bilingual: bool
) -> None:
    lines = lines_of(language) * 60
    if bilingual:
        lines = [f"{line}\r\n{ENGLISH[i % len(ENGLISH)]}" for i, line in enumerate(lines)]
    text = srt(lines)

    decoded = decode_subtitle(encoded(text, encoding))

    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize(("language", "encoding"), CASES)
def test_a_wrong_label_on_the_site_does_not_change_the_reading(
    language: str, encoding: str
) -> None:
    text = srt(lines_of(language))
    for hint in ("en", "zh", "ja", "ru", "pl", "fr"):
        decoded = decode_subtitle(encoded(text, encoding), hint)
        assert decoded is not None
        assert decoded.text == text


@pytest.mark.parametrize(("language", "encoding"), CASES)
def test_a_few_lines_are_read_correctly_or_refused(language: str, encoding: str) -> None:
    lines = lines_of(language)
    for size in (2, 4):
        for start in range(len(lines) - size + 1):
            text = srt(lines[start : start + size])
            decoded = decode_subtitle(encoded(text, encoding), language)
            assert decoded is None or decoded.text == text


@pytest.mark.parametrize("language", ["zh", "zht", "ja", "ko"])
def test_one_line_is_enough_for_east_asian_text(language: str) -> None:
    for line in lines_of(language):
        text = srt([line])
        decoded = decode_subtitle(text.encode(DIALOGUE[language][0]))
        assert decoded is not None
        assert decoded.text == text


def test_the_language_label_settles_a_file_too_short_to_judge() -> None:
    text = srt([lines_of("pl")[0]])
    assert decode_subtitle(text.encode("cp1250")) is None
    decoded = decode_subtitle(text.encode("cp1250"), "pl")
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16-be"])
def test_utf16_without_a_mark_is_recognized_in_long_cues(encoding: str) -> None:
    text = srt(["".join(lines_of("ja"))[:100]] * 50)
    decoded = decode_subtitle(text.encode(encoding))
    assert decoded is not None
    assert decoded.text == text


def test_the_older_japanese_escape_is_recognized() -> None:
    text = srt(lines_of("ja"))
    decoded = decode_subtitle(text.encode("iso2022_jp").replace(b"\x1b$B", b"\x1b$@"))
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize("encoding", ["iso8859_7", "cp1253"])
@pytest.mark.parametrize("copies", [1, 100])
def test_one_letter_in_a_film_can_decide_between_two_encodings(encoding: str, copies: int) -> None:
    text = srt([*lines_of("el") * copies, "Άσε με ήσυχο."])
    decoded = decode_subtitle(text.encode(encoding))
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize("encoding", UNICODE)
def test_unicode_files_are_recognized(tmp_path: Path, encoding: str) -> None:
    path = tmp_path / "unicode.srt"
    lines = lines_of("zh") + ENGLISH
    path.write_bytes(srt(lines).encode(encoding))
    assert [line.text for line in load_subtitle_file(path)] == lines


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "latin-1"])
@pytest.mark.parametrize("language", ["fr", "de", "es", "pt", "it", "nl", "sv", "da", "ca", "is"])
def test_files_that_already_opened_keep_every_character(
    tmp_path: Path, language: str, encoding: str
) -> None:
    path = tmp_path / "western.srt"
    lines = lines_of(language)
    for size in (3, len(lines)):
        for start in range(len(lines) - size + 1):
            content = srt(lines[start : start + size]).replace("œ", "oe")
            path.write_bytes(content.encode(encoding))
            before = pysubs2.load(str(path), encoding=encoding.removesuffix("-sig"))
            after = load_subtitle_file(path)
            assert [line.text for line in after] == [event.plaintext for event in before]


@pytest.mark.parametrize("apostrophe", ["\u00b4", "\u2018"])
@pytest.mark.parametrize("language", ["fr", "it", "de"])
def test_an_accent_used_as_an_apostrophe_is_not_a_misread(language: str, apostrophe: str) -> None:
    contractions = {
        "fr": ["C'est l'eau de l'étang.", "Qu'il s'en aille d'ici, j'ai fini.", "N'y pense plus."],
        "it": ["L'altro giorno c'era un'amica.", "Dov'è l'uscita dell'albergo?"],
        "de": ["Wie geht's dir heute?", "Ich hab's ja gesagt, wenn's regnet."],
    }
    text = srt((lines_of(language) + contractions[language] * 4) * 10).replace("'", apostrophe)
    decoded = decode_subtitle(text.encode("cp1252"), language)
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize("label", ["en", ""])
@pytest.mark.parametrize(
    "marked",
    ["THANK YOU, JOSÉ.", "IT IS 40° OUTSIDE.", "Très bien, he said.", "Déjà vu", "80 kg ± 5"],
)
def test_one_accent_in_a_long_english_film(marked: str, label: str) -> None:
    lines = [line.upper() if marked.isupper() else line for line in ENGLISH] * 60
    text = srt([*lines, marked])
    decoded = decode_subtitle(text.encode("latin-1"), label)
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize(
    ("font", "encoding"),
    [
        ("方正准圆", "gb18030"),
        ("微軟正黑體", "big5"),
        ("맑은 고딕", "cp949"),
        ("メイリオ", "cp932"),
    ],
)
def test_a_font_name_in_another_encoding_does_not_block_the_dialogue(
    tmp_path: Path, font: str, encoding: str
) -> None:
    document = pysubs2.SSAFile()
    document.styles = {f"Style {i}": pysubs2.SSAStyle(fontname=font) for i in range(4)}
    document.events = [
        pysubs2.SSAEvent(start=i * 2000, end=i * 2000 + 1500, text=line)
        for i, line in enumerate(ENGLISH)
    ]
    path = tmp_path / "styled.ass"
    path.write_bytes(document.to_string("ass").encode(encoding))
    assert [line.text for line in load_subtitle_file(path, "en")] == ENGLISH


@pytest.mark.parametrize("cues", [300, 1700, 1800, 1900, 2100])
def test_one_symbol_in_a_plain_english_film_still_opens(cues: int) -> None:
    text = srt([ENGLISH[i % len(ENGLISH)] for i in range(cues)] + ["20°C"])
    decoded = decode_subtitle(text.encode("latin-1"), "en")
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize(
    ("language", "encoding", "extra"),
    [
        ("el", "cp1253", ["Άσε με ήσυχο.", "Έλα, Άννα!"]),
        ("el", "iso8859_7", ["Άσε με ήσυχο.", "Έλα, Άννα!"]),
        ("he", "cp1255", ["וַיֹּאמֶר אֵלָיו לֵךְ", "שָׁלוֹם עָלֵינוּ"]),
        ("hu", "cp1250", ["No…"]),
        ("ro", "cp1250", ["„Da”"]),
    ],
)
def test_a_few_rare_characters_do_not_change_the_reading(
    language: str, encoding: str, extra: list[str]
) -> None:
    for repeats in (1, 40):
        text = srt(lines_of(language) * 60 + extra * repeats)
        decoded = decode_subtitle(text.encode(encoding), language)
        assert decoded is not None
        assert decoded.text == text


@pytest.mark.parametrize(
    ("language", "encoding"),
    [("ru", "cp1251"), ("ru", "koi8_r"), ("ru", "cp866"), ("uk", "cp1251"), ("el", "cp1253")],
)
def test_a_film_in_capitals(language: str, encoding: str) -> None:
    text = srt([line.upper() for line in lines_of(language)] * 40)
    decoded = decode_subtitle(text.encode(encoding), language)
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize("language", ["pl", "cs", "hu", "ro", "tr"])
def test_english_on_the_same_line_does_not_outvote_the_letters(language: str) -> None:
    lines = [f"{line} / {ENGLISH[i % 14]}" for i, line in enumerate(lines_of(language) * 40)]
    text = srt(lines)
    decoded = decode_subtitle(text.encode(DIALOGUE[language][0]), language)
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize("repeats", [1, 200])
@pytest.mark.parametrize(
    "marked",
    ["Zoë", "café", "¶ la la ¶", "£5", "30°", "½", "¡Hola!", "Façade", "Señor", "NOËL", "Ó Briain"],
)
def test_an_english_film_with_one_unusual_word_still_opens(marked: str, repeats: int) -> None:
    lines = ENGLISH * 20
    text = srt([f"{line}\r\n{marked}" for line in lines[:repeats]] + lines)
    decoded = decode_subtitle(text.encode("latin-1"))
    assert decoded is not None
    assert decoded.text == text


def test_typographic_quotes_survive() -> None:
    text = srt([line.replace("'", "’") + " “Yes” – no…" for line in ENGLISH])
    decoded = decode_subtitle(text.encode("cp1252"))
    assert decoded is not None
    assert decoded.text == text


@pytest.mark.parametrize(
    ("language", "encoding"),
    [
        ("pl", "cp852"),
        ("cs", "mac_latin2"),
        ("fr", "cp850"),
        ("fr", "mac_roman"),
        ("de", "cp437"),
        ("ru", "cp855"),
        ("ar", "cp720"),
        ("el", "cp737"),
        ("ko", "johab"),
        ("tr", "cp857"),
    ],
)
def test_an_unsupported_encoding_is_refused(tmp_path: Path, language: str, encoding: str) -> None:
    path = tmp_path / "unsupported.srt"
    path.write_bytes(srt(lines_of(language)).encode(encoding, errors="ignore"))
    with pytest.raises(UnknownEncodingError, match="unsupported.srt"):
        load_subtitle_file(path, language)


def test_random_bytes_are_refused() -> None:
    noise = random.Random(1)
    for alphabet in (range(32, 256), range(161, 255)):
        body = "\n".join(
            "".join(chr(noise.choice(alphabet)) for _ in range(20)) for _ in range(200)
        )
        assert decode_subtitle(body.encode("latin-1")) is None


@pytest.mark.parametrize(
    ("language", "encoding"),
    [
        ("zh", "utf-8"),
        ("zh", "gb18030"),
        ("zht", "big5"),
        ("ja", "cp932"),
        ("ja", "iso2022_jp"),
        ("ru", "cp1251"),
    ],
)
def test_a_few_damaged_bytes_cost_only_their_own_lines(language: str, encoding: str) -> None:
    lines = lines_of(language) * 20
    blocks = srt(lines).encode(encoding).split(b"\r\n\r\n")
    damaged = {40, 200}
    for index in damaged:
        # Meaningless in cp1251 and ISO-2022-JP, and the lost first half of a character elsewhere.
        blocks[index] += b"\x98"

    decoded = decode_subtitle(b"\r\n\r\n".join(blocks))

    assert decoded is not None
    for index, (block, line) in enumerate(zip_longest(decoded.text.split("\r\n\r\n")[:-1], lines)):
        assert block.split("\r\n")[2] == line + ("\ufffd" if index in damaged else "")


@pytest.mark.parametrize("credit", ["感谢观看", "ترجمة", "Конец"])
def test_an_unclear_credit_does_not_cost_an_english_film(credit: str) -> None:
    encoding = {"感": "gb18030", "ت": "cp1256", "К": "cp1251"}[credit[0]]
    film = srt([*ENGLISH * 60, credit])
    decoded = decode_subtitle(film.encode(encoding))
    assert decoded is not None
    assert decoded.text.replace("\ufffd", "") == film.replace(credit, "")
    assert decode_subtitle(srt([*ENGLISH, credit]).encode(encoding)) is None


@pytest.mark.parametrize("suffix", ["srt", "vtt", "ass"])
@pytest.mark.parametrize(("language", "encoding"), CASES)
def test_every_format_is_read_with_its_markup(
    tmp_path: Path, language: str, encoding: str, suffix: str
) -> None:
    lines = [f"{line}\n{other}" for line, other in zip(lines_of(language), ENGLISH, strict=False)]
    document = pysubs2.SSAFile()
    document.events = [
        pysubs2.SSAEvent(
            start=i * 2000,
            end=i * 2000 + 1500,
            text=("{\\an8\\i1}" if suffix == "ass" else "") + line.replace("\n", "\\N"),
        )
        for i, line in enumerate(lines)
    ]
    path = tmp_path / f"styled.{suffix}"
    path.write_bytes(encoded(document.to_string(suffix), encoding))
    assert [line.text for line in load_subtitle_file(path, language)] == lines


def _gb18030(lines: list[str]) -> bytes:
    return srt(lines).encode("gb18030")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["subtitle_pair", "auto_candidates", "ocr_fallback"])
async def test_every_way_to_prepare_a_session_reads_old_files(tmp_path, mocker, mode) -> None:
    controller, _, download = _pair_controller(tmp_path, mocker)
    controller._state.selected_feature_id = "match-1"
    source, target = lines_of("zh"), lines_of("ru")
    (tmp_path / "source.srt").write_bytes(_gb18030(source))
    (tmp_path / "target.srt").write_bytes(srt(target).encode("cp1251"))
    if mode == "ocr_fallback":
        download.side_effect = [tmp_path / "target.srt"]

    await controller.prepare_session(
        mode=mode, feature_id="match-1", source_file_id="result-1", target_file_id="result-2"
    )

    runtime = controller._prepared_runtime
    assert runtime is not None
    assert [line.text for line in runtime.target_lines] == target
    for candidate in runtime.source_candidates:
        assert [line.text for line in candidate.pair.source_lines] == source


def _auto_controller(tmp_path: Path, mocker, readable: list[bool]):
    controller, _, download = _pair_controller(tmp_path, mocker)
    catalog = controller._search_catalog
    assert catalog is not None
    first, target = catalog.results
    paths = []
    sources = []
    for number, good in enumerate(readable):
        path = tmp_path / f"candidate-{number}.srt"
        lines = lines_of("zht") if good else lines_of("ru")
        path.write_bytes(srt(lines).encode("big5" if good else "cp855"))
        paths.append(path)
        sources.append(replace(first, result_id=f"source-{number}", file_name=path.name))
    controller._search_catalog = replace(catalog, results=[*sources, target])
    download.side_effect = [*paths, tmp_path / "target.srt"]
    return controller


@pytest.mark.asyncio
@pytest.mark.parametrize("readable", [[False, True], [True, False], [False, True, False]])
async def test_an_unreadable_candidate_does_not_cost_the_readable_ones(
    tmp_path, mocker, readable
) -> None:
    controller = _auto_controller(tmp_path, mocker, readable)

    session = await controller.prepare_session(mode="auto_candidates", feature_id="match-1")

    assert session["source_candidate_count"] == 1
    runtime = controller._prepared_runtime
    assert runtime is not None
    (candidate,) = runtime.source_candidates
    assert [line.text for line in candidate.pair.source_lines] == lines_of("zht")


@pytest.mark.asyncio
async def test_automatic_preparation_names_the_file_when_none_is_readable(tmp_path, mocker) -> None:
    controller = _auto_controller(tmp_path, mocker, [False, False])
    with pytest.raises(UnknownEncodingError, match="candidate-1.srt"):
        await controller.prepare_session(mode="auto_candidates", feature_id="match-1")
    assert controller.state_snapshot()["status"] == "error"


@pytest.mark.asyncio
async def test_editing_one_track_keeps_an_old_encoding_in_the_other(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("meocosub2.overlay.controller.engine.ensure_ready", AsyncMock())
    controller = editor_server(tmp_path).controller
    source = srt(lines_of("zh")).encode("gb18030")
    (tmp_path / "source.srt").write_bytes(source)

    await controller.save_subtitle_edits(request_for(controller, target=TARGET))

    runtime = controller._prepared_runtime
    assert runtime is not None
    (candidate,) = runtime.source_candidates
    assert [line.text for line in candidate.pair.source_lines] == lines_of("zh")
    assert (tmp_path / "source.srt").read_bytes() == source
    await controller.shutdown()

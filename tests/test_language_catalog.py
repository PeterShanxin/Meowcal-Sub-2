from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image

from meocosub2 import capture, engine, native_ocr
from meocosub2 import language_catalog as registry
from meocosub2.config import AppConfig, config_from_payload, load_config
from meocosub2.core_client import CoreTimeoutError
from meocosub2.errors import TranslationError
from meocosub2.languages import languages_payload, subtitle_code
from meocosub2.output_validation import is_usable_translation
from meocosub2.overlay.server import OverlayServer
from meocosub2.prompts import build_prompt
from meocosub2.translator import TranslationClient
from tests.conftest import TEST_TOKEN, studio_client


def test_every_released_alias_resolves_without_case_sensitive_matching(core_languages):
    for entry in core_languages:
        for spelling in (entry.tag, *entry.aliases):
            assert subtitle_code(spelling.swapcase()) == entry.code


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        ("zh", "zht", ("zh", "zht", "zh-CN")),
        ("ZH-Hant-TW", "en-GB", ("zht", "en", "zh-TW")),
        ("x-source", "x-target", ("x-source", "x-target", "nb-NO")),
        ("it", "x-target", ("it", "x-target", "nb-NO")),
    ],
)
def test_stored_pair_and_custom_reader_survive_loading(tmp_path, source, target, expected):
    path = tmp_path / "config.toml"
    original = f'[languages]\nsource = "{source}"\ntarget = "{target}"\n[capture]\nocr_language = "nb-NO"\n'.encode()
    path.write_bytes(original)
    cfg = load_config(path)
    assert (cfg.source_language, cfg.target_language, cfg.ocr_language) == expected
    assert path.read_bytes() == original
    assert config_from_payload({"ui": {"language": "en"}}, cfg).ocr_language == expected[2]


async def test_switch_from_english_uses_the_admitted_windows_reader(core_languages, monkeypatch):
    readers = [{"kind": "windows", "tag": "ms-MY", "evidence": "admitted"}]
    languages = tuple(
        registry.Language.model_validate({**e.model_dump(by_alias=True), "readers": readers})
        if e.tag == "id"
        else e
        for e in core_languages
    )
    monkeypatch.setattr(registry, "_catalog", registry.LanguageCatalog(languages))
    cfg = config_from_payload(
        {"languages": {"source": "id"}, "capture": {"ocrLanguage": "en-US"}}, AppConfig()
    )
    assert cfg.ocr_language == "ms-MY"
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["en-US", "id"])
    assert not capture.resolve_ocr_language(cfg.ocr_source, "auto").available
    recognize = AsyncMock(return_value="Ada subtitle")
    monkeypatch.setattr(native_ocr, "recognize", recognize)
    assert await capture.ocr_image(Image.new("RGB", (32, 16)), cfg.ocr_source, engine="auto") == ""
    recognize.assert_not_awaited()
    payload = languages_payload({"id", "en-US"})
    assert next(o["ocrLanguage"] for o in payload["sources"] if o["code"] == "id") == "ms-MY"
    assert not next(o["installed"] for o in payload["ocr"] if o["tag"] == "id")
    assert next(o["installed"] for o in languages_payload({"MS-MY"})["ocr"] if o["tag"] == "id")

    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ms-MY"])
    await capture.ocr_image(Image.new("RGB", (32, 16)), cfg.ocr_source, engine="auto")
    assert recognize.await_count > 0
    assert all(call.args[1] == "ms-MY" for call in recognize.await_args_list)


def test_unproven_reader_and_pack_metadata_do_not_make_an_ocr_source(monkeypatch):
    client = Mock()
    client.request_sync.return_value = {
        "languages": [
            {
                "tag": "id",
                "englishName": "Indonesian",
                "script": "Latn",
                "translation": True,
                "promptName": {"en": "Indonesian", "zh": "印尼语"},
                "readers": [{"kind": "windows", "tag": "id-ID", "evidence": "candidate"}],
            },
            {
                "tag": "en",
                "englishName": "English",
                "script": "Latn",
                "translation": False,
                "promptName": {"en": "English", "zh": "英语"},
                "readers": [{"kind": "embedded", "id": "ppOcrV6", "evidence": "admitted"}],
            },
        ],
        "packs": [{"id": "trial", "tags": ["id"], "installed": True}],
    }
    monkeypatch.setattr(registry, "_catalog", registry.read_catalog(client))
    payload = languages_payload({"id-ID"})
    assert [option["tag"] for option in payload["targets"]] == ["id"]
    assert [option["tag"] for option in payload["sources"]] == ["en"]
    with pytest.raises(ValueError, match="No subtitle reader"):
        config_from_payload({"languages": {"source": "id"}}, AppConfig())


async def test_indonesian_target_from_studio_config_to_model_reply(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    server = OverlayServer(AppConfig(), path, access_token=TEST_TOKEN)
    monkeypatch.setattr("meocosub2.overlay.server.available_ocr_languages", lambda: ["en-US"])
    with studio_client(server) as studio:
        choices = studio.get("/api/languages").json()
        option = next(o for o in choices["targets"] if o["label"] == "Indonesian")
        assert all(o["code"] != option["code"] for o in choices["sources"])
        assert choices["customSourceTargetEnabled"]
        response = studio.put("/api/config", json={"languages": {"target": option["code"]}})
        assert response.json()["capture"]["ocrLanguage"] == "en-US"
    cfg = load_config(path)
    complete = AsyncMock(return_value={"choices": [{"message": {"content": "Selamat pagi."}}]})
    monkeypatch.setattr(engine, "complete", complete)
    answer = await TranslationClient(5).translate(
        "Good morning.", cfg.source_language, cfg.target_language
    )
    assert answer == "Selamat pagi."
    assert "into Indonesian," in complete.await_args.args[0]["messages"][0]["content"]
    assert "翻译为印尼语" in build_prompt("你好", "zh-CN", cfg.target_language)


def test_unavailable_catalog_keeps_the_studio_and_saved_pair_available(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "_catalog", None)
    resolve = Mock(side_effect=OSError("missing"))
    monkeypatch.setattr(registry, "resolve_core_executable", resolve)
    monkeypatch.setattr("meocosub2.overlay.server.available_ocr_languages", lambda: [])
    path = tmp_path / "config.toml"
    original = b'[languages]\nsource="zht"\ntarget="x-local"\n[capture]\nocr_language="zh-TW"\n'
    path.write_bytes(original)
    with studio_client(OverlayServer(load_config(path), path, access_token=TEST_TOKEN)) as client:
        assert client.get("/api/config").json()["languages"] == {
            "source": "zht",
            "target": "x-local",
        }
        assert client.get("/api/languages").json() == {
            "sources": [],
            "targets": [],
            "ocr": [],
            "customSourceTargetEnabled": True,
        }
    with pytest.raises(TranslationError, match="Language choices are unavailable"):
        build_prompt("Hello", "en", "zht")
    resolve.assert_called_once()
    assert path.read_bytes() == original


def test_languages_are_kept_when_core_takes_eight_seconds_to_answer(monkeypatch, core_languages):
    class SlowCore:
        def __init__(self, _executable):
            pass

        def request_sync(self, method, params, *, timeout_s):
            if timeout_s <= 8:
                raise CoreTimeoutError("CLIENT_TIMEOUT", f"Core {method} timed out")
            return {"languages": [entry.model_dump(by_alias=True) for entry in core_languages]}

        def close_sync(self):
            pass

    monkeypatch.setattr(registry, "_catalog", None)
    monkeypatch.setattr(registry, "resolve_core_executable", Mock())
    monkeypatch.setattr(registry, "CoreClient", SlowCore)
    assert registry.language_catalog().languages == core_languages


@pytest.mark.parametrize(
    ("code", "answer"),
    [
        ("ru", "Доброе утро"),
        ("ar", "صباح الخير"),
        ("he", "בוקר טוב לכולם"),
        ("th", "สวัสดีตอนเช้า"),
        ("hi", "आपका स्वागत है"),
        ("bn", "সুপ্রভাত সবাইকে"),
        ("gu", "તમારું સ્વાગત છે"),
        ("ta", "காலை வணக்கம்"),
        ("te", "శుభోదయం అందరికీ"),
        ("km", "អរុណសួស្តី"),
        ("my", "မင်္ဂလာနံနက်ခင်းပါ"),
        ("bo", "ཁྱེད་རང་སྐུ་གཟུགས་བདེ་པོ་ཡིན་པས།"),
        ("yue", "今日天氣真係好好"),
    ],
)
def test_target_script_keeps_native_text_and_rejects_plain_english(code, answer):
    assert is_usable_translation("Good morning everyone", answer, code)
    assert not is_usable_translation("Good morning", "Good morning", code)
    assert is_usable_translation("OK", "OK", code)
    assert is_usable_translation("Ariadne", "Ariadne", code)


def test_indonesian_rejects_a_chinese_echo_and_keeps_accented_latin():
    assert not is_usable_translation("早上天气很好", "早上天气很好", "id")
    assert is_usable_translation("Hello", "Halo, José!", "id")
    assert is_usable_translation("Morning", "李 明 — déjà été", "fr")


def test_mongolian_and_kazakh_are_held_back_as_targets_but_a_stored_choice_loads(
    core_languages, monkeypatch
):
    russian = next(e for e in core_languages if e.tag == "ru").model_dump(by_alias=True)
    held = tuple(
        registry.Language.model_validate(
            {**russian, "tag": tag, "aliases": (), "englishName": name, "readers": ()}
        )
        for tag, name in (("mn", "Mongolian"), ("kk", "Kazakh"))
    )
    monkeypatch.setattr(registry, "_catalog", registry.LanguageCatalog(core_languages + held))
    offered = {o["tag"] for o in languages_payload(set())["targets"]}
    assert offered == {e.tag for e in core_languages if e.translation}
    cfg = config_from_payload({"languages": {"target": "mn"}}, AppConfig())
    assert cfg.target_language == "mn"

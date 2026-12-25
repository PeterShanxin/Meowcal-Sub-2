import json
import logging

import pytest

from meocosub2 import engine
from meocosub2.errors import TranslationError
from meocosub2.output_validation import is_usable_translation, looks_like_a_loop
from meocosub2.translator import (
    TranslationClient,
    drop_restated_context,
    echoable_targets,
    echoes_context,
    is_untranslatable,
    sanitize_output,
)


def test_sanitize_output_removes_labels_and_quotes() -> None:
    assert sanitize_output('Translation: "你好"') == "你好"
    assert sanitize_output("译文：你好") == "你好"
    assert sanitize_output("Note: this is an explanation") == ""


def test_sanitize_output_joins_wrapped_lines_into_one_subtitle() -> None:
    assert sanitize_output("I don't know\nwhat to say.") == "I don't know what to say."


def test_sanitize_output_keeps_a_subtitle_that_starts_with_here() -> None:
    assert sanitize_output("Here we go.") == "Here we go."
    assert sanitize_output('Here is the translation: "Let\'s go."') == "Let's go."
    assert sanitize_output("Note what she said.") == "Note what she said."


@pytest.mark.parametrize("text", ["", "  ", "-", "1", "//"])
def test_untranslatable_reads_are_rejected(text: str) -> None:
    assert is_untranslatable(text)


@pytest.mark.parametrize("text", ["OK", "好的", "No."])
def test_short_real_subtitles_are_translatable(text: str) -> None:
    assert not is_untranslatable(text)


def _client(monkeypatch, handler) -> TranslationClient:
    async def complete(request, _timeout_s):
        return handler(request)

    monkeypatch.setattr(engine, "complete", complete)
    return TranslationClient(5.0)


@pytest.mark.asyncio
async def test_translate_posts_the_prompt_and_returns_the_cleaned_reply(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def handler(request: dict) -> dict:
        seen["body"] = request
        return {"choices": [{"message": {"content": 'Translation: "你好"'}}]}

    client = _client(monkeypatch, handler)
    assert await client.translate("Hello", "en", "zh") == "你好"
    assert "将以下文本翻译为" in json.dumps(seen["body"], ensure_ascii=False)
    assert seen["body"]["max_tokens"] == 150
    assert seen["body"]["temperature"] == 0.3
    await client.close()


@pytest.mark.asyncio
async def test_translate_skips_the_engine_for_ocr_noise(monkeypatch) -> None:
    def handler(request: dict) -> dict:  # pragma: no cover - must not run
        raise AssertionError("noise should never reach the engine")

    client = _client(monkeypatch, handler)
    assert await client.translate("//", "en", "zh") == ""
    await client.close()


@pytest.mark.asyncio
async def test_verified_file_cues_keep_symbols_and_translate_single_letters(monkeypatch):
    calls = []

    def answer(request):
        calls.append(request)
        return {"choices": [{"message": {"content": "我"}}]}

    client = _client(monkeypatch, answer)
    for symbol in ["42", "♪", "…"]:
        assert await client.translate(symbol, "en", "zh", pairs=[]) == symbol
    assert await client.translate("I", "en", "zh") == ""
    assert await client.translate("I", "en", "zh", pairs=[]) == "我"
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_translate_reports_an_unreachable_engine(monkeypatch) -> None:
    def handler(request: dict) -> dict:
        raise engine.EngineStartError("connection refused")

    client = _client(monkeypatch, handler)
    with pytest.raises(TranslationError):
        await client.translate("Hello", "en", "zh")
    await client.close()


def test_a_translation_of_the_line_is_usable() -> None:
    assert is_usable_translation("请给我们五分钟", "Please give us five minutes.", "en")
    assert is_usable_translation("Hello there", "你好", "zh")
    assert is_usable_translation("好的", "OK", "en")


def test_output_that_swallowed_the_context_is_refused() -> None:
    assert not is_usable_translation(
        "请给我们五分钟",
        "Why do dreamers even participate at all? Please give us five minutes. "
        "Five minutes? We talked for at least an hour.",
        "en",
    )


@pytest.mark.parametrize(
    ("source", "answer", "target"),
    [
        ("你为什么不早说？", "Kenapa kamu tidak bilang dari tadi?", "id"),
        ("公司决定裁员了。", "Perusahaan sudah memutuskan untuk melakukan PHK.", "id"),
        ("你为什么不早说？", "Почему ты не сказал мне об этом раньше?", "ru"),
        ("别来这里。", "ฉันบอกคุณแล้วไม่ใช่เหรอว่าอย่ามาที่นี่อีก", "th"),
        ("Help me.", "தயவுசெய்து எனக்கு உதவி செய்யுங்கள்.", "ta"),
    ],
)
def test_an_ordinary_answer_longer_than_a_short_line_is_usable(source, answer, target) -> None:
    assert len(answer) > max(len(source) * 4, 32)
    assert is_usable_translation(source, answer, target)


@pytest.mark.parametrize(
    ("source", "target", "limit"),
    [
        ("你好", "id", 48),
        ("你为什么不早说？", "id", 64),
        ("你好", "fr", 32),
        ("你好", "ja", 32),
        ("你好", "th", 64),
        ("Hello", "th", 48),
        ("Hello", "id", 32),
        ("你好", "en-US", 64),
    ],
)
def test_the_length_limit_depends_on_both_languages(source, target, limit) -> None:
    letter = {"ja": "あ", "th": "ก"}.get(target, "a")
    assert is_usable_translation(source, "1" + letter * (limit - 1), target)
    assert not is_usable_translation(source, "1" + letter * limit, target)


def test_a_repetition_loop_is_refused() -> None:
    assert not is_usable_translation("Hello", "no no no no no no no no no", "zh")
    assert looks_like_a_loop("go go go go and then go go go go")


def test_ordinary_output_is_not_a_loop() -> None:
    assert not looks_like_a_loop("I don't know what to say about any of this.")


def test_empty_output_is_refused() -> None:
    assert not is_usable_translation("Hello", "", "zh")


@pytest.mark.asyncio
async def test_unusable_output_is_not_shown(monkeypatch) -> None:
    def handler(request: dict) -> dict:
        return {"choices": [{"message": {"content": "x " * 400}}]}

    client = _client(monkeypatch, handler)
    assert await client.translate("请给我们五分钟", "zh", "en") == ""
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", ["", "Here is the translation:"])
async def test_discarded_output_debug_log_distinguishes_raw_from_cleaned(
    monkeypatch, caplog, raw: str
) -> None:
    def handler(request: dict) -> dict:
        return {"choices": [{"message": {"content": raw}}]}

    client = _client(monkeypatch, handler)
    with caplog.at_level(logging.DEBUG, logger="meocosub2.translator"):
        assert await client.translate("我们走吧", "zh", "en") == ""
    assert f"raw_len={len(raw)}" in caplog.text
    assert "cleaned=''" in caplog.text
    await client.close()


@pytest.mark.asyncio
async def test_discarded_output_debug_log_bounds_private_dialogue(monkeypatch, caplog) -> None:
    raw = "a" * 80 + "private text" + "b" * 200

    def handler(request: dict) -> dict:
        return {"choices": [{"message": {"content": raw}}]}

    client = _client(monkeypatch, handler)
    with caplog.at_level(logging.DEBUG, logger="meocosub2.translator"):
        assert await client.translate("我们走吧", "zh", "en") == ""
    assert f"raw_len={len(raw)}" in caplog.text
    assert "private text" not in caplog.text
    await client.close()


def test_a_sentence_the_model_said_twice_is_refused() -> None:
    assert not is_usable_translation(
        "人类只使用了大脑的一小部分",
        "Yes, humans use only a small part of their brains. "
        "Yes, humans use only a small part of their brains.",
        "en",
    )


@pytest.mark.parametrize(
    ("source", "answer", "target"),
    [
        ("Hurry up! Hurry up!", "เร็วเข้า! เร็วเข้า!", "th"),
        ("Hurry.", "சீக்கிரம், சீக்கிரம்!", "ta"),
        ("Thank you, thank you!", "धन्यवाद, धन्यवाद!", "hi"),
        ("I don't know. I don't know.", "मुझे नहीं पता। मुझे नहीं पता।", "hi"),
        ("我不知道。我不知道。", "I don't know. I don't know.", "en"),
        ("来来来！", "Come on, come on, come on!", "en"),
        ("哈哈哈哈哈哈哈", "Ha ha ha ha ha ha", "en"),
        ("谢谢，谢谢啊，谢谢您。", "Thank you, thank you, thank you.", "en"),
    ],
)
def test_a_repeat_in_the_dialogue_is_usable(source, answer, target) -> None:
    assert is_usable_translation(source, answer, target)


@pytest.mark.parametrize(
    ("source", "answer", "target"),
    [
        ("I told you not to come here.", "ฉันบอกแล้วว่าอย่ามาที่นี่ ฉันบอกแล้วว่าอย่ามาที่นี่", "th"),
        ("Help", "ช่วยด้วย ช่วยด้วย ช่วยด้วย ช่วยด้วย ช่วยด้วย", "th"),
        ("I will wait", "நான் காத்திருப்பேன் நான் காத்திருப்பேன் நான் காத்திருப்பேன்", "ta"),
        ("谢谢", "Thank you very much. Thank you very much.", "en"),
    ],
)
def test_a_sentence_only_the_model_repeats_is_refused(source, answer, target) -> None:
    assert not is_usable_translation(source, answer, target)


def test_chinese_returned_for_an_english_target_is_refused() -> None:
    assert not is_usable_translation("真正的灵感 对吧", "真正的灵感，对吧？", "en")


def test_english_returned_for_a_chinese_target_is_refused() -> None:
    assert not is_usable_translation("Hello there", "Hello there", "zh")


def test_a_name_the_model_left_alone_is_accepted() -> None:
    assert is_usable_translation("Ariadne", "Ariadne", "zh")
    assert is_usable_translation("SAITO", "SAITO", "zh")


def test_a_short_latin_answer_is_not_judged_by_script() -> None:
    assert is_usable_translation("好的", "OK", "en")
    assert is_usable_translation("是", "Yes", "zh")


def test_an_english_answer_with_a_quoted_chinese_name_is_kept() -> None:
    assert is_usable_translation("他叫做小明", "His name is 小明, and he lives nearby.", "en")


def test_leading_sentences_that_restate_the_context_are_dropped() -> None:
    context = [
        "I understand; it's like I'm trying to uncover something within it.",
        "Isn't that the real inspiration, right?",
    ]
    answer = (
        "I understand; it's as if I'm trying to uncover something within it. "
        "Isn't that the real inspiration, right? "
        "Yes, we will continue to do so in our dreams."
    )
    assert drop_restated_context(answer, context) == "Yes, we will continue to do so in our dreams."


def test_a_fresh_translation_is_left_alone() -> None:
    context = ["Please give us five minutes."]
    assert drop_restated_context("Five minutes? We talked for an hour.", context) == (
        "Five minutes? We talked for an hour."
    )


def test_an_answer_that_is_only_restatement_is_dropped() -> None:
    context = ["Please give us five minutes.", "Five minutes?"]
    answer = "Please give us five minutes. Five minutes?"
    assert drop_restated_context(answer, context) == ""


def test_nothing_is_dropped_without_context() -> None:
    assert drop_restated_context("One. Two.", []) == "One. Two."


def test_trailing_sentences_that_restate_the_context_are_dropped() -> None:
    context = [
        "In our dreams, we will continue to do this.",
        "Also, design and create your own world.",
    ]
    answer = (
        "Everything happens naturally; we don't even realize it. "
        "In our dreams, we will continue to do this. "
        "Also, design and create your own world."
    )
    assert (
        drop_restated_context(answer, context)
        == "Everything happens naturally; we don't even realize it."
    )


@pytest.mark.parametrize("text", ["好", "是", "ハ"])
def test_a_single_cjk_character_is_a_whole_word(text: str) -> None:
    assert not is_untranslatable(text)


@pytest.mark.parametrize("text", ["ดี!", "வா!", "ने"])
def test_a_letter_with_its_vowel_sign_is_a_whole_word(text: str) -> None:
    assert not is_untranslatable(text)


@pytest.mark.parametrize("text", ["ก", "ี่", "ा ा"])
def test_a_bare_letter_or_stray_vowel_signs_are_noise(text: str) -> None:
    assert is_untranslatable(text)


@pytest.mark.parametrize("text", ["a", "1", "-"])
def test_a_single_latin_glyph_is_still_noise(text: str) -> None:
    assert is_untranslatable(text)


def test_a_verbatim_context_line_is_an_echo() -> None:
    context = ["Damn it, I almost parked."]
    assert echoes_context("Damn it, I almost parked.", context)


def test_a_short_context_line_does_not_condemn_a_longer_answer() -> None:
    # Every word of "Wait." appears in the answer, which a set comparison scores
    # as a perfect echo; the answer is a translation all the same.
    assert not echoes_context("Wait, let me see what happens here.", ["Wait."])


@pytest.mark.asyncio
async def test_an_echoed_answer_is_asked_again_without_the_context(monkeypatch) -> None:
    prompts: list[str] = []

    def handler(request: dict) -> dict:
        prompts.append(json.dumps(request, ensure_ascii=False))
        reply = "Wait a moment." if len(prompts) == 1 else "Look at this."
        return {"choices": [{"message": {"content": reply}}]}

    client = _client(monkeypatch, handler)
    assert await client.translate("你看这个", "zh", "en", ["Wait a moment."]) == "Look at this."
    assert len(prompts) == 2
    assert "Wait a moment." in prompts[0]
    assert "Wait a moment." not in prompts[1]
    await client.close()


@pytest.mark.asyncio
async def test_an_answer_that_echoes_twice_is_still_refused(monkeypatch) -> None:
    def handler(request: dict) -> dict:
        return {"choices": [{"message": {"content": "Wait a moment."}}]}

    client = _client(monkeypatch, handler)
    assert await client.translate("你看这个", "zh", "en", ["Wait a moment."]) == ""
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        # Measured with HY-MT1.5 on misread lines: all the context, joined or as rows.
        "Wait a moment. Did you hear that? They will be back soon.",
        "Wait a moment.  \nDid you hear that?  \nThey will be back soon.",
        "",
    ],
)
async def test_an_answer_with_nothing_new_is_asked_again_without_the_context(
    monkeypatch, reply
) -> None:
    context = ["Wait a moment.", "Did you hear that?", "They will be back soon."]
    prompts: list[str] = []

    def handler(request: dict) -> dict:
        prompts.append(json.dumps(request, ensure_ascii=False))
        content = reply if len(prompts) == 1 else "Close the door, it is cold outside."
        return {"choices": [{"message": {"content": content}}]}

    client = _client(monkeypatch, handler)
    answer = await client.translate("申0关上，外面太冷土", "zh", "en", context)
    assert answer == "Close the door, it is cold outside."
    assert len(prompts) == 2
    assert not any(line in prompts[1] for line in context)
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(("context", "calls"), [([], 1), (["Wait a moment."], 2)])
async def test_an_unusable_answer_is_asked_again_once_at_most(monkeypatch, context, calls) -> None:
    prompts: list[str] = []

    def handler(request: dict) -> dict:
        prompts.append(json.dumps(request, ensure_ascii=False))
        return {"choices": [{"message": {"content": "申0关上，外面太冷土"}}]}

    client = _client(monkeypatch, handler)
    assert await client.translate("申0关上，外面太冷土", "zh", "en", context) == ""
    assert len(prompts) == calls
    await client.close()


def test_a_pair_answering_this_very_line_is_not_held_against_the_answer() -> None:
    """Dialogue repeats, and the repeat's honest answer is the neighbour's answer."""
    pairs = [("好的", "Okay."), ("你看这个", "Look at this.")]
    assert echoable_targets("好的", pairs) == ["Look at this."]


def test_pairs_about_other_lines_all_stay_in_the_echo_check() -> None:
    pairs = [("好的", "Okay."), ("你看这个", "Look at this.")]
    assert echoable_targets("我们走吧", pairs) == ["Okay.", "Look at this."]


@pytest.mark.asyncio
async def test_a_gap_translated_the_same_as_its_neighbour_is_still_filled(monkeypatch) -> None:
    """The old check dropped it twice over and left the cue unanswered for good.

    Asked for a line whose neighbour says the same thing, the model answers the
    neighbour's answer because that is the right one. Read as an echo it was
    retried without context, given the same answer again, and discarded.
    """
    asked: list[str] = []

    def handler(request: dict) -> dict:
        asked.append(json.dumps(request, ensure_ascii=False))
        return {"choices": [{"message": {"content": "Okay."}}]}

    client = _client(monkeypatch, handler)
    filled = await client.translate("好的", "zh", "en", pairs=[("好的", "Okay.")])
    assert filled == "Okay."
    # Answered first time: no retry, because nothing looked like an echo.
    assert len(asked) == 1
    await client.close()

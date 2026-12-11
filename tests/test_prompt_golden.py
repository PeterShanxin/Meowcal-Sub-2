import pytest

from meocosub2.prompts import build_paired_prompt, build_prompt

RELEASED_LABELS = {
    "en": ("English", "英语"),
    "zh": ("Chinese (Simplified)", "中文"),
    "zht": ("Chinese (Traditional)", "繁体中文"),
    "ja": ("Japanese", "日语"),
    "ko": ("Korean", "韩语"),
    "es": ("Spanish", "西班牙语"),
    "fr": ("French", "法语"),
    "de": ("German", "德语"),
}


@pytest.mark.parametrize("source", RELEASED_LABELS)
@pytest.mark.parametrize("target", RELEASED_LABELS)
def test_released_prompt_bytes(source, target):
    english, chinese = RELEASED_LABELS[target]
    if source in {"zh", "zht"} or target in {"zh", "zht"}:
        expected = (
            f"将以下文本翻译为{chinese}，注意只需要输出翻译后的结果，不要额外解释：\n\nLine.",
            f"Earlier.\n参考上面的信息，把下面的文本翻译成{chinese}，"
            "注意不需要翻译上文，也不要额外解释：\nLine.",
            f"这部片子已有的译文：\nOne => 一\n按同样的风格和用词，把下面这句翻译成{chinese}，只输出译文：\nLine.",
        )
    else:
        expected = (
            f"Translate the following segment into {english}, without additional explanation.\n\nLine.",
            f"Earlier.\nBased on the information above, translate the text below into {english}. "
            "Do not translate the context or add explanations:\nLine.",
            f"This subtitle file already renders these lines:\nOne => 一\nTranslate the line below into {english} "
            "in the same style and wording. Output only the translation:\nLine.",
        )
    actual = (
        build_prompt("Line.", source, target),
        build_prompt("Line.", source, target, ["Earlier."]),
        build_paired_prompt("Line.", source, target, [("One", "一")]),
    )
    assert [s.encode("utf-8") for s in actual] == [s.encode("utf-8") for s in expected]

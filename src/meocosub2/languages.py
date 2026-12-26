"""Sub 2 language choices, stored codes and subtitle search policy."""

from __future__ import annotations

from meocosub2.language_catalog import language_catalog

_CHINESE_FAMILY = {"zh", "zht"}

# The pinned model answers these in another script than the catalog's Cyrillic
# (Myanmar or traditional Mongolian; Arabic-script Kazakh or Russian), so every
# answer would be refused. Meowcal Sub holds the same two back; see
# PeterShanxin/Meowcal-Sub#504. A stored choice still loads and is shown by its code.
HELD_BACK_TARGETS = frozenset({"mn", "kk"})


def subtitle_code(code: str) -> str:
    if not code:
        return "en"
    entry = language_catalog().find(code)
    return entry.code if entry else code.strip().lower()


def is_target(code: str) -> bool:
    entry = language_catalog().find(code)
    return entry is not None and entry.translation and entry.tag not in HELD_BACK_TARGETS


def normalize_ocr_language(code: str) -> str:
    entry = language_catalog().find(code)
    return (entry.windows_tag if entry else None) or code.strip()


def is_chinese_family(code: str) -> bool:
    return subtitle_code(code).startswith("zh")


def expand_search_languages(source_language: str, target_language: str) -> str:
    codes = {subtitle_code(code) for code in (source_language, target_language) if code}
    if any(is_chinese_family(code) for code in codes):
        codes.update(_CHINESE_FAMILY)
    return ",".join(sorted(codes))


def derive_ocr_language(source_language: str, existing_ocr_language: str = "") -> str:
    entry = language_catalog().find(source_language)
    if entry and entry.source:
        return entry.windows_tag or entry.tag
    return existing_ocr_language.strip() or source_language.strip()


def selected_ocr_language(
    source: str, previous_source: str, previous_reader: str, explicit: object
) -> str:
    changed = source != subtitle_code(previous_source)
    entry = language_catalog().find(source)
    if changed and entry and not entry.source:
        raise ValueError(f"No subtitle reader is available for {entry.english_name}.")
    reader = explicit if isinstance(explicit, str) else ("" if changed else previous_reader)
    return derive_ocr_language(source, reader)


def source_result_matches_requested_language(requested_language: str, result_language: str) -> bool:
    if not result_language:
        # A file whose site names no language could be in any of them.
        return False
    requested = subtitle_code(requested_language)
    result = subtitle_code(result_language)
    return requested == result or (is_chinese_family(requested) and is_chinese_family(result))


def source_language_mode(requested_language: str, resolved_language: str) -> str:
    requested = subtitle_code(requested_language)
    resolved = subtitle_code(resolved_language)
    if requested != resolved and is_chinese_family(requested) and is_chinese_family(resolved):
        return "family_fallback"
    return "exact"


def windows_pack_candidates(tag: str) -> tuple[str, ...]:
    return {
        "zh-CN": ("zh-CN", "zh-Hans-CN"),
        "zh-TW": ("zh-TW", "zh-Hant", "zh-Hant-TW"),
        "en-US": ("en-US", "en-GB"),
    }.get(tag, (tag,))


def languages_payload(installed_ocr_languages: set[str]) -> dict[str, object]:
    installed = {tag.casefold() for tag in installed_ocr_languages}
    sources, targets, ocr = [], [], []
    for entry in language_catalog().languages:
        option = {
            "code": entry.code,
            "tag": entry.tag,
            "label": entry.english_name,
            "aliases": entry.aliases,
        }
        if is_target(entry.tag):
            targets.append(option)
        if entry.source:
            sources.append({**option, "ocrLanguage": entry.windows_tag or entry.tag})
        if entry.windows_tag:
            ocr.append(
                {
                    **option,
                    "code": entry.windows_tag,
                    "installed": any(
                        tag.casefold() in installed
                        for tag in windows_pack_candidates(entry.windows_tag)
                    ),
                }
            )
    return {"sources": sources, "targets": targets, "ocr": ocr, "customSourceTargetEnabled": True}

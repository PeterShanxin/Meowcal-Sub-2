"""What a subtitle search depends on, and what it says when a source was left out."""

from __future__ import annotations

from meocosub2.config import AppConfig
from meocosub2.languages import is_chinese_family
from meocosub2.models import SearchRequest


def languages_changed(previous: AppConfig, current: AppConfig) -> bool:
    return (previous.source_language, previous.target_language) != (
        current.source_language,
        current.target_language,
    )


def sources_changed(previous: AppConfig, current: AppConfig) -> bool:
    """Whether other titles could be found now."""
    return (
        previous.opensubtitles_enabled,
        previous.opensubtitles_api_key,
        previous.subdl_enabled,
        previous.subdl_api_key,
        previous.assrt_enabled,
        previous.assrt_token,
        previous.tmdb_api_key,
        previous.tmdb_merge_enabled,
    ) != (
        current.opensubtitles_enabled,
        current.opensubtitles_api_key,
        current.subdl_enabled,
        current.subdl_api_key,
        current.assrt_enabled,
        current.assrt_token,
        current.tmdb_api_key,
        current.tmdb_merge_enabled,
    )


def search_warning(request: SearchRequest, warnings: list[str]) -> str:
    normalized_warnings = [warning.strip() for warning in warnings if warning and warning.strip()]
    if not normalized_warnings:
        return ""
    if not is_chinese_family(request.source_language):
        return "; ".join(normalized_warnings[:3])

    rewritten: list[str] = []
    for warning in normalized_warnings[:3]:
        if warning == "ASSRT is disabled.":
            rewritten.append("ASSRT is disabled, so Chinese subtitle coverage may be thin.")
        elif warning == "ASSRT token is not configured.":
            rewritten.append("ASSRT is not configured, so Chinese subtitle coverage may be thin.")
        else:
            rewritten.append(warning)
    return "; ".join(rewritten)

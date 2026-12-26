"""What the subtitle sources answered lately, so the same question is not asked again."""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import replace

from meocosub2.config import AppConfig
from meocosub2.subtitle_sources.types import ProviderSearchCatalog

#: New files appear while a title is popular, so an answer does not stay for the whole run.
KEEP_S = 30 * 60.0
KEEP_AT_MOST = 200

Question = tuple[str, str, frozenset[str]]


def source_settings(config: AppConfig) -> tuple[object, ...]:
    """The settings that decide what a search can find."""
    return (
        config.opensubtitles_enabled,
        config.opensubtitles_api_key,
        config.opensubtitles_enable_org_fallback,
        config.subdl_enabled,
        config.subdl_api_key,
        config.assrt_enabled,
        config.assrt_token,
        config.tmdb_api_key,
        config.tmdb_merge_enabled,
    )


class RecentSearches:
    """One source's answers by its question.

    Only complete answers with files are kept. A source that failed or found
    nothing is asked again the next time.
    """

    def __init__(self) -> None:
        self._answers: OrderedDict[Question, tuple[float, ProviderSearchCatalog]] = OrderedDict()

    def get(self, provider: str, query: str, languages: str) -> ProviderSearchCatalog | None:
        asked, catalog = self._answers.get(_question(provider, query, languages), (0.0, None))
        return catalog if time.monotonic() - asked < KEEP_S else None

    def earlier(
        self, providers: list[str], query: str, languages: str
    ) -> dict[str, ProviderSearchCatalog]:
        """The last answers whatever their age, to show until new ones are there."""
        questions = {provider: _question(provider, query, languages) for provider in providers}
        return {
            provider: self._answers[question][1]
            for provider, question in questions.items()
            if question in self._answers
        }

    def keep(
        self, provider: str, query: str, languages: str, catalog: ProviderSearchCatalog
    ) -> None:
        if catalog.warnings or not catalog.results:
            return
        question = _question(provider, query, languages)
        self._answers[question] = (time.monotonic(), catalog)
        self._answers.move_to_end(question)
        while len(self._answers) > KEEP_AT_MOST:
            self._answers.popitem(last=False)

    def forget(self, query: str) -> None:
        """Ask again about a title that the answers did not cover."""
        words = _words(query)
        for question in [item for item in self._answers if item[1] == words]:
            del self._answers[question]


def best_answer(
    provider: str, new: ProviderSearchCatalog, earlier: dict[str, ProviderSearchCatalog]
) -> ProviderSearchCatalog:
    """A source can report a failure as an answer with a warning and no files."""
    if provider in earlier and new.warnings and not new.results:
        return replace(earlier[provider], warnings=new.warnings)
    return new


def _question(provider: str, query: str, languages: str) -> Question:
    return provider, _words(query), frozenset(languages.split(","))


def _words(query: str) -> str:
    return " ".join(query.casefold().split())

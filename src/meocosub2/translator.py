"""Subtitle translation through the managed local HY-MT engine.

Prompt shape and sampling are ported from Meowcal Sub v1, where they were tuned
for HY-MT1.5: a single instruction line per subtitle, recent lines as context,
and low-temperature sampling so the model translates instead of chatting.
"""

from __future__ import annotations

import logging
import re
from time import monotonic

from rapidfuzz import fuzz

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.errors import TranslationError
from meocosub2.output_validation import is_usable_translation
from meocosub2.prompts import build_paired_prompt, build_prompt
from meocosub2.textnorm import (
    collapse_whitespace,
    is_cjk_char,
    is_cjk_compactable_char,
    is_combining_mark,
)

logger = logging.getLogger(__name__)

# How closely a leading sentence must restate a line already on screen before it
# is treated as the model repeating its context rather than translating.
RESTATED_CONTEXT_SIMILARITY = 80.0
# How closely a whole answer must restate one context line before it is read as
# the model handing back what it was given instead of translating.
ECHOED_CONTEXT_SIMILARITY = 88.0
# How alike two source lines have to be before answering them alike is the
# dialogue repeating itself rather than the model echoing an example.
REPEATED_SOURCE_SIMILARITY = 88.0

SAMPLING = {"temperature": 0.3, "top_k": 20, "top_p": 0.6, "repeat_penalty": 1.05}
MAX_OUTPUT_TOKENS = 150


def is_untranslatable(text: str) -> bool:
    """OCR noise that should never reach the model.

    One CJK character can be a whole word - 好, 是 - so a single one counts,
    while a lone Latin letter is a stray glyph. A Thai or Tamil letter with its
    vowel sign - ดี, வா - is a word too, but signs without a letter are noise.
    """
    cleaned = collapse_whitespace(text)
    if not cleaned:
        return True
    if any(is_cjk_compactable_char(ch) for ch in cleaned):
        return False
    letters = sum(1 for ch in cleaned if ch.isalpha() or is_cjk_char(ch))
    marks = sum(1 for ch in cleaned if is_combining_mark(ch))
    return not letters or letters + marks < 2


def sanitize_output(text: str) -> str:
    cleaned_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        line = re.sub(r"^\s*(translation|output|译文)\s*[:：]\s*", "", line, flags=re.IGNORECASE)
        line = re.sub(
            r"^here(?: is|'s) (?:the )?translation\s*[:：]\s*", "", line, flags=re.IGNORECASE
        )
        line = line.strip().strip("\"'")
        if not line:
            continue
        if re.match(r"^(note|explanation)\s*[:：]", line, flags=re.IGNORECASE):
            continue
        cleaned_lines.append(line)
    return " ".join(cleaned_lines).strip()


def echoes_context(translated: str, context_lines: list[str]) -> bool:
    """Whether the answer is one of the lines the model was given as context.

    Measured against a real HY-MT session: asked to translate a new subtitle
    with the previous two as context, the model sometimes returns the previous
    one word for word. Sentence-by-sentence trimming does not catch it, because
    every sentence is genuine - they are just the wrong line. Showing the line
    already on screen a second time reads as new dialogue, so nothing is shown
    and the plate keeps the line it has.
    """
    if not translated:
        return False
    # Length-sensitive on purpose: a set comparison scores a short context line
    # whose words all appear in a longer answer as a perfect echo, so "Wait." in
    # the context would condemn any translation containing the word.
    return any(
        fuzz.ratio(translated.lower(), line.lower()) >= ECHOED_CONTEXT_SIMILARITY
        for line in context_lines
    )


def echoable_targets(text: str, pairs: list[tuple[str, str]]) -> list[str]:
    """The paired answers that would be an echo rather than the dialogue repeating.

    Dialogue repeats itself - two acknowledgements a beat apart carry the same
    translation - and a cue whose honest answer is a neighbour's answer would be
    read as an echo, retried without context, given that same answer again, and
    dropped for good. A pair whose source is this line over again is exactly that
    case, so its answer is not held against the model. The rest still catch it
    handing back an example instead of translating.

    An answer is licensed by its wording, not by the pair it came from. Two
    different lines translate alike often enough - `好的` and `行` both being
    `Okay.` - that dropping only the matching pair leaves the same answer in the
    check through the other one, and refuses it anyway.
    """
    licensed = {
        target
        for source, target in pairs
        if fuzz.ratio(text.lower(), source.lower()) >= REPEATED_SOURCE_SIMILARITY
    }
    return [target for _, target in pairs if target not in licensed]


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。！？])\s+", text.strip())
    return [part for part in parts if part.strip()]


def drop_restated_context(translated: str, context_lines: list[str]) -> str:
    """Remove leading sentences that repeat a line the viewer has already seen.

    Asked to translate one subtitle with recent lines as context, the model
    sometimes answers with the context and the new line together. The new line is
    the tail, so the leading restatements are dropped; an answer that is nothing
    but restatement is dropped entirely, leaving the line already on screen.
    """
    if not context_lines:
        return translated
    sentences = _sentences(translated)
    if len(sentences) < 2:
        return translated

    def restates(sentence: str) -> bool:
        return any(
            fuzz.ratio(sentence.lower(), line.lower()) >= RESTATED_CONTEXT_SIMILARITY
            for line in context_lines
        )

    start = 0
    while start < len(sentences) and restates(sentences[start]):
        start += 1
    end = len(sentences)
    while end > start and restates(sentences[end - 1]):
        end -= 1
    if start == 0 and end == len(sentences):
        return translated
    # Nothing survives when every sentence restates something already on screen:
    # the answer carries nothing new, and the line being read is still the right one.
    return " ".join(sentences[start:end]).strip()


class TranslationClient:
    """Translation policy around one serialized Core completion transport."""

    def __init__(self, timeout_s: float) -> None:
        self._timeout_s = timeout_s

    async def _complete(self, prompt: str) -> str:
        started = monotonic()
        try:
            payload = await engine.complete(
                {
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": MAX_OUTPUT_TOKENS,
                    **SAMPLING,
                },
                self._timeout_s,
            )
        except engine.EngineStartError as exc:
            raise TranslationError(f"The local translation engine did not respond: {exc}") from exc

        # Prompt and answer are the viewer's dialogue, so only their shape is
        # recorded. Without this the log says nothing about how long the model
        # takes, which is the whole question when a line arrives too late.
        logger.debug(
            "Model completion took %dms (prompt=%d chars)",
            int((monotonic() - started) * 1000),
            len(prompt),
        )
        choices = payload.get("choices") or []
        return choices[0].get("message", {}).get("content", "") if choices else ""

    async def translate(
        self,
        text: str,
        source_language: str,
        target_language: str,
        context_lines: list[str] | None = None,
        pairs: list[tuple[str, str]] | None = None,
        names: list[tuple[str, str]] | None = None,
    ) -> str:
        """Translate one line, optionally in the voice a paired file already uses.

        `pairs` are lines this subtitle file has already answered, source beside
        target. Only the target halves are held against the answer: the checks
        below ask whether the model handed back something it was given, and the
        source halves are in the wrong language to ever look like an answer.
        """
        if pairs is not None and not any(ch.isalpha() for ch in text):
            # A countdown or music symbol in a subtitle file already reads the
            # same in the target. Keep its timing without asking the model.
            return text.strip()
        if pairs is None and is_untranslatable(text):
            return ""
        context = echoable_targets(text, pairs) if pairs else list(context_lines or [])
        prompt = (
            build_paired_prompt(text, source_language, target_language, pairs)
            if pairs
            else build_prompt(text, source_language, target_language, context, names)
        )
        raw_completion = await self._complete(prompt)
        translated = drop_restated_context(sanitize_output(raw_completion), context)

        if context and (
            echoes_context(translated, context)
            or not is_usable_translation(text, translated, target_language)
        ):
            # Given a read too damaged to translate, this model hands back one
            # context line or all of them, and dropping those leaves nothing.
            # Asked again with nothing to copy, it either translates the read or
            # fails in a way the checks below catch. Either beats a blank plate,
            # as the context only advances when a line gets through.
            logger.debug("No usable answer for %r, retrying without context", text[:40])
            raw_completion = await self._complete(
                build_prompt(text, source_language, target_language, None)
            )
            translated = sanitize_output(raw_completion)
            if echoes_context(translated, context):
                logger.debug("Discarded echoed context for %r: %r", text[:40], translated[:80])
                return ""

        if not is_usable_translation(text, translated, target_language):
            logger.debug(
                "Discarded unusable translation for %r: raw_len=%d raw=%r cleaned=%r",
                text[:40],
                len(raw_completion),
                raw_completion[:80],
                translated[:80],
            )
            return ""
        return translated

    async def close(self) -> None:
        return None


async def open_translation_client(config: AppConfig) -> TranslationClient:
    await engine.ensure_ready()
    return TranslationClient(config.translation_timeout_s)

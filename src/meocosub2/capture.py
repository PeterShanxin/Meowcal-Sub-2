"""Screen capture and OCR helpers."""

from __future__ import annotations

import asyncio
import io
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Literal

import mss
from PIL import Image, ImageChops, ImageOps
from rapidfuzz.distance import LCSseq

from meocosub2 import native_ocr
from meocosub2.language_catalog import language_catalog
from meocosub2.languages import normalize_ocr_language, windows_pack_candidates
from meocosub2.textnorm import clean_cjk_text, is_cjk_char

logger = logging.getLogger(__name__)
_OCR_PASS_TIMEOUT_SECONDS = 1.0
_DETACHED_MARKS = re.compile(r"(?<=\w)[ \t]+[^\w\s](?:[ \t]+[^\w\s]){2,}(?=[ \t]+\w)")


@dataclass(frozen=True)
class OcrResolution:
    requested_language: str
    resolved_language: str
    warning_message: str = ""
    engine: Literal["windows", "ppOcrV6"] = "windows"
    available: bool = True


def available_ocr_languages(*, refresh: bool = True) -> list[str]:
    try:
        return sorted(set(native_ocr.available_languages(refresh=refresh)))
    except Exception:
        return []


def resolve_ocr_language(language: str, engine: str = "windows") -> OcrResolution:
    entry = language_catalog().find(language)
    requested = (entry.windows_tag if entry else None) or language
    fallback = ""
    if engine not in {"auto", "windows", "ppOcrV6"}:
        raise ValueError("Unknown OCR engine")
    windows_allowed = not entry or entry.windows_tag is not None
    if engine == "auto" and windows_allowed:
        windows = _resolve_windows_language(requested)
        if windows.available and not windows.warning_message:
            return windows
    if engine != "windows":
        if entry and entry.embedded:
            if native_ocr.supports_ppocr():
                return OcrResolution(requested, requested, engine="ppOcrV6")
            fallback = "PP-OCRv6 is unavailable. Using Windows OCR."
        elif engine == "ppOcrV6":
            fallback = "PP-OCRv6 does not support this language. Using Windows OCR."
    if not windows_allowed:
        return OcrResolution(
            requested,
            requested,
            f"No Windows OCR reader is available for {language}.",
            available=False,
        )
    resolution = _resolve_windows_language(requested)
    return OcrResolution(
        requested,
        resolution.resolved_language,
        " ".join(part for part in (fallback, resolution.warning_message) if part),
        available=resolution.available,
    )


def _resolve_windows_language(requested: str) -> OcrResolution:
    installed = available_ocr_languages(refresh=False)
    if not installed:
        return OcrResolution(
            requested, requested, "Windows OCR languages could not be enumerated.", available=False
        )

    installed_tags = {tag.casefold(): tag for tag in installed}
    for candidate in windows_pack_candidates(requested):
        if match := installed_tags.get(candidate.casefold()):
            return OcrResolution(requested, match)

    simplified = next((tag for tag in ("zh-CN", "zh-Hans-CN") if tag in installed), None)
    traditional = next(
        (tag for tag in ("zh-TW", "zh-Hant", "zh-Hant-TW") if tag in installed), None
    )
    if requested == "zh-TW" and simplified:
        return OcrResolution(
            requested,
            simplified,
            "Traditional Chinese OCR pack is missing. Falling back to Simplified Chinese OCR.",
        )
    if requested == "zh-CN" and traditional:
        return OcrResolution(
            requested,
            traditional,
            "Simplified Chinese OCR pack is missing. Falling back to Traditional Chinese OCR.",
        )
    if requested == "en-US" and "en-GB" in installed:
        return OcrResolution(
            requested, "en-GB", "English (US) OCR pack is missing. Falling back to English."
        )

    return OcrResolution(
        requested,
        requested,
        f"OCR language '{requested}' is not installed. "
        "Install its Windows OCR language pack before starting.",
        available=False,
    )


def capture_region(region: tuple[int, int, int, int]) -> Image.Image:
    left, top, width, height = region
    with mss.mss() as sct:
        screenshot = sct.grab({"left": left, "top": top, "width": width, "height": height})
        return Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")


def capture_region_jpeg(region: tuple[int, int, int, int], quality: int = 80) -> bytes:
    """The screen as it looks right now, for the capture selector to draw on.

    JPEG rather than PNG: nothing reads these pixels, they are only there for the
    user to aim at, and a full screen encodes and travels an order of magnitude
    cheaper this way.
    """
    buffer = io.BytesIO()
    capture_region(region).save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def preprocess_for_ocr(image: Image.Image) -> Image.Image:
    grayscale = image.convert("L")
    equalized = ImageOps.equalize(grayscale)
    return equalized.point(lambda pixel: 255 if pixel >= 128 else 0)


def preprocess_white_text_for_ocr(image: Image.Image) -> Image.Image:
    # Equalization preserves scene edges that can hide an entire subtitle row.
    # Require every channel to be bright so colored scenery stays out of the mask.
    red, green, blue = image.convert("RGB").split()
    darkest_channel = ImageChops.darker(ImageChops.darker(red, green), blue)
    return darkest_channel.point(lambda pixel: 255 if pixel >= 200 else 0)


def _should_try_raw_first(language: str) -> bool:
    normalized = normalize_ocr_language(language)
    return normalized.startswith("zh") or normalized.startswith("ja")


def _ocr_score(text: str) -> tuple[int, int, int]:
    cleaned = clean_cjk_text(text)
    meaningful = sum(1 for ch in cleaned if ch.isalpha() or is_cjk_char(ch))
    noise = 0
    if any(is_cjk_char(ch) for ch in cleaned):
        # Scenery can break a reading into false letters and disconnected marks.
        # Marks outside the dialogue can leave an otherwise complete read intact.
        # Windows also spaces genuine ellipses, so count only mixed runs.
        for run in _DETACHED_MARKS.findall(text):
            kinds = len(set(run.split()))
            if kinds >= 3:
                noise += kinds - 1
    return (max(1, meaningful - noise) if meaningful else 0, -noise, len(cleaned))


async def _run_ocr(image: Image.Image, language: str) -> str:
    return await native_ocr.recognize(image, language, _OCR_PASS_TIMEOUT_SECONDS)


async def prepare_ocr(language: str, engine: str, *, prefer_windows: bool = False) -> OcrResolution:
    if engine == "auto" and prefer_windows:
        windows = await asyncio.to_thread(resolve_ocr_language, language, "windows")
        if windows.available:
            return windows
    resolution = await asyncio.to_thread(resolve_ocr_language, language, engine)
    if resolution.engine == "ppOcrV6":
        try:
            await native_ocr.initialize_ppocr()
        except (OSError, RuntimeError) as exc:
            logger.warning("PP-OCRv6 initialization failed: %s", type(exc).__name__)
            windows = await asyncio.to_thread(resolve_ocr_language, language, "windows")
            return OcrResolution(
                windows.requested_language,
                windows.resolved_language,
                "PP-OCRv6 could not start. Using Windows OCR. " + windows.warning_message,
                available=windows.available,
            )
    return resolution


async def ocr_image(
    image: Image.Image,
    language: str,
    *,
    engine: str = "windows",
    on_error: Callable[[str], None] | None = None,
) -> str:
    """Read a caption, optionally reporting failure types without subtitle text."""
    resolution = await prepare_ocr(language, engine)
    if engine == "ppOcrV6" and resolution.engine != "ppOcrV6" and on_error:
        on_error("ppocr-initialization-fallback")
    if resolution.engine == "ppOcrV6":
        try:
            lines = await asyncio.wait_for(
                native_ocr.recognize_ppocr_lines(image, _OCR_PASS_TIMEOUT_SECONDS),
                timeout=_OCR_PASS_TIMEOUT_SECONDS,
            )
        except (OSError, RuntimeError, TimeoutError) as exc:
            logger.debug("PP-OCRv6 frame failed: %s", type(exc).__name__)
            if on_error:
                on_error(f"ppocr:{type(exc).__name__}")
            return ""
        tallest = max((line.height for line in lines), default=0)
        return clean_cjk_text(
            "\n".join(line.text for line in lines if line.height >= 0.6 * tallest)
        )
    if not resolution.available:
        return ""
    raw_first = _should_try_raw_first(resolution.resolved_language)
    passes = [image, preprocess_for_ocr(image)] if raw_first else [preprocess_for_ocr(image), image]
    pass_names = ["raw", "preprocessed"] if raw_first else ["preprocessed", "raw"]
    passes.append(preprocess_white_text_for_ocr(image))
    pass_names.append("white-text")
    best_text = ""
    best_score = _ocr_score("")
    best_pass = "none"
    whole_scene_reads: list[str] = []
    t0 = monotonic()
    for pass_name, candidate in zip(pass_names, passes, strict=True):
        try:
            text = await asyncio.wait_for(
                _run_ocr(candidate, resolution.resolved_language), timeout=_OCR_PASS_TIMEOUT_SECONDS
            )
        except TimeoutError as exc:
            logger.debug("OCR pass=%s timed out", pass_name)
            if on_error:
                on_error(f"windows-{pass_name}:{type(exc).__name__}")
            break
        except Exception as exc:
            logger.debug("OCR pass=%s failed: %s", pass_name, exc)
            if on_error:
                on_error(f"windows-{pass_name}:{type(exc).__name__}")
            text = ""
        score = _ocr_score(text)
        letters = "".join(ch for ch in text.casefold() if ch.isalpha())
        if pass_name == "white-text":
            # A mask can retain scenery text while removing colored subtitles.
            # Require most of a prior read, allowing one OCR error per five letters.
            if not any(
                LCSseq.similarity(prior, letters) >= 0.8 * len(prior) for prior in whole_scene_reads
            ):
                continue
        elif len(letters) >= 3:
            whole_scene_reads.append(letters)
        if score > best_score:
            best_score = score
            best_text = text
            best_pass = pass_name
    best_text = clean_cjk_text(best_text)
    elapsed_ms = int((monotonic() - t0) * 1000)
    logger.debug(
        "OCR pass=%s score=%s len=%d text=%r duration_ms=%d",
        best_pass,
        best_score,
        len(best_text),
        best_text[:80],
        elapsed_ms,
    )
    return best_text

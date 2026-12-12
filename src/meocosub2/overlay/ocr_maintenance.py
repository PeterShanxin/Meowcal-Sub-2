"""Verify the configured OCR path and install a requested Windows capability."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from PIL import Image

from meocosub2 import native_ocr
from meocosub2.capture import (
    available_ocr_languages,
    missing_pack,
    refresh_installed_packs,
    resolve_ocr_language,
)
from meocosub2.engine.progress import Component
from meocosub2.languages import normalize_ocr_language

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
OCR_CAPABILITY_TAGS: dict[str, tuple[str, ...]] = {
    "en-US": ("en-US",),
    "zh-CN": ("zh-CN", "zh-Hans", "zh-Hans-CN"),
    "zh-TW": ("zh-TW", "zh-Hant", "zh-Hant-TW"),
    "ja-JP": ("ja-JP", "ja"),
    "ko-KR": ("ko-KR", "ko"),
    "es-ES": ("es-ES", "es"),
    "fr-FR": ("fr-FR", "fr"),
    "de-DE": ("de-DE", "de"),
}


async def check_ocr(language: str, engine: str) -> Component:
    try:
        if engine != "ppOcrV6":
            await asyncio.to_thread(native_ocr.available_languages, refresh=True)
        if engine != "windows":
            await asyncio.to_thread(refresh_installed_packs)
        choice = await asyncio.to_thread(resolve_ocr_language, language, engine)
        pack = missing_pack(choice)
        if pack is not None:
            # Check & Repair offers the install. Core reuses a copy that Meowcal
            # Sub installed and downloads only when none exists on this PC.
            return {"state": "needsDownload", "detail": choice.warning_message, "pack": pack}
        if not choice.available or (
            choice.engine == "windows"
            and choice.warning_message
            and normalize_ocr_language(choice.resolved_language) != choice.requested_language
        ):
            return {
                "state": "needsDownload"
                if choice.requested_language in OCR_CAPABILITY_TAGS
                else "failed",
                "detail": choice.requested_language,
            }
        # Exercise the selected engine without capturing any screen content.
        if choice.engine == "ppOcrV6":
            await native_ocr.initialize_ppocr(recognizer=choice.recognizer)
        await native_ocr.recognize(
            Image.new("RGB", (96, 48)),
            choice.resolved_language,
            10,
            engine=choice.engine,
            recognizer=choice.recognizer,
        )
        label = "PP-OCRv6" if choice.engine == "ppOcrV6" else "Windows OCR"
        return {"state": "healthy", "detail": f"{label} · {choice.resolved_language}"}
    except (OSError, RuntimeError, ValueError) as error:
        return {"state": "failed", "detail": str(error)}


async def install_ocr_language(language_tag: str) -> dict[str, object]:
    normalized = normalize_ocr_language(language_tag)
    capability_tags = OCR_CAPABILITY_TAGS.get(normalized)
    if capability_tags is None:
        raise ValueError(f"Unsupported OCR language: {language_tag}")

    before_languages = {normalize_ocr_language(code) for code in available_ocr_languages()}
    result_path = Path(tempfile.gettempdir()) / f"meowcal-sub2-ocr-install-{uuid4().hex}.json"
    pattern_list = ", ".join(f"'{tag}'" for tag in capability_tags)
    escaped_result_path = str(result_path).replace("'", "''")
    escaped_label = normalized.replace("'", "''")
    inner_script = (
        f"$patterns = @({pattern_list}); "
        f"Write-Host 'Installing OCR language pack: {escaped_label}...' -ForegroundColor Cyan; "
        "$caps = @(); "
        "foreach ($pattern in $patterns) { "
        '  $caps += Get-WindowsCapability -Online | Where-Object { $_.Name -Like "Language.OCR~~~$pattern~*" }; '
        "} "
        "$caps = @($caps | Sort-Object Name -Unique); "
        "$supported = ($caps.Count -gt 0); "
        "if ($supported) { "
        "  $pending = @($caps | Where-Object { $_.State -ne 'Installed' }); "
        "  if ($pending.Count -gt 0) { $pending | Add-WindowsCapability -Online | Out-Null }; "
        "  $caps = @(); "
        "  foreach ($pattern in $patterns) { "
        '    $caps += Get-WindowsCapability -Online | Where-Object { $_.Name -Like "Language.OCR~~~$pattern~*" }; '
        "  } "
        "  $caps = @($caps | Sort-Object Name -Unique); "
        "  $installed = (@($caps | Where-Object { $_.State -eq 'Installed' }).Count -gt 0); "
        "  $message = if ($installed) { 'OCR language pack is installed.' } else { 'OCR capability install completed, but Windows still does not report it as installed.' }; "
        "} else { "
        "  $installed = $false; "
        "  $message = 'OCR language pack is not available on this system.'; "
        "} "
        "$payload = @{ supported = $supported; installed = $installed; message = $message; capabilities = @($caps | ForEach-Object { @{ name = $_.Name; state = $_.State } }) }; "
        f"$payload | ConvertTo-Json -Compress | Set-Content -Encoding UTF8 -LiteralPath '{escaped_result_path}';"
    )

    outer_args = [
        "powershell",
        "-NoProfile",
        "-Command",
        "Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile -Command "
        + inner_script.replace("'", "''")
        + "'",
    ]

    completed = await asyncio.to_thread(
        subprocess.run,
        outer_args,
        check=False,
        creationflags=CREATE_NO_WINDOW,
        timeout=1800,
    )
    payload: dict[str, object] = {
        "requested": normalized,
        "supported": False,
        "installed": False,
        "message": "Windows did not complete the OCR installation. Try again or add the language in Windows Settings.",
        "capabilities": [],
    }
    try:
        if result_path.exists():
            try:
                payload.update(json.loads(result_path.read_text(encoding="utf-8-sig")))
            except (ValueError, UnicodeError) as error:
                raise RuntimeError(
                    "Windows returned an unreadable OCR installation result."
                ) from error
    finally:
        result_path.unlink(missing_ok=True)

    after_languages = {normalize_ocr_language(code) for code in available_ocr_languages()}
    payload["availableLanguages"] = sorted(after_languages)
    payload["installed"] = normalized in after_languages
    payload["changed"] = normalized not in before_languages and payload["installed"]
    if completed.returncode and not payload["installed"]:
        payload["message"] = (
            "Windows did not complete the OCR installation. Try again or add the language in Windows Settings."
        )
    elif payload["installed"]:
        payload["message"] = "OCR language pack is installed."
    elif payload.get("supported"):
        payload["message"] = (
            "Windows finished the install flow, but the OCR language still is not available. "
            "Restart Windows or install the full language pack, or switch the source language."
        )
    return payload

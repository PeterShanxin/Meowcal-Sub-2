"""Authenticated repair of the configured local subtitle components."""

import subprocess
from typing import TYPE_CHECKING

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing_extensions import TypedDict

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.engine.repair import Component
from meocosub2.errors import OcrUnavailableError, TranslationError
from meocosub2.languages import normalize_ocr_language
from meocosub2.overlay.ocr_maintenance import check_ocr, install_ocr_language

if TYPE_CHECKING:
    from meocosub2.overlay.controller import GuiController


class RepairReport(TypedDict):
    components: dict[str, Component]
    ocrLanguage: str


class RepairBody(BaseModel):
    allowDownload: bool = False
    requireTranslation: bool = False
    ocrPack: str | None = None


def repairable_error(error: TranslationError | OcrUnavailableError) -> HTTPException:
    translation = isinstance(error, TranslationError)
    return HTTPException(
        status_code=502 if translation else 409,
        detail=str(error),
        headers={"X-Meowcal-Repair": "translation" if translation else "ocr"},
    )


def repair_router(controller: "GuiController") -> APIRouter:
    router = APIRouter()

    @router.post("/api/engine/repair")
    async def api_check_repair(body: RepairBody) -> RepairReport:
        try:
            return await controller.check_repair(
                body.allowDownload, body.requireTranslation, body.ocrPack
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return router


async def repair_assets(
    config: AppConfig, required: bool, allow_download: bool, ocr_pack: str | None
) -> RepairReport:
    language = normalize_ocr_language(config.ocr_language)
    if ocr_pack is not None and language != ocr_pack:
        raise ValueError("The OCR language changed. Check again before installing.")
    with engine.setup_progress("Checking local files…") as job:
        rows = await engine.check_repair(required, allow_download, job)
        job.report("Checking OCR…")
        rows["ocr"] = await check_ocr(language, config.ocr_engine)
        if ocr_pack is not None and rows["ocr"]["state"] == "needsDownload":
            try:
                result = await install_ocr_language(language)
                rows["ocr"] = await check_ocr(language, config.ocr_engine)
                if rows["ocr"]["state"] == "healthy":
                    rows["ocr"]["state"] = "restored"
                elif rows["ocr"]["state"] == "needsDownload":
                    rows["ocr"]["detail"] = str(result["message"])
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                rows["ocr"] = {"state": "failed", "detail": str(error)}
        return {"components": rows, "ocrLanguage": language}

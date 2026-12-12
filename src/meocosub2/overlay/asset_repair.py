"""Authenticated repair of the configured local subtitle components."""

import subprocess
from typing import TYPE_CHECKING

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from meocosub2 import engine, native_ocr
from meocosub2.config import AppConfig
from meocosub2.engine.progress import Component, RepairSnapshot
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
    operationId: str | None = Field(default=None, min_length=1, max_length=64)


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
                body.allowDownload, body.requireTranslation, body.ocrPack, body.operationId
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/api/engine/repair/progress")
    async def get_progress(operationId: str) -> RepairSnapshot | None:
        return engine.repair_progress(operationId)

    return router


async def repair_assets(
    config: AppConfig,
    required: bool,
    allow_download: bool,
    ocr_pack: str | None,
    operation_id: str | None = None,
) -> RepairReport:
    language = normalize_ocr_language(config.ocr_language)
    if ocr_pack is not None and language != ocr_pack:
        raise ValueError("The OCR language changed. Check again before installing.")
    with engine.setup_progress("Checking local files…", operation_id) as job:
        rows = await engine.check_repair(required, allow_download, job)
        job.advance("Checking OCR…", rows)
        rows["ocr"] = await check_ocr(config.ocr_source, config.ocr_engine)
        pack = rows["ocr"].get("pack")
        if ocr_pack is not None and rows["ocr"]["state"] == "needsDownload" and pack:
            try:
                job.report("Installing the recognizer pack…")
                await native_ocr.install_pack(pack, job.report)
                job.report("Verifying the recognizer pack…")
                rows["ocr"] = await check_ocr(config.ocr_source, config.ocr_engine)
                if rows["ocr"]["state"] == "healthy":
                    rows["ocr"]["state"] = "restored"
            except (OSError, RuntimeError) as error:
                rows["ocr"] = {"state": "failed", "detail": str(error)}
        elif ocr_pack is not None and rows["ocr"]["state"] == "needsDownload":
            try:
                job.report("Installing the Windows OCR language pack…")
                result = await install_ocr_language(language)
                job.report("Verifying the installed OCR language pack…")
                rows["ocr"] = await check_ocr(config.ocr_source, config.ocr_engine)
                if rows["ocr"]["state"] == "healthy":
                    rows["ocr"]["state"] = "restored"
                elif rows["ocr"]["state"] == "needsDownload":
                    rows["ocr"]["detail"] = str(result["message"])
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                rows["ocr"] = {"state": "failed", "detail": str(error)}
        return {"components": rows, "ocrLanguage": language}

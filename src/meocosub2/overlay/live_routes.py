"""What the live controls change without leaving the video."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from meocosub2.config import config_from_payload, overlay_style_payload
from meocosub2.config_store import SettingsSaveError
from meocosub2.errors import TranslationError
from meocosub2.overlay.controller import GuiController


class TargetLanguageBody(BaseModel):
    language: str


class StylePreviewBody(BaseModel):
    overlay: dict[str, object] = {}
    # Between lines there is nothing on the plate to judge a style by.
    sample: bool = True


def live_router(
    controller: GuiController, emit: Callable[[str, dict[str, object]], Awaitable[None]]
) -> APIRouter:
    router = APIRouter()

    @router.get("/config")
    async def plate_style() -> dict[str, object]:
        return overlay_style_payload(controller.config)

    @router.post("/api/session/target-language")
    async def change_target_language(body: TargetLanguageBody) -> dict[str, object]:
        try:
            answer = await controller.change_target_language(body.language)
        except (ValueError, SettingsSaveError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except TranslationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        # Going back to this title brings the files that were on screen last.
        controller.watch_history.record(controller.state_snapshot())
        return answer

    @router.post("/api/overlay/style-preview")
    async def preview_style(body: StylePreviewBody) -> dict[str, str]:
        """Show a style on the plate without saving it."""
        config = config_from_payload({"overlay": body.overlay}, fallback=controller.config)
        style = overlay_style_payload(config)
        await emit("style", {"style": style, "sample": body.sample})
        return {"status": "shown"}

    return router

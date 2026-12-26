"""Reading and saving the settings."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from meocosub2.config import AppConfig, config_to_payload
from meocosub2.config_store import SettingsSaveError
from meocosub2.overlay.controller import GuiController


def config_router(controller: GuiController) -> APIRouter:
    router = APIRouter()

    @router.get("/api/config")
    async def get_config() -> dict[str, object]:
        return await controller.get_config_payload()

    @router.get("/api/config/defaults")
    async def get_default_config() -> dict[str, object]:
        """What a new install starts with, for Settings to offer a way back."""
        return config_to_payload(AppConfig())

    @router.put("/api/config")
    async def put_config(payload: dict[str, object]) -> dict[str, object]:
        try:
            return await controller.save_config_payload(payload)
        except (ValueError, SettingsSaveError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    return router

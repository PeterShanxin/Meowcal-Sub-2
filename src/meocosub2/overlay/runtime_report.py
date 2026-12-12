"""Authenticated Studio report endpoint and seven-day retention task."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse

from meocosub2.event_log import expire_runtime_reports, latest_runtime_report


@asynccontextmanager
async def _lifespan(app: FastAPI):
    expiry = asyncio.create_task(expire_runtime_reports())
    try:
        yield
    finally:
        expiry.cancel()
        await asyncio.gather(expiry, return_exceptions=True)


router = APIRouter(lifespan=_lifespan)


@router.get("/api/runtime-diagnostics")
def runtime_report() -> JSONResponse:
    return JSONResponse(latest_runtime_report(), headers={"Cache-Control": "no-store"})

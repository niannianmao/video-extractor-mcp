"""FastAPI 应用入口。

启动：
    video-extract-server
或：
    uvicorn app.main:app --host 0.0.0.0 --port 8000
或：
    python run.py
"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app import __version__
from app.api.routes import router as api_router
from app.config import get_settings
from app.core.cleanup import cleanup_expired_files

WEB_INDEX = Path(__file__).resolve().parent / "web" / "index.html"
WEB_FAVICON = Path(__file__).resolve().parent.parent / "assets" / "icon.png"


async def _cleanup_loop() -> None:
    settings = get_settings()
    interval = max(30, settings.CLEANUP_INTERVAL_SECONDS)
    while True:
        cleanup_expired_files(settings.download_path, settings.FILE_TTL_MINUTES)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    task: asyncio.Task[None] | None = None
    if settings.FILE_TTL_MINUTES > 0:
        task = asyncio.create_task(_cleanup_loop())
    try:
        yield
    finally:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="Video Extractor API",
    description="粘贴短视频链接，自动解析原视频并下载。支持抖音/TikTok、快手、小红书、B站、视频号。",
    version=__version__,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/", include_in_schema=False)
def index():
    """WebUI 首页。"""
    return FileResponse(WEB_INDEX, media_type="text/html; charset=utf-8")


@app.get("/favicon.png", include_in_schema=False)
def favicon():
    """浏览器标签页图标。"""
    if not WEB_FAVICON.is_file():
        raise HTTPException(status_code=404, detail="favicon not found")
    return FileResponse(WEB_FAVICON, media_type="image/png")


@app.get("/info", include_in_schema=False)
def info():
    settings = get_settings()
    return {
        "name": "video-extractor-mcp",
        "version": __version__,
        "auth_enabled": bool(settings.API_KEY.strip()),
        "file_ttl_minutes": settings.FILE_TTL_MINUTES,
        "webui": "/",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


def run_server() -> None:
    """CLI 入口：启动 HTTP 服务。"""
    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=False)

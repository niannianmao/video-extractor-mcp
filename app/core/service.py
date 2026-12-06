"""MCP、CLI 与 HTTP 共享的业务编排与响应裁剪层。"""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.core.downloader import VideoDownloader
from app.core.parser import ParseError, VideoParser
from app.errors import ErrorCode, classify_error
from app.models import DownloadResult, VideoInfo
from app.platforms import SUPPORTED_PLATFORMS

# 仅供内部下载器使用的扩展字段，不暴露给 AI 上下文或外部调用方
_INTERNAL_EXTRA_KEYS = frozenset({"video_headers", "audio_headers"})


def extract_error_info(exc: Exception, default_code: ErrorCode) -> tuple[str, str]:
    """统一提取 (error_code, message)。"""
    if isinstance(exc, ParseError):
        return exc.error_code.value, exc.message
    msg = str(exc)
    return classify_error(msg, default=default_code).value, msg


def format_error(exc: Exception, default_code: ErrorCode) -> dict[str, Any]:
    """构造统一的 AI 友好错误结构（供 MCP / CLI 使用）。"""
    error_code, message = extract_error_info(exc, default_code)
    return {
        "ok": False,
        "error_code": error_code,
        "message": message,
    }


def sanitize_video_info(info: VideoInfo) -> VideoInfo:
    """剔除仅供内部下载器使用的 headers 等噪声字段，减少 AI Token 消耗与信息泄露。"""
    if not info.extra or not (_INTERNAL_EXTRA_KEYS & info.extra.keys()):
        return info
    cleaned_extra = {k: v for k, v in info.extra.items() if k not in _INTERNAL_EXTRA_KEYS}
    return info.model_copy(update={"extra": cleaned_extra})


def sanitize_download_result(result: DownloadResult) -> DownloadResult:
    """清理 DownloadResult 内嵌的 VideoInfo 内部字段。"""
    cleaned_video = sanitize_video_info(result.video)
    if cleaned_video is result.video:
        return result
    return result.model_copy(update={"video": cleaned_video})


def parse_video_payload(url: str) -> dict[str, Any]:
    """解析短视频链接或分享口令，返回裁剪后的无水印直链与元信息（不落盘）。"""
    try:
        info = VideoParser().parse(url)
        return {
            "ok": True,
            "video": sanitize_video_info(info).model_dump(),
        }
    except Exception as exc:  # noqa: BLE001
        return format_error(exc, ErrorCode.PARSE_FAILED)


def download_video_payload(
    url: str,
    filename: str | None = None,
    output_dir: str | None = None,
) -> dict[str, Any]:
    """解析并下载视频到本地文件，自动合并分离的音视频流。"""
    try:
        settings = get_settings()
        if output_dir:
            settings = settings.model_copy(update={"DOWNLOAD_DIR": output_dir})
        info = VideoParser(settings=settings).parse(url)
        result = VideoDownloader(settings=settings).download(info, filename=filename)
        cleaned_video = sanitize_video_info(result.video)
        return {
            "ok": True,
            "file_path": result.file_path,
            "file_name": result.file_name,
            "bytes_written": result.bytes_written,
            "warning": result.warning,
            "video": cleaned_video.model_dump(),
        }
    except Exception as exc:  # noqa: BLE001
        return format_error(exc, ErrorCode.DOWNLOAD_FAILED)


def platforms_payload() -> dict[str, Any]:
    """返回当前支持的短视频平台列表与使用说明。"""
    return {
        "ok": True,
        "platforms": SUPPORTED_PLATFORMS,
    }

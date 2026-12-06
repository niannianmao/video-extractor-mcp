import hmac
import re
from urllib.parse import quote, urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from app.config import get_settings
from app.core.downloader import REFERERS, UA, VideoDownloader
from app.core.parser import VideoParser
from app.core.service import (
    extract_error_info,
    sanitize_download_result,
    sanitize_video_info,
)
from app.errors import ErrorCode
from app.models import ApiResponse, DownloadRequest, ParseRequest
from app.platforms import SUPPORTED_PLATFORMS

router = APIRouter(prefix="/api/v1", tags=["短视频解析"])
parser = VideoParser()
downloader = VideoDownloader()

# stream 接口只允许代理已知媒体的域名，防止被当成任意 URL 的开放代理
ALLOWED_STREAM_HOSTS = (
    "douyinvod.com", "snssdk.com", "byteimg.com", "bytecdn.cn", "bytegoofy.com",
    "ixigua.com", "douyin.com", "tiktok.com", "tiktokcdn.com",
    "kuaishou.com", "kuaishoucdn.com", "ksyungcdn.com", "xiaohongshu.com",
    "xhscdn.com", "bilibili.com", "bilivideo.com", "bilivideo.cn", "mcdn.bilivideo.cn",
)


def _host_allowed(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    return any(host == h or host.endswith("." + h) for h in ALLOWED_STREAM_HOSTS)


def verify_api_key(request: Request) -> None:
    """当环境变量配置了 API_KEY 时，校验调用方凭证。"""
    expected = get_settings().API_KEY.strip()
    if not expected:
        return

    token = ""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = request.headers.get("x-api-key", "").strip()
    if not token:
        token = request.query_params.get("api_key", "").strip()

    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(
            status_code=401,
            detail={
                "code": 401,
                "error_code": ErrorCode.UNAUTHORIZED.value,
                "message": "无效或缺少 API Key",
            },
        )


def _error_response(exc: Exception, default_code: ErrorCode) -> ApiResponse:
    error_code, message = extract_error_info(exc, default_code)
    return ApiResponse(
        code=1,
        error_code=error_code,
        message=message,
        data=None,
    )


@router.get("/health", response_model=ApiResponse)
def health():
    return ApiResponse(data={"status": "ok"})


@router.get("/platforms", response_model=ApiResponse)
def platforms():
    return ApiResponse(data=SUPPORTED_PLATFORMS)


@router.post("/parse", response_model=ApiResponse, dependencies=[Depends(verify_api_key)])
def parse(req: ParseRequest):
    """只解析，返回视频直链和元信息，不下载。"""
    try:
        info = parser.parse(req.url)
        return ApiResponse(data=sanitize_video_info(info))
    except Exception as exc:  # noqa: BLE001
        return _error_response(exc, ErrorCode.PARSE_FAILED)


@router.post("/download", response_model=ApiResponse, dependencies=[Depends(verify_api_key)])
def download(req: DownloadRequest, request: Request):
    """解析并下载视频到本地，返回可访问地址。"""
    try:
        info = parser.parse(req.url)
        result = downloader.download(info, req.filename, base_url=str(request.base_url))
        return ApiResponse(data=sanitize_download_result(result))
    except Exception as exc:  # noqa: BLE001
        return _error_response(exc, ErrorCode.DOWNLOAD_FAILED)


@router.post("/parse_and_download", response_model=ApiResponse, dependencies=[Depends(verify_api_key)])
def parse_and_download(req: ParseRequest, request: Request):
    """一步完成解析与下载，返回视频信息 + 本地文件地址。"""
    try:
        info = parser.parse(req.url)
        cleaned_info = sanitize_video_info(info)
        if not req.with_download:
            return ApiResponse(data={"video": cleaned_info, "download": None})
        result = downloader.download(info, req.filename, base_url=str(request.base_url))
        return ApiResponse(data={"video": cleaned_info, "download": sanitize_download_result(result)})
    except Exception as exc:  # noqa: BLE001
        return _error_response(exc, ErrorCode.DOWNLOAD_FAILED)


@router.get("/stream", dependencies=[Depends(verify_api_key)])
def stream(url: str, filename: str = "video", platform: str = "unknown"):
    """流式转发视频直链，不落盘，浏览器收到后直接下载。

    限制：
    - 仅允许已知媒体 CDN 域名（防开放代理）
    - 音视频分离的直链不可用（只有画面），这类必须走 /download 合并
    """
    if not _host_allowed(url):
        raise HTTPException(status_code=400, detail="不允许代理该域名")
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="仅支持 http/https 链接")

    settings = get_settings()
    safe_name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", filename).strip(" .") or "video"
    if not safe_name.lower().endswith((".mp4", ".mov", ".webm", ".mkv")):
        safe_name += ".mp4"
    encoded_name = quote(safe_name)

    client = httpx.Client(
        timeout=settings.REQUEST_TIMEOUT,
        follow_redirects=True,
        proxy=settings.proxy_url,
        headers={
            "User-Agent": UA,
            "Referer": REFERERS.get(platform, ""),
        },
    )
    try:
        req = client.build_request("GET", url)
        upstream = client.send(req, stream=True)
    except Exception as exc:  # noqa: BLE001
        client.close()
        raise HTTPException(status_code=502, detail=f"上游请求失败：{exc}") from exc

    if upstream.status_code >= 400:
        upstream.close()
        client.close()
        raise HTTPException(status_code=502, detail=f"上游返回 {upstream.status_code}")

    def chunks():
        try:
            yield from upstream.iter_bytes(chunk_size=64 * 1024)
        finally:
            upstream.close()
            client.close()

    return StreamingResponse(
        chunks(),
        media_type=upstream.headers.get("content-type", "video/mp4").split(";")[0].strip(),
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
            "Cache-Control": "no-store",
        },
    )


@router.get("/files/{filename}", dependencies=[Depends(verify_api_key)])
def get_file(filename: str):
    """下载已保存的视频文件。"""
    settings = get_settings()
    base = settings.download_path.resolve()
    target = (base / filename).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    media_type = "video/mp4" if target.suffix.lower() == ".mp4" else "application/octet-stream"
    return FileResponse(target, filename=target.name, media_type=media_type)

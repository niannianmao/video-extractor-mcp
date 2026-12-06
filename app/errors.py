"""结构化错误码与异常定义，便于 AI Agent 根据错误类型自动决策。"""

from enum import Enum


class ErrorCode(str, Enum):
    INVALID_URL = "INVALID_URL"
    COOKIE_REQUIRED = "COOKIE_REQUIRED"
    UNSUPPORTED_PLATFORM = "UNSUPPORTED_PLATFORM"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    FFMPEG_MISSING = "FFMPEG_MISSING"
    NETWORK_ERROR = "NETWORK_ERROR"
    PARSE_FAILED = "PARSE_FAILED"
    DOWNLOAD_FAILED = "DOWNLOAD_FAILED"
    UNAUTHORIZED = "UNAUTHORIZED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class VideoExtractorError(Exception):
    """带结构化错误码的业务异常。"""

    def __init__(self, message: str, error_code: ErrorCode | None = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code or classify_error(message)


def classify_error(message: str, default: ErrorCode = ErrorCode.PARSE_FAILED) -> ErrorCode:
    """根据异常文本推断结构化错误码。"""
    lower = (message or "").lower()

    if any(k in lower for k in ("未在输入中找到有效", "无效链接", "invalid url", "仅支持 http/https")):
        return ErrorCode.INVALID_URL

    if any(
        k in lower
        for k in (
            "cookie",
            "fresh cookies",
            "s_v_web_id",
            "argussecurityplugin",
            "uifid",
            "login required",
            "sign in",
            "需要登录",
            "登录后",
            "403 forbidden",
        )
    ):
        return ErrorCode.COOKIE_REQUIRED

    if any(k in lower for k in ("超过限制", "too large", "exceeds limit")):
        return ErrorCode.FILE_TOO_LARGE

    if any(k in lower for k in ("unsupported url", "不支持的平台", "unsupported platform")):
        return ErrorCode.UNSUPPORTED_PLATFORM

    if any(k in lower for k in ("ffmpeg",)):
        return ErrorCode.FFMPEG_MISSING

    if any(
        k in lower
        for k in (
            "timeout",
            "timed out",
            "connection",
            "connecterror",
            "proxy",
            "ssl",
            "dns",
            "network",
            "remoteprotocolerror",
            "readerror",
        )
    ):
        return ErrorCode.NETWORK_ERROR

    return default

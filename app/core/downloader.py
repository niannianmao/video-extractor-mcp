"""将视频直链下载到本地；遇到分离音视频流时用 ffmpeg 合并。"""

import logging
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from app.config import Settings, get_settings
from app.core.parser import ParseError
from app.errors import ErrorCode, classify_error
from app.models import DownloadResult, VideoInfo

logger = logging.getLogger(__name__)

REFERERS = {
    "douyin": "https://www.douyin.com/",
    "tiktok": "https://www.tiktok.com/",
    "kuaishou": "https://www.kuaishou.com/",
    "xiaohongshu": "https://www.xiaohongshu.com/",
    "bilibili": "https://www.bilibili.com/",
    "wechat": "https://channels.weixin.qq.com/",
}

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


class VideoDownloader:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def download(
        self,
        info: VideoInfo,
        filename: str | None = None,
        base_url: str = "",
    ) -> DownloadResult:
        if not info.video_url:
            raise ParseError("视频直链为空，无法下载")

        ext = self._extension(info.video_url)
        name = self._safe_filename(filename or info.title or f"video_{int(time.time())}") + ext
        target = self._unique_path(name)
        warning = ""

        if info.need_merge and info.audio_url:
            written, warning = self._download_with_merge(info, target)
        else:
            written = self._download_stream(
                info.video_url,
                target,
                self._headers(info, info.extra.get("video_headers")),
            )

        access_path = f"/api/v1/files/{quote(target.name)}"
        return DownloadResult(
            video=info,
            file_path=str(target.resolve()),
            file_name=target.name,
            access_url=f"{base_url.rstrip('/')}{access_path}" if base_url else access_path,
            bytes_written=written,
            warning=warning,
        )

    # ---------- 下载实现 ----------
    def _download_stream(self, url: str, target: Path, headers: dict[str, str]) -> int:
        written = 0
        limit = self.settings.MAX_VIDEO_SIZE_MB * 1024 * 1024
        proxy = self.settings.proxy_url
        try:
            with httpx.Client(
                timeout=self.settings.REQUEST_TIMEOUT,
                follow_redirects=True,
                proxy=proxy,
                headers=headers,
            ) as client:
                with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length") or 0)
                    if limit and total > limit:
                        raise ParseError(
                            f"视频体积 {total / 1048576:.1f}MB 超过限制 {self.settings.MAX_VIDEO_SIZE_MB}MB",
                            error_code=ErrorCode.FILE_TOO_LARGE,
                        )
                    with target.open("wb") as fh:
                        for chunk in resp.iter_bytes(chunk_size=64 * 1024):
                            fh.write(chunk)
                            written += len(chunk)
                            if limit and written > limit:
                                fh.close()
                                target.unlink(missing_ok=True)
                                raise ParseError(
                                    "视频体积超过限制，已中止下载",
                                    error_code=ErrorCode.FILE_TOO_LARGE,
                                )
        except ParseError:
            target.unlink(missing_ok=True)
            raise
        except Exception as exc:
            target.unlink(missing_ok=True)
            msg = f"下载失败：{exc}"
            raise ParseError(msg, error_code=classify_error(msg, default=ErrorCode.DOWNLOAD_FAILED)) from exc
        return written

    def _download_with_merge(self, info: VideoInfo, target: Path) -> tuple[int, str]:
        video_tmp = target.with_name(target.stem + ".video.part")
        audio_tmp = target.with_name(target.stem + ".audio.part")
        try:
            video_bytes = self._download_stream(
                info.video_url, video_tmp, self._headers(info, info.extra.get("video_headers"))
            )
            audio_bytes = self._download_stream(
                info.audio_url, audio_tmp, self._headers(info, info.extra.get("audio_headers"))
            )
        except Exception:
            video_tmp.unlink(missing_ok=True)
            audio_tmp.unlink(missing_ok=True)
            raise

        if not shutil.which("ffmpeg"):
            shutil.move(str(video_tmp), str(target))
            audio_tmp.unlink(missing_ok=True)
            return video_bytes, "未检测到 ffmpeg，仅保存视频流（无声音）"

        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(video_tmp),
            "-i", str(audio_tmp),
            "-c", "copy",
            "-movflags", "+faststart",
            str(target),
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=600)  # noqa: S603
            if not target.exists() or target.stat().st_size == 0:
                raise RuntimeError("ffmpeg 输出文件为空")
            return video_bytes + audio_bytes, ""
        except Exception as exc:  # noqa: BLE001
            logger.warning("ffmpeg 合并失败，降级为仅视频流: %s", exc)
            shutil.move(str(video_tmp), str(target))
            audio_tmp.unlink(missing_ok=True)
            return video_bytes, f"音视频合并失败（{exc}），仅保存视频流（无声音）"
        finally:
            video_tmp.unlink(missing_ok=True)
            audio_tmp.unlink(missing_ok=True)

    # ---------- 工具 ----------
    def _headers(self, info: VideoInfo, extra_headers: object) -> dict[str, str]:
        headers: dict[str, str] = {"User-Agent": UA, "Referer": REFERERS.get(info.platform, "")}
        if isinstance(extra_headers, dict):
            headers.update({str(k): str(v) for k, v in extra_headers.items()})
        return headers

    def _unique_path(self, name: str) -> Path:
        target = self.settings.download_path / name
        counter = 1
        while target.exists():
            stem = Path(name).stem
            name = f"{stem}_{counter}{target.suffix}"
            target = self.settings.download_path / name
            counter += 1
        return target

    @staticmethod
    def _safe_filename(name: str) -> str:
        cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip(" .")
        cleaned = re.sub(r"\s+", " ", cleaned)
        return (cleaned or "video")[:120]

    @staticmethod
    def _extension(url: str) -> str:
        try:
            path = urlparse(url).path.lower()
        except Exception:
            return ".mp4"
        for ext in (".mp4", ".mov", ".webm", ".mkv", ".avi", ".flv"):
            if path.endswith(ext):
                return ext
        return ".mp4"

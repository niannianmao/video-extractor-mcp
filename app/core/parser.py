"""统一视频解析器。

抖音优先走分享页 SSR 适配器（无需 cookie，绕开 yt-dlp 的 s_v_web_id 要求）。
其他平台优先使用 yt-dlp，失败时用 HTTP 兜底适配器。
"""

import json
import logging
import re
import uuid
from typing import Any

import httpx
import yt_dlp

from app.config import Settings, get_settings
from app.core.share import detect_platform, extract_url
from app.errors import ErrorCode, VideoExtractorError, classify_error
from app.models import VideoInfo

logger = logging.getLogger(__name__)


class ParseError(VideoExtractorError):
    """解析失败。"""


class VideoParser:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    # ---------- 对外入口 ----------
    def parse(self, raw_input: str) -> VideoInfo:
        try:
            url = extract_url(raw_input)
        except ValueError as exc:
            raise ParseError(str(exc), error_code=ErrorCode.INVALID_URL) from exc
        platform = detect_platform(url)
        last_error: Exception | None = None

        # 抖音先用分享页 SSR 解析：yt-dlp 现在要求 s_v_web_id cookie，
        # 而分享页二次请求会带上完整的作品数据，无需 cookie。
        if platform == "douyin":
            try:
                result = self._douyin_share(url, url)
                if result and result.video_url:
                    return result
            except Exception as exc:  # noqa: BLE001
                logger.warning("抖音分享页解析失败，尝试其他方式: %s", exc)
                last_error = exc

        try:
            info = self._extract_with_ytdlp(url)
            result = self._to_video_info(info, url, platform)
            if result.video_url:
                return result
            last_error = ParseError("yt-dlp 未返回可用视频直链")
        except Exception as exc:  # noqa: BLE001 - 需要兜底所有 extractor 异常
            logger.warning("yt-dlp 解析失败，尝试兜底适配器: %s", exc)
            last_error = exc

        try:
            fallback = self._fallback(url, platform, url)
            if fallback and fallback.video_url:
                return fallback
        except Exception as exc:  # noqa: BLE001
            logger.warning("兜底适配器失败: %s", exc)
            last_error = exc

        msg = f"无法解析该视频链接：{last_error}"
        raise ParseError(msg, error_code=classify_error(msg, default=ErrorCode.PARSE_FAILED))

    # ---------- yt-dlp ----------
    def _extract_with_ytdlp(self, url: str) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "socket_timeout": self.settings.REQUEST_TIMEOUT,
            "retries": 2,
            "fragment_retries": 2,
        }
        cookie_path = self.settings.cookie_path
        if cookie_path:
            opts["cookiefile"] = str(cookie_path)
        if self.settings.proxy_url:
            opts["proxy"] = self.settings.proxy_url

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            raise ParseError("yt-dlp 返回空信息")
        return info

    def _to_video_info(self, info: dict[str, Any], raw_url: str, platform: str) -> VideoInfo:
        formats = info.get("formats") or []
        video_fmt, audio_fmt = self._pick_formats(formats, info)

        video_url = video_fmt.get("url") or info.get("url") or ""
        audio_url = audio_fmt.get("url") if audio_fmt else ""
        if platform in {"douyin", "tiktok"}:
            video_url = self._strip_watermark(video_url)

        description = info.get("description") or ""
        title = info.get("title") or (description[:120] if isinstance(description, str) else "")
        size = int(
            video_fmt.get("filesize")
            or video_fmt.get("filesize_approx")
            or info.get("filesize")
            or 0
        )
        if audio_fmt:
            size += int(audio_fmt.get("filesize") or audio_fmt.get("filesize_approx") or 0)

        return VideoInfo(
            platform=platform,
            video_url=video_url,
            audio_url=audio_url,
            need_merge=bool(audio_url),
            title=str(title),
            author=str(info.get("uploader") or info.get("channel") or info.get("creator") or ""),
            cover_url=str(info.get("thumbnail") or ""),
            duration=float(info.get("duration") or 0),
            size=size,
            raw_url=raw_url,
            extra={
                "extractor": info.get("extractor_key") or info.get("extractor") or "",
                "webpage_url": info.get("webpage_url") or raw_url,
                "format_id": video_fmt.get("format_id") or "",
                "audio_format_id": (audio_fmt or {}).get("format_id") or "",
                "format_count": len(formats),
                "description": description[:500] if isinstance(description, str) else "",
                "video_headers": video_fmt.get("http_headers") or {},
                "audio_headers": (audio_fmt or {}).get("http_headers") or {},
            },
        )

    @staticmethod
    def _pick_formats(
        formats: list[dict[str, Any]], info: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """优先选单文件；若平台分离音视频（如 B站 DASH），选最佳视频+音频流。"""

        def score_video(fmt: dict[str, Any]) -> float:
            height = fmt.get("height") or 0
            ext = fmt.get("ext") or ""
            size = fmt.get("filesize") or fmt.get("filesize_approx") or 0
            return height + (200 if ext == "mp4" else 0) + min(size / 1_000_000, 30)

        progressive = [
            f for f in formats
            if f.get("url") and f.get("vcodec") != "none" and f.get("acodec") != "none"
        ]
        if progressive:
            return max(progressive, key=score_video), None

        videos = [
            f for f in formats
            if f.get("url") and f.get("vcodec") != "none" and f.get("acodec") == "none"
        ]
        audios = [
            f for f in formats
            if f.get("url") and f.get("acodec") != "none" and f.get("vcodec") == "none"
        ]
        if not videos:
            return info, None
        best_video = max(videos, key=score_video)
        best_audio = max(audios, key=lambda f: f.get("abr") or f.get("tbr") or 0) if audios else None
        return best_video, best_audio

    @staticmethod
    def _strip_watermark(url: str) -> str:
        """抖音 playwm -> play，是获取无水印源的常见方式。"""
        if not url:
            return url
        url = re.sub(r"/playwm(?=/)", "/play", url)
        url = re.sub(r"playwm\.", "play.", url)
        return url

    # ---------- 兜底适配器 ----------
    def _fallback(self, url: str, platform: str, raw_url: str) -> VideoInfo | None:
        final_url = self._resolve_redirect(url)
        if platform == "kuaishou":
            result = self._kuaishou_api(final_url, raw_url)
            if result:
                return result
        return self._html_mp4(final_url, raw_url, platform)

    def _client(self) -> httpx.Client:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            )
        }
        proxy = self.settings.proxy_url
        return httpx.Client(
            headers=headers,
            timeout=self.settings.REQUEST_TIMEOUT,
            follow_redirects=True,
            proxy=proxy,
        )

    def _resolve_redirect(self, url: str) -> str:
        try:
            with self._client() as client:
                resp = client.get(url)
                return str(resp.url)
        except Exception as exc:  # noqa: BLE001
            logger.warning("解析短链重定向失败: %s", exc)
            return url

    def _douyin_share(self, url: str, raw_url: str) -> VideoInfo | None:
        """通过 iesdouyin 分享页的 SSR 数据解析抖音视频，无需 cookie。

        要点：
        1. 短链要先重定向拿到 aweme_id（/video/<id> 或 /note/<id>）。
        2. 分享页第一次请求通常是空壳，第二次请求才会带上 videoInfoRes。
        3. 用移动端 UA，解析 window._ROUTER_DATA。
        4. playwm 换成 play 得到无水印直链。
        """
        final_url = self._resolve_redirect(url)
        match = re.search(r"/(?:video|note)/(\d+)", final_url)
        if not match:
            return None
        aweme_id = match.group(1)

        mobile_ua = (
            "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36"
        )
        share_url = f"https://www.iesdouyin.com/share/video/{aweme_id}/"
        item: dict[str, Any] | None = None
        with httpx.Client(
            headers={"User-Agent": mobile_ua},
            timeout=self.settings.REQUEST_TIMEOUT,
            follow_redirects=True,
            proxy=self.settings.proxy_url,
        ) as client:
            # 第一次请求预热 cookie（ttwid），第二次才有完整 SSR 数据
            for _ in range(2):
                try:
                    resp = client.get(share_url)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("抖音分享页请求失败: %s", exc)
                    continue
                item = self._parse_douyin_router_data(resp.text)
                if item:
                    break

        if not item:
            return None
        return self._douyin_item_to_info(item, aweme_id, raw_url)

    @staticmethod
    def _parse_douyin_router_data(html: str) -> dict[str, Any] | None:
        """从分享页 HTML 中提取 window._ROUTER_DATA 里的作品对象。"""
        match = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", html, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(1))
        except Exception:  # noqa: BLE001
            return None
        page = (data.get("loaderData") or {}).get("video_(id)/page") or {}
        items = (page.get("videoInfoRes") or {}).get("item_list") or []
        return items[0] if items and isinstance(items[0], dict) else None

    def _douyin_item_to_info(
        self, item: dict[str, Any], aweme_id: str, raw_url: str
    ) -> VideoInfo | None:
        """把抖音作品对象转成统一的 VideoInfo。"""
        video = item.get("video") or {}
        url_list = (video.get("play_addr") or {}).get("url_list") or []
        if not url_list:
            url_list = (video.get("download_addr") or {}).get("url_list") or []
        if not url_list:
            return None
        video_url = self._strip_watermark(url_list[0])

        cover_list = (video.get("cover") or {}).get("url_list") or []
        if not cover_list:
            cover_list = ((video.get("origin_cover") or {}).get("url_list")) or []
        author = item.get("author") or {}
        duration = video.get("duration") or 0
        # 抖音 duration 单位是毫秒
        duration_sec = float(duration) / 1000 if duration > 10000 else float(duration)

        return VideoInfo(
            platform="douyin",
            video_url=video_url,
            title=str(item.get("desc") or ""),
            author=str(author.get("nickname") or ""),
            cover_url=str(cover_list[0]) if cover_list else "",
            duration=duration_sec,
            size=0,
            raw_url=raw_url,
            extra={
                "aweme_id": aweme_id,
                "source": "iesdouyin_share_ssr",
                "webpage_url": f"https://www.douyin.com/video/{aweme_id}",
            },
        )

    def _kuaishou_api(self, url: str, raw_url: str) -> VideoInfo | None:
        """使用快手 web graphql 接口解析作品。"""
        match = re.search(r"/(?:short-video|f|video)/([A-Za-z0-9_-]{8,})", url)
        if not match:
            return None
        photo_id = match.group(1)
        query = """
        query visionVideoDetail($photoId: String, $page: String) {
          visionVideoDetail(photoId: $photoId, page: $page) {
            photoId
            caption
            viewCount
            likeCount
            timestamp
            author { id name }
            coverUrls { url }
            video { id duration src manifest { adaptationSet { representation { url } } } }
          }
        }
        """
        payload = {
            "operationName": "visionVideoDetail",
            "variables": {"photoId": photo_id, "page": "detail"},
            "query": query,
        }
        with self._client() as client:
            resp = client.post(
                "https://www.kuaishou.com/graphql",
                json=payload,
                cookies={"did": "web_" + uuid.uuid4().hex},
                headers={
                    "Referer": "https://www.kuaishou.com/",
                    "Content-Type": "application/json",
                },
            )
            try:
                body = resp.json()
            except Exception:  # noqa: BLE001
                return None

        detail = (((body.get("data") or {}).get("visionVideoDetail")) or {})
        video = detail.get("video") or {}
        video_url = video.get("src") or ""
        if not video_url:
            for adaptation in (video.get("manifest") or {}).get("adaptationSet") or []:
                for rep in adaptation.get("representation") or []:
                    if rep.get("url"):
                        video_url = rep["url"]
                        break
                if video_url:
                    break
        if not video_url:
            return None
        covers = detail.get("coverUrls") or []
        author = detail.get("author") or {}
        return VideoInfo(
            platform="kuaishou",
            video_url=video_url,
            title=str(detail.get("caption") or ""),
            author=str(author.get("name") or ""),
            cover_url=str(covers[0].get("url") or "") if covers else "",
            duration=float(video.get("duration") or 0) / 1000 if video.get("duration") else 0,
            size=0,
            raw_url=raw_url,
            extra={"photo_id": photo_id, "source": "kuaishou_graphql"},
        )

    def _html_mp4(self, url: str, raw_url: str, platform: str) -> VideoInfo | None:
        """从页面 HTML/JSON 中扫描 mp4 直链。"""
        with self._client() as client:
            resp = client.get(url)
            text = resp.text
        text = text.replace("\\u002F", "/").replace("\\/", "/")
        match = re.search(r"https?://[^\"'\s\\]+\.(?:mp4|mov|webm)[^\"'\s\\]*", text)
        if not match:
            return None
        video_url = match.group(0)
        if platform in {"douyin", "tiktok"}:
            video_url = self._strip_watermark(video_url)
        return VideoInfo(
            platform=platform,
            video_url=video_url,
            title="",
            author="",
            cover_url="",
            duration=0,
            size=0,
            raw_url=raw_url,
            extra={"source": "html_scan", "page_url": url},
        )

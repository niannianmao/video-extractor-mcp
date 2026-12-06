import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.cli import _normalize_argv, run_cli
from app.config import Settings, get_settings
from app.core.cleanup import cleanup_expired_files
from app.core.parser import ParseError, VideoParser
from app.errors import ErrorCode, classify_error
from app.main import app
from app.mcp_server import list_platforms_tool, parse_video_tool
from app.models import VideoInfo


class ErrorClassificationTests(unittest.TestCase):
    def test_classify_cookie_required(self):
        self.assertEqual(
            classify_error("Fresh cookies (not necessarily logged in) are needed"),
            ErrorCode.COOKIE_REQUIRED,
        )
        self.assertEqual(
            classify_error("Blocked by ArgusSecurityPlugin Uifid Not Found"),
            ErrorCode.COOKIE_REQUIRED,
        )

    def test_classify_invalid_url(self):
        self.assertEqual(
            classify_error("未在输入中找到有效链接"),
            ErrorCode.INVALID_URL,
        )

    def test_classify_file_too_large(self):
        self.assertEqual(
            classify_error("视频体积 200MB 超过限制 100MB"),
            ErrorCode.FILE_TOO_LARGE,
        )

    def test_classify_network_error(self):
        self.assertEqual(
            classify_error("ConnectError: timed out"),
            ErrorCode.NETWORK_ERROR,
        )


class CleanupTests(unittest.TestCase):
    def test_cleanup_expired_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            old_file = base / "old.mp4"
            new_file = base / "new.mp4"
            keep_file = base / ".gitkeep"
            old_file.write_bytes(b"old")
            new_file.write_bytes(b"new")
            keep_file.write_bytes(b"")

            old_mtime = time.time() - 3600
            os.utime(old_file, (old_mtime, old_mtime))
            os.utime(keep_file, (old_mtime, old_mtime))

            removed = cleanup_expired_files(base, ttl_minutes=30)
            self.assertEqual(removed, 1)
            self.assertFalse(old_file.exists())
            self.assertTrue(new_file.exists())
            self.assertTrue(keep_file.exists())


class CliTests(unittest.TestCase):
    def test_normalize_legacy_argv(self):
        self.assertEqual(_normalize_argv(["https://v.douyin.com/abc"]), ["parse", "https://v.douyin.com/abc"])
        self.assertEqual(
            _normalize_argv(["https://v.douyin.com/abc", "--download"]),
            ["download", "https://v.douyin.com/abc"],
        )

    def test_cli_platforms_outputs_valid_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = run_cli(["platforms", "--compact"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertIn("douyin", payload["platforms"])

    def test_cli_parse_invalid_url_returns_error_json_to_stderr(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run_cli(["parse", "no-link-here"])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue().strip(), "")
        payload = json.loads(err.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_code"], ErrorCode.INVALID_URL.value)


class ApiAuthAndMcpTests(unittest.TestCase):
    def test_mcp_list_platforms(self):
        res = list_platforms_tool()
        self.assertTrue(res["ok"])
        self.assertIn("bilibili", res["platforms"])

    def test_mcp_parse_invalid_url(self):
        res = parse_video_tool("not a url")
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_code"], ErrorCode.INVALID_URL.value)

    def test_mcp_parse_strips_internal_headers(self):
        fake_info = VideoInfo(
            platform="bilibili",
            video_url="https://example.com/v.mp4",
            extra={
                "extractor": "BiliBili",
                "video_headers": {"Cookie": "secret=1", "User-Agent": "UA"},
                "audio_headers": {"Referer": "https://www.bilibili.com/"},
            },
        )
        with patch("app.core.service.VideoParser.parse", return_value=fake_info):
            res = parse_video_tool("https://www.bilibili.com/video/BV1xx")
        self.assertTrue(res["ok"])
        self.assertNotIn("video_headers", res["video"]["extra"])
        self.assertNotIn("audio_headers", res["video"]["extra"])
        self.assertEqual(res["video"]["extra"]["extractor"], "BiliBili")
        # 原始 VideoInfo 保持不变（供内部下载器使用）
        self.assertIn("video_headers", fake_info.extra)

    def test_douyin_fallback_does_not_retry_share_twice(self):
        parser = VideoParser()
        with (
            patch.object(parser, "_douyin_share", return_value=None) as mock_share,
            patch.object(parser, "_extract_with_ytdlp", side_effect=RuntimeError("yt-dlp failed")),
            patch.object(parser, "_resolve_redirect", return_value="https://www.douyin.com/video/123"),
            patch.object(parser, "_html_mp4", return_value=None),
        ):
            with self.assertRaises(ParseError):
                parser.parse("https://v.douyin.com/abc/")
        self.assertEqual(mock_share.call_count, 1)

    def test_settings_proxy_url_fallback(self):
        self.assertEqual(Settings(HTTP_PROXY="http://127.0.0.1:7890", HTTPS_PROXY="").proxy_url, "http://127.0.0.1:7890")
        self.assertEqual(
            Settings(HTTP_PROXY="http://127.0.0.1:7890", HTTPS_PROXY="http://127.0.0.1:8888").proxy_url,
            "http://127.0.0.1:8888",
        )
        self.assertIsNone(Settings(HTTP_PROXY="", HTTPS_PROXY="").proxy_url)

    def test_api_key_auth(self):
        get_settings.cache_clear()
        with patch("app.api.routes.get_settings", return_value=Settings(API_KEY="secret-token")):
            client = TestClient(app)

            # /health 不需要鉴权
            r_health = client.get("/api/v1/health")
            self.assertEqual(r_health.status_code, 200)

            # 无凭证访问 /parse 应返回 401
            r_unauth = client.post("/api/v1/parse", json={"url": "no-link"})
            self.assertEqual(r_unauth.status_code, 401)

            # 正确 Bearer Token 通过鉴权并拿到结构化错误码
            r_auth = client.post(
                "/api/v1/parse",
                json={"url": "no-link"},
                headers={"Authorization": "Bearer secret-token"},
            )
            self.assertEqual(r_auth.status_code, 200)
            body = r_auth.json()
            self.assertEqual(body["code"], 1)
            self.assertEqual(body["error_code"], ErrorCode.INVALID_URL.value)
        get_settings.cache_clear()


if __name__ == "__main__":
    unittest.main()

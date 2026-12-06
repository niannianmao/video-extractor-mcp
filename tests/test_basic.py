import unittest

from app.core.downloader import VideoDownloader
from app.core.parser import VideoParser
from app.core.share import detect_platform, extract_url


class ShareTextTests(unittest.TestCase):
    def test_extract_from_douyin_share_text(self):
        text = "7.86 复制打开抖音，看看【测试作品】https://v.douyin.com/iRxxxxx/ 复制此链接"
        self.assertEqual(extract_url(text), "https://v.douyin.com/iRxxxxx/")

    def test_extract_with_chinese_punctuation(self):
        self.assertEqual(extract_url("看看这个 https://b23.tv/abc123，很快"), "https://b23.tv/abc123")

    def test_no_url_raises(self):
        with self.assertRaises(ValueError):
            extract_url("这是一段没有链接的文本")

    def test_platform_detection(self):
        cases = {
            "https://v.douyin.com/abc": "douyin",
            "https://vm.tiktok.com/Zabc": "tiktok",
            "https://v.kuaishou.com/9xyz": "kuaishou",
            "http://xhslink.com/a/abc": "xiaohongshu",
            "https://b23.tv/abc": "bilibili",
            "https://channels.weixin.qq.com/web/pages/video?eid=x": "wechat",
            "https://example.com/a.mp4": "unknown",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(detect_platform(url), expected)


class DouyinShareTests(unittest.TestCase):
    SHARE_HTML = (
        "<html><script>window._ROUTER_DATA = "
        '{"loaderData":{"video_(id)/page":{"videoInfoRes":{"item_list":[{"desc":"测试视频",'
        '"author":{"nickname":"作者A"},"video":{"play_addr":{"url_list":'
        '["https:\\u002F\\u002Faweme.snssdk.com\\u002Faweme\\u002Fv1\\u002Fplaywm\\u002F?video_id=abc"]},'
        '"duration":28608}}]}}}}</script></html>'
    )

    def test_parse_router_data(self):
        item = VideoParser._parse_douyin_router_data(self.SHARE_HTML)
        self.assertIsNotNone(item)
        self.assertEqual(item["desc"], "测试视频")

    def test_parse_router_data_empty_shell(self):
        self.assertIsNone(VideoParser._parse_douyin_router_data("<html></html>"))

    def test_item_to_info(self):
        item = VideoParser._parse_douyin_router_data(self.SHARE_HTML)
        parser = VideoParser()
        info = parser._douyin_item_to_info(item, "123", "https://v.douyin.com/xxx/")
        self.assertEqual(info.platform, "douyin")
        self.assertEqual(info.title, "测试视频")
        self.assertEqual(info.author, "作者A")
        self.assertAlmostEqual(info.duration, 28.608, places=2)
        self.assertIn("/play/?", info.video_url)
        self.assertNotIn("playwm", info.video_url)


class FormatSelectionTests(unittest.TestCase):
    def test_prefers_progressive_mp4(self):
        formats = [
            {"url": "v-only", "vcodec": "avc1", "acodec": "none", "height": 1080},
            {"url": "progressive", "vcodec": "avc1", "acodec": "mp4a", "height": 720, "ext": "mp4"},
        ]
        video, audio = VideoParser._pick_formats(formats, {})
        self.assertEqual(video["url"], "progressive")
        self.assertIsNone(audio)

    def test_picks_best_video_and_audio_for_dash(self):
        formats = [
            {"url": "v360", "vcodec": "avc1", "acodec": "none", "height": 360},
            {"url": "v1080", "vcodec": "avc1", "acodec": "none", "height": 1080},
            {"url": "a64", "vcodec": "none", "acodec": "mp4a", "abr": 64},
            {"url": "a128", "vcodec": "none", "acodec": "mp4a", "abr": 128},
        ]
        video, audio = VideoParser._pick_formats(formats, {})
        self.assertEqual(video["url"], "v1080")
        self.assertEqual(audio["url"], "a128")

    def test_watermark_strip(self):
        self.assertEqual(
            VideoParser._strip_watermark("https://x/aweme/v1/playwm/?a=1"),
            "https://x/aweme/v1/play/?a=1",
        )


class DownloaderTests(unittest.TestCase):
    def test_safe_filename(self):
        self.assertEqual(VideoDownloader._safe_filename('a/b:c* d?.mp4'), 'a_b_c_ d_.mp4')
        self.assertEqual(VideoDownloader._safe_filename('   '), 'video')

    def test_extension(self):
        self.assertEqual(VideoDownloader._extension("https://x/a.MP4?t=1"), ".mp4")
        self.assertEqual(VideoDownloader._extension("https://x/a"), ".mp4")


if __name__ == "__main__":
    unittest.main()

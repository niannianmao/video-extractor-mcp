"""从分享口令/文本中提取真实链接，并识别平台。"""

import re
from urllib.parse import urlparse, unquote

URL_RE = re.compile(r"""https?://[^\s，。；、"'"'\]）)]+""", re.IGNORECASE)

# 常见短链域名 -> 平台
SHORT_DOMAIN_MAP = {
    "v.douyin.com": "douyin",
    "www.douyin.com": "douyin",
    "douyin.com": "douyin",
    "www.tiktok.com": "tiktok",
    "vm.tiktok.com": "tiktok",
    "vt.tiktok.com": "tiktok",
    "v.kuaishou.com": "kuaishou",
    "www.kuaishou.com": "kuaishou",
    "kuaishou.com": "kuaishou",
    "xhslink.com": "xiaohongshu",
    "www.xiaohongshu.com": "xiaohongshu",
    "xiaohongshu.com": "xiaohongshu",
    "b23.tv": "bilibili",
    "www.bilibili.com": "bilibili",
    "bilibili.com": "bilibili",
    "weixin.qq.com": "wechat",
    "channels.weixin.qq.com": "wechat",
    "mp.weixin.qq.com": "wechat",
}


def extract_url(text: str) -> str:
    """从任意分享文本中抽出第一个 http(s) 链接。"""
    raw = (text or "").strip()
    matched = URL_RE.search(raw)
    if not matched:
        raise ValueError("未在输入内容中找到有效链接，请检查分享口令是否完整")
    url = matched.group(0).rstrip(".,;!?，。；！？")
    return unquote(url)


def detect_platform(url: str) -> str:
    """根据域名判断平台。"""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return "unknown"
    if host in SHORT_DOMAIN_MAP:
        return SHORT_DOMAIN_MAP[host]
    for domain, platform in SHORT_DOMAIN_MAP.items():
        if host.endswith("." + domain) or host == domain:
            return platform
    if "douyin" in host:
        return "douyin"
    if "tiktok" in host:
        return "tiktok"
    if "kuaishou" in host:
        return "kuaishou"
    if "xiaohongshu" in host or "xhslink" in host:
        return "xiaohongshu"
    if "bilibili" in host or host == "b23.tv":
        return "bilibili"
    if "weixin.qq.com" in host or "wechat" in host:
        return "wechat"
    return "unknown"

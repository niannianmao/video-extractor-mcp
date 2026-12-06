"""平台标识与说明。"""

SUPPORTED_PLATFORMS = {
    "douyin": {
        "name": "抖音",
        "domains": ["v.douyin.com", "www.douyin.com", "iesdouyin.com"],
        "notes": "支持分享口令/短链；有水印链接会尝试转换为无水印源。",
    },
    "tiktok": {
        "name": "TikTok",
        "domains": ["vm.tiktok.com", "vt.tiktok.com", "www.tiktok.com"],
        "notes": "部分地区可能需要代理。",
    },
    "kuaishou": {
        "name": "快手",
        "domains": ["v.kuaishou.com", "www.kuaishou.com"],
        "notes": "支持短链与作品链接。",
    },
    "xiaohongshu": {
        "name": "小红书",
        "domains": ["xhslink.com", "www.xiaohongshu.com"],
        "notes": "部分内容需要配置 cookie。",
    },
    "bilibili": {
        "name": "哔哩哔哩",
        "domains": ["b23.tv", "www.bilibili.com"],
        "notes": "支持短视频与常规视频。",
    },
    "wechat": {
        "name": "微信视频号",
        "domains": ["channels.weixin.qq.com", "weixin.qq.com"],
        "notes": "视频号限制较多，通常需要有效 cookie。",
    },
}

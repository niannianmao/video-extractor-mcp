from typing import Any, Optional
from pydantic import BaseModel, Field


class VideoInfo(BaseModel):
    """解析出的视频信息。"""

    platform: str = Field(description="平台标识：douyin/tiktok/kuaishou/xiaohongshu/bilibili/wechat/unknown")
    video_url: str = Field(description="视频直链（可下载的无水印地址，尽力而为）")
    audio_url: str = Field(default="", description="音频直链；仅当平台把音视频拆分为两条流时提供")
    need_merge: bool = Field(default=False, description="是否需要合并音视频流才能得到完整视频")
    title: str = Field(default="", description="视频标题/描述")
    author: str = Field(default="", description="作者昵称")
    cover_url: str = Field(default="", description="封面地址")
    duration: float = Field(default=0, description="时长（秒）")
    size: int = Field(default=0, description="文件体积（字节），未知为 0")
    raw_url: str = Field(default="", description="用户提供的原始链接")
    extra: dict[str, Any] = Field(default_factory=dict, description="平台原始扩展信息")


class ParseRequest(BaseModel):
    url: str = Field(description="视频链接或分享口令文本")
    with_download: bool = Field(default=False, description="是否同时下载到本地")
    filename: Optional[str] = Field(default=None, description="下载时的自定义文件名（不含扩展名）")


class DownloadRequest(BaseModel):
    url: str = Field(description="视频链接或分享口令文本")
    filename: Optional[str] = Field(default=None, description="自定义文件名（不含扩展名）")


class ApiResponse(BaseModel):
    code: int = 0
    error_code: Optional[str] = Field(default=None, description="结构化错误码，成功时为 None")
    message: str = "success"
    data: Optional[Any] = None


class DownloadResult(BaseModel):
    video: VideoInfo
    file_path: str = Field(description="服务器本地绝对路径")
    file_name: str = Field(description="文件名")
    access_url: str = Field(description="可通过 HTTP 访问该文件的地址")
    bytes_written: int = 0
    warning: str = Field(default="", description="非致命提示，例如音视频合并失败时只保留画面")

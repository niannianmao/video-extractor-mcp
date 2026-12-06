"""MCP Server 入口，供 Claude Desktop、Cursor、Antigravity 等 AI 客户端调用。

启动示例：
    # stdio 模式（本地 MCP 客户端默认）
    video-extract-mcp

    # Streamable HTTP 模式（远程/容器部署）
    video-extract-mcp --transport streamable-http --host 0.0.0.0 --port 8001
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerClass
    _IS_MCP_V2 = True
except ImportError:  # pragma: no cover - 兼容 mcp 1.x
    from mcp.server.fastmcp import FastMCP as _MCPServerClass  # type: ignore[no-redef]
    _IS_MCP_V2 = False

from app.core.service import (
    download_video_payload,
    parse_video_payload,
    platforms_payload,
)

# stdio 模式下禁止向 stdout 输出日志，避免污染 JSON-RPC 通信
logging.basicConfig(
    level=logging.WARNING,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def parse_video_tool(url: str) -> dict[str, Any]:
    """解析短视频链接或分享口令，返回无水印直链与元信息（不落盘）。"""
    return parse_video_payload(url)


def download_video_tool(
    url: str,
    filename: str | None = None,
    output_dir: str | None = None,
) -> dict[str, Any]:
    """解析并下载视频到本地文件；音视频分离的平台（如 B 站）会自动调用 ffmpeg 合并。"""
    return download_video_payload(url=url, filename=filename, output_dir=output_dir)


def list_platforms_tool() -> dict[str, Any]:
    """返回当前支持的短视频平台列表与使用说明。"""
    return platforms_payload()


def create_mcp_server(host: str = "127.0.0.1", port: int = 8001) -> _MCPServerClass:
    init_kwargs: dict[str, Any] = {
        "name": "video-extractor-mcp",
        "instructions": (
            "Short-video extraction and download server supporting Douyin, TikTok, "
            "Kuaishou, Xiaohongshu, Bilibili, and WeChat Channels. "
            "Use parse_video to inspect metadata and direct URLs without downloading; "
            "use download_video to save a complete playable file (required when need_merge is true, e.g. Bilibili)."
        ),
    }
    if not _IS_MCP_V2:
        init_kwargs["host"] = host
        init_kwargs["port"] = port

    mcp = _MCPServerClass(**init_kwargs)

    @mcp.tool(
        name="parse_video",
        description=(
            "Parse a short-video URL or raw share text (e.g. Douyin/TikTok/Bilibili/Kuaishou/Xiaohongshu/WeChat) "
            "and return metadata plus watermark-free direct video URL without downloading."
        ),
    )
    def parse_video(url: str) -> dict[str, Any]:
        return parse_video_tool(url)

    @mcp.tool(
        name="download_video",
        description=(
            "Parse and download a short video to local disk. Automatically merges separate video and audio "
            "streams with ffmpeg (e.g. Bilibili DASH). Optionally specify filename (without extension) and output_dir."
        ),
    )
    def download_video(
        url: str,
        filename: str | None = None,
        output_dir: str | None = None,
    ) -> dict[str, Any]:
        return download_video_tool(url=url, filename=filename, output_dir=output_dir)

    @mcp.tool(
        name="list_platforms",
        description="List all supported video platforms, their domains, and usage notes.",
    )
    def list_platforms() -> dict[str, Any]:
        return list_platforms_tool()

    return mcp


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Run video-extractor MCP server")
    ap.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default="stdio",
        help="MCP transport mode (default: stdio)",
    )
    ap.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP/SSE transport")
    ap.add_argument("--port", type=int, default=8001, help="Bind port for HTTP/SSE transport")
    args = ap.parse_args(argv)

    server = create_mcp_server(host=args.host, port=args.port)
    if _IS_MCP_V2 and args.transport != "stdio":
        server.run(transport=args.transport, host=args.host, port=args.port)
    else:
        server.run(transport=args.transport)


if __name__ == "__main__":
    main()

"""面向 AI Agent 与终端用户的标准化 CLI。

用法示例：
    video-extract parse "https://v.douyin.com/xxxxx/"
    video-extract download "https://www.bilibili.com/video/BV1GJ411x7h7" --output-dir ./out
    video-extract platforms

兼容旧用法：
    python cli.py "https://v.douyin.com/xxxxx/" [--download]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from app.core.service import (
    download_video_payload,
    parse_video_payload,
    platforms_payload,
)

SUBCOMMANDS = {"parse", "download", "platforms"}


def _dump_json(payload: Any, compact: bool = False) -> str:
    if compact:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="video-extract",
        description="解析并下载短视频（stdout 仅输出 JSON，便于 AI Agent 调用）",
    )
    sub = ap.add_subparsers(dest="command", required=True)

    p_parse = sub.add_parser("parse", help="仅解析视频直链与元信息")
    p_parse.add_argument("url", help="视频链接或分享口令文本")
    p_parse.add_argument("--compact", action="store_true", help="输出紧凑单行 JSON")

    p_dl = sub.add_parser("download", help="解析并下载视频到本地（支持自动合并音视频）")
    p_dl.add_argument("url", help="视频链接或分享口令文本")
    p_dl.add_argument("--filename", default=None, help="自定义文件名（不含扩展名）")
    p_dl.add_argument("--output-dir", default=None, help="自定义输出目录")
    p_dl.add_argument("--compact", action="store_true", help="输出紧凑单行 JSON")

    p_plat = sub.add_parser("platforms", help="查看支持的平台列表")
    p_plat.add_argument("--compact", action="store_true", help="输出紧凑单行 JSON")

    return ap


def _normalize_argv(argv: list[str]) -> list[str]:
    """兼容旧版用法：python cli.py '<url>' [--download] [--filename NAME]"""
    if not argv or argv[0] in SUBCOMMANDS or argv[0] in {"-h", "--help"}:
        return argv
    args = list(argv)
    if "--download" in args:
        args.remove("--download")
        return ["download", *args]
    return ["parse", *args]


def run_cli(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = _build_parser().parse_args(_normalize_argv(raw_argv))
    compact = getattr(args, "compact", False)

    if args.command == "platforms":
        print(_dump_json(platforms_payload(), compact=compact))
        return 0

    if args.command == "parse":
        payload = parse_video_payload(args.url)
        stream = sys.stdout if payload.get("ok") else sys.stderr
        print(_dump_json(payload, compact=compact), file=stream)
        return 0 if payload.get("ok") else 1

    if args.command == "download":
        payload = download_video_payload(
            url=args.url,
            filename=args.filename,
            output_dir=args.output_dir,
        )
        stream = sys.stdout if payload.get("ok") else sys.stderr
        print(_dump_json(payload, compact=compact), file=stream)
        return 0 if payload.get("ok") else 1

    return 2


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == "__main__":
    main()

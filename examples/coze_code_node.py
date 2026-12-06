"""可直接粘贴到 Coze「代码节点」的 Python 示例。

Coze 代码节点约定：定义 async def main(args: dict) -> dict。
输入参数 args 需包含 url（字符串），可选 base_url（你的服务地址）。
依赖：Coze 代码节点内置 requests（若不可用，改用 urllib）。
"""

import json
import urllib.request


async def main(args: dict) -> dict:
    url = args.get("url", "")
    base_url = args.get("base_url", "http://127.0.0.1:8000").rstrip("/")
    if not url:
        return {"code": 1, "message": "缺少 url 参数", "data": {}}

    endpoint = base_url + "/api/v1/parse"
    body = json.dumps({"url": url, "with_download": False}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"code": 1, "message": f"请求解析服务失败：{exc}", "data": {}}

    if payload.get("code") != 0:
        return {"code": 1, "message": payload.get("message", "解析失败"), "data": {}}

    data = payload.get("data") or {}
    return {
        "code": 0,
        "message": "success",
        "data": {
            "platform": data.get("platform", ""),
            "video_url": data.get("video_url", ""),
            "audio_url": data.get("audio_url", ""),
            "need_merge": data.get("need_merge", False),
            "title": data.get("title", ""),
            "author": data.get("author", ""),
            "cover_url": data.get("cover_url", ""),
            "duration": data.get("duration", 0),
        },
    }

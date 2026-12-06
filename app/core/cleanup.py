"""下载目录 TTL 自动清理工具。"""

import logging
import time
from pathlib import Path

logger = logging.getLogger(__name__)


def cleanup_expired_files(download_dir: Path, ttl_minutes: int) -> int:
    """删除 download_dir 中修改时间超过 ttl_minutes 分钟的文件，返回删除数量。"""
    if ttl_minutes <= 0 or not download_dir.exists():
        return 0

    cutoff = time.time() - ttl_minutes * 60
    removed = 0
    for entry in download_dir.iterdir():
        if not entry.is_file() or entry.name.startswith("."):
            continue
        try:
            if entry.stat().st_mtime < cutoff:
                entry.unlink(missing_ok=True)
                removed += 1
        except OSError as exc:
            logger.warning("清理过期文件失败 %s: %s", entry, exc)

    if removed:
        logger.info("已清理 %d 个过期下载文件（TTL=%d 分钟）", removed, ttl_minutes)
    return removed

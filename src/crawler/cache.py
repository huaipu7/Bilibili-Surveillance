"""
B站API响应缓存模块

缓存搜索结果/视频详情/评论到 database/cache/，48小时过期。
避免重复API请求，加速开发调试。
"""
import json
import time
import hashlib
from pathlib import Path

from src.logger import setup_logger

logger = setup_logger("cache")

# 缓存根目录
CACHE_DIR = Path(__file__).parent.parent.parent / "database" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# 默认过期时间：48 小时
DEFAULT_TTL = 172800  # 48 * 3600


def _key_to_path(key: str) -> Path:
    """将缓存键转换为文件路径（MD5 哈希）"""
    h = hashlib.md5(key.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{h}.json"


def get_cache(key: str, ttl: int = DEFAULT_TTL) -> list | dict | None:
    """
    读取缓存，过期返回 None
    key: 缓存键（如 "search_崩铁_p1"）
    ttl: 过期时间秒数，默认 48h
    """
    path = _key_to_path(key)
    if not path.exists():
        return None

    # 检查过期
    age = time.time() - path.stat().st_mtime
    if age > ttl:
        logger.debug(f"缓存过期: {key} ({age:.0f}s > {ttl}s)")
        path.unlink(missing_ok=True)
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.debug(f"缓存命中: {key}")
        return data
    except (json.JSONDecodeError, OSError) as e:
        logger.warning(f"缓存读取失败: {key} - {e}")
        path.unlink(missing_ok=True)
        return None


def set_cache(key: str, data: list | dict) -> bool:
    """写入缓存"""
    path = _key_to_path(key)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.debug(f"缓存写入: {key} ({path.stat().st_size} bytes)")
        return True
    except OSError as e:
        logger.warning(f"缓存写入失败: {key} - {e}")
        return False


def clear_cache() -> int:
    """清空所有缓存，返回删除文件数"""
    count = 0
    for f in CACHE_DIR.glob("*.json"):
        f.unlink()
        count += 1
    logger.info(f"缓存已清空: {count} 个文件")
    return count

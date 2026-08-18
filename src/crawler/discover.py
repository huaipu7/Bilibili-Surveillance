"""
UP主发现模块
首次全量爬取后，自动识别UP主分层候选列表
"""
import time
import random
from typing import Optional

from config import BILIBILI, CREATOR_TRACKING
from src.logger import setup_logger
from src.crawler.scheduler import crawl_by_keywords
from src.crawler.bilibili_api import get_up_follower

logger = setup_logger("discover")


def _enrich_up_followers(up_dict: dict) -> dict:
    """获取UP主粉丝数（逐个获取，relation/stat 接口限制较宽松）"""
    mids = list(up_dict.keys())
    logger.info(f"开始获取 {len(mids)} 个UP主的粉丝数...")

    for i, mid in enumerate(mids):
        logger.info(f"  [{i+1}/{len(mids)}] {up_dict[mid]['name']}")
        follower = get_up_follower(mid)
        up_dict[mid]["follower"] = follower
        logger.info(f"    → 粉丝数: {follower}")
        time.sleep(random.uniform(3, 5))  # 适度间隔

    return up_dict


def discover_creators(pages: int = 2) -> dict:
    """
    首次全量搜索 → 识别UP主分层列表
    返回:
    {
        "high": [...],  高粉丝UP主列表
        "mid": [...],   中粉丝UP主列表
        "low": [...],   低粉丝UP主列表
        "viral": [...], 爆品视频列表
        "all_videos": [...]
        "up_count": int
    }
    """
    videos = crawl_by_keywords(pages=pages)
    logger.info(f"共获取 {len(videos)} 个视频，开始UP主识别...")

    # 按UP主聚合
    up_dict = {}
    for v in videos:
        mid = v.get("mid", 0)
        if not mid:
            continue
        if mid not in up_dict:
            up_dict[mid] = {
                "name": v.get("author", "未知"),
                "mid": mid,
                "follower": 0,  # 待填充
                "videos": [],
                "total_views": 0,
            }
        up_dict[mid]["videos"].append({
            "bvid": v["bvid"],
            "title": v.get("title", ""),
            "view": v.get("view", 0),
            "uri": v.get("uri", ""),
            "pubdate": v.get("pubdate", 0),
        })
        up_dict[mid]["total_views"] += v.get("view", 0)

    # 填充粉丝数
    up_dict = _enrich_up_followers(up_dict)

    # 分层
    high, mid_list, low = [], [], []
    for mid, info in up_dict.items():
        f = info["follower"]
        if f >= CREATOR_TRACKING["high_follower_min"]:
            high.append(info)
        elif f >= CREATOR_TRACKING["mid_follower_min"]:
            mid_list.append(info)
        else:
            low.append(info)

    # 各层排序取Top N
    n = CREATOR_TRACKING["top_n_per_tier"]
    high = sorted(high, key=lambda x: x["follower"], reverse=True)[:n]
    mid_list = sorted(mid_list, key=lambda x: x["follower"], reverse=True)[:n]
    low = sorted(low, key=lambda x: x["follower"], reverse=True)[:n]

    # 检测爆品视频
    viral = []
    for mid, info in up_dict.items():
        for v in info["videos"]:
            ratio = v["view"] / max(info["follower"], 1)
            if ratio >= CREATOR_TRACKING["viral_threshold"]:
                viral.append({
                    **v,
                    "mid": info["mid"],
                    "author": info["name"],
                    "follower": info["follower"],
                    "ratio": round(ratio, 1),
                })
    viral = sorted(viral, key=lambda x: x["ratio"], reverse=True)[:CREATOR_TRACKING["viral_top_n"]]

    logger.info(
        f"分层结果: 高粉丝={len(high)} | 中粉丝={len(mid_list)} | "
        f"低粉丝={len(low)} | 爆品={len(viral)}"
    )

    return {
        "high": high,
        "mid": mid_list,
        "low": low,
        "viral": viral,
        "all_videos": videos,
        "up_count": len(up_dict),
    }

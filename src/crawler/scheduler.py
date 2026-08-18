"""
爬虫调度器
组合搜索 + 详情获取，提供批量采集能力
"""
import time
import random
from typing import Optional

from config import BILIBILI
from src.logger import setup_logger
from src.crawler.bilibili_api import search_videos, get_video_detail, get_comments, get_popular

logger = setup_logger("crawler")


def scan_keywords(keywords: list[str] = None, pages: int = 2,
                  force_refresh: bool = False) -> int:
    """阶段①：仅搜索去重计数，不调用详情/评论API，轻量快速"""
    keywords = keywords or BILIBILI["search_keywords"]
    seen_bvids = set()
    for keyword in keywords:
        for page in range(1, pages + 1):
            results = search_videos(keyword, page=page, no_cache=force_refresh)
            if not results:
                break
            for v in results:
                seen_bvids.add(v["bvid"])
    return len(seen_bvids)


def crawl_by_keywords(keywords: list[str] = None, pages: int = 2,
                      on_progress: callable = None,
                      on_keyword_progress: callable = None,
                      force_refresh: bool = False,
                      comment_pages: int = None) -> list[dict]:
    """
    按关键词搜索视频，获取详情
    返回已去重的视频列表（含UP主粉丝数、评论列表）
    on_progress(msg, current_index, total):
        msg: 进度消息
        current_index: 当前已处理的视频序号（从1开始）
        total: 视频总数（需提前扫描）
    on_keyword_progress(kw_stats: dict):
        kw_stats = {keyword: {"videos": int, "comments": int, "status": "pending"|"running"|"done"}}
    """
    keywords = keywords or BILIBILI["search_keywords"]
    comment_pages = comment_pages or BILIBILI.get("comment_pages", 3)
    seen_bvids = set()
    all_videos = []

    # 关键词状态追踪
    kw_stats = {kw: {"videos": 0, "comments": 0, "status": "pending"} for kw in keywords}

    # 阶段①：扫描计数（内置自动扫描，无需外部调用）
    logger.info("⏳ 正在扫描视频总量...")
    total = scan_keywords(keywords, pages, force_refresh=force_refresh)
    logger.info(f"📊 共 {total} 个不重复视频，开始采集")

    if on_keyword_progress:
        on_keyword_progress(kw_stats)

    for keyword in keywords:
        kw_stats[keyword]["status"] = "running"
        if on_keyword_progress:
            on_keyword_progress(kw_stats)

        for page in range(1, pages + 1):
            results = search_videos(keyword, page=page, no_cache=force_refresh)
            if not results:
                break

            for v in results:
                if v["bvid"] in seen_bvids:
                    continue
                seen_bvids.add(v["bvid"])

                # 获取详情
                detail = get_video_detail(v["bvid"], no_cache=force_refresh)
                current = len(all_videos) + 1  # 当前序号（从1开始）
                kw_stats[keyword]["videos"] += 1

                title_short = (detail or v).get("title", "")[:30]
                d_msg = f"[{current:03d}/{total}] 📄 {v['bvid']} {title_short}"
                logger.info(d_msg)
                if on_progress:
                    on_progress(d_msg, current, total)

                if detail:
                    # 获取评论
                    all_comments = []
                    for cp in range(1, comment_pages + 1):
                        page_comments = get_comments(
                            v["bvid"], page=cp, page_size=20,
                            aid=detail.get("aid"),
                            no_cache=force_refresh,
                        )
                        if not page_comments:
                            break
                        all_comments.extend(page_comments)
                        time.sleep(random.uniform(*BILIBILI["request_interval"]))
                    if all_comments:
                        detail["comments"] = all_comments
                        kw_stats[keyword]["comments"] += len(all_comments)
                        c_msg = f"[{current:03d}/{total}] 💬 获取到 {len(all_comments)} 条评论"
                        if on_progress:
                            on_progress(c_msg, current, total)
                    else:
                        detail["comments"] = []
                    all_videos.append(detail)
                else:
                    all_videos.append(v)

                time.sleep(random.uniform(*BILIBILI["request_interval"]))

        kw_stats[keyword]["status"] = "done"
        if on_keyword_progress:
            on_keyword_progress(kw_stats)

    done_msg = f"✅ 采集完成，共获取 {len(all_videos)} 个不重复视频"
    logger.info(done_msg)
    if on_progress:
        on_progress(done_msg, len(all_videos), total)
    return all_videos


def hot_tracking(force_refresh: bool = False, on_progress: callable = None,
                 comment_pages: int = None) -> list[dict]:
    """
    热门追踪：扫描B站全站热门榜单 → 过滤崩铁相关内容 → 采集详情和评论
    """
    logger.info("🔥 开始热门追踪...")
    popular = get_popular(no_cache=force_refresh)
    if not popular:
        logger.info("热门榜单为空")
        return []

    comment_pages = comment_pages or BILIBILI.get("comment_pages", 3)

    # 过滤：标题/描述包含崩铁相关关键词
    hot_keywords = ["崩坏", "星穹铁道", "崩铁", "流萤", "黄泉", "砂金",
                    "知更鸟", "周日哥", "飞霄", "乱破", "银狼", "星穹"]
    related = []
    for v in popular:
        title_lower = v.get("title", "").lower()
        desc_lower = v.get("description", "").lower()
        if any(kw.lower() in title_lower or kw.lower() in desc_lower for kw in hot_keywords):
            related.append(v)

    if not related:
        logger.info("热门榜单中无崩铁相关内容")
        return []

    logger.info(f"热门榜单中发现 {len(related)} 个崩铁视频，开始采集详情")
    seen = set()
    collected = []
    for i, v in enumerate(related):
        if v["bvid"] in seen:
            continue
        seen.add(v["bvid"])
        detail = get_video_detail(v["bvid"], no_cache=force_refresh)
        current = i + 1
        title_short = (detail or v).get("title", "")[:30]
        d_msg = f"[🔥{current:03d}/{len(related)}] 📄 {v['bvid']} {title_short}"
        logger.info(d_msg)
        if on_progress:
            on_progress(d_msg, current, len(related))

        if detail:
            all_comments = []
            for cp in range(1, comment_pages + 1):
                page_comments = get_comments(
                    v["bvid"], page=cp, page_size=20,
                    aid=detail.get("aid"), no_cache=force_refresh,
                )
                if not page_comments:
                    break
                all_comments.extend(page_comments)
                time.sleep(random.uniform(*BILIBILI["request_interval"]))
            if all_comments:
                detail["comments"] = all_comments
            else:
                detail["comments"] = []
            collected.append(detail)
        else:
            collected.append(v)

        time.sleep(random.uniform(*BILIBILI["request_interval"]))

    done_msg = f"🔥 热门追踪完成: {len(collected)} 个视频"
    logger.info(done_msg)
    if on_progress:
        on_progress(done_msg, len(collected), len(related))
    return collected

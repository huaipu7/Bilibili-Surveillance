"""
为已有视频回填评论 — 遍历所有视频，逐个拉取评论并入库
"""
import sys
import time
sys.path.insert(0, "D:\\Desktop\\ClaudeProjects\\StarRail-Bilibili-Surveillance")

from src.database.models import get_session, Video, Comment
from src.crawler.bilibili_api import get_comments
from src.database.repository import batch_upsert_comments
from src.logger import setup_logger

logger = setup_logger("backfill_comments")


def main():
    session = get_session()
    try:
        all_videos = session.query(Video.bvid).order_by(Video.id).all()
        total = len(all_videos)
        logger.info(f"共 {total} 个视频，开始回填评论...")
    finally:
        session.close()

    ok = 0
    skipped = 0
    for i, (bvid,) in enumerate(all_videos, 1):
        # 检查是否已有评论
        s = get_session()
        try:
            exists = s.query(Comment).filter_by(bvid=bvid).count()
        finally:
            s.close()

        if exists > 0:
            skipped += 1
            logger.info(f"[{i}/{total}] {bvid} 已有 {exists} 条评论，跳过")
            continue

        # 拉取评论（利用已有缓存或重新请求）
        comments = get_comments(bvid, page=1, page_size=10, aid=None, no_cache=False)
        if comments:
            added = batch_upsert_comments(comments)
            logger.info(f"[{i}/{total}] {bvid}: 新增 {added} 条评论")
            ok += 1
        else:
            logger.info(f"[{i}/{total}] {bvid}: 无评论")
            ok += 1  # 算作已处理

        # 避免请求过快
        time.sleep(0.5)

    logger.info(f"回填完成: {ok} 个视频已处理, {skipped} 个跳过")


if __name__ == "__main__":
    main()

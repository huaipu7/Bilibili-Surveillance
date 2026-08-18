"""
一次性脚本：回填所有粉丝数为0的UP主真实粉丝数
"""
import sys
sys.path.insert(0, ".")
import time
import random
from src.database.models import get_session, UpOwner
from src.database.repository import update_owner_follower
from src.crawler.bilibili_api import get_up_follower
from src.logger import setup_logger

logger = setup_logger("backfill")

session = get_session()
try:
    owners = session.query(UpOwner).filter(UpOwner.follower_count == 0).all()
    total = len(owners)
    logger.info(f"需回填粉丝数的UP主: {total} 个")
    updated = 0
    for i, o in enumerate(owners):
        follower = get_up_follower(o.mid)
        if follower:
            update_owner_follower(o.mid, follower)
            updated += 1
            logger.info(f"  [{i+1}/{total}] {o.name}: {follower:,}")
        time.sleep(random.uniform(1.5, 3.5))
    logger.info(f"回填完成: {updated}/{total} 个")
finally:
    session.close()

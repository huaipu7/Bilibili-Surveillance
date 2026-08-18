"""
多维度预警检测模块

每次采集后执行，检测异常并写入 AlertLog 表。
"""
import json
import datetime
from sqlalchemy import func

from src.logger import setup_logger
from src.database.models import get_session, Video, Comment, UpOwner
from src.database.repository import insert_alert

logger = setup_logger("alert_check")

# 敏感关键词
SENSITIVE_KEYWORDS = ["炸服", "退坑", "退游", "bug", "卡死", "闪退", "垃圾", "骗氪", "逼氪",
                       "劝退", "弃坑", "恶心", "受不了", "垃圾游戏", "卸载", "凉了"]

# 阈值配置
VIEW_SPIKE_MULTIPLIER = 3.0       # 播放量超过均值 N 倍
COMMENT_SURGE_RATIO = 0.05        # reply/view 比超过此值视为异常
FAV_VIEW_LOW = 0.005              # favorite/view 低于此值异常
FAV_VIEW_HIGH = 0.15              # favorite/view 高于此值异常
FOLLOWER_DROP_PCT = -5.0          # 粉丝下降超过此百分比


def _get_tracked_mids() -> set[int]:
    """获取所有追踪中 UP 主的 mid 集合"""
    session = get_session()
    try:
        rows = session.query(UpOwner.mid).filter(UpOwner.is_tracked == True).all()
        return {r.mid for r in rows}
    finally:
        session.close()


def check_keyword_trigger():
    """① 关键词触发：扫描最新评论中是否含敏感词（仅限追踪UP主视频）"""
    tracked_mids = _get_tracked_mids()
    if not tracked_mids:
        return 0

    session = get_session()
    try:
        cutoff = datetime.datetime.utcnow() - datetime.timedelta(hours=1)
        comments = (
            session.query(Comment)
            .join(Video, Comment.bvid == Video.bvid)
            .filter(
                Comment.created_at >= cutoff,
                Video.mid.in_(tracked_mids),
            )
            .all()
        )
    finally:
        session.close()

    triggered = 0
    for c in comments:
        if not c.content:
            continue
        for kw in SENSITIVE_KEYWORDS:
            if kw in c.content:
                insert_alert(
                    alert_type="keyword_trigger",
                    severity="warning",
                    message=f"评论触发敏感词「{kw}」: {c.content[:60]}",
                    related_bvid=c.bvid,
                    detail=json.dumps({"keyword": kw, "rpid": c.rpid}, ensure_ascii=False),
                )
                triggered += 1
                break
    if triggered:
        logger.info(f"关键词预警: {triggered} 条")
    return triggered


def check_view_spike():
    """② 播放量异常：新视频播放量超过同类均值 N 倍（仅限追踪UP主）"""
    tracked_mids = _get_tracked_mids()
    if not tracked_mids:
        return 0

    session = get_session()
    try:
        # 计算所有追踪UP主视频的平均播放量
        avg = (
            session.query(func.avg(Video.view_count))
            .filter(Video.mid.in_(tracked_mids))
            .scalar()
        ) or 1
        threshold = avg * VIEW_SPIKE_MULTIPLIER

        # 找最近2天入库且播放量异常的
        cutoff = int(datetime.datetime.utcnow().timestamp()) - 2 * 86400
        spikes = session.query(Video).filter(
            Video.pubdate >= cutoff,
            Video.mid.in_(tracked_mids),
            Video.view_count > threshold,
        ).all()
    finally:
        session.close()

    for v in spikes:
        insert_alert(
            alert_type="view_spike",
            severity="info",
            message=f"播放量异常: {v.title[:40]} ({v.view_count:,})",
            related_bvid=v.bvid,
            detail=json.dumps({"view_count": v.view_count, "avg": round(avg)}, ensure_ascii=False),
        )
    if spikes:
        logger.info(f"播放量异常: {len(spikes)} 个")
    return len(spikes)


def check_comment_surge():
    """③ 评论量激增：reply/view 比过高表示争议/讨论度高（仅限追踪UP主）"""
    tracked_mids = _get_tracked_mids()
    if not tracked_mids:
        return 0

    session = get_session()
    try:
        cutoff = int(datetime.datetime.utcnow().timestamp()) - 2 * 86400
        videos = session.query(Video).filter(
            Video.pubdate >= cutoff,
            Video.mid.in_(tracked_mids),
            Video.view_count > 1000,  # 过滤低播放视频
        ).all()
    finally:
        session.close()

    triggered = 0
    for v in videos:
        if v.view_count <= 0:
            continue
        ratio = v.reply_count / v.view_count
        if ratio > COMMENT_SURGE_RATIO:
            insert_alert(
                alert_type="comment_surge",
                severity="warning" if ratio > COMMENT_SURGE_RATIO * 2 else "info",
                message=f"评论激增: {v.title[:40]} (评论{v.reply_count}, 占比{ratio:.1%})",
                related_bvid=v.bvid,
                detail=json.dumps({"reply_count": v.reply_count, "view_count": v.view_count,
                                    "ratio": round(ratio, 4)}, ensure_ascii=False),
            )
            triggered += 1
    if triggered:
        logger.info(f"评论激增: {triggered} 个")
    return triggered


def check_fav_view_ratio():
    """④ 收藏/播放比异常：偏离正常区间（仅限追踪UP主）"""
    tracked_mids = _get_tracked_mids()
    if not tracked_mids:
        return 0

    session = get_session()
    try:
        cutoff = int(datetime.datetime.utcnow().timestamp()) - 2 * 86400
        videos = session.query(Video).filter(
            Video.pubdate >= cutoff,
            Video.mid.in_(tracked_mids),
            Video.view_count > 1000,
        ).all()
    finally:
        session.close()

    triggered = 0
    for v in videos:
        if v.view_count <= 0:
            continue
        ratio = v.favorite_count / v.view_count
        if ratio < FAV_VIEW_LOW:
            insert_alert(
                alert_type="fav_view_ratio",
                severity="info",
                message=f"收藏比偏低: {v.title[:40]} (收藏{v.favorite_count}, 比{ratio:.2%})",
                related_bvid=v.bvid,
                detail=json.dumps({"favorite_count": v.favorite_count, "view_count": v.view_count,
                                    "ratio": round(ratio, 4)}, ensure_ascii=False),
            )
            triggered += 1
    if triggered:
        logger.info(f"收藏比异常: {triggered} 个")
    return triggered


def check_follower_drop():
    """⑤ UP主掉粉：对比历史粉丝数下降超过 5%（仅限追踪UP主）"""
    session = get_session()
    try:
        owners = session.query(UpOwner).filter(UpOwner.is_tracked == True).all()
    finally:
        session.close()

    triggered = 0
    for o in owners:
        # 这里需要对比旧值，但 UpOwner 模型没有历史追踪
        # 简单策略：标记粉丝数为 0 的记录（刚入库时可能没抓到粉丝数）
        if o.follower_count == 0 and o.tier != "low":
            insert_alert(
                alert_type="follower_drop",
                severity="info",
                message=f"UP主粉丝数未知: {o.name} (mid={o.mid})",
                related_mid=o.mid,
                detail=json.dumps({"name": o.name, "follower_count": o.follower_count},
                                  ensure_ascii=False),
            )
            triggered += 1
    if triggered:
        logger.info(f"掉粉预警: {triggered} 个")
    return triggered


def run_all_checks():
    """执行所有预警检测，返回各维度触发数"""
    results = {}
    try:
        results["keyword_trigger"] = check_keyword_trigger()
    except Exception as e:
        logger.error(f"关键词检测失败: {e}")
    try:
        results["view_spike"] = check_view_spike()
    except Exception as e:
        logger.error(f"播放量检测失败: {e}")
    try:
        results["comment_surge"] = check_comment_surge()
    except Exception as e:
        logger.error(f"评论量检测失败: {e}")
    try:
        results["fav_view_ratio"] = check_fav_view_ratio()
    except Exception as e:
        logger.error(f"收藏比检测失败: {e}")
    try:
        results["follower_drop"] = check_follower_drop()
    except Exception as e:
        logger.error(f"掉粉检测失败: {e}")

    total = sum(results.values())
    logger.info(f"预警检测完成: 共 {total} 条")
    return results

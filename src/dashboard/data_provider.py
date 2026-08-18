"""
Dashboard 数据桥接层
从数据库/分析模块读取真实数据，供各组件 render() 使用。
"""
import math
from datetime import datetime, timezone, timedelta
from sqlalchemy import func

import streamlit as st

from src.database.models import get_session, UpOwner, Video, Comment, Setting
from src.database.repository import list_tracked_owners, list_videos, list_comments, list_alerts, mark_alert_read
from src.analysis.metrics import calc_engagement_rate, calc_heat_index, calc_video_score
from src.analysis.classifier import classify_video
from src.analysis.sentiment import get_sentiment_distribution, analyze_sentiment
from src.analysis.wordcloud import extract_hot_words
from config import ANALYSIS

POSITIVE_THRESHOLD = ANALYSIS["sentiment_positive_threshold"]
NEGATIVE_THRESHOLD = ANALYSIS["sentiment_negative_threshold"]


@st.cache_data(ttl=300)
def get_overview_stats() -> dict:
    """总览页 KPI：UP主数 / 视频数 / 总播放量 / 平均互动率"""
    session = get_session()
    try:
        total_owners = session.query(UpOwner).filter_by(is_tracked=True).count()
        total_videos = session.query(Video).count()

        result = session.query(func.sum(Video.view_count),
                               func.sum(Video.like_count),
                               func.sum(Video.reply_count),
                               func.sum(Video.danmaku_count)).first()
        total_views = result[0] or 0
        total_likes = result[1] or 0
        total_replies = result[2] or 0
        total_danmaku = result[3] or 0

        avg_engagement = round(
            calc_engagement_rate(total_views, total_likes, total_replies, total_danmaku), 1
        ) if total_views > 0 else 0.0

        return {
            "total_owners": total_owners,
            "total_videos": total_videos,
            "total_views": total_views,
            "avg_engagement": avg_engagement,
        }
    finally:
        session.close()


def get_total_views_str(views: int) -> str:
    """将播放量格式化为万/亿显示"""
    if views >= 100_000_000:
        return f"{views / 100_000_000:.1f}亿"
    elif views >= 10_000:
        return f"{views / 10_000:.0f}万"
    return str(views)


def get_hot_videos(limit: int = 20) -> list[dict]:
    """获取热门视频列表，按热度指数排序"""
    # 使用大池（2000）确保覆盖老但高播放量的官方视频（如角色PV）
    videos = list_videos(limit=2000)
    result = []
    for v in videos:
        heat = calc_heat_index(
            view_count=v.view_count,
            like_count=v.like_count,
            comment_count=v.reply_count,
            danmaku_count=v.danmaku_count,
            coin_count=v.coin_count,
            favorite_count=v.favorite_count,
            pubdate=v.pubdate,
        )
        er = calc_engagement_rate(v.view_count, v.like_count, v.reply_count, v.danmaku_count)
        score = calc_video_score(v.view_count, v.like_count, v.favorite_count, v.coin_count)
        result.append({
            "bvid": v.bvid,
            "title": v.title,
            "author": v.author,
            "view_count": v.view_count,
            "like_count": v.like_count,
            "reply_count": v.reply_count,
            "danmaku_count": v.danmaku_count,
            "heat_index": heat,
            "engagement_rate": er,
            "video_score": score,
            "pubdate": v.pubdate,
            "pic_url": v.pic_url,
        })

    result.sort(key=lambda x: x["heat_index"], reverse=True)
    return result[:limit]


@st.cache_data(ttl=300)
def get_videos_by_keyword(keyword: str, limit: int = 50, days: int = None,
                          order_by: str = "pubdate", min_views: int = 0) -> list[dict]:
    """按关键词搜索视频标题，返回匹配的视频列表

    Args:
        keyword: 搜索关键词
        limit: 返回数量上限
        days: 近N天过滤（按 pubdate），None 表示不限
        order_by: 排序方式 — "pubdate"（最新发布）, "view_count"（最多播放）
        min_views: 最低播放量过滤，默认0不过滤。设为100可过滤无播放量噪声
    """
    session = get_session()
    try:
        pattern = f"%{keyword}%"
        q = session.query(Video).filter(Video.title.like(pattern))

        if days is not None:
            cutoff = int(datetime.now().timestamp()) - days * 86400
            q = q.filter(Video.pubdate >= cutoff)

        if min_views > 0:
            q = q.filter(Video.view_count >= min_views)

        if order_by == "view_count":
            q = q.order_by(Video.view_count.desc())
        else:
            q = q.order_by(Video.pubdate.desc())

        rows = q.limit(limit).all()
        result = []
        for v in rows:
            heat = calc_heat_index(
                view_count=v.view_count, like_count=v.like_count,
                comment_count=v.reply_count, danmaku_count=v.danmaku_count,
                coin_count=v.coin_count, favorite_count=v.favorite_count,
                pubdate=v.pubdate,
            )
            er = calc_engagement_rate(v.view_count, v.like_count, v.reply_count, v.danmaku_count)
            result.append({
                "bvid": v.bvid,
                "title": v.title,
                "author": v.author,
                "view_count": v.view_count,
                "like_count": v.like_count,
                "heat_index": heat,
                "engagement_rate": er,
                "duration": v.duration,
                "pubdate": v.pubdate,
                "pic_url": v.pic_url,
            })
        return result
    finally:
        session.close()


def get_sentiment_overview() -> dict:
    """情感分析总览：评论总数 / 分布 / 平均分 / 趋势"""
    session = get_session()
    try:
        total_comments = session.query(Comment).count()
        if total_comments == 0:
            return {"total": 0, "positive": 0, "neutral": 0, "negative": 0,
                    "positive_pct": 0, "neutral_pct": 0, "negative_pct": 0,
                    "avg_score": 0.0}

        scores = [c.sentiment_score for c in session.query(Comment.sentiment_score).all()
                  if c.sentiment_score is not None]
        if not scores:
            return {"total": total_comments, "positive": 0, "neutral": 0, "negative": 0,
                    "positive_pct": 0, "neutral_pct": 0, "negative_pct": 0, "avg_score": 0.0}

        dist = get_sentiment_distribution(scores)
        avg_score = round(sum(scores) / len(scores), 2)
        dist["avg_score"] = avg_score
        return dist
    finally:
        session.close()


def get_negative_comments(limit: int = 10) -> list[dict]:
    """获取情感评分最低的N条评论"""
    session = get_session()
    try:
        comments = session.query(Comment).filter(
            Comment.sentiment_score.isnot(None),
            Comment.sentiment_score < POSITIVE_THRESHOLD,
        ).order_by(Comment.sentiment_score.asc()).limit(limit).all()

        return [
            {
                "content": c.content[:80],
                "score": c.sentiment_score,
                "pub_time": c.pub_time,
            }
            for c in comments
        ]
    finally:
        session.close()


@st.cache_data(ttl=300)
def get_creator_matrix() -> list[dict]:
    """UP主效能矩阵：每个UP主 + 视频统计 + 评级"""
    owners = list_tracked_owners()
    session = get_session()
    try:
        matrix = []
        for o in owners:
            video_stats = session.query(
                func.count(Video.id),
                func.sum(Video.view_count),
                func.sum(Video.like_count),
                func.sum(Video.reply_count),
            ).filter(Video.mid == o.mid).first()

            video_count = video_stats[0] or 0
            total_views = video_stats[1] or 0
            total_likes = video_stats[2] or 0
            total_replies = video_stats[3] or 0
            avg_views = round(total_views / video_count) if video_count > 0 else 0

            er = calc_engagement_rate(total_views, total_likes, total_replies, 0)

            # 效能评级
            if o.follower_count >= 1_000_000:
                grade = "S" if er >= 8 else ("A" if er >= 5 else "B+")
            elif o.follower_count >= 100_000:
                grade = "A" if er >= 8 else ("B+" if er >= 4 else "B")
            else:
                grade = "B+" if er >= 10 else ("B" if er >= 5 else "C+")

            matrix.append({
                "mid": o.mid,
                "name": o.name,
                "tier": o.tier,
                "follower_count": o.follower_count,
                "video_count": video_count,
                "avg_views": avg_views,
                "engagement_rate": er,
                "grade": grade,
            })

        return matrix
    finally:
        session.close()


@st.cache_data(ttl=300)
def get_category_distribution() -> list[dict]:
    """对所有视频进行分类统计"""
    videos = list_videos(limit=500)
    category_count = {}
    category_videos = {}

    for v in videos:
        result = classify_video(title=v.title, description=v.description)
        cat = result["category"]
        category_count[cat] = category_count.get(cat, 0) + 1
        if cat not in category_videos:
            category_videos[cat] = []
        category_videos[cat].append(v.title[:30])

    total = sum(category_count.values()) or 1
    return [
        {
            "category": cat,
            "count": count,
            "pct": round(count / total * 100, 1),
            "samples": category_videos.get(cat, [])[:3],
        }
        for cat, count in sorted(category_count.items(), key=lambda x: x[1], reverse=True)
    ]


@st.cache_data(ttl=300)
def get_category_trend(days: int = 7) -> dict:
    """近N日每日各类别视频发布数量"""
    from collections import defaultdict
    from src.analysis.classifier import classify_video

    videos = list_videos(days=days, limit=1000)
    daily_cats: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for v in videos:
        cat = classify_video(title=v.title, description=v.description)["category"]
        d = datetime.fromtimestamp(v.pubdate).strftime("%Y-%m-%d") if v.pubdate else ""
        if d:
            daily_cats[d][cat] += 1

    all_cats = sorted({c for dc in daily_cats.values() for c in dc})
    dates = sorted(daily_cats.keys())
    series = {cat: [] for cat in all_cats}
    for d in dates:
        for cat in all_cats:
            series[cat].append(daily_cats[d].get(cat, 0))
    return {"dates": dates, "categories": all_cats, "series": series}


def get_hot_words_trend(days: int = 7) -> dict:
    """获取热词热度图数据：按天分组的评论 → extract_hot_words"""
    session = get_session()
    try:
        now = int(datetime.now().timestamp())
        cutoff = now - days * 86400
        comments = (
            session.query(Comment.content, Comment.pub_time)
            .filter(Comment.pub_time >= cutoff)
            .all()
        )
    finally:
        session.close()

    texts_by_day: dict[str, list[str]] = {}
    for content, pub_time in comments:
        d = datetime.fromtimestamp(pub_time).strftime("%Y-%m-%d") if pub_time else ""
        if d:
            texts_by_day.setdefault(d, []).append(content or "")

    if not texts_by_day:
        return {"dates": [], "words": [], "matrix": []}

    from src.analysis.wordcloud import generate_hot_words_heatmap
    return generate_hot_words_heatmap(texts_by_day)


def get_keyword_sentiment_association(top_k: int = 10) -> list[dict]:
    """每个高频词的情感分布：正面/中性/负面评论数"""
    session = get_session()
    try:
        comments = session.query(Comment.content, Comment.sentiment_score).filter(
            Comment.sentiment_score.isnot(None)
        ).limit(2000).all()
    finally:
        session.close()

    if not comments:
        return []

    import jieba
    from collections import Counter, defaultdict

    word_sentiments: dict[str, list[float]] = defaultdict(list)
    for content, score in comments:
        if not content:
            continue
        words = jieba.lcut(content)
        for w in words:
            if len(w) < 2:
                continue
            word_sentiments[w].append(score)

    # Score each word by total comments containing it, pick top_k
    word_counts = {w: len(scores) for w, scores in word_sentiments.items()}
    top_words = sorted(word_counts, key=word_counts.get, reverse=True)[:top_k]

    result = []
    for word in top_words:
        scores = word_sentiments[word]
        n = len(scores)
        pos = sum(1 for s in scores if s >= POSITIVE_THRESHOLD)
        neg = sum(1 for s in scores if s <= NEGATIVE_THRESHOLD)
        neu = n - pos - neg
        avg_score = round(sum(scores) / n, 3) if n > 0 else 0
        result.append({
            "word": word,
            "total": n,
            "positive": pos,
            "neutral": neu,
            "negative": neg,
            "avg_score": avg_score,
        })
    return result


@st.cache_data(ttl=300)
def get_view_trend(days: int = 30) -> list[dict]:
    """近N日每日视频发布量与播放量趋势"""
    session = get_session()
    try:
        now = int(datetime.now().timestamp())
        cutoff = now - days * 86400
        rows = (
            session.query(
                func.strftime("%Y-%m-%d", Video.pubdate, "unixepoch"),
                func.count(Video.id),
                func.sum(Video.view_count),
            )
            .filter(Video.pubdate >= cutoff)
            .group_by(func.strftime("%Y-%m-%d", Video.pubdate, "unixepoch"))
            .order_by(func.strftime("%Y-%m-%d", Video.pubdate, "unixepoch"))
            .all()
        )
        date_map = {row[0]: {"count": row[1], "views": row[2] or 0} for row in rows}

        result = []
        for i in range(days - 1, -1, -1):
            d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            entry = date_map.get(d, {"count": 0, "views": 0})
            result.append({"date": d, "count": entry["count"], "views": entry["views"]})
        return result
    finally:
        session.close()


@st.cache_data(ttl=300)
def get_sentiment_trend(days: int = 30) -> list[dict]:
    """近N日每日平均情感分趋势"""
    session = get_session()
    try:
        now = int(datetime.now().timestamp())
        cutoff = now - days * 86400
        rows = (
            session.query(
                func.strftime("%Y-%m-%d", Comment.pub_time, "unixepoch"),
                func.avg(Comment.sentiment_score),
                func.count(Comment.id),
            )
            .filter(
                Comment.pub_time >= cutoff,
                Comment.sentiment_score.isnot(None),
            )
            .group_by(func.strftime("%Y-%m-%d", Comment.pub_time, "unixepoch"))
            .order_by(func.strftime("%Y-%m-%d", Comment.pub_time, "unixepoch"))
            .all()
        )
        date_map = {row[0]: {"avg_score": round(row[1], 3), "count": row[2]} for row in rows}

        result = []
        for i in range(days - 1, -1, -1):
            d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            entry = date_map.get(d, {"avg_score": None, "count": 0})
            result.append({"date": d, "avg_score": entry["avg_score"], "count": entry["count"]})
        return result
    finally:
        session.close()


def list_reports(limit: int = 10) -> list[dict]:
    """列出已生成的周报文件"""
    from config import REPORTS_DIR
    files = sorted(REPORTS_DIR.glob("weekly_report_*.md"), reverse=True)
    result = []
    for f in files[:limit]:
        stat = f.stat()
        result.append({
            "name": f.name,
            "path": str(f),
            "size": stat.st_size,
            "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })
    return result


def list_insight_reports(limit: int = 5) -> list[dict]:
    """列出已生成的洞察简报文件"""
    from config import BASE_DIR, INSIGHT
    from pathlib import Path
    insight_dir = Path(BASE_DIR) / INSIGHT["insight_data_dir"]
    if not insight_dir.exists():
        return []
    files = sorted(insight_dir.glob("insight_*.json"), reverse=True)
    result = []
    for f in files[:limit]:
        stat = f.stat()
        result.append({
            "name": f.name,
            "path": str(f),
            "size": stat.st_size,
            "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })
    return result


def get_collection_stats() -> dict:
    """采集状态统计：今日新增/更新、采集趋势、最后采集时间"""
    session = get_session()
    try:
        now = datetime.utcnow()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_start = today_start - timedelta(days=1)

        # 总量
        total_videos = session.query(Video).count()

        # 今日新增（created_at >= today）
        today_new = session.query(Video).filter(Video.created_at >= today_start).count()

        # 今日更新（updated_at >= today，排除今日新增的纯更新）
        today_updated = session.query(Video).filter(
            Video.updated_at >= today_start,
            Video.created_at < today_start,
        ).count()

        # 近14日每日新增趋势
        trend_days = 14
        rows = (
            session.query(
                func.date(Video.created_at),
                func.count(Video.id),
            )
            .filter(Video.created_at >= today_start - timedelta(days=trend_days))
            .group_by(func.date(Video.created_at))
            .order_by(func.date(Video.created_at))
            .all()
        )
        date_map = {row[0]: row[1] for row in rows}

        trend = []
        for i in range(trend_days - 1, -1, -1):
            d = (now - timedelta(days=i)).strftime("%Y-%m-%d")
            trend.append({"date": d, "count": date_map.get(d, 0)})

        # 数据库最早和最晚的视频 pubdate（数据覆盖范围）
        extent = session.query(
            func.min(Video.pubdate),
            func.max(Video.pubdate),
        ).first()
        min_pub = extent[0] or 0
        max_pub = extent[1] or 0

        return {
            "total_videos": total_videos,
            "today_new": today_new,
            "today_updated": today_updated,
            "trend": trend,
            "min_pubdate": min_pub,
            "max_pubdate": max_pub,
        }
    finally:
        session.close()


def get_task_status() -> list[dict]:
    """获取各任务开关状态"""
    session = get_session()
    try:
        tasks = [
            ("每日数据采集", "task_daily_crawl", "每日 02:00 爬取15+关键词 × 14天视频/评论数据"),
            ("评论情感分析", "task_sentiment", "爬取后自动运行 SnowNLP 情感分析"),
            ("话题挖掘", "task_topic_mining", "每24小时聚类评论热点话题，供选题工坊使用"),
            ("洞察简报", "task_insight_report", "每周一/四生成AI营销洞察简报"),
            ("爆款预测", "task_prediction", "每12小时运行爆款潜力预测"),
            ("热门追踪", "task_hot_tracking", "每6小时扫描B站热门榜单，发现崩铁新爆款"),
            ("舆情预警监控", "task_alert", "监控负面评论激增，推送告警"),
            ("周报自动生成", "task_weekly_report", "每周日生成营销周报"),
        ]
        result = []
        for name, key, desc in tasks:
            setting = session.query(Setting).filter_by(key=key).first()
            status = setting.value if setting else "off"
            result.append({"name": name, "key": key, "desc": desc, "status": status})
        return result
    finally:
        session.close()


# ──────────────────────────────────────────
#  Phase 3: 数据分析深化
# ──────────────────────────────────────────

def get_aspect_sentiment(days: int = 30) -> list[dict]:
    """方面级情感分析"""
    from src.analysis.aspect_sentiment import analyze_aspect_sentiment
    return analyze_aspect_sentiment(days=days)


def get_comment_distribution(days: int = 30) -> dict:
    """评论意图+情绪分布"""
    from src.analysis.comment_classifier import analyze_comment_distribution
    return analyze_comment_distribution(days=days)


# ──────────────────────────────────────────
#  Phase 3: 展示面板优化
# ──────────────────────────────────────────

def get_data_health() -> dict:
    """数据健康度指标：覆盖天数 / 采集新鲜度 / 今日采集状态 / 健康度"""
    session = get_session()
    try:
        now = datetime.utcnow()

        # 数据覆盖范围
        extent = session.query(
            func.min(Video.pubdate),
            func.max(Video.pubdate),
        ).first()
        min_pub = extent[0] or 0
        max_pub = extent[1] or 0

        # 覆盖天数
        if min_pub > 0:
            coverage_days = (datetime.fromtimestamp(max_pub) - datetime.fromtimestamp(min_pub)).days
        else:
            coverage_days = 0

        # 最新更新的视频时间
        last_updated = session.query(func.max(Video.updated_at)).scalar()
        if last_updated:
            hours_since_update = (now - last_updated).total_seconds() / 3600
        else:
            hours_since_update = 999

        # 今日是否有新增/更新
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_new = session.query(Video).filter(Video.created_at >= today_start).count()
        today_updated = session.query(Video).filter(
            Video.updated_at >= today_start,
            Video.created_at < today_start,
        ).count()
        has_today_activity = (today_new + today_updated) > 0

        # 综合健康度
        if hours_since_update < 12 and has_today_activity:
            health = "healthy"
        elif hours_since_update < 48:
            health = "warning"
        else:
            health = "stale"

        return {
            "coverage_days": coverage_days,
            "hours_since_update": round(hours_since_update, 1),
            "has_today_activity": has_today_activity,
            "today_new": today_new,
            "today_updated": today_updated,
            "health": health,
            "total_videos": session.query(Video).count(),
        }
    finally:
        session.close()


def get_prediction_accuracy() -> dict:
    """获取预测精度统计：MAPE / MAE / 分 tier 精度"""
    import json
    from pathlib import Path
    from config import PREDICTION

    feedback_path = Path(PREDICTION["model_data_dir"]) / "prediction_feedback.json"
    if not feedback_path.exists():
        return {"mape": None, "mae": None, "n_samples": 0, "by_tier": {}}

    try:
        with open(feedback_path, "r", encoding="utf-8") as f:
            feedback = json.load(f)
    except Exception:
        return {"mape": None, "mae": None, "n_samples": 0, "by_tier": {}}

    if not feedback:
        return {"mape": None, "mae": None, "n_samples": 0, "by_tier": {}}

    abs_errors = []
    tier_errors: dict[str, list[float]] = {}

    for fb in feedback:
        actual = fb.get("actual_views", 0)
        predicted = fb.get("predicted_views", 0)
        tier = fb.get("tier", "unknown")
        if actual <= 0:
            continue
        abs_errors.append(abs(predicted - actual))
        tier_errors.setdefault(tier, []).append(abs(predicted - actual) / actual)

    if not abs_errors:
        return {"mape": None, "mae": None, "n_samples": 0, "by_tier": {}}

    mae = sum(abs_errors) / len(abs_errors)
    pct_errors = []
    for fb in feedback:
        actual = fb.get("actual_views", 0)
        predicted = fb.get("predicted_views", 0)
        if actual > 0:
            pct_errors.append(abs(predicted - actual) / actual)
    mape = sum(pct_errors) / len(pct_errors) if pct_errors else 0

    by_tier = {tier: round(sum(errs) / len(errs), 4) for tier, errs in tier_errors.items()}

    return {
        "mape": round(mape, 4),
        "mae": int(mae),
        "n_samples": len(abs_errors),
        "by_tier": by_tier,
    }

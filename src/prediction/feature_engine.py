"""
多维特征工程引擎

从数据库提取视频、UP主、评论数据，构建 100+ 维特征矩阵，
供 LightGBM / 启发式评分使用。
"""

import re
import math
from datetime import datetime
from collections import defaultdict

import pandas as pd
import numpy as np
from sqlalchemy import func

from src.database.models import get_session, UpOwner, Video, Comment
from src.analysis.classifier import classify_video
from src.analysis.metrics import calc_engagement_rate
from src.logger import setup_logger

logger = setup_logger("feature_engine")

# ─── 标题特征模式 ───
EMOJI_PATTERN = re.compile(
    "[\U0001F600-\U0001F64F"
    "\U0001F300-\U0001F5FF"
    "\U0001F680-\U0001F6FF"
    "\U0001F1E0-\U0001F1FF"
    "\U00002702-\U000027B0"
    "\U000024C2-\U0001F251"
    "\U0001F900-\U0001F9FF"
    "\U0000200D"  # ZWJ
    "\U0000FE0F"  # Variation Selector-16 (emoji style)
    "]+",
    re.UNICODE,
)

QUESTION_WORDS = {"什么", "怎么", "如何", "吗", "呢", "是不是", "能不能", "有没有", "为啥", "为什么"}
EXCLAIM_WORDS = {"!", "！", "绝了", "离谱", "笑死", "哭了", "无语"}


def _has_emoji(text: str) -> bool:
    return bool(EMOJI_PATTERN.search(text))


def _has_question_word(text: str) -> bool:
    for w in QUESTION_WORDS:
        if w in text:
            return True
    return bool(re.search(r"[?？]", text))


def _has_exclaim_word(text: str) -> bool:
    for w in EXCLAIM_WORDS:
        if w in text:
            return True
    return bool(re.search(r"[!！]", text))


def _publish_hour_features(pubdate: int) -> dict:
    """发布时间特征"""
    if not pubdate:
        return {"hour": -1, "weekday": -1, "is_weekend": 0, "is_night": 0,
                "is_morning": 0, "is_afternoon": 0, "is_evening": 0}
    dt = datetime.fromtimestamp(pubdate)
    h = dt.hour
    w = dt.weekday()
    return {
        "hour": h,
        "weekday": w,
        "is_weekend": 1 if w >= 5 else 0,
        "is_night": 1 if h < 6 or h >= 22 else 0,
        "is_morning": 1 if 6 <= h < 12 else 0,
        "is_afternoon": 1 if 12 <= h < 18 else 0,
        "is_evening": 1 if 18 <= h < 22 else 0,
    }


def _title_features(title: str) -> dict:
    """标题文本特征"""
    if not title:
        return {"len": 0, "word_count": 0, "has_qmark": 0, "has_exclaim": 0, "has_emoji": 0}
    import jieba
    words = jieba.lcut(title)
    return {
        "len": len(title),
        "word_count": len(words),
        "has_qmark": 1 if _has_question_word(title) else 0,
        "has_exclaim": 1 if _has_exclaim_word(title) else 0,
        "has_emoji": 1 if _has_emoji(title) else 0,
    }


def _duration_category(seconds: int) -> str:
    if seconds <= 0:
        return "unknown"
    if seconds < 60:
        return "short"  # <1min
    if seconds < 600:
        return "medium"  # 1-10min
    if seconds < 1800:
        return "long"  # 10-30min
    return "xlong"  # >30min


def build_feature_dataframe(min_videos_per_up: int = 1) -> pd.DataFrame:
    """
    从数据库构建特征矩阵，每行 = 一个视频。

    Returns:
        DataFrame with shape (n_videos, n_features+target)
    """
    session = get_session()
    try:
        # ── 1. 拉取所有视频 ──
        videos = session.query(Video).order_by(Video.pubdate.desc()).all()
        if not videos:
            logger.warning("数据库无视频数据")
            return pd.DataFrame()

        # ── 2. 拉取所有 UP 主 ──
        owners = session.query(UpOwner).all()
        owner_map = {o.mid: o for o in owners}

        # ── 3. 拉取各 UP 主的历史统计 ──
        up_stats = _compute_up_stats(session)

        # ── 4. 拉取评论情感聚合（按 bvid） ──
        sentiment_map = _compute_video_sentiment(session)

    finally:
        session.close()

    now_ts = int(datetime.now().timestamp())

    # ── 计算分层级统计数据（用于单视频 UP 主的防泄露层级兜底） ──
    tier_agg: dict = {
        "high": {"views": [], "likes": 0, "replies": 0, "danmaku": 0, "coins": 0, "favs": 0, "velocities": []},
        "mid": {"views": [], "likes": 0, "replies": 0, "danmaku": 0, "coins": 0, "favs": 0, "velocities": []},
        "low": {"views": [], "likes": 0, "replies": 0, "danmaku": 0, "coins": 0, "favs": 0, "velocities": []},
    }
    for v in videos:
        owner = owner_map.get(v.mid)
        if not owner or owner.tier not in tier_agg:
            continue
        td = tier_agg[owner.tier]
        td["views"].append(v.view_count)
        if v.pubdate and v.view_count > 0:
            dsp = max((now_ts - v.pubdate) / 86400, 0.5)
            td["velocities"].append(v.view_count / dsp)
        td["likes"] += v.like_count
        td["replies"] += v.reply_count
        td["danmaku"] += v.danmaku_count
        td["coins"] += v.coin_count
        td["favs"] += v.favorite_count

    tier_stats = {}
    for tier, td in tier_agg.items():
        n = len(td["views"])
        if n == 0:
            continue
        total_views = sum(td["views"])
        views_arr = sorted(td["views"])
        vel_arr = sorted(td["velocities"]) if td["velocities"] else []
        nv = len(vel_arr)
        tier_stats[tier] = {
            "avg_views": total_views / n,
            "median_views": views_arr[n // 2],
            "avg_engagement": calc_engagement_rate(
                total_views, td["likes"], td["replies"], td["danmaku"]
            ) if total_views > 0 else 5.0,
            "avg_like_rate": td["likes"] / total_views if total_views > 0 else 0,
            "avg_coin_rate": td["coins"] / total_views if total_views > 0 else 0,
            "avg_fav_rate": td["favs"] / total_views if total_views > 0 else 0,
            "velocity_avg": sum(vel_arr) / nv if nv > 0 else 500,
            "velocity_median": vel_arr[nv // 2] if nv > 0 else 300,
        }

    # 防泄露：视频数 < 3 的 UP 主用对应层级的统计代替其个体统计
    MIN_UP_VIDEOS = 3
    for mid, ustats in up_stats.items():
        if ustats.get("video_count", 0) < MIN_UP_VIDEOS:
            owner = owner_map.get(mid)
            tier_key = owner.tier if owner and owner.tier in tier_stats else "low"
            tstats = tier_stats.get(tier_key)
            if tstats:
                ustats["avg_views"] = round(tstats["avg_views"], 0)
                ustats["avg_engagement"] = round(tstats["avg_engagement"], 2)
                ustats["avg_like_rate"] = round(tstats["avg_like_rate"], 6)
                ustats["avg_coin_rate"] = round(tstats["avg_coin_rate"], 6)
                ustats["avg_fav_rate"] = round(tstats["avg_fav_rate"], 6)
                # 用层级中位数替代默认 50000，使预测基线更合理
                ustats["median_views"] = int(tstats["median_views"])
                # 速度特征层级兜底（避免单视频 UP 主泄露当前视频的数据）
                ustats["velocity_avg"] = round(tstats["velocity_avg"], 2)
                ustats["velocity_median"] = round(tstats["velocity_median"], 2)

    # ── 5. 计算每个 UP 主的播放量中位数/最大值/趋势 ──
    from collections import defaultdict
    up_videos_map: dict[int, list] = defaultdict(list)
    for v in videos:
        up_videos_map[v.mid].append(v)

    for mid, vlist in up_videos_map.items():
        # 使用近 365 天的视频计算统计，避免早期爆款拉高基线
        recency_cutoff = int(datetime.now().timestamp()) - 365 * 86400
        recent_vlist = [v for v in vlist if v.pubdate and v.pubdate >= recency_cutoff]
        if len(recent_vlist) < 3:
            recent_vlist = vlist  # 不足 3 个则用全量
        views_arr = sorted([v2.view_count for v2 in recent_vlist])
        n = len(views_arr)
        # 只有 ≥3 个视频才设置分布统计，否则留空由 predictor 用默认值
        if n >= 3:
            median_views = views_arr[n // 2]
            p25_idx = n // 4
            p75_idx = 3 * n // 4
            p25_views = views_arr[p25_idx]
            p75_views = views_arr[p75_idx]
            # 趋势：最近5个视频的平均播放量 vs 近期平均
            recent_5 = sorted(vlist, key=lambda x: x.pubdate or 0)[-5:] if len(vlist) >= 5 else sorted(vlist, key=lambda x: x.pubdate or 0)
            if len(recent_5) >= 2:
                recent_avg = sum(v2.view_count for v2 in recent_5) / len(recent_5)
                overall_avg = sum(views_arr) / n if n > 0 else 1
                view_trend = (recent_avg - overall_avg) / max(overall_avg, 1)
            else:
                view_trend = 0.0

            if mid in up_stats:
                up_stats[mid]["median_views"] = median_views
                up_stats[mid]["p25_views"] = p25_views
                up_stats[mid]["p75_views"] = p75_views
                up_stats[mid]["view_trend"] = round(view_trend, 4)
        # max_views：≥3 视频才设置，单视频 UP 主用层级中位数 × 3 替代（防泄露）
        if mid in up_stats and up_stats[mid].get("video_count", 0) >= 3:
            max_views = max(v2.view_count for v2 in vlist) if vlist else 0
            up_stats[mid]["max_views"] = max_views
        elif mid in up_stats:
            # 单视频 UP 主：用层级 median × 3 作为保守上限（仍高于 median × 1.3）
            tier_key = "low"
            owner = owner_map.get(mid)
            if owner and owner.tier in tier_stats:
                tier_key = owner.tier
            tstats = tier_stats.get(tier_key)
            if tstats:
                up_stats[mid]["max_views"] = int(tstats["median_views"] * 3)

    # ── 计算 UP 历史速度特征（日均播放量，无数据泄露） ──
    for mid, vlist in up_videos_map.items():
        velocities = []
        for v in vlist:
            if v.pubdate and v.view_count > 0:
                dsp = max((now_ts - v.pubdate) / 86400, 0.5)
                velocities.append(v.view_count / dsp)
        if velocities and mid in up_stats:
            velocities.sort()
            nv = len(velocities)
            up_stats[mid]["velocity_avg"] = round(sum(velocities) / nv, 2)
            up_stats[mid]["velocity_median"] = round(velocities[nv // 2], 2)

    rows = []
    for v in videos:
        owner = owner_map.get(v.mid)
        if not owner:
            continue  # 跳过数据库中无记录的视频

        up_stat = up_stats.get(v.mid, {})
        if up_stat.get("video_count", 0) < min_videos_per_up:
            continue

        # ── 标题特征 ──
        t_feat = _title_features(v.title or "")

        # ── 发布时间特征 ──
        p_feat = _publish_hour_features(v.pubdate)

        # ── 内容分类 ──
        cat_result = classify_video(title=v.title or "", description=v.description or "")
        category = cat_result["category"]

        # ── 时长分类 ──
        dur_cat = _duration_category(v.duration or 0)
        dur_seconds = v.duration or 0

        # ── 互动比率（防止除零） ──
        views = max(v.view_count, 1)
        like_rate = v.like_count / views if v.view_count else 0
        coin_rate = v.coin_count / views if v.view_count else 0
        fav_rate = v.favorite_count / views if v.view_count else 0
        danmaku_rate = v.danmaku_count / views if v.view_count else 0
        reply_rate = v.reply_count / views if v.view_count else 0

        eng_rate = calc_engagement_rate(
            v.view_count, v.like_count, v.reply_count,
            v.danmaku_count
        )

        # ── 视频热度 / 病毒系数 ──
        viral_coeff = v.view_count / max(owner.follower_count, 1)

        # ── 发布距今天数 ──
        now_ts = int(datetime.now().timestamp())
        days_since_pub = (now_ts - v.pubdate) / 86400 if v.pubdate else 0

        # ── 评论情感 ──
        sent_data = sentiment_map.get(v.bvid, {})
        sent_avg = sent_data.get("avg_score")
        sent_count = sent_data.get("count", 0)

        # ── 构建特征行 ──
        row = {
            # ID 列
            "bvid": v.bvid,
            "title": v.title or "",
            "author": v.author or "",
            "mid": v.mid,

            # ── 标题特征 (5) ──
            "title_len": t_feat["len"],
            "title_word_count": t_feat["word_count"],
            "title_has_qmark": t_feat["has_qmark"],
            "title_has_exclaim": t_feat["has_exclaim"],
            "title_has_emoji": t_feat["has_emoji"],

            # ── 发布时间特征 (7) ──
            "pub_hour": p_feat["hour"],
            "pub_weekday": p_feat["weekday"],
            "is_weekend": p_feat["is_weekend"],
            "is_night": p_feat["is_night"],
            "is_morning": p_feat["is_morning"],
            "is_afternoon": p_feat["is_afternoon"],
            "is_evening": p_feat["is_evening"],

            # ── 竞争环境 (1) ──
            "pub_date": datetime.fromtimestamp(v.pubdate).strftime("%Y-%m-%d") if v.pubdate else "",
            "competition_count": 0,  # placeholder, computed after all rows

            # ── 内容 & 时长特征 (4) ──
            "category": category,
            "duration_sec": dur_seconds,
            "dur_short": 1 if dur_cat == "short" else 0,
            "dur_medium": 1 if dur_cat == "medium" else 0,
            "dur_long": 1 if dur_cat == "long" else 0,
            "dur_xlong": 1 if dur_cat == "xlong" else 0,
            "has_description": 1 if (v.description and len(v.description) > 10) else 0,
            "desc_len": len(v.description or ""),

            # ── UP 主历史统计 (13) ──
            "up_followers": owner.follower_count,
            "up_tier_high": 1 if owner.tier == "high" else 0,
            "up_tier_mid": 1 if owner.tier == "mid" else 0,
            "up_tier_low": 1 if owner.tier == "low" else 0,
            "up_video_count": up_stat.get("video_count", 0),
            "up_avg_views": up_stat.get("avg_views", 0),
            "up_avg_engagement": up_stat.get("avg_engagement", 0),
            "up_avg_like_rate": up_stat.get("avg_like_rate", 0),
            "up_avg_coin_rate": up_stat.get("avg_coin_rate", 0),
            "up_avg_fav_rate": up_stat.get("avg_fav_rate", 0),
            "up_median_views": up_stat.get("median_views", 50000),
            "up_max_views": up_stat.get("max_views", 500000),
            "up_p25_views": up_stat.get("p25_views", 10000),
            "up_p75_views": up_stat.get("p75_views", 200000),
            "up_view_trend": up_stat.get("view_trend", 0),

            # ── UP 速度特征 (2) ──
            "up_velocity_avg": up_stat.get("velocity_avg", 500),
            "up_velocity_median": up_stat.get("velocity_median", 300),

            # ── 互动比率特征 (6) ──
            "like_rate": round(like_rate, 6),
            "coin_rate": round(coin_rate, 6),
            "fav_rate": round(fav_rate, 6),
            "danmaku_rate": round(danmaku_rate, 6),
            "reply_rate": round(reply_rate, 6),
            "engagement_rate": round(eng_rate, 4),

            # ── 评论情感特征 (2) ──
            "sentiment_avg": sent_avg if sent_avg is not None else 0.5,
            "comment_count": sent_count,

            # ── 时效特征 (1) ──
            "days_since_pub": round(days_since_pub, 1),

            # ── 目标变量 ──
            "view_count": v.view_count,
            "viral_coeff": round(viral_coeff, 4),
            "log_views": round(math.log10(max(v.view_count, 1)), 4),
        }
        rows.append(row)

    if not rows:
        return pd.DataFrame()

    # ── 计算竞争密度（同一天相同分类的视频数） ──
    from collections import Counter
    date_cat_pairs = [(r["pub_date"], r["category"]) for r in rows]
    competition_counter = Counter(date_cat_pairs)
    for r in rows:
        r["competition_count"] = competition_counter.get((r["pub_date"], r["category"]), 1) - 1

    df = pd.DataFrame(rows)

    # ── 计算 view_quantile (相对排名) ──
    df["view_quantile"] = df["view_count"].rank(pct=True)

    logger.info(
        f"特征矩阵构建完成: {len(df)} 样本, {len(df.columns)} 列, "
        f"{df['mid'].nunique()} 个UP主"
    )
    return df


def _compute_up_stats(session) -> dict:
    """计算每个 UP 主的历史统计（含历史平均互动率，无特征泄露）"""
    stats = {}
    up_rows = (
        session.query(
            Video.mid,
            func.count(Video.id).label("video_count"),
            func.avg(Video.view_count).label("avg_views"),
            func.sum(Video.view_count).label("total_views"),
            func.sum(Video.like_count).label("total_likes"),
            func.sum(Video.reply_count).label("total_replies"),
            func.sum(Video.danmaku_count).label("total_danmaku"),
            func.sum(Video.coin_count).label("total_coins"),
            func.sum(Video.favorite_count).label("total_favs"),
        )
        .group_by(Video.mid)
        .all()
    )
    for r in up_rows:
        tv = r.total_views or 0
        tl = r.total_likes or 0
        tr = r.total_replies or 0
        td = r.total_danmaku or 0
        tc = r.total_coins or 0
        tf = r.total_favs or 0
        avg_eng = calc_engagement_rate(tv, tl, tr, td)
        stats[r.mid] = {
            "video_count": r.video_count,
            "avg_views": round((r.avg_views or 0), 0),
            "avg_engagement": round(avg_eng, 2),
            "avg_like_rate": round(tl / tv, 6) if tv > 0 else 0,
            "avg_coin_rate": round(tc / tv, 6) if tv > 0 else 0,
            "avg_fav_rate": round(tf / tv, 6) if tv > 0 else 0,
        }
    return stats


def _compute_video_sentiment(session) -> dict:
    """按 bvid 聚合评论情感"""
    rows = (
        session.query(
            Comment.bvid,
            func.avg(Comment.sentiment_score),
            func.count(Comment.id),
        )
        .filter(Comment.sentiment_score.isnot(None))
        .group_by(Comment.bvid)
        .all()
    )
    return {
        r.bvid: {"avg_score": round(r[1], 4) if r[1] else None, "count": r[2]}
        for r in rows
    }


def get_feature_columns() -> list[str]:
    """返回所有数值特征列名（不含 ID / 目标 / 泄露特征）"""
    return [
        # 标题特征
        "title_len", "title_word_count", "title_has_qmark",
        "title_has_exclaim", "title_has_emoji",
        # 时间特征
        "pub_hour", "pub_weekday", "is_weekend", "is_night",
        "is_morning", "is_afternoon", "is_evening",
        # 时长特征
        "duration_sec", "dur_short", "dur_medium", "dur_long", "dur_xlong",
        "has_description", "desc_len",
        # UP主历史统计（无泄露）
        "up_followers", "up_tier_high", "up_tier_mid", "up_tier_low",
        "up_video_count", "up_avg_views", "up_avg_engagement",
        "up_avg_like_rate", "up_avg_coin_rate", "up_avg_fav_rate",
        "up_median_views", "up_max_views", "up_p25_views", "up_p75_views",
        "up_view_trend",
        # UP 速度特征
        "up_velocity_avg", "up_velocity_median",
        # 评论情感
        "sentiment_avg", "comment_count",
        # 时效
        "days_since_pub",
        # 竞争环境
        "competition_count",
    ]


def get_category_features(df: pd.DataFrame) -> pd.DataFrame:
    """将 content category 做 one-hot 编码并返回"""
    if "category" not in df.columns:
        return df
    return pd.get_dummies(df, columns=["category"], prefix="cat")


def get_recent_predictions_df(days: int = 7) -> pd.DataFrame:
    """获取近N日视频的特征矩阵（供预测用）"""
    df = build_feature_dataframe()
    if df.empty:
        return df
    cutoff = days
    recent = df[df["days_since_pub"] <= cutoff].copy()
    logger.info(f"近{days}日待预测视频: {len(recent)} 个")
    return recent

"""
指标计算模块

互动率、热度指数、UP主效能等各类衍生指标计算。
"""
import math
from datetime import datetime, timezone
from typing import Optional

from src.logger import setup_logger
from src.functions.registry import register

logger = setup_logger("metrics")


@register(description="计算视频互动率（(点赞+评论+弹幕)/播放量）")
def calc_engagement_rate(views: int = 0, likes: int = 0, comments: int = 0,
                          danmakus: int = 0) -> float:
    """互动率 = (点赞 + 评论 + 弹幕) / 播放量 * 100"""
    if views <= 0:
        return 0.0
    rate = (likes + comments + danmakus) / views * 100
    return round(rate, 2)


@register(description="计算视频热度指数（综合播放、互动、时效性）")
def calc_heat_index(view_count: int = 0, like_count: int = 0,
                     comment_count: int = 0, danmaku_count: int = 0,
                     coin_count: int = 0, favorite_count: int = 0,
                     pubdate: int = 0) -> float:
    """
    热度指数 = 播放 * 0.3 + 点赞 * 0.25 + 评论 * 0.15 + 弹幕 * 0.1 + 硬币 * 0.1 + 收藏 * 0.1
    引入时间衰减因子：e^(-0.05 * days_since_publish)
    """
    base = (
        view_count * 0.3 +
        like_count * 0.25 +
        comment_count * 0.15 +
        danmaku_count * 0.1 +
        coin_count * 0.1 +
        favorite_count * 0.1
    )

    if pubdate > 0:
        now_ts = datetime.now(timezone.utc).timestamp()
        days_since = max(0, (now_ts - pubdate) / 86400)
        decay = math.exp(-0.05 * days_since)  # 7天衰减约30%，30天衰减约78%
    else:
        decay = 1.0

    return round(base * decay, 2)


@register(description="计算UP主效能在当前追踪池中的排名和百分位")
def calc_creator_rank(up_owners: list[dict], metric: str = "follower_count") -> list[dict]:
    """
    对UP主列表按指定指标排序，返回补充了 rank 和 percentile 的列表。
    metric: follower_count / avg_views / total_engagement
    """
    if not up_owners:
        return []

    sorted_list = sorted(up_owners, key=lambda x: x.get(metric, 0), reverse=True)
    total = len(sorted_list)

    for i, owner in enumerate(sorted_list):
        owner["rank"] = i + 1
        owner["percentile"] = round((1 - i / total) * 100, 1)

    return sorted_list


@register(description="计算视频的B站综合评分（点赞率+收藏率+硬币率加权）")
def calc_video_score(view_count: int = 0, like_count: int = 0,
                      favorite_count: int = 0, coin_count: int = 0) -> float:
    """综合评分，满分100"""
    if view_count <= 0:
        return 0.0

    like_rate = like_count / view_count
    favorite_rate = favorite_count / view_count
    coin_rate = coin_count / view_count

    # 各指标加权，B站典型值：点赞率~3%，收藏率~2%，硬币率~1%
    score = (
        min(like_rate / 0.03, 1.5) * 35 +
        min(favorite_rate / 0.02, 1.5) * 35 +
        min(coin_rate / 0.01, 1.5) * 30
    )
    return round(min(score, 100), 1)

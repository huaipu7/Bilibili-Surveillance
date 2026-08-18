"""
创作者内容风格画像引擎 (Creator Profiler)

基于 UP 主历史视频的标题、描述和分类，构建内容风格指纹。
输出结构化的 CreatorProfile，供匹配引擎使用。

依赖: jieba (已有), sklearn (已有), classifier (已有)
无需额外下载模型。
"""

import json
import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import jieba

from src.database.models import get_session, UpOwner, Video
from src.analysis.classifier import classify_video
from src.analysis.metrics import calc_engagement_rate
from src.logger import setup_logger

logger = setup_logger("creator_profiler")

# ─── 内容风格原型标签 ───
# 每个 UP 主会被归类到其主要创作方向
ARCHETYPES = {
    "攻略导师": {"攻略解说", "版本资讯"},
    "剧情考据党": {"剧情吐槽"},
    "二创达人": {"二创手书"},
    "整活乐子人": {"整活趣味"},
    "官方资讯站": {"官方动态", "版本资讯"},
    "综合型创作者": set(),
}


@dataclass
class CreatorProfile:
    """UP 主内容风格画像"""
    mid: int
    name: str
    follower_count: int
    tier: str                     # high / mid / low

    # 内容特征
    video_count: int
    top_keywords: list[str]       # 高频内容词 Top-15
    category_distribution: dict[str, float]  # {分类: 占比}
    dominant_category: str        # 占比最高的分类
    archetype: str                # 内容原型标签

    # 效能指标
    avg_engagement_rate: float
    avg_views: int
    total_views: int

    # 元信息
    generated_at: str = ""


def _list_videos_by_mid(mid: int) -> list[Video]:
    """查询某个 UP 主的所有视频"""
    session = get_session()
    try:
        return session.query(Video).filter(Video.mid == mid).order_by(Video.pubdate.desc()).all()
    finally:
        session.close()


def _extract_top_keywords(texts: list[str], top_n: int = 15) -> list[str]:
    """从多个文本中提取高频关键词"""
    all_text = " ".join(texts)
    words = jieba.lcut(all_text)
    # 过滤单字和停用词
    stopwords = {
        "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都",
        "一", "一个", "上", "也", "很", "到", "说", "要", "去", "你",
        "会", "着", "没有", "看", "好", "自己", "这", "他", "她", "它",
        "们", "那", "什么", "如何", "为何", "怎么", "可以", "这个", "那个",
        "还是", "不是", "就是", "但是", "因为", "所以", "真的", "没有",
        "不要", "可能", "已经", "知道", "觉得", "应该", "需要", "之后",
    }
    filtered = [w for w in words if len(w) > 1 and w not in stopwords]
    freqs = Counter(filtered)
    return [w for w, _ in freqs.most_common(top_n)]


def _classify_archetype(category_dist: dict[str, float]) -> str:
    """根据内容分布确定创作者原型标签"""
    if not category_dist:
        return "未分类"

    dominant = max(category_dist, key=category_dist.get)
    dominant_pct = category_dist[dominant]

    # 判断是否为综合型（没有任何一类超过50%）
    if dominant_pct < 0.5:
        return "综合型创作者"

    for archetype, cats in ARCHETYPES.items():
        if dominant in cats:
            return archetype

    return dominant


def build_creator_profile(mid: int) -> Optional[CreatorProfile]:
    """构建单个 UP 主的内容画像"""
    session = get_session()
    try:
        owner = session.query(UpOwner).filter_by(mid=mid).first()
    finally:
        session.close()

    if not owner:
        logger.warning(f"UP 主不存在: mid={mid}")
        return None

    videos = _list_videos_by_mid(mid)
    if not videos:
        logger.warning(f"UP 主无视频数据: {owner.name}(mid={mid})")
        return None

    # 逐条分类
    category_counts: dict[str, int] = defaultdict(int)
    titles_and_descs: list[str] = []
    total_views = 0
    total_likes = 0

    for v in videos:
        titles_and_descs.append(f"{v.title} {v.description}")
        result = classify_video(title=v.title, description=v.description)
        category_counts[result["category"]] += 1
        total_views += v.view_count or 0
        total_likes += v.like_count or 0

    # 分类分布
    n_videos = len(videos)
    cat_dist = {cat: round(c / n_videos, 3) for cat, c in sorted(category_counts.items(), key=lambda x: -x[1])}
    dominant_cat = max(cat_dist, key=cat_dist.get) if cat_dist else "其他"

    # 关键词
    top_kw = _extract_top_keywords(titles_and_descs)

    # 效能
    avg_views = total_views // n_videos
    er = calc_engagement_rate(views=total_views, likes=total_likes)

    # 原型
    archetype = _classify_archetype(cat_dist)

    from datetime import datetime, timezone
    return CreatorProfile(
        mid=mid,
        name=owner.name,
        follower_count=owner.follower_count,
        tier=owner.tier,
        video_count=n_videos,
        top_keywords=top_kw,
        category_distribution=cat_dist,
        dominant_category=dominant_cat,
        archetype=archetype,
        avg_engagement_rate=er,
        avg_views=avg_views,
        total_views=total_views,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


def build_all_profiles(tier: Optional[str] = None) -> list[CreatorProfile]:
    """构建所有追踪中 UP 主的画像"""
    session = get_session()
    try:
        q = session.query(UpOwner).filter_by(is_tracked=True)
        if tier:
            q = q.filter_by(tier=tier)
        owners = q.all()
    finally:
        session.close()

    profiles = []
    for owner in owners:
        try:
            profile = build_creator_profile(owner.mid)
            if profile:
                profiles.append(profile)
        except Exception as e:
            logger.warning(f"画像构建失败: {owner.name}(mid={owner.mid}): {e}")

    logger.info(f"画像构建完成: {len(profiles)}/{len(owners)} 个 UP 主")
    return profiles


# ─── 持久化 ───

PROFILES_DIR = "data/profiles"


def save_profiles(profiles: list[CreatorProfile]) -> str:
    """批量保存画像到 JSON"""
    save_dir = Path(PROFILES_DIR)
    save_dir.mkdir(parents=True, exist_ok=True)
    path = save_dir / "creator_profiles.json"
    data = {
        "profiles": [asdict(p) for p in profiles],
        "count": len(profiles),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    logger.info(f"画像已保存: {path}")
    return str(path)


def load_profiles() -> list[CreatorProfile]:
    """加载已保存的画像"""
    path = Path(PROFILES_DIR) / "creator_profiles.json"
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [CreatorProfile(**p) for p in data.get("profiles", [])]
    except Exception as e:
        logger.warning(f"加载画像失败: {e}")
        return []

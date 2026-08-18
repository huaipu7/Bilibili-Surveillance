"""
创作者智能匹配引擎 (Creator Matcher)

根据营销目标（如版本推广、攻略合作、二创扶持等），
匹配最合适的创作者，按综合匹配度排序。

匹配维度:
  - 内容分类匹配度 (category fit)
  - 创作者原型匹配度 (archetype fit)
  - 互动效能评分 (engagement)
  - 粉丝层级评分 (follower tier)
  - 粉丝数惩罚 (follower penalty) — 防止极低粉丝 UP 主异常排名
"""

import math
from dataclasses import dataclass, field
from typing import Optional

from src.analysis.creator_profiler import CreatorProfile, build_all_profiles, load_profiles, save_profiles
from src.logger import setup_logger

logger = setup_logger("creator_matcher")

# ─── 营销目标 ↔ 偏好内容映射 ───
# 每个目标对应: 偏好的内容分类 + 各维度权重
GOAL_CONFIGS: dict[str, dict] = {
    "版本推广": {
        "label": "📢 版本推广",
        "description": "寻找能高效传播版本新内容、新角色的创作者",
        "preferred_categories": {"官方动态", "版本资讯"},
        "preferred_archetypes": {"官方资讯站", "攻略导师"},
        "weights": {"category": 0.35, "archetype": 0.20, "engagement": 0.25, "tier": 0.20},
    },
    "攻略合作": {
        "label": "🎮 攻略合作",
        "description": "寻找高质量攻略、配队、养成内容创作者",
        "preferred_categories": {"攻略解说"},
        "preferred_archetypes": {"攻略导师"},
        "weights": {"category": 0.30, "archetype": 0.20, "engagement": 0.30, "tier": 0.20},
    },
    "二创扶持": {
        "label": "🎨 二创扶持",
        "description": "寻找同人、手书、MMD、cos等二创创作者",
        "preferred_categories": {"二创手书"},
        "preferred_archetypes": {"二创达人"},
        "weights": {"category": 0.40, "archetype": 0.25, "engagement": 0.20, "tier": 0.15},
    },
    "剧情解读": {
        "label": "📖 剧情解读",
        "description": "寻找剧情分析、考据、彩蛋解读类创作者",
        "preferred_categories": {"剧情吐槽"},
        "preferred_archetypes": {"剧情考据党"},
        "weights": {"category": 0.35, "archetype": 0.25, "engagement": 0.20, "tier": 0.20},
    },
    "整活推广": {
        "label": "😂 整活推广",
        "description": "寻找搞笑、整活、沙雕类创作者进行趣味推广",
        "preferred_categories": {"整活趣味"},
        "preferred_archetypes": {"整活乐子人"},
        "weights": {"category": 0.35, "archetype": 0.25, "engagement": 0.25, "tier": 0.15},
    },
    "综合曝光": {
        "label": "🌟 综合曝光",
        "description": "广泛覆盖，寻找综合能力最强的创作者",
        "preferred_categories": set(),
        "preferred_archetypes": set(),
        "weights": {"category": 0.10, "archetype": 0.10, "engagement": 0.40, "tier": 0.40},
    },
    "新人孵化": {
        "label": "🌱 新人孵化",
        "description": "发掘有潜力的中低粉丝创作者，提前建立合作关系",
        "preferred_categories": set(),
        "preferred_archetypes": set(),
        "weights": {"category": 0.20, "archetype": 0.15, "engagement": 0.45, "tier": 0.20},
    },
}


@dataclass
class CreatorMatch:
    """单个匹配结果"""
    profile: CreatorProfile
    overall_score: float            # 综合匹配度 0~1
    category_score: float           # 内容分类匹配度
    archetype_score: float          # 原型匹配度
    engagement_score: float         # 互动效能评分
    tier_score: float               # 粉丝层级评分
    match_reasons: list[str] = field(default_factory=list)


def _normalize(value: float, min_val: float, max_val: float) -> float:
    """将值归一化到 [0, 1]"""
    if max_val <= min_val:
        return 0.5
    return max(0.0, min(1.0, (value - min_val) / (max_val - min_val)))


def match_creators(
    goal: str = "综合曝光",
    top_n: int = 10,
    tier_filter: Optional[list[str]] = None,
    rebuild: bool = False,
) -> list[CreatorMatch]:
    """
    根据营销目标匹配最合适的创作者。

    Args:
        goal: 营销目标 key (见 GOAL_CONFIGS)
        top_n: 返回前 N 名
        tier_filter: 粉丝层级筛选, e.g. ["high", "mid"]
        rebuild: 是否重新构建画像（从 DB）

    Returns:
        按匹配度降序排列的 CreatorMatch 列表
    """
    if goal not in GOAL_CONFIGS:
        logger.warning(f"未知营销目标: {goal}，使用综合曝光")
        goal = "综合曝光"

    goal_cfg = GOAL_CONFIGS[goal]
    pref_cats = goal_cfg["preferred_categories"]
    pref_archs = goal_cfg["preferred_archetypes"]
    weights = goal_cfg["weights"]
    is_newcomer = goal == "新人孵化"

    # 加载或构建画像
    profiles = load_profiles() if not rebuild else []
    if not profiles or rebuild:
        profiles = build_all_profiles()
        if profiles:
            save_profiles(profiles)

    if not profiles:
        logger.warning("无创作者画像数据")
        return []

    # 应用层级筛选
    if tier_filter:
        profiles = [p for p in profiles if p.tier in tier_filter]

    if not profiles:
        return []

    # 提取各指标的最大最小值用于归一化
    eng_rates = [p.avg_engagement_rate for p in profiles]
    min_eng, max_eng = min(eng_rates), max(eng_rates)
    followers = [p.follower_count for p in profiles]
    min_follow, max_follow = min(followers), max(followers)

    scored: list[CreatorMatch] = []

    for p in profiles:
        # 1. 内容分类匹配度
        cat_score = 0.0
        if pref_cats:
            cat_score = sum(p.category_distribution.get(cat, 0.0) for cat in pref_cats)
        elif goal == "新人孵化":
            # 新人孵化不需要特定分类，取最高分类占比
            cat_score = max(p.category_distribution.values()) if p.category_distribution else 0.3
        else:
            cat_score = 0.5  # 综合曝光默认中等

        # 2. 原型匹配度
        arch_score = 1.0 if p.archetype in pref_archs else 0.0
        if not pref_archs:
            arch_score = 0.5  # 没有偏好就取中等

        # 3. 互动效能评分
        eng_score = _normalize(p.avg_engagement_rate, min_eng, max_eng)

        # 4. 粉丝层级评分
        if is_newcomer:
            # 新人孵化：中小创作者优先
            tier_scores = {"high": 0.2, "mid": 0.8, "low": 1.0}
            tier_score = tier_scores.get(p.tier, 0.5)
        else:
            tier_scores = {"high": 1.0, "mid": 0.7, "low": 0.4, "viral": 0.3}
            tier_score = tier_scores.get(p.tier, 0.5)

        # 综合得分
        overall = (
            cat_score * weights["category"]
            + arch_score * weights["archetype"]
            + eng_score * weights["engagement"]
            + tier_score * weights["tier"]
        )

        # 粉丝数惩罚：log 缩放确保粉丝数少的 UP 主不会异常高排名
        # 使用 log10(follower+1) 正则化到 [0, 1]，然后以 0.1 权重调整最终分数
        log_follow = math.log10(p.follower_count + 1)
        log_min = math.log10(min_follow + 1)
        log_max = math.log10(max_follow + 1)
        follower_penalty = _normalize(log_follow, log_min, log_max)
        overall = overall * 0.9 + follower_penalty * 0.1

        # 生成匹配理由
        reasons = []
        if cat_score > 0.3:
            top_cats = sorted(p.category_distribution.items(), key=lambda x: -x[1])[:2]
            cat_str = "、".join(f"{c}({pct*100:.0f}%)" for c, pct in top_cats)
            reasons.append(f"内容偏向 {cat_str}")
        if eng_score > 0.7:
            reasons.append(f"互动率高 ({p.avg_engagement_rate:.1f}%)")
        if p.tier == "high" and not is_newcomer:
            reasons.append(f"头部创作者 ({p.follower_count//10000}万粉丝)")
        if p.tier in ("mid", "low") and is_newcomer:
            reasons.append("潜力新人，可早期绑定")
        if p.archetype in pref_archs:
            reasons.append(f"原型匹配「{p.archetype}」")

        match = CreatorMatch(
            profile=p,
            overall_score=round(overall, 4),
            category_score=round(cat_score, 3),
            archetype_score=round(arch_score, 3),
            engagement_score=round(eng_score, 3),
            tier_score=round(tier_score, 3),
            match_reasons=reasons,
        )
        scored.append(match)

    scored.sort(key=lambda x: x.overall_score, reverse=True)
    logger.info(f"创作者匹配完成: goal={goal}, 候选={len(scored)}, 返回={min(top_n, len(scored))}")
    return scored[:top_n]


def get_goals() -> list[tuple[str, str, str]]:
    """返回所有营销目标列表: (key, label, description)"""
    return [(k, v["label"], v["description"]) for k, v in GOAL_CONFIGS.items()]

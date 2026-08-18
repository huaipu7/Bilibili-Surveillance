"""
分发优化建议引擎 (Distribution Optimizer)

基于爆款预测结果，生成加推建议、渠道策略、预算分配建议。
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional

from src.prediction.predictor import ViralPrediction


@dataclass
class BoostSuggestion:
    """单个加推建议"""
    bvid: str
    title: str
    author: str
    category: str

    viral_score: float
    priority: str           # "high" | "medium" | "low"
    confidence: float

    # 建议策略
    suggested_action: str
    budget_tier: str        # "high" | "medium" | "low"
    target_audience: str
    expected_roi: str
    timing: str

    # 理由
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class OptimizationReport:
    suggestions: list[BoostSuggestion] = field(default_factory=list)
    n_high_priority: int = 0
    n_medium_priority: int = 0
    n_low_priority: int = 0
    generated_at: str = ""

    def to_dict(self) -> dict:
        return {
            "suggestions": [s.to_dict() for s in self.suggestions],
            "n_high_priority": self.n_high_priority,
            "n_medium_priority": self.n_medium_priority,
            "n_low_priority": self.n_low_priority,
            "generated_at": self.generated_at,
        }


class DistributionOptimizer:
    """
    分发优化器

    输入预测结果 → 输出加推策略建议。
    """

    def __init__(self, prediction_result=None):
        self.result = prediction_result

    def optimize(self, prediction_result=None) -> OptimizationReport:
        """运行优化分析"""
        if prediction_result is not None:
            self.result = prediction_result

        if not self.result or not self.result.predictions:
            return OptimizationReport(generated_at=datetime.now().isoformat())

        suggestions = []
        for pred in self.result.predictions:
            suggestion = self._generate_suggestion(pred)
            suggestions.append(suggestion)

        n_high = sum(1 for s in suggestions if s.priority == "high")
        n_medium = sum(1 for s in suggestions if s.priority == "medium")

        return OptimizationReport(
            suggestions=suggestions,
            n_high_priority=n_high,
            n_medium_priority=n_medium,
            n_low_priority=len(suggestions) - n_high - n_medium,
            generated_at=datetime.now().isoformat(),
        )

    def _generate_suggestion(self, pred: ViralPrediction) -> BoostSuggestion:
        """为单个视频生成加推建议"""
        score = pred.viral_score
        confidence = pred.confidence

        # ── 优先级 ──
        if score >= 0.7 and confidence >= 0.4:
            priority = "high"
        elif score >= 0.5 or (score >= 0.4 and confidence >= 0.6):
            priority = "medium"
        else:
            priority = "low"

        # ── 预算级别 ──
        if priority == "high":
            budget_tier = "high"
            if "头部" in pred.tier_label:
                budget_tier = "very_high"
        elif priority == "medium":
            budget_tier = "medium"
        else:
            budget_tier = "low"

        # ── 建议行动 ──
        if pred.is_viral and priority == "high":
            suggested_action = "立即加推 — 爆款已确认，加大投流预算"
        elif priority == "high":
            suggested_action = "重点加推 — 高潜力视频，建议48小时内启动推广"
        elif priority == "medium":
            suggested_action = "观察加推 — 中等潜力，配合自然流量观察24小时后再决定"
        else:
            suggested_action = "维持自然流量 — 不建议额外投流"

        # ── 目标受众 ──
        audience_map = {
            "攻略解说": "游戏攻略玩家 / 强度党",
            "官方动态": "全体玩家 / 版本更新关注者",
            "版本资讯": "活跃玩家 / 内鬼关注者",
            "二创手书": "同人圈 / 二次元爱好者",
            "剧情吐槽": "剧情党 / 考据党",
            "整活趣味": "泛娱乐用户 / 沙雕网友",
        }
        target_audience = audience_map.get(pred.category, "目标玩家群体")

        # ── 预期 ROI ──
        if priority == "high" and pred.viral_coeff > 1:
            expected_roi = f"预计播放量可达粉丝数{pred.viral_coeff:.1f}倍，建议加大投入"
        elif priority == "high":
            expected_roi = "预期 ROI 良好，建议测试投流"
        elif priority == "medium":
            expected_roi = "ROI 不确定，建议小预算测试"
        else:
            expected_roi = "不建议投流"

        # ── 时机 ──
        days = pred.days_since_pub
        if days < 1:
            timing = "黄金窗口期（发布24小时内），立即行动"
        elif days < 3:
            timing = "尚在窗口期（发布3天内），尽快决定"
        elif days < 7:
            timing = "窗口期即将关闭（发布1周内）"
        else:
            timing = "已过最佳加推窗口"

        # ── 理由 ──
        reasons = []
        if pred.engagement_score > 0.6:
            reasons.append(f"互动率高 ({pred.engagement_score:.0%})")
        if pred.up_history_score > 0.6:
            reasons.append(f"UP主历史表现优异 ({pred.up_history_score:.0%})")
        if pred.category_score > 0.6:
            reasons.append(f"内容分类热度高 ({pred.category_score:.0%})")
        if pred.title_score > 0.6:
            reasons.append("标题吸引力强")
        if pred.is_viral:
            reasons.append(f"已确认爆款 (播放/粉丝={pred.viral_coeff:.1f}x)")
        if pred.sentiment_score > 0.6:
            reasons.append("评论情感正向")

        return BoostSuggestion(
            bvid=pred.bvid,
            title=pred.title,
            author=pred.author,
            category=pred.category,
            viral_score=pred.viral_score,
            priority=priority,
            confidence=pred.confidence,
            suggested_action=suggested_action,
            budget_tier=budget_tier,
            target_audience=target_audience,
            expected_roi=expected_roi,
            timing=timing,
            reasons=reasons,
        )

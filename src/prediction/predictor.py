"""
爆款潜力预测引擎 (Viral Potential Predictor)

两层架构：
  1. 启发式评分（始终可用）— 基于互动率 × UP主层级 × 内容热度
  2. LightGBM 模型（数据 ≥ 50 时自动激活）— SHAP 可解释性

覆盖 JD：#2（精准内容模型）#3（AI优化内容生产）#4（技术选型与模型调优）
"""

import json
import math
import pickle
import hashlib
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import Optional

import pandas as pd
import numpy as np

from src.prediction.feature_engine import (
    build_feature_dataframe,
    get_feature_columns,
    get_category_features,
    get_recent_predictions_df,
)
from src.analysis.trend_analyzer import TrendAnalyzer, TrendReport
from src.logger import setup_logger

logger = setup_logger("predictor")

# ─── 模型持久化路径 ───
MODEL_DIR = Path(__file__).parent.parent.parent / "data" / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
MODEL_PATH = MODEL_DIR / "viral_predictor.pkl"
ENCODER_PATH = MODEL_DIR / "category_encoder.pkl"
SCALER_PATH = MODEL_DIR / "feature_scaler.pkl"

# ─── 训练阈值 ───
MIN_TRAIN_SAMPLES = 50

# ─── 可调权重（启发式模式） ───
HEURISTIC_WEIGHTS = {
    "engagement": 0.20,
    "up_history": 0.20,
    "category_hotness": 0.15,
    "content_trend": 0.30,   # 内容趋势权重最高
    "title_quality": 0.05,
    "timing": 0.05,
    "sentiment": 0.05,
}

# ─── 分层权重（低/中/高层级使用不同权重分配） ───
# 高层级：UP主历史最可靠，内容趋势辅助
# 中层级：内容趋势主导，UP主历史中等
# 低层级：内容趋势绝对主导，UP主历史几乎不可靠
TIER_WEIGHTS = {
    "high": {
        "engagement": 0.25,
        "up_history": 0.30,
        "category_hotness": 0.10,
        "content_trend": 0.20,
        "title_quality": 0.05,
        "timing": 0.05,
        "sentiment": 0.05,
    },
    "mid": {
        "engagement": 0.20,
        "up_history": 0.15,
        "category_hotness": 0.15,
        "content_trend": 0.35,
        "title_quality": 0.05,
        "timing": 0.05,
        "sentiment": 0.05,
    },
    "low": {
        "engagement": 0.15,
        "up_history": 0.08,
        "category_hotness": 0.15,
        "content_trend": 0.45,
        "title_quality": 0.09,
        "timing": 0.05,
        "sentiment": 0.03,
    },
}

# ─── LightGBM 导入（可选） ───
try:
    import lightgbm as lgb
    LGB_AVAILABLE = True
except ImportError:
    LGB_AVAILABLE = False
    logger.info("lightgbm 未安装，将使用启发式评分模式")

try:
    import shap
    SHAP_AVAILABLE = True
except ImportError:
    SHAP_AVAILABLE = False


@dataclass
class ViralPrediction:
    """单个视频的预测结果"""
    bvid: str
    title: str
    author: str
    mid: int
    category: str

    # 预测分数
    viral_score: float          # 爆款潜力 0~1
    pred_log_views: float       # 预测 log10(播放量)
    confidence: float           # 置信度 0~1

    # 分维度评分
    engagement_score: float
    up_history_score: float
    category_score: float
    title_score: float
    timing_score: float
    sentiment_score: float
    trend_score: float = 0.0           # 内容趋势分 0~1
    trend_themes: list[str] = field(default_factory=list)  # 命中的热门主题

    # 特征贡献（SHAP / 启发式）
    top_features: list[dict] = field(default_factory=list)

    # 实际观测值
    actual_views: int = 0
    viral_coeff: float = 0.0
    days_since_pub: float = 0.0

    # 标签
    is_viral: bool = False
    tier_label: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PredictionResult:
    """批量预测结果"""
    predictions: list[ViralPrediction] = field(default_factory=list)
    model_mode: str = "heuristic"  # "heuristic" | "lightgbm"
    n_samples: int = 0
    n_features: int = 0
    trend_report: Optional[TrendReport] = None  # 内容趋势分析报告
    generated_at: str = ""

    def to_dict(self) -> dict:
        return {
            "predictions": [p.to_dict() for p in self.predictions],
            "model_mode": self.model_mode,
            "n_samples": self.n_samples,
            "n_features": self.n_features,
            "generated_at": self.generated_at,
        }


class ViralPredictor:
    """
    爆款潜力预测器

    Usage:
        predictor = ViralPredictor()
        result = predictor.predict(days=7)
    """

    def __init__(self):
        self.model = None
        self.tier_models = {}           # 分层 LightGBM 模型 {tier: model}
        self.feature_cols = get_feature_columns()
        self.is_trained = False
        self.model_mode = "heuristic"
        self.trend_report = None        # 趋势分析报告（由 predict() 填充）
        self.trend_analyzer = TrendAnalyzer()

        # 加载已训练的模型
        self._load_model()

    # ──────────────────────────────────────────
    #  外部 API
    # ──────────────────────────────────────────

    def predict(self, days: int = 7, top_n: int = 20) -> PredictionResult:
        """
        预测近 N 日视频的爆款潜力。

        Args:
            days: 分析近几日发布视频
            top_n: 返回 Top N

        Returns:
            PredictionResult 含排序后的预测列表
        """
        df = get_recent_predictions_df(days=days)
        if df.empty:
            logger.warning("无近期视频可预测")
            return PredictionResult(generated_at=datetime.now().isoformat())

        # 内容趋势分析（用于 trend_score 维度）
        try:
            self.trend_report = self.trend_analyzer.analyze(days=days * 2, min_views=1000)
            n_themes = len(self.trend_report.themes)
            logger.info(f"内容趋势分析: {n_themes} 个活跃主题")
        except Exception as e:
            logger.warning(f"趋势分析失败（不影响预测）: {e}")
            self.trend_report = None

        # 获取内容热度基准 & 各层级实际播放量分布
        hotness_map = self._compute_category_hotness(df)
        tier_view_stats = self._compute_tier_view_stats(df)

        predictions = []
        for _, row in df.iterrows():
            pred = self._predict_one(row, hotness_map, tier_view_stats)
            predictions.append(pred)

        # 按爆款分降序排列
        predictions.sort(key=lambda p: p.viral_score, reverse=True)

        # 精度追踪
        try:
            self._track_accuracy(predictions, df)
        except Exception as e:
            logger.debug(f"预测精度追踪失败: {e}")

        logger.info(
            f"预测完成: {len(predictions)} 视频, "
            f"模式={self.model_mode}, Top1={predictions[0].title[:20] if predictions else 'N/A'}"
        )
        return PredictionResult(
            predictions=predictions[:top_n],
            model_mode=self.model_mode,
            n_samples=len(df),
            n_features=len(self.feature_cols),
            trend_report=self.trend_report,
            generated_at=datetime.now().isoformat(),
        )

    def train(self, force: bool = False) -> bool:
        """
        用数据库历史数据训练 LightGBM 模型。

        Returns:
            True 表示训练成功或已是最新
        """
        if not LGB_AVAILABLE:
            logger.info("lightgbm 未安装，跳过训练")
            return False

        df = build_feature_dataframe()
        if len(df) < MIN_TRAIN_SAMPLES:
            logger.info(f"训练数据不足: {len(df)} < {MIN_TRAIN_SAMPLES}")
            return False

        # 准备训练数据
        df_encoded = get_category_features(df)
        # 重新获取含 category one-hot 的列
        feature_cols = [c for c in self.feature_cols if c in df_encoded.columns]
        # 加上 one-hot 列
        cat_cols = [c for c in df_encoded.columns if c.startswith("category_")]
        all_features = feature_cols + cat_cols

        X = df_encoded[all_features].fillna(0)
        y = df_encoded["log_views"].values

        # 训练 LightGBM
        try:
            model = lgb.LGBMRegressor(
                n_estimators=200,
                max_depth=6,
                learning_rate=0.05,
                num_leaves=31,
                min_child_samples=5,
                subsample=0.8,
                colsample_bytree=0.8,
                random_state=42,
                verbose=-1,
            )
            model.fit(X, y)

            self.model = model
            self.is_trained = True
            self.model_mode = "lightgbm"
            self._feature_cols_trained = all_features

            # ── 训练分层 LightGBM 模型（low / mid / high） ──
            self.tier_models = {}
            tier_cols = {"high": "up_tier_high", "mid": "up_tier_mid", "low": "up_tier_low"}
            for tier_name, tier_col in tier_cols.items():
                tier_df = df_encoded[df_encoded[tier_col] == 1]
                if len(tier_df) < MIN_TRAIN_SAMPLES:
                    logger.info(f"跳过 {tier_name} 层级模型：数据不足 ({len(tier_df)} < {MIN_TRAIN_SAMPLES})")
                    continue

                # 各层级使用不同超参
                if tier_name == "mid":
                    # mid 层：更多树 + 低学习率 + 深度适中，充分学习 296 样本的模式
                    params = dict(
                        n_estimators=300,
                        max_depth=5,
                        learning_rate=0.02,
                        num_leaves=24,
                        min_child_samples=8,
                        subsample=0.7,
                        colsample_bytree=0.7,
                        reg_alpha=0.1,
                        reg_lambda=0.3,
                        min_split_gain=0.01,
                        random_state=42,
                        verbose=-1,
                    )
                elif tier_name == "high":
                    # high 层：样本少（41），浅树防过拟合
                    params = dict(
                        n_estimators=100,
                        max_depth=3,
                        learning_rate=0.05,
                        num_leaves=8,
                        min_child_samples=2,
                        subsample=0.9,
                        colsample_bytree=0.8,
                        random_state=42,
                        verbose=-1,
                    )
                else:
                    # low 层：样本多（1996），深树充分学习
                    params = dict(
                        n_estimators=250,
                        max_depth=6,
                        learning_rate=0.05,
                        num_leaves=31,
                        min_child_samples=10,
                        subsample=0.8,
                        colsample_bytree=0.8,
                        random_state=42,
                        verbose=-1,
                    )

                X_tier = tier_df[all_features].fillna(0)
                y_tier = tier_df["log_views"].values
                tier_model = lgb.LGBMRegressor(**params)

                if tier_name == "mid" and len(tier_df) >= 100:
                    # mid 层使用 early_stopping 防止过拟合
                    train_size = max(50, int(len(tier_df) * 0.8))
                    X_train, X_val = X_tier[:train_size], X_tier[train_size:]
                    y_train, y_val = y_tier[:train_size], y_tier[train_size:]
                    tier_model.fit(
                        X_train, y_train,
                        eval_set=[(X_val, y_val)],
                        eval_metric="mae",
                        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
                    )
                else:
                    tier_model.fit(X_tier, y_tier)

                self.tier_models[tier_name] = tier_model
                logger.info(f"{tier_name} 层级 LightGBM 训练完成: {len(X_tier)} 样本")

            # 持久化
            model_data = {
                "model": model,
                "feature_cols": all_features,
                "trained_at": datetime.now().isoformat(),
                "tier_models": self.tier_models,
            }
            with open(MODEL_PATH, "wb") as f:
                pickle.dump(model_data, f)

            logger.info(
                f"LightGBM 训练完成: {len(X)} 样本, {len(all_features)} 特征, "
                f"{len(self.tier_models)} 个分层模型"
            )
            return True

        except Exception as e:
            logger.error(f"LightGBM 训练失败: {e}")
            return False

    # ──────────────────────────────────────────
    #  内部方法
    # ──────────────────────────────────────────

    def _predict_one(self, row: pd.Series, hotness_map: dict, tier_view_stats: dict = None) -> ViralPrediction:
        """单个视频的预测"""
        category = row.get("category", "unknown")
        hotness = hotness_map.get(category, 0.5)

        title_len = row.get("title_len", 0)
        title_wc = row.get("title_word_count", 0)

        # ── 分维度评分 ──
        eng_score = self._score_engagement(row)
        up_score = self._score_up_history(row)
        cat_score = self._score_category(category, hotness)
        title_score = self._score_title(title_len, title_wc, row)
        timing_score = self._score_timing(row)
        sent_score = self._score_sentiment(row)
        trend_score, trend_themes = self._score_content_trend(row)

        # ── 分层权重 ──
        tier = "high" if row.get("up_tier_high") else ("mid" if row.get("up_tier_mid") else "low")
        weights = TIER_WEIGHTS.get(tier, HEURISTIC_WEIGHTS)

        # ── 综合评分（分层加权） ──
        viral_score = (
            eng_score * weights["engagement"]
            + up_score * weights["up_history"]
            + cat_score * weights["category_hotness"]
            + title_score * weights["title_quality"]
            + timing_score * weights["timing"]
            + sent_score * weights["sentiment"]
            + trend_score * weights["content_trend"]
        )

        # ── 趋势-UP主协同加成（适度，防止饱和） ──
        synergy = 1.0
        if trend_score > 0.25 and up_score > 0.5:
            synergy = 1.08
        elif trend_score > 0.3 and eng_score > 0.5:
            synergy = 1.05
        heuristic_score = min(1.0, viral_score * synergy)

        # 如已训练，LightGBM + 启发式混合输出
        lgb_active = False
        if self.is_trained and self.model is not None:
            try:
                lgb_log = self._predict_lgb_raw(row, tier)
                if lgb_log is not None:
                    pred_views = int(10 ** lgb_log)
                    # 速度归一化：log10(views/day)，避免老视频因总播放累积而虚高
                    days = max(row.get("days_since_pub", 1), 1)
                    log_velocity = lgb_log - math.log10(days)  # log10(日均播放量)
                    # /5 对应 0~5.5 log_velocity 范围 → 日均约 1~316K，覆盖更多真实分布
                    lgb_viral = max(0.0, min(1.0, (log_velocity + 0.5) / 6))
                    # 混合：60% LGB 速度分 + 40% 启发式多维度分，防止 LGB 预测聚集时失去区分度
                    viral_score = 0.60 * lgb_viral + 0.40 * heuristic_score
                    lgb_active = True
            except Exception as e:
                logger.debug(f"LightGBM 预测失败 ({row.get('bvid','')}): {e}")

        if not lgb_active:
            viral_score = heuristic_score
            # 启发式模式：基于 UP 主历史播放量中位数 × 爆款分因子
            pred_views = self._estimate_views_heuristic(row, viral_score, trend_score)

        # 分层地板保护
        if tier == "low":
            floor_value = max(10, int(row.get("up_median_views", 10000) * 0.01))
        elif tier == "mid":
            floor_value = max(30, int(row.get("up_median_views", 50000) * 0.02))
        else:
            floor_value = 100
        pred_views = max(pred_views, floor_value)
        pred_log = math.log10(max(pred_views, 1))

        # ── 多因子置信度 ──
        days = row.get("days_since_pub", 1)
        confidence = 0.30  # 基础分：至少有 30% 置信度

        # 1. 模型模式 (0-0.25): LGB 比启发式更可靠
        if lgb_active:
            confidence += 0.25
        else:
            confidence += 0.10

        # 2. UP 主历史可靠性 (0-0.15): 视频数越多统计越可靠
        up_vc = int(row.get("up_video_count", 0))
        if up_vc >= 10:
            confidence += 0.15
        elif up_vc >= 5:
            confidence += 0.10
        elif up_vc >= 2:
            confidence += 0.05

        # 3. 层级样本量 (0-0.10): 该层级训练数据越多越可靠
        if tier == "low":
            confidence += 0.10
        elif tier == "mid":
            confidence += 0.06
        elif tier == "high":
            confidence += 0.04

        # 4. 预测合理性 (0-0.10): 预测日均 vs UP 历史日均越接近越可靠
        up_avg_views = row.get("up_avg_views", 0)
        if up_avg_views > 0 and lgb_active:
            pred_daily = pred_views / max(days, 1)
            up_daily = up_avg_views / 14
            ratio = min(pred_daily, up_daily) / max(pred_daily, up_daily, 0.01)
            confidence += min(0.10, ratio * 0.10)

        # 5. 观测时长 (0-0.10): 发布越久观测数据越多
        confidence += min(0.10, days / 28)

        confidence = min(1.0, confidence)

        # 爆款标签
        viral_coeff = row.get("viral_coeff", 0)
        is_viral = viral_coeff > 3.0 or row.get("view_quantile", 0) > 0.85

        # 特征贡献（Top 5）
        top_features = self._get_top_features(row, weights, trend_score, trend_themes)

        return ViralPrediction(
            bvid=row.get("bvid", ""),
            title=row.get("title", ""),
            author=row.get("author", ""),
            mid=int(row.get("mid", 0)),
            category=category,
            viral_score=round(min(1.0, viral_score), 4),
            pred_log_views=round(pred_log, 4),
            confidence=round(confidence, 3),
            engagement_score=round(eng_score, 3),
            up_history_score=round(up_score, 3),
            category_score=round(cat_score, 3),
            title_score=round(title_score, 3),
            timing_score=round(timing_score, 3),
            sentiment_score=round(sent_score, 3),
            trend_score=round(trend_score, 3),
            trend_themes=trend_themes,
            top_features=top_features,
            actual_views=int(row.get("view_count", 0)),
            viral_coeff=round(viral_coeff, 3),
            days_since_pub=round(row.get("days_since_pub", 0), 1),
            is_viral=is_viral,
            tier_label=tier,
        )

    def _predict_lgb_raw(self, row: pd.Series, tier: str = "high") -> Optional[float]:
        """LightGBM 推理，直接返回 log_views。优先使用分层模型。"""
        # 确定使用哪个模型
        use_model = None
        use_features = None
        # mid 层样本太少（~300），使用全局模型（2345 样本）更稳健
        if tier in self.tier_models:
            use_model = self.tier_models[tier]
            use_features = self._feature_cols_trained
        elif self.model is not None and hasattr(self, "_feature_cols_trained"):
            use_model = self.model
            use_features = self._feature_cols_trained

        if use_model is None or use_features is None:
            return None
        try:
            df_encoded = get_category_features(row.to_frame().T)
            missing = [c for c in use_features if c not in df_encoded.columns]
            for c in missing:
                df_encoded[c] = 0
            X = df_encoded[use_features].fillna(0).astype(float)
            return float(use_model.predict(X)[0])
        except Exception as e:
            logger.debug(f"LGB predict error ({tier}): {e}")
            return None

    def _estimate_views_heuristic(self, row: pd.Series, viral_score: float,
                                  trend_score: float = 0.0) -> int:
        """
        启发式模式播放量预估（幂曲线映射）。

        viral_score(0~1) → views 使用 power=1.5 曲线：
          低分端（<0.5）压低，高分端（>0.7）拉升。
          Mid: 额外叠加 trend_score 加成（内容趋势强 → 增幅大）
        """
        median = row.get("up_median_views", 50000)
        max_v = row.get("up_max_views", int(median * 3))

        # ── 分层 range ──
        if row.get("up_tier_low", 0):
            upper = min(int(median * 1.2), max_v)
            lower = max(int(median * 0.03), 10)
        elif row.get("up_tier_mid", 0):
            upper = min(int(median * 1.5), max_v)
            lower = max(int(median * 0.05), 50)          # 降低 baseline
        else:
            upper = min(int(median * 1.3), max_v)
            lower = max(int(median * 0.15), 100)          # 适度降低 high baseline

        # ── 幂曲线映射：viral_score^1.5，低分端更贴地 ──
        scaled = viral_score ** 1.5
        pred = int(lower + scaled * (upper - lower))

        # ── Mid 层：trend_score 额外加成 ──
        if row.get("up_tier_mid", 0) and trend_score > 0.3:
            # trend_score 0.3~1.0 → 加成 1.0~1.6x
            trend_mult = 1.0 + trend_score * 0.6
            pred = int(pred * trend_mult)
        # ── Low 层：trend_score 微弱加成（趋势强时给有限提升） ──
        elif row.get("up_tier_low", 0) and trend_score > 0.5:
            trend_mult = 1.0 + trend_score * 0.25
            pred = int(pred * trend_mult)

        return max(pred, lower)

    # ── 各维度启发式评分 ──

    def _score_engagement(self, row: pd.Series) -> float:
        # 使用 UP 主历史平均互动率（无特征泄露）
        er = row.get("up_avg_engagement", 0)
        lr = row.get("up_avg_like_rate", 0)
        cr = row.get("up_avg_coin_rate", 0)
        fr = row.get("up_avg_fav_rate", 0)
        quality_bonus = (cr * 5 + fr * 3) * 10
        raw = er / 10.0 + quality_bonus
        return min(1.0, raw)

    def _score_up_history(self, row: pd.Series) -> float:
        avg_eng = row.get("up_avg_engagement", 0)
        avg_views = row.get("up_avg_views", 0)
        followers = row.get("up_followers", 1)
        # 历史平均互动率
        eng_score = min(1.0, avg_eng / 15.0)
        # 历史平均播放/粉丝比（低层级 UP 主压制上限防止虚高）
        ratio_cap = 0.3 if row.get("up_tier_low", 0) else 1.0
        view_ratio = avg_views / max(followers, 1)
        ratio_score = min(ratio_cap, view_ratio)
        return 0.6 * eng_score + 0.4 * ratio_score

    def _score_category(self, category: str, hotness: float) -> float:
        return hotness

    def _score_title(self, length: int, word_count: int, row: pd.Series) -> float:
        score = 0.5
        # 标题长度适中（15-30 字）
        if 15 <= length <= 30:
            score += 0.2
        elif length > 40:
            score -= 0.1
        # 有疑问/感叹词
        if row.get("title_has_qmark"):
            score += 0.15
        if row.get("title_has_exclaim"):
            score += 0.1
        if row.get("title_has_emoji"):
            score += 0.05
        return min(1.0, max(0.0, score))

    def _score_timing(self, row: pd.Series) -> float:
        score = 0.5
        # 晚间发布加分（18-22点）
        if row.get("is_evening"):
            score += 0.2
        elif row.get("is_afternoon"):
            score += 0.1
        # 工作日 vs 周末（周末略高）
        if row.get("is_weekend"):
            score += 0.1
        # 新鲜度：发布越近爆款潜力越高，14天为核心窗口
        days = row.get("days_since_pub", 14)
        freshness = max(0.0, 1.0 - days / 14)
        score = score * 0.6 + freshness * 0.4
        return min(1.0, max(0.0, score))

    def _score_content_trend(self, row: pd.Series) -> tuple[float, list[str]]:
        """基于内容趋势分析评分（命中热门主题 → 高分）"""
        if not self.trend_report:
            return 0.0, []
        title = row.get("title", "")
        if not title:
            return 0.0, []
        result = self.trend_analyzer.get_theme_viral_potential(title, self.trend_report)
        return result["score"], result["themes"]

    def _score_sentiment(self, row: pd.Series) -> float:
        sent = row.get("sentiment_avg", 0.5)
        # 情感分 0.5~0.8 最佳（中性偏正面）
        if 0.5 <= sent <= 0.8:
            return 0.8
        elif sent > 0.8:
            return 0.6
        elif sent >= 0.4:
            return 0.5
        return 0.3

    def _compute_category_hotness(self, df: pd.DataFrame) -> dict:
        """计算每个分类的热度基准（基于播放量中位数）"""
        if "category" not in df.columns or df.empty:
            return {}
        medians = df.groupby("category")["view_count"].median()
        if medians.empty:
            return {}
        max_med = medians.max()
        if max_med <= 0:
            return {cat: 0.5 for cat in medians.index}
        return {cat: min(1.0, v / max_med) for cat, v in medians.items()}

    def _compute_tier_view_stats(self, df: pd.DataFrame) -> dict:
        """计算各层级UP主的播放量分布统计数据（用于评估报告，不再用于绝对值预测）"""
        all_views = df["view_count"]
        global_stats = {
            "median": int(all_views.median()),
            "mean": int(all_views.mean()),
            "p25": int(all_views.quantile(0.25)),
            "p75": int(all_views.quantile(0.75)),
        }
        tier_cols = {"high": "up_tier_high", "mid": "up_tier_mid", "low": "up_tier_low"}
        stats = {}
        for tier, col in tier_cols.items():
            tier_df = df[df[col] == 1]
            if len(tier_df) < 3:
                stats[tier] = global_stats
                continue
            views = tier_df["view_count"]
            stats[tier] = {
                "median": int(views.median()),
                "mean": int(views.mean()),
                "p25": int(views.quantile(0.25)),
                "p75": int(views.quantile(0.75)),
                "count": len(views),
            }
        return stats

    def _get_top_features(self, row: pd.Series, weights: dict, trend_score: float = 0.0, trend_themes: list = None) -> list[dict]:
        """获取 Top-5 贡献特征（启发式模式，使用分层权重）"""
        trend_themes = trend_themes or []
        contributions = [
            ("互动率", self._score_engagement(row) * weights["engagement"]),
            ("UP主历史", self._score_up_history(row) * weights["up_history"]),
            ("内容热度", self._score_category(
                row.get("category", "unknown"),
                self._compute_category_hotness(row.to_frame().T).get(row.get("category", "unknown"), 0.5)
            ) * weights["category_hotness"]),
            ("标题质量", self._score_title(
                row.get("title_len", 0), row.get("title_word_count", 0), row
            ) * weights["title_quality"]),
            ("发布时间", self._score_timing(row) * weights["timing"]),
            ("评论情感", self._score_sentiment(row) * weights["sentiment"]),
            ("内容趋势", trend_score * weights["content_trend"]),
        ]
        if trend_themes:
            theme_str = "+".join(trend_themes[:3])
            contributions.append((f"🔥 {theme_str}", trend_score * weights["content_trend"]))
        contributions.sort(key=lambda x: x[1], reverse=True)
        return [
            {"name": name, "contribution": round(val, 4)}
            for name, val in contributions[:5]
        ]

    def _load_model(self):
        """加载已持久化的 LightGBM 模型（自动跳过含泄露特征的旧版）"""
        if not MODEL_PATH.exists():
            return
        try:
            with open(MODEL_PATH, "rb") as f:
                data = pickle.load(f)
            feature_cols = data["feature_cols"]
            # 检查是否含泄露特征（旧模型），如有则忽略
            leaky = {"like_rate", "coin_rate", "fav_rate", "danmaku_rate", "reply_rate", "engagement_rate"}
            if leaky & set(feature_cols):
                logger.warning("检测到旧版模型（含泄露特征），已忽略，请点击「训练模型」重新训练")
                return
            self.model = data["model"]
            self._feature_cols_trained = feature_cols
            self.tier_models = data.get("tier_models", {})
            self.is_trained = True
            self.model_mode = "lightgbm"
            if self.tier_models:
                logger.info(f"已加载新版 LightGBM 模型 ({len(feature_cols)} 特征, {len(self.tier_models)} 个分层模型)")
            else:
                logger.info(f"已加载新版 LightGBM 模型 ({len(feature_cols)} 特征, 无分层模型)")
        except Exception as e:
            logger.warning(f"模型加载失败: {e}")

    # ──────────────────────────────────────────
    #  预测精度追踪（Phase 3）
    # ──────────────────────────────────────────

    def _track_accuracy(self, predictions: list[ViralPrediction], df: pd.DataFrame):
        """将预测与实际播放量对比，记录误差"""
        import json
        from datetime import datetime as dt

        feedback_path = MODEL_DIR / "prediction_feedback.json"
        feedback = []
        if feedback_path.exists():
            try:
                with open(feedback_path, "r", encoding="utf-8") as f:
                    feedback = json.load(f)
            except Exception:
                feedback = []

        # 构建 bvid→actual_views 映射
        actual_map = {}
        for _, row in df.iterrows():
            bvid = row.get("bvid", "")
            views = row.get("view_count", 0)
            if bvid and views > 0:
                actual_map[bvid] = views

        now_ts = dt.now().isoformat()
        updated = 0
        new_entries = []

        for pred in predictions:
            bvid = pred.bvid
            actual = actual_map.get(bvid, 0)
            if actual == 0:
                continue
            pred_views = int(10 ** pred.pred_log_views)

            # 是否已有记录
            existing = [f for f in feedback if f["bvid"] == bvid]
            if existing:
                ef = existing[0]
                if actual > ef.get("actual_views", 0):
                    ef["actual_views"] = actual
                    ef["actual_log_views"] = math.log10(max(actual, 1))
                    ef["error_pct"] = abs(ef["predicted_views"] - actual) / max(actual, 1)
                    ef["verified_at"] = now_ts
                    updated += 1
            else:
                new_entries.append({
                    "bvid": bvid,
                    "title": pred.title[:50],
                    "author": pred.author,
                    "tier": pred.tier_label,
                    "predicted_views": pred_views,
                    "pred_log_views": pred.pred_log_views,
                    "actual_views": actual,
                    "actual_log_views": math.log10(max(actual, 1)),
                    "error_pct": round(abs(pred_views - actual) / max(actual, 1), 4),
                    "predicted_at": now_ts,
                    "verified_at": now_ts,
                })

        feedback.extend(new_entries)
        feedback = feedback[-2000:]  # 保留最近 2000 条，确保高层级数据不被过早淘汰
        feedback_path.parent.mkdir(parents=True, exist_ok=True)
        with open(feedback_path, "w", encoding="utf-8") as f:
            json.dump(feedback, f, ensure_ascii=False, indent=2)

        if new_entries or updated:
            logger.info(f"预测精度追踪: {len(new_entries)} 新增, {updated} 更新")


# ─── 便捷函数 ───

def run_prediction(days: int = 7, top_n: int = 20) -> PredictionResult:
    """一键运行预测"""
    predictor = ViralPredictor()
    return predictor.predict(days=days, top_n=top_n)


def train_model() -> bool:
    """训练 LightGBM 模型"""
    predictor = ViralPredictor()
    return predictor.train()

if __name__ == "__main__":
    result = run_prediction(days=30, top_n=10)
    print(f"模式: {result.model_mode}, 样本: {result.n_samples}")
    for p in result.predictions[:5]:
        print(f"  {p.title[:30]:30s} 评分={p.viral_score:.3f} 置信度={p.confidence:.2f}")

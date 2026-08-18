"""
情感分析模块

基于 SnowNLP 的批量情感分析，用于评论/弹幕的正面/负面判断。
"""
from typing import Optional

from snownlp import SnowNLP

from config import ANALYSIS
from src.logger import setup_logger
from src.functions.registry import register

logger = setup_logger("sentiment")

POSITIVE_THRESHOLD = ANALYSIS["sentiment_positive_threshold"]
NEGATIVE_THRESHOLD = ANALYSIS["sentiment_negative_threshold"]


@register(description="对文本列表进行批量情感分析，返回0~1分数列表")
def analyze_sentiment(texts: list[str]) -> list[float]:
    """批量情感分析，每条文本返回0~1的情感得分（越接近1越正面）"""
    scores = []
    for text in texts:
        try:
            if not text or not text.strip():
                scores.append(None)
                continue
            s = SnowNLP(text)
            scores.append(round(s.sentiments, 4))
        except Exception as e:
            logger.warning(f"sentiment analysis failed for text: {text[:30]}... error: {e}")
            scores.append(None)
    logger.info(f"sentiment analysis done: {len(scores)} items")
    return scores


@register(description="计算情感分布：正面/中性/负面评论的数量和占比")
def get_sentiment_distribution(scores: list[float]) -> dict:
    """根据情感分数计算分布"""
    valid = [s for s in scores if s is not None]
    if not valid:
        return {"positive": 0, "neutral": 0, "negative": 0,
                "positive_pct": 0, "neutral_pct": 0, "negative_pct": 0,
                "total": 0}

    positive = sum(1 for s in valid if s >= POSITIVE_THRESHOLD)
    negative = sum(1 for s in valid if s <= NEGATIVE_THRESHOLD)
    neutral = len(valid) - positive - negative
    total = len(valid)

    return {
        "positive": positive,
        "neutral": neutral,
        "negative": negative,
        "positive_pct": round(positive / total * 100, 1),
        "neutral_pct": round(neutral / total * 100, 1),
        "negative_pct": round(negative / total * 100, 1),
        "total": total,
    }


@register(description="对评论列表进行情感分析，返回添加了情感分数的评论列表")
def analyze_comments_sentiment(comments: list[dict]) -> list[dict]:
    """处理评论列表，每条补充 sentiment_score 字段"""
    texts = [c.get("content", "") for c in comments]
    scores = analyze_sentiment(texts)
    result = []
    for comment, score in zip(comments, scores):
        comment["sentiment_score"] = score
        result.append(comment)
    logger.info(f"comments sentiment analysis done: {len(result)} items")
    return result

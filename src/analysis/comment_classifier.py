"""
评论意图+情绪分类引擎 (Comment Intent & Emotion Classifier)

基于关键词+规则的多标签分类，将评论分为：
- 意图: question / suggestion / complaint / praise / sharing / discussion
- 情绪: excitement / satisfaction / disappointment / anger / confusion / neutral
"""
from collections import Counter
from datetime import datetime
from typing import Optional

from src.database.models import get_session, Comment
from src.logger import setup_logger

logger = setup_logger("comment_classifier")

# ─── 意图关键词 ───

INTENT_RULES = {
    "question": {
        "keywords": ["?", "？", "吗", "呢", "怎么", "如何", "为啥", "为什么", "啥意思",
                      "不懂", "求问", "请教", "有没有大佬", "求解"],
        "min_match": 1,
    },
    "suggestion": {
        "keywords": ["建议", "希望", "能不能", "要是", "就好了", "要是...就",
                      "优化", "改进", "增加", "加强", "削弱", "调整"],
        "min_match": 1,
    },
    "complaint": {
        "keywords": ["垃圾", "恶心", "受不了", "退坑", "退游", "垃圾游戏",
                      "卸载", "凉了", "什么玩意", "有病", "就这", "就这?",
                      "失望", "无语", "醉了", "坑", "割韭菜", "摆烂"],
        "min_match": 1,
    },
    "praise": {
        "keywords": ["好美", "太强", "神作", "绝了", "太棒了", "好帅", "好看",
                      "好可爱", "好喜欢", "爱了", "吹爆", "yyds", "YYDS",
                      "神了", "无敌", "完美", "顶级", "天花板"],
        "min_match": 1,
    },
    "sharing": {
        "keywords": ["我", "我的", "终于", "分享", "推荐", "今天", "昨天",
                      "刚刚", "给大家", "兄弟们", "家人们"],
        "min_match": 2,
    },
}

INTENT_LABELS = {
    "question": "提问",
    "suggestion": "建议",
    "complaint": "抱怨",
    "praise": "称赞",
    "sharing": "分享",
    "discussion": "讨论",
}

# ─── 情绪关键词 ───

EMOTION_RULES = {
    "excitement": {
        "keywords": ["期待", "快点", "什么时候", "希望出", "等不及", "好想要",
                      "好期待", "冲冲冲", "上线", "快来", "必抽", "必氪"],
        "min_match": 1,
    },
    "satisfaction": {
        "keywords": ["不错", "好看", "太棒了", "绝了", "满意", "好美", "吹爆",
                      "yyds", "YYDS", "爱了", "好喜欢", "满意", "好评"],
        "min_match": 1,
    },
    "disappointment": {
        "keywords": ["失望", "就这", "就这?", "就这样", "就这就这", "没意思",
                      "无聊", "一般", "不行", "拉了", "寄了", "拉了胯"],
        "min_match": 1,
    },
    "anger": {
        "keywords": ["气死", "垃圾", "什么玩意", "有病", "恶心", "吐了",
                      "服了", "醉了", "无语", "TM", "tmd", "md"],
        "min_match": 1,
    },
    "confusion": {
        "keywords": ["不懂", "不理解", "为什么", "啥意思", "疑惑", "奇怪",
                      "看不懂", "不明白", "啥", "什么情况", "怎么回事"],
        "min_match": 1,
    },
}

EMOTION_LABELS = {
    "excitement": "期待",
    "satisfaction": "满意",
    "disappointment": "失望",
    "anger": "愤怒",
    "confusion": "疑惑",
    "neutral": "中性",
}


def classify_intent(text: str) -> str:
    """
    分类评论意图，返回意图 key。
    按优先级: complaint > praise > question > suggestion > sharing > discussion
    """
    if not text:
        return "discussion"

    # 高优先级先检测
    for intent in ["complaint", "praise", "question", "suggestion", "sharing"]:
        rule = INTENT_RULES[intent]
        match_count = sum(1 for kw in rule["keywords"] if kw in text)
        if match_count >= rule["min_match"]:
            return intent

    return "discussion"


def classify_emotion(text: str, sentiment_score: Optional[float] = None) -> str:
    """
    分类评论情绪。关键词优先，无匹配时 fallback 到 sentiment_score。
    """
    if not text:
        return "neutral"

    for emotion in ["excitement", "anger", "disappointment", "satisfaction", "confusion"]:
        rule = EMOTION_RULES[emotion]
        match_count = sum(1 for kw in rule["keywords"] if kw in text)
        if match_count >= rule["min_match"]:
            return emotion

    # Fallback: 用 sentiment_score 判断
    if sentiment_score is not None:
        if sentiment_score >= 0.6:
            return "satisfaction"
        elif sentiment_score <= 0.4:
            return "disappointment"

    return "neutral"


def analyze_comment_distribution(days: int = 30, limit: int = 5000) -> dict:
    """
    分析近期评论的意图和情绪分布。

    Returns:
        {
            "total": 1000,
            "intent_distribution": {"提问": 200, "建议": 150, ...},
            "emotion_distribution": {"期待": 180, "满意": 300, ...},
            "intent_trend": [{"date": "...", "提问": 20, "建议": 15, ...}, ...],
        }
    """
    session = get_session()
    try:
        now = int(datetime.now().timestamp())
        cutoff = now - days * 86400
        rows = (
            session.query(Comment.content, Comment.sentiment_score, Comment.pub_time)
            .filter(
                Comment.pub_time >= cutoff,
                Comment.sentiment_score.isnot(None),
            )
            .order_by(Comment.pub_time.desc())
            .limit(limit)
            .all()
        )
    finally:
        session.close()

    if not rows:
        return {
            "total": 0,
            "intent_distribution": {label: 0 for label in INTENT_LABELS.values()},
            "emotion_distribution": {label: 0 for label in EMOTION_LABELS.values()},
            "intent_trend": [],
            "emotion_trend": [],
        }

    intent_counts: dict[str, int] = Counter()
    emotion_counts: dict[str, int] = Counter()
    intent_daily: dict[str, Counter] = {}
    emotion_daily: dict[str, Counter] = {}

    for content, score, pub_time in rows:
        if not content or score is None:
            continue

        intent = classify_intent(content)
        emotion = classify_emotion(content, score)

        intent_counts[intent] += 1
        emotion_counts[emotion] += 1

        if pub_time:
            d = datetime.fromtimestamp(pub_time).strftime("%Y-%m-%d")
            if d not in intent_daily:
                intent_daily[d] = Counter()
                emotion_daily[d] = Counter()
            intent_daily[d][intent] += 1
            emotion_daily[d][emotion] += 1

    # intent_trend: sorted by date
    sorted_dates = sorted(set(intent_daily.keys()) | set(emotion_daily.keys()))
    intent_trend = []
    emotion_trend = []
    for d in sorted_dates:
        intent_trend.append({
            "date": d,
            **{INTENT_LABELS[i]: intent_daily.get(d, Counter()).get(i, 0)
               for i in INTENT_LABELS},
        })
        emotion_trend.append({
            "date": d,
            **{EMOTION_LABELS[e]: emotion_daily.get(d, Counter()).get(e, 0)
               for e in EMOTION_LABELS},
        })

    # 转中文 label
    intent_dist = {INTENT_LABELS[k]: v for k, v in intent_counts.items()}
    emotion_dist = {EMOTION_LABELS[k]: v for k, v in emotion_counts.items()}

    # 补全缺失维度
    for label in INTENT_LABELS.values():
        intent_dist.setdefault(label, 0)
    for label in EMOTION_LABELS.values():
        emotion_dist.setdefault(label, 0)

    logger.info(f"评论分类完成: {len(rows)} 条")
    return {
        "total": len(rows),
        "intent_distribution": intent_dist,
        "emotion_distribution": emotion_dist,
        "intent_trend": intent_trend,
        "emotion_trend": emotion_trend,
    }

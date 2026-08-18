"""
方面级情感分析引擎 (Aspect-Based Sentiment Analysis)

将评论情感分映射到 6 个维度（角色/剧情/战斗/抽卡/美术/运营），
回答"用户对哪个方面满意/不满意"。
"""
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from src.database.models import get_session, Comment
from src.analysis.sentiment import POSITIVE_THRESHOLD, NEGATIVE_THRESHOLD
from src.logger import setup_logger

logger = setup_logger("aspect_sentiment")

# 6 个分析方面及其关键词词典
ASPECT_KEYWORDS = {
    "character": [
        "流萤", "黄泉", "砂金", "知更鸟", "星期日", "飞霄", "乱破", "灵砂",
        "云璃", "椒丘", "银狼", "景元", "符玄", "镜流", "刃", "卡芙卡",
        "希儿", "布洛妮娅", "姬子", "克拉拉", "罗刹", "白露", "彦卿",
        "阮梅", "黑天鹅", "花火", "托帕", "藿藿",
        "强度", "命座", "专武", "光锥", "星魂", "角色", "sp", "SP",
        "0命", "1命", "2命", "6命", "满命", "满命座",
    ],
    "story": [
        "剧情", "主线", "文本", "对话", "演出", "叙事", "故事",
        "匹诺康尼", "仙舟", "贝洛伯格", "翁法罗斯",
        "彩蛋", "伏笔", "刀子", "刀与糖", "世界观", "设定",
        "考据", "细节", "隐藏", "彩蛋",
    ],
    "combat": [
        "深渊", "混沌回忆", "虚构叙事", "末日幻影", "忘却之庭",
        "DPS", "dps", "配队", "阵容", "配速",
        "输出", "伤害", "大数字", "核爆",
        "攻略", "通关", "满星", "平民", "高配", "低配",
        "循环", "打伤害", "dps检测", "机制",
    ],
    "gacha": [
        "卡池", "保底", "歪了", "大保底", "小保底",
        "抽卡", "抽", "十连", "单抽", "连金", "双金",
        "欧皇", "非酋", "吸欧", "吸吸",
        "免费十抽", "抽出来了", "出货", "沉船",
        "648", "首充", "双倍", "充钱", "氪金",
    ],
    "art": [
        "建模", "立绘", "场景", "特效", "动画",
        "音乐", "BGM", "OST", "配乐", "战斗曲",
        "EP", "OP", "PV", "动画短片",
        "画风", "美术", "质感", "渲染", "画面",
        "好看", "好美", "帅", "漂亮", "精致",
    ],
    "operation": [
        "福利", "奖励", "活动", "签到", "补偿",
        "运营", "策划", "米哈游", "mhy", "ch",
        "优化", "改进", "建议", "希望", "能不能",
        "延期", "修复", "更新", "版本", "新版本",
        "黑暗森林", "复刻", "联动", "Fate",
    ],
}

ASPECT_LABELS = {
    "character": "角色",
    "story": "剧情",
    "combat": "战斗",
    "gacha": "抽卡",
    "art": "美术",
    "operation": "运营",
}


def analyze_aspect_sentiment(days: int = 30, limit: int = 5000) -> list[dict]:
    """
    分析近期评论的方面级情感。

    Args:
        days: 分析近N天评论
        limit: 最大评论数

    Returns:
        每个方面一个 dict:
        {
            "aspect": "角色",
            "aspect_key": "character",
            "mention_count": 342,
            "avg_score": 0.72,
            "distribution": {"positive": N, "neutral": N, "negative": N},
            "keywords_top": [...],
            "trend": [{"date": "...", "score": 0.71}, ...],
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
        logger.warning("无评论数据可供方面级分析")
        return _empty_results()

    # 按方面聚合
    aspect_scores: dict[str, list[float]] = defaultdict(list)
    aspect_dates: dict[str, list[str]] = defaultdict(list)
    aspect_keyword_hits: dict[str, list[str]] = defaultdict(list)

    import jieba

    for content, score, pub_time in rows:
        if not content or score is None:
            continue
        matched = _match_aspects(content)
        for aspect_key in matched:
            aspect_scores[aspect_key].append(score)
            if pub_time:
                d = datetime.fromtimestamp(pub_time).strftime("%Y-%m-%d")
                aspect_dates[aspect_key].append(d)
            # 提取匹配到的具体关键词（前3个）
            for kw in ASPECT_KEYWORDS[aspect_key]:
                if kw in content:
                    aspect_keyword_hits[aspect_key].append(kw)
                    break

    if not aspect_scores:
        return _empty_results()

    results = []
    for aspect_key in ASPECT_KEYWORDS:
        scores = aspect_scores.get(aspect_key, [])
        if not scores:
            results.append({
                "aspect": ASPECT_LABELS[aspect_key],
                "aspect_key": aspect_key,
                "mention_count": 0,
                "avg_score": 0.0,
                "distribution": {"positive": 0, "neutral": 0, "negative": 0},
                "keywords_top": [],
                "trend": [],
            })
            continue

        pos = sum(1 for s in scores if s >= POSITIVE_THRESHOLD)
        neg = sum(1 for s in scores if s <= NEGATIVE_THRESHOLD)
        neu = len(scores) - pos - neg
        avg_s = round(sum(scores) / len(scores), 3)

        # 高频关键词
        kw_hits = aspect_keyword_hits.get(aspect_key, [])
        from collections import Counter
        top_kws = [kw for kw, _ in Counter(kw_hits).most_common(5)]

        # 趋势（按天聚合）
        dates = aspect_dates.get(aspect_key, [])
        daily_scores = defaultdict(list)
        for d, s in zip(dates, scores):
            daily_scores[d].append(s)
        trend = [
            {"date": d, "score": round(sum(ss) / len(ss), 3)}
            for d, ss in sorted(daily_scores.items())
        ]

        results.append({
            "aspect": ASPECT_LABELS[aspect_key],
            "aspect_key": aspect_key,
            "mention_count": len(scores),
            "avg_score": avg_s,
            "distribution": {"positive": pos, "neutral": neu, "negative": neg},
            "keywords_top": top_kws,
            "trend": trend,
        })

    logger.info(f"方面级情感分析完成: {len(results)} 个方面")
    return results


def _match_aspects(text: str) -> list[str]:
    """返回文本匹配到的方面 key 列表（可多标签）"""
    matched = []
    for aspect_key, keywords in ASPECT_KEYWORDS.items():
        for kw in keywords:
            if kw in text:
                matched.append(aspect_key)
                break
    return matched


def _empty_results() -> list[dict]:
    return [
        {
            "aspect": label,
            "aspect_key": key,
            "mention_count": 0,
            "avg_score": 0.0,
            "distribution": {"positive": 0, "neutral": 0, "negative": 0},
            "keywords_top": [],
            "trend": [],
        }
        for key, label in ASPECT_LABELS.items()
    ]

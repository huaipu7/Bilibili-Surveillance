"""
视频内容分类引擎

基于关键词匹配，将视频归类为 官方动态/二创手书/攻略解说/剧情吐槽 等类别。
"""
from typing import Optional

from config import CLASSIFIER
from src.logger import setup_logger
from src.functions.registry import register

logger = setup_logger("classifier")

OFFICIAL_NAME = CLASSIFIER.get("official_up_name", "")
CATEGORIES = CLASSIFIER.get("categories", {})


@register(description="根据标题和描述对视频进行内容分类")
def classify_video(title: str = "", description: str = "", tags: list = None) -> dict:
    """
    分类视频内容。
    返回: {"category": str, "confidence": float, "matched_keyword": str}
    """
    tags = tags or []
    text = f"{title} {description} {' '.join(tags)}".lower()

    # 逐类别匹配
    best_category = "其他"
    best_confidence = 0.0
    matched_keyword = ""

    for category, keywords in CATEGORIES.items():
        for kw in keywords:
            if kw.lower() in text:
                # 关键词在标题中比在描述中更重要
                confidence = 0.8 if kw.lower() in title.lower() else 0.5
                if confidence > best_confidence:
                    best_category = category
                    best_confidence = confidence
                    matched_keyword = kw

    result = {
        "category": best_category,
        "confidence": round(best_confidence, 2),
        "matched_keyword": matched_keyword,
    }
    logger.debug(f"classified: '{title[:30]}' → {result['category']} ({result['confidence']})")
    return result


@register(description="批量分类多个视频")
def batch_classify(videos: list[dict]) -> list[dict]:
    """输入 [{title, description, ...}, ...]，返回补充了 category 字段的列表"""
    for v in videos:
        result = classify_video(
            title=v.get("title", ""),
            description=v.get("description", ""),
        )
        v["category"] = result["category"]
        v["classification_confidence"] = result["confidence"]
    logger.info(f"batch classified {len(videos)} videos")
    return videos

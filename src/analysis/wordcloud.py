"""
词云 & 热词热度图模块

提供词云生成和高频词提取功能，支持按时间段对比。
"""
import os
from collections import Counter
from typing import Optional

import jieba
import jieba.analyse

from config import ANALYSIS
from src.logger import setup_logger
from src.functions.registry import register

logger = setup_logger("wordcloud")

STOPWORDS = set(ANALYSIS.get("stopwords", []))
HOT_WORDS_TOP_K = ANALYSIS.get("hot_words_top_k", 20)

# 额外加载崩铁专有词以提高分词准确度
_CUSTOM_WORDS = [
    "崩坏星穹铁道", "星穹铁道", "崩铁", "千冶刃", "流萤", "黄泉",
    "知更鸟", "开拓者", "阮梅", "黑天鹅", "花火", "砂金",
    "波提欧", "翡翠", "云璃", "椒丘", "飞霄", "灵砂", "忘归人",
    "星期日", "阿格莱雅", "万维克", "遐蝶", "那刻夏", "赛飞儿",
    "白厄", "刻律德拉", "海瑟音", "Fate", "UBW", "远坂凛",
    "金闪闪", "吉尔伽美什", "Saber", "阿尔托莉雅",
    "星穹列车", "贝洛伯格", "仙舟罗浮", "匹诺康尼", "翁法罗斯",
]
for w in _CUSTOM_WORDS:
    jieba.add_word(w)


@register(description="从文本列表中提取高频词及其频次")
def extract_hot_words(texts: list[str], top_k: int = HOT_WORDS_TOP_K) -> list[dict]:
    """分词 + 去停用词 + 统计词频，返回 [{word, count}, ...]"""
    counter: Counter = Counter()
    for text in texts:
        if not text or not text.strip():
            continue
        words = jieba.lcut(text)
        for w in words:
            w = w.strip()
            if len(w) < 2:
                continue
            if w in STOPWORDS:
                continue
            counter[w] += 1

    most_common = counter.most_common(top_k)
    result = [{"word": w, "count": c} for w, c in most_common]
    logger.info(f"extracted top {len(result)} hot words")
    return result


@register(description="按天分组的热词热度数据，返回 heatmap 所需数据格式")
def generate_hot_words_heatmap(
    texts_by_day: dict[str, list[str]], top_k: int = HOT_WORDS_TOP_K
) -> dict:
    """
    按天输入文本，输出热词热度图数据。
    texts_by_day: {"2026-05-01": ["text1", "text2"], ...}
    返回: {
        "dates": [...],
        "words": [...],
        "matrix": [[count, ...], ...],  # words x dates
    }
    """
    dates = sorted(texts_by_day.keys())
    all_texts = []
    for t_list in texts_by_day.values():
        all_texts.extend(t_list)

    # 全局 Top K 词
    top_words = [item["word"] for item in extract_hot_words(all_texts, top_k)]

    matrix = []
    for word in top_words:
        row = []
        for date in dates:
            day_texts = texts_by_day.get(date, [])
            day_words = jieba.lcut(" ".join(day_texts))
            row.append(day_words.count(word))
        matrix.append(row)

    logger.info(f"heatmap data: {len(dates)} days x {len(top_words)} words")
    return {
        "dates": dates,
        "words": top_words,
        "matrix": matrix,
    }


def generate_wordcloud(
    texts: list[str],
    output_path: str,
    width: int = None,
    height: int = None,
    max_words: int = None,
) -> Optional[str]:
    """
    生成词云图片保存到本地。
    需要 wordcloud 包：pip install wordcloud
    返回保存路径，失败返回 None。
    """
    try:
        from wordcloud import WordCloud
    except ImportError:
        logger.warning("wordcloud package not installed, skip image generation")
        return None

    w = width or ANALYSIS.get("wordcloud_width", 800)
    h = height or ANALYSIS.get("wordcloud_height", 400)
    mw = max_words or ANALYSIS.get("wordcloud_max_words", 100)

    # 合并所有文本
    full_text = " ".join(text.strip() for text in texts if text and text.strip())

    # 分词后再用空格连接（wordcloud 需要空格分隔的词）
    words = jieba.lcut(full_text)
    filtered = [w for w in words if len(w) >= 2 and w not in STOPWORDS]
    segmented = " ".join(filtered)

    try:
        wc = WordCloud(
            font_path="msyh.ttc",  # Windows 微软雅黑
            width=w,
            height=h,
            max_words=mw,
            background_color="white",
            collocations=False,
        )
        wc.generate(segmented)
        wc.to_file(output_path)
        logger.info(f"wordcloud saved to {output_path}")
        return output_path
    except Exception as e:
        logger.error(f"wordcloud generation failed: {e}")
        return None

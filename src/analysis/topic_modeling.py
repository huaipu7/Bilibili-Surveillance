"""
评论主题聚类引擎 (Topic Modeling)

TF-IDF + K-Means 自适应聚类。
jieba 分词 + 停用词过滤 → TF-IDF 向量化 → K-Means（轮廓系数自适应选 k）。
对短文本评论，TF-IDF 稀疏向量比句向量更具区分度。
"""

import json
import os
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import math
import re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.metrics import silhouette_score
from sklearn.metrics.pairwise import cosine_similarity

from src.database.repository import list_comments
from src.analysis.sentiment import POSITIVE_THRESHOLD, NEGATIVE_THRESHOLD
from config import AI
from src.logger import setup_logger

logger = setup_logger("topic_modeling")

# ─── jieba 分词初始化 ───
import jieba

# 加截崩铁领域词典（确保游戏术语被正确切分）
GAME_LEXICON = [
    "崩坏星穹铁道", "星穹铁道", "崩铁", "原神", "绝区零", "鸣潮",
    "开拓者", "星神", "命途", "光锥", "遗器", "行迹", "星魂",
    "卡芙卡", "景元", "饮月", "镜流", "托帕", "符玄", "藿藿",
    "阮梅", "黑天鹅", "花火", "黄泉", "砂金", "知更鸟",
    "匹诺康尼", "仙舟", "贝洛伯格", "模拟宇宙", "忘却之庭",
    "虚构叙事", "混沌回忆", "末日幻影",
]
for word in GAME_LEXICON:
    jieba.add_word(word)

# ─── 噪声过滤正则 ───
RE_BILIBILI_EMOJI = re.compile(r'\[[^\]]+\]')   # [doge] [笑哭] [打call]
RE_MENTION = re.compile(r'@\S+')                 # @用户名
RE_URL = re.compile(r'https?://\S+')             # 链接
RE_REPEATED_CHAR = re.compile(r'(.)\1{2,}')      # 哈哈哈 → 哈, 666 → 6

# ─── 停用词（中文通用 + B站噪声） ───
STOP_WORDS = {
    # 中文通用高频虚词
    "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一",
    "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "看", "好",
    "自己", "这", "他", "她", "它", "们", "那", "些",
    # 连词/副词（常常是关键词噪声）
    "什么", "怎么", "因为", "所以", "可以", "这个", "那个", "如果", "但是",
    "还是", "不是", "就是", "真的", "觉得", "知道", "应该", "可能", "已经",
    "比较", "虽然", "然后", "而且", "不过", "或者", "以后", "现在", "时候",
    "不会", "不能", "只是", "哪里", "这里", "那里", "大家", "有人", "一直",
    "一样", "一些", "有点", "起来", "没有", "为什么", "是不是",
    # B站评论区高频噪声
    "哈哈哈", "哈哈", "笑死", "确实", "卧槽", "我靠", "牛逼", "牛啊",
    "来了", "第一", "前排", "打卡", "绝了", "大佬", "好家伙",
    "666", "233", "111", "hhh",
    "沙发", "板凳", "地板",
    "视频", "评论", "回复", "点赞", "投币", "收藏", "转发",
    "关注", "三连", "一键三连",
    # 语气词/填充词
    "嗯", "呃", "哦", "噢", "啊", "呀", "吧", "吗", "嘛", "啦", "哟",
    "哈", "呵", "嘿", "嗨", "喂",
    "是吧", "对吧", "好吧", "好了", "行了", "对了",
    # 单字噪声（分词残留）
    "个", "这", "那", "就", "也", "还", "又", "都", "把", "被", "让",
    "给", "对", "从", "在", "到", "和", "与", "或", "而", "但", "并",
    "很", "太", "更", "最", "越", "极", "几", "多", "少", "大", "小",
}

# ─── 句向量模型已移除（v2: TF-IDF + K-Means，无需句向量） ───


@dataclass
class Topic:
    """单个话题簇"""
    topic_id: int
    keywords: list[str]              # Top-N 关键词
    doc_count: int                    # 包含评论数
    proportion: float                 # 占比
    sentiment_distribution: dict = field(default_factory=lambda:
        {"positive": 0, "neutral": 0, "negative": 0, "avg_score": 0.0})
    representative_comments: list[str] = field(default_factory=list)
    heat_index: float = 0.0           # 热度指数


@dataclass
class TopicResult:
    """话题挖掘结果"""
    topics: list[Topic]
    total_comments: int
    n_clusters: int
    silhouette: float                 # 聚类轮廓系数
    generated_at: str                 # ISO 时间戳
    pca_components: list[list] = field(default_factory=list)  # PCA 降维坐标


def _preprocess(texts: list[str]) -> list[str]:
    """中文分词 + 噪声过滤 + 停用词清洗，跳过无实质内容的短评"""
    result = []
    for t in texts:
        if not t or not t.strip():
            continue
        t = t.strip()
        if len(t) < 2 or len(t) > 500:
            continue

        # 移除 B站表情 [doge] [笑哭] ...
        t = RE_BILIBILI_EMOJI.sub("", t)
        # 移除 @提及
        t = RE_MENTION.sub("", t)
        # 移除 URL
        t = RE_URL.sub("", t)
        # 压缩重复字符：哈哈哈 → 哈, 666 → 6
        t = RE_REPEATED_CHAR.sub(r"\1", t)

        if not t.strip():
            continue
        # 跳过纯数字/标点
        if re.match(r'^[\d\s\+\-\*\/\.\,\;\:\(\)\[\]\!\?\"\']+$', t):
            continue

        # jieba 分词 + 停用词过滤
        words = [w for w in jieba.lcut(t) if w.strip() and w not in STOP_WORDS and len(w) >= 2]
        # 跳过无实质内容的短评（全停用词、纯语气等）
        if len(words) < 2:
            continue

        result.append(" ".join(words))
    return result


def extract_topics_from_comments(
    days: int = 7,
    max_comments: int = 2000,
    n_clusters: Optional[int] = None,
) -> TopicResult:
    """
    从近期评论中提取热点话题。

    使用 TF-IDF + K-Means 自适应聚类。
    jieba 分词 → TF-IDF 向量化 → K-Means（轮廓系数选最优 k）。
    相比句向量方案，TF-IDF 稀疏向量对短文本评论区分度更好。

    Args:
        days: 取最近N天的评论
        max_comments: 最大评论数
        n_clusters: 已废弃（K-Means 自适应选 k，无需预设）

    Returns:
        TopicResult 包含所有话题簇
    """
    # 1. 读取评论
    comments = list_comments(days=days, limit=max_comments)
    if not comments:
        logger.warning("无评论数据可聚类")
        return TopicResult(
            topics=[], total_comments=0, n_clusters=0,
            silhouette=0.0, generated_at=datetime.now(timezone.utc).isoformat(),
        )

    texts = [c.content or "" for c in comments]
    scores = [c.sentiment_score for c in comments]

    logger.info(f"读取 {len(texts)} 条评论，开始聚类")

    # 2. 分词预处理
    processed = _preprocess(texts)
    if len(processed) < 3:
        logger.warning("预处理后有效评论不足")
        return TopicResult(
            topics=[], total_comments=0, n_clusters=0,
            silhouette=0.0, generated_at=datetime.now(timezone.utc).isoformat(),
        )

    n_docs = len(processed)

    # 3. TF-IDF 向量化 + K-Means 聚类
    vectorizer = TfidfVectorizer(
        max_features=3000,
        min_df=2,
        max_df=0.8,
        ngram_range=(1, 2),
        sublinear_tf=True,
        stop_words=list(STOP_WORDS),
    )
    tfidf_matrix = vectorizer.fit_transform(processed)
    feature_names = vectorizer.get_feature_names_out()
    logger.info(f"TF-IDF 矩阵形状: {tfidf_matrix.shape}")

    # K-Means 自适应 k 搜索（轮廓系数引导）
    max_k = min(AI["topic_max_clusters"], max(3, n_docs // 5))
    best_k = 2
    best_sil = -1.0
    best_labels = None

    for k in range(2, max_k + 1):
        km = KMeans(n_clusters=k, random_state=42, n_init="auto")
        labels = km.fit_predict(tfidf_matrix)
        try:
            sil = float(silhouette_score(tfidf_matrix, labels, sample_size=min(1000, n_docs)))
        except Exception:
            continue
        if sil > best_sil:
            best_sil = sil
            best_k = k
            best_labels = labels
            best_km = km

    labels = best_labels
    n_actual_clusters = best_k
    unique_labels = sorted(set(labels))
    logger.info(f"自适应选 k={best_k}（轮廓系数={best_sil:.3f}）")

    # 4. 轮廓系数
    sil = best_sil
    logger.info(f"轮廓系数: {sil:.3f}")

    # 5. 降维（TruncatedSVD，用于可视化）
    svd = TruncatedSVD(n_components=min(2, tfidf_matrix.shape[1] - 1), random_state=42)
    coords = svd.fit_transform(tfidf_matrix)
    pca_components = coords.tolist() if coords.size > 0 else []

    # 6. 构建话题描述
    topics_map: dict[int, dict] = {}
    for i in unique_labels:
        mask = labels == i
        cluster_indices = np.where(mask)[0]
        if len(cluster_indices) < 2:
            continue

        # Top 关键词（聚类内 TF-IDF 均值排序，替代 K-Means 质心）
        cluster_data = tfidf_matrix[cluster_indices].toarray()
        cluster_tfidf = cluster_data.mean(axis=0)
        top_indices = cluster_tfidf.argsort()[::-1][:AI["topic_top_n_words"]]
        keywords = [str(feature_names[idx]) for idx in top_indices if idx < len(feature_names)]

        # 所属评论及其情感
        cluster_scores = [scores[int(idx)] for idx in cluster_indices if int(idx) < len(scores)]
        pos = sum(1 for s in cluster_scores if s is not None and s >= POSITIVE_THRESHOLD)
        neg = sum(1 for s in cluster_scores if s is not None and s <= NEGATIVE_THRESHOLD)
        neu = len(cluster_scores) - pos - neg
        avg_s = float(np.mean([s for s in cluster_scores if s is not None])) if cluster_scores else 0.0

        # 代表性评论（取 TF-IDF 余弦相似度最接近聚类中心的 3 条）
        centroid = cluster_data.mean(axis=0, keepdims=True)
        sims = cosine_similarity(cluster_data, centroid).ravel()
        closest = sims.argsort()[::-1][:3]
        rep_comments = []
        for idx in closest:
            cid = int(cluster_indices[idx])
            if cid < len(texts):
                rep_comments.append(texts[cid][:80])

        # 热度指数（用 sqrt(proportion) 压制大聚类 dominance）
        proportion = len(cluster_indices) / n_docs
        sentiment_spread = (pos / len(cluster_scores)) if cluster_scores else 0
        heat = round(math.sqrt(proportion) * (1 + sentiment_spread) * 100, 1)

        topics_map[i] = Topic(
            topic_id=i,
            keywords=keywords,
            doc_count=int(len(cluster_indices)),
            proportion=round(proportion * 100, 1),
            sentiment_distribution={
                "positive": pos,
                "neutral": neu,
                "negative": neg,
                "avg_score": round(avg_s, 3),
            },
            representative_comments=rep_comments[:3],
            heat_index=heat,
        )

    # 按热度排序
    sorted_topics = sorted(topics_map.values(), key=lambda t: t.heat_index, reverse=True)

    result = TopicResult(
        topics=sorted_topics,
        total_comments=n_docs,
        n_clusters=len(sorted_topics),
        silhouette=round(sil, 3),
        generated_at=datetime.now(timezone.utc).isoformat(),
        pca_components=pca_components,
    )
    logger.info(f"聚类完成: {len(sorted_topics)} 个话题")
    return result


def _convert_native(obj):
    """递归将 numpy 类型转为原生 Python 类型（JSON 兼容）"""
    if isinstance(obj, dict):
        return {k: _convert_native(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_convert_native(v) for v in obj]
    elif isinstance(obj, tuple):
        return tuple(_convert_native(v) for v in obj)
    elif isinstance(obj, (np.integer,)):
        return int(obj)
    elif isinstance(obj, (np.floating,)):
        return float(obj)
    elif isinstance(obj, (np.bool_,)):
        return bool(obj)
    elif isinstance(obj, np.ndarray):
        return _convert_native(obj.tolist())
    return obj


def save_topics(result: TopicResult, path: Optional[str] = None) -> str:
    """持久化话题挖掘结果到 JSON（同时保存历史副本到 history/ 目录）"""
    save_path = path or os.path.join(AI["topics_data_dir"], "latest_topics.json")
    Path(save_path).parent.mkdir(parents=True, exist_ok=True)
    data = {
        "total_comments": result.total_comments,
        "n_clusters": result.n_clusters,
        "silhouette": result.silhouette,
        "generated_at": result.generated_at,
        "topics": [_convert_native(asdict(t)) for t in result.topics],
    }
    with open(save_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    logger.info(f"话题数据已保存: {save_path}")

    # 同时保存历史副本
    history_dir = Path(save_path).parent / "history"
    history_dir.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    history_path = history_dir / f"topics_{date_str}.json"
    # 当天已存在则不覆盖（一天只存一份）
    if not history_path.exists():
        with open(history_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"话题历史已保存: {history_path}")

    return save_path


def load_latest_topics() -> Optional[TopicResult]:
    """加载最近一次话题挖掘结果"""
    path = os.path.join(AI["topics_data_dir"], "latest_topics.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        topics = [Topic(**t) for t in data.get("topics", [])]
        return TopicResult(
            topics=topics,
            total_comments=data.get("total_comments", 0),
            n_clusters=data.get("n_clusters", 0),
            silhouette=data.get("silhouette", 0.0),
            generated_at=data.get("generated_at", ""),
            pca_components=data.get("pca_components", []),
        )
    except Exception as e:
        logger.warning(f"加载话题数据失败: {e}")
        return None


def list_topic_history() -> list[dict]:
    """列出历史话题挖掘记录，按时间排序"""
    history_dir = Path(AI["topics_data_dir"]) / "history"
    if not history_dir.exists():
        return []
    files = sorted(history_dir.glob("topics_*.json"))
    result = []
    for f in files:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            date_str = f.stem.replace("topics_", "")
            result.append({
                "date": f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}",
                "path": str(f),
                "n_clusters": data.get("n_clusters", 0),
                "total_comments": data.get("total_comments", 0),
                "silhouette": data.get("silhouette", 0.0),
                "generated_at": data.get("generated_at", ""),
                "keywords_lists": [
                    t.get("keywords", []) for t in data.get("topics", [])
                ],
            })
        except Exception:
            continue
    return result


def compute_topic_evolution() -> list[dict]:
    """
    计算话题演化状态（新兴/上升/下降/稳定）。
    比较最新话题与上一次话题的关键词 Jaccard 相似度 + 热度变化。

    Returns:
        每条话题附加演化状态:
        {"topic_id": int, "keywords": [...], "heat_index": float,
         "status": "emerging"|"trending"|"declining"|"stable",
         "prev_heat": float, "heat_change_pct": float}
    """
    history = list_topic_history()
    if len(history) < 2:
        # 只有一次或无历史，全部标为新兴
        latest = load_latest_topics()
        if not latest:
            return []
        return [
            {
                "topic_id": t.topic_id,
                "keywords": t.keywords,
                "heat_index": t.heat_index,
                "status": "emerging",
                "prev_heat": None,
                "heat_change_pct": None,
            }
            for t in latest.topics
        ]

    # 最新和上一次
    current = load_latest_topics()
    prev_data = history[-2]
    if not current:
        return []

    prev_keyword_sets = [set(kws) for kws in prev_data["keywords_lists"]]
    prev_heats = []  # 无法从 keywords_lists 直接获取热度，用比例替代
    # 从 prev_data 重新加载 Topic 对象
    prev_path = prev_data["path"]
    try:
        with open(prev_path, "r", encoding="utf-8") as f:
            prev_full = json.load(f)
        prev_heats = {t["keywords"][0] if t["keywords"] else f"topic_{i}": t["heat_index"]
                      for i, t in enumerate(prev_full.get("topics", []))}
    except Exception:
        prev_heats = {}

    evolution = []
    for t in current.topics:
        kw_set = set(t.keywords)
        # 找最相似的历史话题
        best_sim = 0.0
        best_prev_kws = None
        for pk_set in prev_keyword_sets:
            if not kw_set or not pk_set:
                continue
            jaccard = len(kw_set & pk_set) / len(kw_set | pk_set)
            if jaccard > best_sim:
                best_sim = jaccard
                best_prev_kws = pk_set

        # 获取前一次热度
        prev_heat = None
        if best_prev_kws:
            rep_keyword = next(iter(best_prev_kws))
            prev_heat = prev_heats.get(rep_keyword)

        heat_change = None
        if prev_heat and prev_heat > 0:
            heat_change = round((t.heat_index - prev_heat) / prev_heat, 4)

        if best_sim < 0.3:
            status = "emerging"
        elif heat_change and heat_change > 0.2:
            status = "trending"
        elif heat_change and heat_change < -0.2:
            status = "declining"
        else:
            status = "stable"

        evolution.append({
            "topic_id": t.topic_id,
            "keywords": t.keywords,
            "heat_index": t.heat_index,
            "status": status,
            "prev_heat": prev_heat,
            "heat_change_pct": heat_change,
        })

    return evolution

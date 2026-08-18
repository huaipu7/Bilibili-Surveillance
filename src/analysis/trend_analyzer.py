"""
内容趋势分析引擎 (Content Trend Analyzer)

从视频标题中提取内容主题（角色、机制、版本等），
统计频率/增长率/共现模式，计算爆款潜力。

搭配预测器使用：高频主题 → 高爆款潜力
"""

import re
import math
from datetime import datetime
from dataclasses import dataclass, field
from collections import defaultdict

from src.database.models import get_session, Video, Comment
from src.analysis.metrics import calc_engagement_rate
from src.logger import setup_logger

logger = setup_logger("trend_analyzer")

# ─── 主题类型 ───
TYPE_CHARACTER = "character"
TYPE_MECHANIC = "mechanic"
TYPE_VERSION = "version"
TYPE_CONTENT = "content_type"


# ════════════════════════════════════════════
#  数据类
# ════════════════════════════════════════════

@dataclass
class ContentTheme:
    """单个内容主题的统计"""
    name: str
    type: str                      # character / mechanic / version / content_type
    frequency: int                 # 当前窗口出现次数
    prev_frequency: int            # 上一窗口出现次数
    growth_rate: float             # 环比增长率
    avg_engagement: float          # 含该主题的视频平均互动率
    avg_views: float               # 含该主题的视频平均播放量
    viral_potential: float = 0.0   # 综合爆款潜力 0~1
    is_current_version: bool = False  # 是否为当前版本热门主题


@dataclass
class ThemeCombination:
    """两个主题的共现组合"""
    theme_a: str
    theme_b: str
    frequency: int                 # 同时出现的视频数
    viral_potential: float = 0.0


@dataclass
class TrendReport:
    """趋势分析报告"""
    themes: list[ContentTheme] = field(default_factory=list)
    combinations: list[ThemeCombination] = field(default_factory=list)
    current_version_themes: list[str] = field(default_factory=list)  # 当前版本官号热门主题
    generated_at: str = ""


# ════════════════════════════════════════════
#  关键词集（从 config CLASSIFIER 提取 + 补充）
# ════════════════════════════════════════════

# 角色名 — 从 classifier 角色二创 + 版本资讯补充
CHARACTER_KEYWORDS = [
    "银狼", "流萤", "黄泉", "砂金", "知更鸟", "星期日",
    "飞霄", "乱破", "灵砂", "云璃", "椒丘",
    "貊泽", "呼雷", "三月七", "丹恒", "景元",
    "符玄", "镜流", "刃", "卡芙卡", "希儿",
    "布洛妮娅", "姬子", "克拉拉", "罗刹", "白露",
    "彦卿", "素裳", "虎克", "娜塔莎", "希露瓦",
    "桑博", "佩拉", "卢卡", "青雀", "停云",
    "驭空", "艾丝妲", "阿兰", "黑塔", "螺丝咕姆",
    "阮梅", "真理医生", "雪衣", "寒鸦", "米沙",
    "花火", "黑天鹅", "加拉赫", "波提欧",
    "翡翠", "萤", "萨姆", "昔涟", "爱莉希雅",
    # Fate 联动补充
    "吉尔伽美什", "Saber", "远坂凛",
    # 泛称
    "新角色", "sp砂金", "sp知更鸟",
]

# 机制 / 玩法词 — 从攻略解说 + 其他分类提取
MECHANIC_KEYWORDS = [
    "配队", "遗器", "光锥", "深渊", "DPS", "dps",
    "强度", "命座", "专武", "星魂", "面板",
    "配速", "循环", "输出", "毕业",
    "主C", "辅助", "平民", "0命", "6命",
    "虚构叙事", "混沌", "忘却", "末日",
    "核爆", "大数字", "通关", "流派",
    "开荒", "入坑", "新手", "攻略",
    "抽卡", "卡池", "复刻",
]

# 内容类型词
CONTENT_TYPE_KEYWORDS = {
    "剧情": "剧情分析",
    "考据": "剧情分析",
    "MMD": "二创同人",
    "手书": "二创同人",
    "同人": "二创同人",
    "翻唱": "二创同人",
    "cos": "日常分享",
    "漫展": "日常分享",
    "整活": "整活趣味",
    "沙雕": "整活趣味",
    "搞笑": "整活趣味",
    "音乐": "游戏音乐",
    "BGM": "游戏音乐",
    "OST": "游戏音乐",
    "官方": "官方动态",
    "动画短片": "官方动态",
    "前瞻": "版本资讯",
    "内鬼": "版本资讯",
}

# 版本号正则
VERSION_RE = re.compile(r"\b(\d+\.\d+)\b")


class TrendAnalyzer:
    """
    内容趋势分析器

    Usage:
        analyzer = TrendAnalyzer()
        report = analyzer.analyze(days=30)
        pot = analyzer.get_theme_viral_potential("吉尔伽美什怎么配队", report)
        # → {"score": 0.85, "themes": ["吉尔伽美什", "配队"], "combinations": ["吉尔伽美什+配队"]}
    """

    def __init__(self):
        self._character_set = set(CHARACTER_KEYWORDS)
        self._mechanic_set = set()
        # 去重（大小写不敏感）
        for kw in MECHANIC_KEYWORDS:
            self._mechanic_set.add(kw.lower() if kw.isascii() else kw)
        self._mechanic_set.discard("")

    # ──────────────────────────────────────────
    #  外部 API
    # ──────────────────────────────────────────

    def analyze(self, days: int = 30, min_views: int = 1000) -> TrendReport:
        """
        分析近期视频内容趋势。

        Args:
            days: 当前窗口天数
            min_views: 最小播放量阈值，低于此值的视频不参与统计（默认 1000）

        Returns:
            TrendReport 含主题排行和组合发现
        """
        now_ts = int(datetime.now().timestamp())
        cutoff_ts = now_ts - days * 86400
        prev_cutoff_ts = now_ts - days * 2 * 86400  # 上周期

        session = get_session()
        try:
            videos = (
                session.query(Video)
                .filter(Video.pubdate >= prev_cutoff_ts)  # 取双倍窗口用于对比
                .order_by(Video.pubdate.desc())
                .all()
            )
        finally:
            session.close()

        if not videos:
            logger.warning("无视频数据用于趋势分析")
            return TrendReport(generated_at=datetime.now().isoformat())

        # 过滤低播放视频（不具统计意义）
        before = len(videos)
        videos = [v for v in videos if v.view_count >= min_views]
        if len(videos) < before:
            logger.info(f"趋势分析过滤低播放视频: {before} → {len(videos)} (min_views={min_views})")

        # 分割为当前窗口和上周期
        current_videos = [v for v in videos if v.pubdate and v.pubdate >= cutoff_ts]
        prev_videos = [v for v in videos if v.pubdate and prev_cutoff_ts <= v.pubdate < cutoff_ts]

        if not current_videos:
            logger.warning("当前窗口无视频")
            return TrendReport(generated_at=datetime.now().isoformat())

        # ── 提取主题 ──
        cur_themes = self._extract_themes_from_videos(current_videos)
        prev_themes = self._extract_themes_from_videos(prev_videos)

        # ── 检测当前版本热门主题（从官方账号视频中提取） ──
        current_version_themes = self._detect_current_version_themes(videos)

        # ── 合并统计 ──
        themes = self._compute_theme_stats(cur_themes, prev_themes, current_videos, current_version_themes)

        # ── 计算共现 ──
        combinations = self._compute_combinations(cur_themes, themes, current_videos)

        logger.info(
            f"趋势分析完成: {len(current_videos)} 视频, "
            f"{len(themes)} 主题, {len(combinations)} 组合"
        )
        return TrendReport(
            themes=sorted(themes, key=lambda t: t.viral_potential, reverse=True),
            combinations=sorted(combinations, key=lambda c: c.viral_potential, reverse=True),
            current_version_themes=sorted(current_version_themes),
            generated_at=datetime.now().isoformat(),
        )

    def get_theme_viral_potential(
        self, title: str, report: TrendReport
    ) -> dict:
        """
        给定视频标题，返回其内容趋势评分。

        Returns:
            {"score": 0~1, "themes": [命中主题], "combinations": [命中组合]}
        """
        if not title or not report.themes:
            return {"score": 0.0, "themes": [], "combinations": []}

        title_lower = title.lower()
        theme_map = {t.name: t for t in report.themes}
        combo_map = {}
        for c in report.combinations:
            key = f"{c.theme_a}+{c.theme_b}"
            combo_map[key] = c
            key_rev = f"{c.theme_b}+{c.theme_a}"
            combo_map[key_rev] = c

        # 提取标题中的主题
        matched_themes = []
        for theme_name in theme_map:
            if theme_name.lower() in title_lower:
                matched_themes.append(theme_name)

        if not matched_themes:
            return {"score": 0.0, "themes": [], "combinations": []}

        # 最高主题潜力分
        max_potential = max(theme_map[t].viral_potential for t in matched_themes)

        # 检查组合命中
        matched_combos = []
        combo_bonus = 1.0
        if len(matched_themes) >= 2:
            for i in range(len(matched_themes)):
                for j in range(i + 1, len(matched_themes)):
                    key = f"{matched_themes[i]}+{matched_themes[j]}"
                    key_rev = f"{matched_themes[j]}+{matched_themes[i]}"
                    combo = combo_map.get(key) or combo_map.get(key_rev)
                    if combo:
                        matched_combos.append(f"{matched_themes[i]}+{matched_themes[j]}")
                        combo_bonus = max(combo_bonus, 1.2)

        # 多个主题加分（每个额外主题 +0.05）
        theme_count_bonus = 1.0 + (len(matched_themes) - 1) * 0.05

        # 当前版本主题加分（命中官号正在推的角色 → +30%）
        version_bonus = 1.3 if any(t in report.current_version_themes for t in matched_themes) else 1.0

        score = min(1.0, max_potential * combo_bonus * theme_count_bonus * version_bonus)

        return {
            "score": round(score, 4),
            "themes": matched_themes,
            "combinations": matched_combos,
        }

    # ──────────────────────────────────────────
    #  内部方法
    # ──────────────────────────────────────────

    def _extract_themes_from_videos(self, videos: list) -> dict[str, list[str]]:
        """从视频列表中提取所有主题 → {bvid: [theme_name, ...]}"""
        result = {}
        for v in videos:
            title = v.title or ""
            if not title.strip():
                continue
            themes = self._extract_themes(title)
            if themes:
                result[v.bvid] = themes
        return result

    def _extract_themes(self, title: str) -> list[str]:
        """从单条标题中提取主题词"""
        title_lower = title.lower()
        found = []

        # 角色名（最长匹配优先，避免"萤"匹配到"流萤"之前被截断）
        for name in sorted(self._character_set, key=len, reverse=True):
            if name.lower() in title_lower:
                found.append(name)

        # 机制词
        for name in self._mechanic_set:
            if name.lower() in title_lower and name not in found:
                found.append(name)

        # 内容类型
        for kw, ctype in CONTENT_TYPE_KEYWORDS.items():
            if kw.lower() in title_lower and kw not in found:
                found.append(f"[{ctype}]")

        # 版本号
        version_match = VERSION_RE.search(title)
        if version_match:
            vnum = version_match.group(1)
            if vnum not in found:
                found.append(vnum)

        return found

    def _detect_current_version_themes(self, videos: list) -> set:
        """从官方账号发布的视频中提取当前版本热门主题（角色名 + 版本号）"""
        official_themes = set()
        for v in videos:
            if not v.title or not v.author:
                continue
            if "崩坏星穹铁道" in v.author:
                themes = self._extract_themes(v.title)
                for t in themes:
                    if t in self._character_set or VERSION_RE.fullmatch(t):
                        official_themes.add(t)
        if official_themes:
            logger.info(f"当前版本热门主题: {sorted(official_themes)}")
        return official_themes

    def _compute_theme_stats(
        self,
        cur_themes: dict[str, list[str]],
        prev_themes: dict[str, list[str]],
        current_videos: list,
        current_version_themes: set = None,
    ) -> list[ContentTheme]:
        """计算每个主题的统计指标"""
        # 频率统计
        cur_freq = defaultdict(int)
        for themes in cur_themes.values():
            for t in set(themes):  # 去重，一个视频只计一次
                cur_freq[t] += 1

        prev_freq = defaultdict(int)
        for themes in prev_themes.values():
            for t in set(themes):
                prev_freq[t] += 1

        # 构建 bvid → video 映射
        video_map = {v.bvid: v for v in current_videos}

        # 计算每个主题的 avg_engagement（带时间衰减权重）
        DECAY_RATE = 0.05  # 14天半衰期：越靠近今天权重越高
        now_ts = int(datetime.now().timestamp())
        theme_engagements = defaultdict(list)
        theme_views = defaultdict(list)
        theme_total_weight = defaultdict(float)   # 总权重（用于时效分）
        theme_recent_weight = defaultdict(float)  # 近7天权重（用于时效分）
        for bvid, themes in cur_themes.items():
            v = video_map.get(bvid)
            if not v or v.view_count <= 0:
                continue
            days_since_pub = (now_ts - (v.pubdate or now_ts)) / 86400
            time_weight = math.exp(-DECAY_RATE * max(0, days_since_pub))
            eng = calc_engagement_rate(
                v.view_count, v.like_count, v.reply_count, v.danmaku_count
            )
            for t in set(themes):
                theme_engagements[t].append((eng, time_weight))
                theme_views[t].append((v.view_count, time_weight))
                theme_total_weight[t] += time_weight
                if days_since_pub <= 7:
                    theme_recent_weight[t] += time_weight

        # 确定主题类型
        def _get_type(name: str) -> str:
            if name in self._character_set:
                return TYPE_CHARACTER
            if name in self._mechanic_set:
                return TYPE_MECHANIC
            if VERSION_RE.fullmatch(name):
                return TYPE_VERSION
            if name.startswith("[") and name.endswith("]"):
                return TYPE_CONTENT
            return TYPE_CONTENT

        # 规范化值
        results = []
        all_freqs = list(cur_freq.values())
        max_freq = max(all_freqs) if all_freqs else 1

        for theme_name, freq in cur_freq.items():
            pf = prev_freq.get(theme_name, 0)
            growth = (freq - pf) / max(pf, 1)
            # 时间衰减加权平均（近期视频权重更高）
            eng_list = theme_engagements.get(theme_name, [(0, 1)])
            total_eng_w = sum(w for _, w in eng_list)
            avg_eng = sum(val * w for val, w in eng_list) / total_eng_w if total_eng_w > 0 else 0
            v_list = theme_views.get(theme_name, [(0, 1)])
            total_v_w = sum(w for _, w in v_list)
            avg_views = sum(val * w for val, w in v_list) / total_v_w if total_v_w > 0 else 0

            # 维度1：频率分 — 对数压缩，防止"配队"等超高频词压制所有主题
            freq_score = math.log2(freq + 1) / math.log2(max_freq + 1) if max_freq > 0 else 0

            # 维度2：增长率分 — 频率门槛加权，低频主题的增长率不具统计意义
            # e^(-freq/5) 平滑衰减：freq=1->权重0.18, freq=5->0.63, freq=10->0.86
            freq_gate = 1 - math.exp(-freq / 5)
            growth_adj = max(0, growth) * freq_gate
            growth_score = min(1.0, growth_adj)

            # 维度3：互动率分 — 绝对基准（10%互动率满分），不再受极端值影响
            eng_score = min(1.0, avg_eng / 10.0)

            # 维度4：播放量分 — 绝对对数基准（1万->0.50, 10万->0.75, 100万->1.0）
            views_score = min(1.0, math.log10(max(avg_views, 1000)) / 6.0)

            # 维度5：时效分 — 近期活跃度（最近7天的权重占比），确保即将有新动态的主题不被历史数据淹没
            total_w = theme_total_weight.get(theme_name, 0)
            recent_w = theme_recent_weight.get(theme_name, 0)
            recency_score = recent_w / total_w if total_w > 0 else 0

            # 综合加权：频率和播放量权重最高，时效分确保新动态主题不被历史数据淹没
            potential = (0.25 * freq_score
                         + 0.10 * growth_score
                         + 0.15 * eng_score
                         + 0.35 * views_score
                         + 0.15 * recency_score)

            # 当前版本主题加成（官号在推的角色 -> +20%）
            is_current = current_version_themes and theme_name in current_version_themes
            if is_current:
                potential *= 1.2

            theme_type = _get_type(theme_name)
            results.append(ContentTheme(
                name=theme_name,
                type=theme_type,
                frequency=freq,
                prev_frequency=pf,
                growth_rate=round(growth, 2),
                avg_engagement=round(avg_eng, 2),
                avg_views=round(avg_views, 0),
                viral_potential=round(min(1.0, potential), 4),
                is_current_version=is_current,
            ))

        return results

    def _compute_combinations(
        self,
        cur_themes: dict[str, list[str]],
        theme_stats: list[ContentTheme],
        current_videos: list,
    ) -> list[ThemeCombination]:
        """计算主题共现组合"""
        theme_map = {t.name: t for t in theme_stats}

        # 共现计数
        combo_count = defaultdict(int)
        for themes in cur_themes.values():
            unique = sorted(set(themes))
            for i in range(len(unique)):
                for j in range(i + 1, len(unique)):
                    key = (unique[i], unique[j])
                    combo_count[key] += 1

        results = []
        for (a, b), freq in combo_count.items():
            a_pot = theme_map.get(a, ContentTheme(a, "", 0, 0, 0, 0, 0)).viral_potential
            b_pot = theme_map.get(b, ContentTheme(b, "", 0, 0, 0, 0, 0)).viral_potential
            potential = (a_pot + b_pot) * 1.2  # 组合加成
            results.append(ThemeCombination(
                theme_a=a,
                theme_b=b,
                frequency=freq,
                viral_potential=round(min(1.0, potential), 4),
            ))

        return results


# ─── 便捷函数 ───

def analyze_trends(days: int = 30, min_views: int = 1000) -> TrendReport:
    """一键运行趋势分析"""
    return TrendAnalyzer().analyze(days=days, min_views=min_views)

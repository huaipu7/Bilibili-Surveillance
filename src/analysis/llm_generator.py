"""
LLM 调用封装模块

支持 OpenAI 兼容协议（GPT、DeepSeek、通义千问等），
基于聚类产出的话题数据，自动生成爆款视频选题和社媒文案。
"""

import json
import os
from typing import Optional

from openai import OpenAI

from config import AI
from src.logger import setup_logger
from src.analysis.topic_modeling import TopicResult
from src.analysis.trend_analyzer import TrendReport

logger = setup_logger("llm_generator")


def _get_client() -> Optional[OpenAI]:
    """获取 LLM 客户端（从配置或环境变量读取 API Key）"""
    api_key = AI.get("llm_api_key") or os.environ.get("LLM_API_KEY", "")
    if not api_key:
        logger.warning("LLM_API_KEY 未配置，请在 config.py 或环境变量中设置")
        return None
    return OpenAI(
        api_key=api_key,
        base_url=AI.get("llm_base_url", "https://api.deepseek.com"),
    )


# ─── Prompt 模板 ───

SYSTEM_PROMPT_TOPIC_IDEAS = """你是一位资深游戏市场营销专家，专精于《崩坏：星穹铁道》的B站内容生态。
你的任务是基于真实的社区评论聚类数据，生成高质量的视频选题建议。

要求：
1. 每个选题必须紧扣热门话题数据，不能凭空编造
2. 选题要兼顾"流量潜力"和"品牌调性"
3. 提供具体的切入角度和内容方向
4. 考虑不同受众群体（硬核玩家/休闲玩家/二创受众/泛二次元）
5. 每个选题包含：标题建议、内容切入角度、目标受众、预期互动方向、预估热度（1-10）"""

SYSTEM_PROMPT_COPY = """你是一位资深社交媒体运营专家，专精于《崩坏：星穹铁道》的小红书/B站内容运营。
你的任务是基于热门话题数据，生成高质量的种草文案和互动话术。

要求：
1. 文案风格符合小红书/B站平台调性
2. 使用目标用户群体的语言习惯
3. 包含 Emoji 和话题标签
4. 突出内容的"分享价值"和"互动钩子"
5. 每条文案控制在 200 字以内"""


def _format_topics_for_prompt(result: TopicResult, max_topics: int = 6) -> str:
    """将话题数据格式化为 LLM 友好的文本"""
    lines = ["## 当前社区热门话题数据\n"]
    for t in result.topics[:max_topics]:
        lines.append(f"### 话题 {t.topic_id + 1}：{'、'.join(t.keywords[:5])}")
        lines.append(f"- 热度指数：{t.heat_index}")
        lines.append(f"- 讨论量占比：{t.proportion}%")
        lines.append(f"- 情感分布：正面{t.sentiment_distribution['positive']} / 中性{t.sentiment_distribution['neutral']} / 负面{t.sentiment_distribution['negative']}")
        lines.append(f"- 平均情感分：{t.sentiment_distribution['avg_score']}")
        lines.append("- 代表性评论：")
        for c in t.representative_comments:
            lines.append(f"  · 「{c}」")
        lines.append("")
    return "\n".join(lines)


def generate_content_ideas(result: TopicResult, max_topics: int = 6) -> Optional[list[dict]]:
    """
    基于话题聚类数据，用 LLM 生成爆款视频选题建议。

    Returns:
        [{"title": "选题标题", "angle": "切入角度", "audience": "目标受众",
          "interaction": "预期互动方向", "heat": 8}, ...]
    """
    client = _get_client()
    if not client:
        return _fallback_ideas(result, max_topics)

    topic_text = _format_topics_for_prompt(result, max_topics)
    user_prompt = f"""{topic_text}

请基于以上热门话题数据，生成 5 个适合《崩坏：星穹铁道》B站官方号或头部UP主的爆款视频选题。

每个选题请包含：
1. 标题建议（吸引眼球、符合B站风格）
2. 内容切入角度（具体怎么做）
3. 目标受众（哪些人群会看）
4. 预期互动方向（观众会在评论区讨论什么）
5. 热度预估（1-10分）

以 JSON 格式输出，格式如下：
[
  {{
    "title": "...",
    "angle": "...",
    "audience": "...",
    "interaction": "...",
    "heat": 8
  }}
]"""

    try:
        resp = client.chat.completions.create(
            model=AI.get("llm_model", "deepseek-chat"),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT_TOPIC_IDEAS},
                {"role": "user", "content": user_prompt},
            ],
            temperature=AI.get("llm_temperature", 0.8),
            max_tokens=AI.get("llm_max_tokens", 2048),
        )
        content = resp.choices[0].message.content.strip()
        # 尝试解析 JSON
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()
        ideas = json.loads(content)
        logger.info(f"LLM 生成 {len(ideas)} 个选题")
        return ideas
    except Exception as e:
        logger.error(f"LLM 生成选题失败: {e}")
        return _fallback_ideas(result, max_topics)


def _fallback_ideas(result: TopicResult, max_topics: int = 6) -> list[dict]:
    """LLM 不可用时的规则回退方案"""
    ideas = []
    for t in result.topics[:max_topics]:
        kw = t.keywords[:3]
        ideas.append({
            "title": f"{'·'.join(kw)} — 崩铁社区最近在聊什么？",
            "angle": f"围绕「{'、'.join(kw)}」热门话题，结合游戏最新版本内容进行深度解读或娱乐化演绎",
            "audience": "崩铁核心玩家 / 版本活跃用户",
            "interaction": f"观众可能围绕 {'、'.join(kw)} 展开讨论，分享自己的观点和经历",
            "heat": min(10, int(t.heat_index / 10) + 5),
        })
    return ideas


def generate_xiaohongshu_copy(result: TopicResult, max_topics: int = 3) -> Optional[list[dict]]:
    """
    基于热门话题生成小红书种草文案 / B站互动话术。

    Returns:
        [{"platform": "小红书/B站", "content": "...", "tags": ["#崩铁", ...]}, ...]
    """
    client = _get_client()
    if not client:
        return _fallback_copy(result, max_topics)

    topic_text = _format_topics_for_prompt(result, max_topics)
    user_prompt = f"""{topic_text}

基于以上热门话题，生成 3 条适合《崩坏：星穹铁道》的社媒文案：
- 2 条小红书种草风格（带 Emoji 和话题标签）
- 1 条B站互动话术（用于官方号评论区运营，带互动钩子）

以 JSON 格式输出：
[
  {{
    "platform": "小红书",
    "content": "文案内容...",
    "tags": ["#崩铁", "#星穹铁道"]
  }},
  {{
    "platform": "B站",
    "content": "互动话术...",
    "tags": []
  }}
]"""

    try:
        resp = client.chat.completions.create(
            model=AI.get("llm_model", "deepseek-chat"),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT_COPY},
                {"role": "user", "content": user_prompt},
            ],
            temperature=AI.get("llm_temperature", 0.8),
            max_tokens=AI.get("llm_max_tokens", 2048),
        )
        content = resp.choices[0].message.content.strip()
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()
        copies = json.loads(content)
        logger.info(f"LLM 生成 {len(copies)} 条社媒文案")
        return copies
    except Exception as e:
        logger.error(f"LLM 生成文案失败: {e}")
        return _fallback_copy(result, max_topics)


def _fallback_copy(result: TopicResult, max_topics: int = 3) -> list[dict]:
    """LLM 不可用时的回退文案"""
    copies = []
    for t in result.topics[:max_topics]:
        kw = "、".join(t.keywords[:3])
        copies.append({
            "platform": "小红书",
            "content": f"🔥崩铁玩家最近都在聊「{kw}」！\n\n你发现了吗？大家都在讨论这个话题～\n\n💬 评论区说说你的看法吧！\n\n#崩坏星穹铁道 #崩铁 #游戏日常",
            "tags": ["#崩坏星穹铁道", "#崩铁", "#游戏日常"],
        })
    copies.append({
        "platform": "B站",
        "content": "👀 看到大家讨论得这么热烈，本官方也想听听你们的想法！你觉得最近版本最让你惊喜的是什么？评论区抽3位开拓者送月卡～",
        "tags": [],
    })
    return copies


# ──────────────────────────────────────────
#  趋势数据 → LLM 选题生成（用于爆款预测看板）
# ──────────────────────────────────────────

SYSTEM_PROMPT_TREND_IDEAS = """你是一位资深游戏市场营销专家，专精于《崩坏：星穹铁道》的B站内容生态。
你的任务是基于近期视频内容趋势数据，生成高质量的视频选题建议。

要求：
1. 每个选题必须紧扣趋势数据中的热门主题，不能凭空编造
2. 选题要兼顾"流量潜力"和"品牌调性"
3. 提供具体的切入角度和内容方向
4. 考虑不同受众群体（硬核玩家/休闲玩家/二创受众/泛二次元）
5. 每个选题包含：标题建议、切入角度、目标受众、预期互动方向、预估热度（1-10）
6. 如果趋势数据中有当前版本热门角色，优先围绕该角色出题"""


def _format_trend_for_prompt(report: TrendReport, max_themes: int = 15) -> str:
    """将 TrendReport 格式化为 LLM 友好的文本"""
    lines = ["## 当前内容趋势数据\n"]
    lines.append(f"共检测到 {len(report.themes)} 个活跃主题, {len(report.combinations)} 个热门组合\n")

    if report.current_version_themes:
        lines.append(f"【当前版本热门】官方账号近期主推主题：{'、'.join(report.current_version_themes)}\n")

    lines.append("### 热门主题排行\n")
    for t in report.themes[:max_themes]:
        ver_tag = " [版本热门🔥]" if t.is_current_version else ""
        lines.append(f"- {t.name} ({t.type}){ver_tag}")
        lines.append(f"  出现 {t.frequency} 次, 增长率 {t.growth_rate:+.0%}, 平均互动率 {t.avg_engagement:.1f}%, 爆款潜力 {t.viral_potential:.2f}")

    if report.combinations:
        lines.append("\n### 热门主题组合\n")
        for c in report.combinations[:10]:
            lines.append(f"- {c.theme_a} + {c.theme_b} (共现 {c.frequency} 次, 潜力 {c.viral_potential:.2f})")

    return "\n".join(lines)


def generate_trend_ideas(report: TrendReport, max_ideas: int = 5) -> Optional[list[dict]]:
    """
    基于内容趋势数据，用 LLM 生成爆款视频选题建议。

    Returns:
        [{"title": "...", "angle": "...", "audience": "...",
          "interaction": "...", "heat": 8}, ...]
    """
    if not report or not report.themes:
        return _fallback_trend_ideas(report)

    client = _get_client()
    if not client:
        return _fallback_trend_ideas(report)

    trend_text = _format_trend_for_prompt(report)
    user_prompt = f"""{trend_text}

请基于以上内容趋势数据，生成 {max_ideas} 个适合《崩坏：星穹铁道》B站官方号或腰部以上UP主的爆款视频选题。

每个选题请包含：
1. 标题建议（吸引眼球、符合B站风格）
2. 内容切入角度（具体怎么做）
3. 目标受众（哪些人群会看）
4. 预期互动方向（观众会在评论区讨论什么）
5. 热度预估（1-10分）

以 JSON 格式输出，格式如下：
[
  {{
    "title": "...",
    "angle": "...",
    "audience": "...",
    "interaction": "...",
    "heat": 8
  }}
]"""

    try:
        resp = client.chat.completions.create(
            model=AI.get("llm_model", "deepseek-chat"),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT_TREND_IDEAS},
                {"role": "user", "content": user_prompt},
            ],
            temperature=AI.get("llm_temperature", 0.8),
            max_tokens=AI.get("llm_max_tokens", 2048),
        )
        content = resp.choices[0].message.content.strip()
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()
        ideas = json.loads(content)
        logger.info(f"LLM 基于趋势生成 {len(ideas)} 个选题")
        return ideas[:max_ideas]
    except Exception as e:
        logger.error(f"LLM 趋势选题生成失败: {e}")
        return _fallback_trend_ideas(report)


def _fallback_trend_ideas(report: Optional[TrendReport]) -> list[dict]:
    """LLM 不可用时的规则回退方案"""
    if not report or not report.themes:
        return [
            {"title": "当前版本热点角色深度解析",
             "angle": "围绕版本新增角色和机制进行攻略/剧情/强度全方位解读",
             "audience": "崩铁核心玩家 / 版本活跃用户",
             "interaction": "讨论角色强度、配队方案和剧情感受",
             "heat": 8},
            {"title": "社区近期热门话题盘点 — 玩家在讨论什么？",
             "angle": "汇总近期社区讨论度最高的话题，以盘点/杂谈形式呈现",
             "audience": "崩铁全体玩家 / 泛二次元受众",
             "interaction": "观众补充自己关注的话题，形成社区共鸣",
             "heat": 7},
        ]

    # 基于趋势数据的规则回退
    top = report.themes[:3]
    hot_themes = "、".join(t.name for t in top)
    current_ver = report.current_version_themes
    version_tag = f"（版本热门：{'、'.join(current_ver)}）" if current_ver else ""

    ideas = []
    for t in top[:3]:
        ideas.append({
            "title": f"【数据向】{t.name} — 崩铁B站近期爆款趋势解读{version_tag}",
            "angle": f"基于内容趋势数据，围绕「{t.name}」展开深度内容制作，"
                     f"结合当前版本热点和社区讨论方向进行创作",
            "audience": "崩铁核心玩家 / 关注角色强度的攻略向用户",
            "interaction": f"观众围绕「{t.name}」展开讨论，分享自己的配队和使用体验",
            "heat": min(10, int(t.viral_potential * 8) + 4),
        })
    return ideas

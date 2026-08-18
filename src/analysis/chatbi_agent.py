"""
ChatBI Agent — OpenAI function calling 直接实现
替代 langchain（Python 3.14 不兼容），使用 openai SDK 调用 DeepSeek API。
"""
import json
import re
from typing import Optional

from openai import OpenAI

from config import AI
from src.dashboard.data_provider import (
    get_overview_stats,
    get_view_trend,
    get_sentiment_trend,
    get_hot_videos,
    get_category_trend,
    get_creator_matrix,
    get_sentiment_overview,
    get_negative_comments,
    get_category_distribution,
    get_videos_by_keyword,
)
from src.database.models import get_session
from src.analysis.chatbi_prompts import SYSTEM_PROMPT
from src.logger import setup_logger

logger = setup_logger("chatbi")

# ─── SQL 安全校验 ───

FORBIDDEN_PATTERNS = [
    r'\bINSERT\b', r'\bUPDATE\b', r'\bDELETE\b', r'\bDROP\b',
    r'\bALTER\b', r'\bCREATE\b', r'\bPRAGMA\b', r'\bATTACH\b',
    r'\bDETACH\b', r'\bREINDEX\b', r'\bREPLACE\b',
]

MAX_ROWS = 200


def _validate_sql(query: str) -> bool:
    """验证 SQL 查询是否安全（只允许 SELECT）。"""
    stripped = query.strip()
    if not stripped:
        return False
    upper = stripped.upper()
    if not upper.startswith("SELECT"):
        return False
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, upper):
            return False
    if re.search(r';\s*\w', upper):
        return False
    return True


# ─── 工具函数 ───


def _query_overview_stats() -> str:
    try:
        data = get_overview_stats()
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_overview_stats failed: {e}")
        return json.dumps({"error": str(e)})


def _query_view_trend(days: int = 30) -> str:
    try:
        data = get_view_trend(days=days)
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_view_trend failed: {e}")
        return json.dumps({"error": str(e)})


def _query_sentiment_trend(days: int = 30) -> str:
    try:
        data = get_sentiment_trend(days=days)
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_sentiment_trend failed: {e}")
        return json.dumps({"error": str(e)})


def _query_hot_videos(limit: int = 10) -> str:
    try:
        data = get_hot_videos(limit=limit)
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_hot_videos failed: {e}")
        return json.dumps({"error": str(e)})


def _query_category_trend(days: int = 7) -> str:
    try:
        data = get_category_trend(days=days)
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_category_trend failed: {e}")
        return json.dumps({"error": str(e)})


def _query_creator_matrix() -> str:
    try:
        data = get_creator_matrix()
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_creator_matrix failed: {e}")
        return json.dumps({"error": str(e)})


def _query_sentiment_overview() -> str:
    try:
        data = get_sentiment_overview()
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_sentiment_overview failed: {e}")
        return json.dumps({"error": str(e)})


def _query_negative_comments(limit: int = 10) -> str:
    try:
        data = get_negative_comments(limit=limit)
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_negative_comments failed: {e}")
        return json.dumps({"error": str(e)})


def _query_category_distribution() -> str:
    try:
        data = get_category_distribution()
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_category_distribution failed: {e}")
        return json.dumps({"error": str(e)})


def _query_videos_by_keyword(keyword: str, limit: int = 20, days: int = None,
                              order_by: str = "pubdate", min_views: int = 0) -> str:
    try:
        data = get_videos_by_keyword(keyword, limit=limit, days=days,
                                     order_by=order_by, min_views=min_views)
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        logger.error(f"query_videos_by_keyword failed: {e}")
        return json.dumps({"error": str(e)})


def _query_safe_sql(sql_query: str) -> str:
    if not _validate_sql(sql_query):
        return json.dumps({"error": "仅允许 SELECT 查询，且不能包含写入/删除/修改操作"}, ensure_ascii=False)

    if "LIMIT" not in sql_query.upper():
        sql_query = sql_query.rstrip("; ") + f" LIMIT {MAX_ROWS}"

    session = get_session()
    try:
        rows = session.execute(sql_query)
        result = [dict(row._mapping) for row in rows]
        logger.info(f"SQL OK ({len(result)} rows): {sql_query[:100]}")
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        logger.warning(f"SQL failed: {e}")
        return json.dumps({"error": f"SQL 执行错误: {str(e)}。请修正后重试。"}, ensure_ascii=False)
    finally:
        session.close()


# ─── 工具注册 ───

TOOL_MAP = {
    "query_overview_stats": _query_overview_stats,
    "query_view_trend": _query_view_trend,
    "query_sentiment_trend": _query_sentiment_trend,
    "query_hot_videos": _query_hot_videos,
    "query_category_trend": _query_category_trend,
    "query_creator_matrix": _query_creator_matrix,
    "query_sentiment_overview": _query_sentiment_overview,
    "query_negative_comments": _query_negative_comments,
    "query_category_distribution": _query_category_distribution,
    "query_videos_by_keyword": _query_videos_by_keyword,
    "query_safe_sql": _query_safe_sql,
}

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "query_overview_stats",
            "description": "获取看板总览 KPI：追踪UP主数、累计视频数、总播放量、平均互动率",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_view_trend",
            "description": "获取近N天的每日视频发布量和播放量趋势",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer", "description": "天数，默认30"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_sentiment_trend",
            "description": "获取近N天每日平均情感评分趋势（0~1范围）",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer", "description": "天数，默认30"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_hot_videos",
            "description": "获取热度最高的N个视频（按热度指数排序）",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "description": "数量，默认10"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_category_trend",
            "description": "获取近N天每日各内容分类（攻略解说/二创同人/官方动态等）的视频发布数量趋势",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer", "description": "天数，默认7"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_creator_matrix",
            "description": "获取所有追踪UP主的效能矩阵数据：粉丝数、视频数、平均播放、互动率、效能评级",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_sentiment_overview",
            "description": "获取情感分析总览：评论总数、正面/中性/负面分布、平均情感分",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_negative_comments",
            "description": "获取情感评分最低的N条评论（负面反馈/风险预警）",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "description": "数量，默认10"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_category_distribution",
            "description": "获取所有视频的内容分类占比统计（每类视频数量、百分比、样例）",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_videos_by_keyword",
            "description": "按角色名、标题关键词搜索相关视频。支持按时间窗口过滤（近N天）、按播放量排序。"
                         "当用户问某角色的视频表现、某关键词下哪些视频最火时，设置 order_by=view_count 并按需设置 days。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "搜索关键词（角色名/标题/UP主名）"},
                    "limit": {"type": "integer", "description": "返回数量上限，默认20，需要更多可设为50"},
                    "days": {"type": "integer", "description": "近N天过滤（按发布时间），例如7表示近7天。不传则不限时间"},
                    "order_by": {"type": "string", "enum": ["pubdate", "view_count"],
                                 "description": "排序方式：pubdate=最新发布（默认），view_count=播放量最高"},
                    "min_views": {"type": "integer", "description": "最低播放量过滤，默认0不过滤。设为1000可排除低播放量噪声视频"}
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_safe_sql",
            "description": "执行只读 SQL 查询。仅允许 SELECT 语句。可用表: videos, comments, up_owners。当其他工具无法满足用户的自定义查询需求时使用。",
            "parameters": {
                "type": "object",
                "properties": {"sql_query": {"type": "string", "description": "SELECT 查询语句"}},
                "required": ["sql_query"],
            },
        },
    },
]

MAX_RECURSION = 10

# ─── 执行入口 ───

_CLIENT_CACHE = None


def _get_client() -> OpenAI:
    global _CLIENT_CACHE
    if _CLIENT_CACHE is None:
        _CLIENT_CACHE = OpenAI(
            api_key=AI["llm_api_key"],
            base_url=AI["llm_base_url"],
            timeout=120,
        )
    return _CLIENT_CACHE


def run_agent(question: str, chat_history: Optional[list[dict]] = None,
              context: Optional[dict] = None) -> dict:
    """执行 Agent 查询，返回结构化结果。

    Args:
        question: 用户提问文本
        chat_history: 之前的对话历史 [{"role": "user"|"assistant", "content": str}, ...]
        context: 上一轮查询上下文 {"last_question": str, "last_summary": str, "has_data": bool}

    Returns:
        {"answer": str, "data": list|dict|None, "chart_type": str|None,
         "steps": list, "success": bool}
    """
    try:
        client = _get_client()
    except Exception as e:
        logger.error(f"初始化 LLM 客户端失败: {e}", exc_info=True)
        return {
            "answer": f"抱歉，AI 服务初始化失败：{str(e)[:150]}。请检查 API 配置后重试。",
            "data": None, "chart_type": None, "steps": [], "success": False,
        }

    steps: list[dict] = []

    # ── 构建消息列表 ──
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # 添加对话历史
    if chat_history:
        for msg in chat_history[-10:]:
            if msg["role"] in ("user", "assistant"):
                messages.append({"role": msg["role"], "content": msg["content"]})

    # 添加上下文推理提示（支持追问/对比/基于已有数据制图）
    question_text = question
    if context and context.get("last_question"):
        context_parts = [
            f'\n\n[上下文参考] 用户上一轮问了："﹝{context["last_question"]}﹞"。',
            f"上一轮分析摘要：{context.get('last_summary', '已完成')}。",
        ]

        # 添加上一轮成功的工具调用详情（帮助重建查询）
        last_tools = context.get("last_tool_calls")
        if last_tools:
            tool_lines = []
            for t in last_tools[:3]:
                inp = t.get("input", "")
                tool_lines.append(f"  → {t.get('tool')}({inp})")
            if tool_lines:
                context_parts.append("上一轮执行的查询：\n" + "\n".join(tool_lines))

        # 关键指引：制图/深入分析需要重新查询获取数据
        context_parts.append(
            "📌 如果用户要求「根据刚才的数据」制作图表（如柱状图、折线图、饼图）"
            "或进一步深入分析，请使用上一轮的相同参数重新调用工具获取数据，"
            "然后在回答末尾添加 CHART 标记。不要不查询数据就直接输出 CHART 标记。"
        )

        question_text = question + "\n".join(context_parts)

    messages.append({"role": "user", "content": question_text})

    # ── 工具调用循环 ──
    recursion_count = 0
    tool_data = None

    try:  # 外层 try — 兜住整个执行流程中的意外异常
        while recursion_count < MAX_RECURSION:
            recursion_count += 1

            try:
                response = client.chat.completions.create(
                    model=AI["llm_model"],
                    messages=messages,
                    tools=TOOL_SCHEMAS,
                    tool_choice="auto",
                    temperature=0.1,
                    max_tokens=2048,
                )
            except Exception as e:
                logger.error(f"LLM 调用失败: {e}", exc_info=True)
                return {
                    "answer": f"抱歉，LLM API 调用失败：{str(e)[:150]}。请稍后重试。",
                    "data": None, "chart_type": None, "steps": steps, "success": False,
                }

            choice = response.choices[0]
            msg = choice.message

            # 没有工具调用 → 最终回答
            if not msg.tool_calls:
                answer = msg.content or ""
                # 提取图表类型
                chart_match = re.search(r'CHART:(\w+)', answer)
                chart_type = chart_match.group(1).lower() if chart_match else None
                return {
                    "answer": answer,
                    "data": tool_data,
                    "chart_type": chart_type,
                    "steps": steps,
                    "success": True,
                }

            # 处理工具调用
            assistant_msg = {"role": "assistant", "content": msg.content or None}
            # OpenAI API 要求 tool_calls 以 dict 格式传递
            assistant_msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in msg.tool_calls
            ]
            messages.append(assistant_msg)

            # 逐个执行工具
            for tc in msg.tool_calls:
                fn_name = tc.function.name
                try:
                    fn_args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                except json.JSONDecodeError:
                    fn_args = {}

                steps.append({"tool": fn_name, "status": "running", "input": str(fn_args)[:120]})
                logger.info(f"工具调用: {fn_name}({fn_args})")

                fn = TOOL_MAP.get(fn_name)
                if fn is None:
                    result = json.dumps({"error": f"未知工具: {fn_name}"})
                    steps[-1]["status"] = "error"
                else:
                    try:
                        if isinstance(fn_args, dict):
                            result = fn(**fn_args)
                        else:
                            result = fn(fn_args)
                        steps[-1]["status"] = "done"
                    except Exception as e:
                        result = json.dumps({"error": str(e)})
                        steps[-1]["status"] = "error"

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result,
                })

                # 提取结构化数据（供前端直接渲染）
                if tool_data is None:
                    try:
                        parsed = json.loads(result)
                        if isinstance(parsed, list) and len(parsed) > 0:
                            tool_data = parsed
                        elif isinstance(parsed, dict) and not parsed.get("error"):
                            tool_data = parsed
                    except (json.JSONDecodeError, TypeError):
                        pass

    except Exception as e:
        logger.error(f"Agent 执行异常: {e}", exc_info=True)
        return {
            "answer": f"抱歉，分析引擎异常：{str(e)[:200]}。请重试或换个问题。",
            "data": tool_data, "chart_type": None, "steps": steps, "success": False,
        }

    # 超出递归限制
    return {
        "answer": "分析步骤较多，已获取到部分数据，但未生成完整回答。请尝试缩小问题范围。",
        "data": tool_data, "chart_type": None, "steps": steps, "success": False,
    }

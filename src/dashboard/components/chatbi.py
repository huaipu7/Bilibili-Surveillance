"""
ChatBI 对话式数据分析 — Streamlit 页面组件

用户通过自然语言提问，Agent 自动查询数据并生成 Plotly 图表。
"""
import json
import re
import threading
import time
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
import plotly.express as px

from src.dashboard.theme import COLORS
from src.logger import setup_logger

logger = setup_logger("chatbi_ui")

EXAMPLE_QUESTIONS = [
    "📈 近30天播放趋势",
    "🔥 哪些视频最火",
    "😊 社区情绪怎么样",
    "📊 UP主效能排行",
]

CHART_COLORS = {
    "line": "#00D4FF",
    "bar": "#7B2D8E",
    "gold": "#F5C518",
    "green": "#00FF88",
    "red": "#FF4444",
}


def _parse_chart_mark(answer: str) -> tuple:
    """从回答中解析 CHART:type(key=val, ...) 标记。

    Returns:
        (clean_answer, chart_type, params_dict)
    """
    pattern = r'CHART:(\w+)\(([^)]*)\)'
    match = re.search(pattern, answer)
    if not match:
        return answer, None, {}

    chart_type = match.group(1).lower()
    raw_params = match.group(2)
    params = {}
    for kv in re.findall(r'(\w+)=["\']?([^,"\')]*)["\']?', raw_params):
        params[kv[0]] = kv[1]

    clean_answer = answer.replace(match.group(0), "").strip()
    return clean_answer, chart_type, params


def _render_line_chart(data: list[dict], title: str = "", x_label: str = "", y_label: str = "") -> go.Figure:
    """渲染折线图"""
    if not data:
        return None
    fig = go.Figure()
    keys = list(data[0].keys()) if data else []
    numeric_cols = _find_numeric_columns(data, keys)

    x_key = keys[0] if len(keys) > 0 else "date"
    y_keys = numeric_cols[1:] if len(numeric_cols) > 1 else (numeric_cols if numeric_cols else [keys[-1]])

    for yk in y_keys:
        fig.add_trace(go.Scatter(
            x=[d.get(x_key) for d in data],
            y=[float(d.get(yk, 0) or 0) for d in data],
            mode="lines+markers",
            name=yk,
            line=dict(color=CHART_COLORS.get("line", "#00D4FF"), width=2),
            marker=dict(size=6),
        ))

    fig.update_layout(
        template="plotly_dark",
        title=dict(text=title, font=dict(size=14, color="#E0E0E0")),
        xaxis=dict(title=x_label or x_key, showgrid=False),
        yaxis=dict(title=y_label or "", showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        height=300,
        margin=dict(l=40, r=20, t=40, b=40),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=11),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.1, x=0),
    )
    return fig


def _find_numeric_columns(data: list[dict], keys: list[str]) -> list[str]:
    """找出数据中所有值为数值类型的列名。"""
    numeric = []
    for k in keys:
        for d in data[:5]:
            v = d.get(k)
            if v is not None and v != "":
                try:
                    float(v)
                    numeric.append(k)
                except (ValueError, TypeError):
                    pass
                break
    return numeric


def _render_bar_chart(data: list[dict], title: str = "", x_label: str = "", y_label: str = "") -> go.Figure:
    """渲染柱状图"""
    if not data:
        return None
    fig = go.Figure()
    keys = list(data[0].keys()) if data else []
    numeric_cols = _find_numeric_columns(data, keys)

    # 智能选择轴：y 轴取第一个数值列，x 轴取第一个非数值列（或数值列本身）
    non_numeric = [k for k in keys if k not in numeric_cols]
    y_key = y_label if y_label in numeric_cols else (numeric_cols[0] if numeric_cols else keys[-1])
    x_key = x_label if x_label in keys else (non_numeric[0] if non_numeric else keys[0])

    items = sorted(data, key=lambda d: float(d.get(y_key, 0) or 0), reverse=True)
    y_vals = [float(d.get(y_key, 0) or 0) for d in items]
    max_val = max(y_vals) if y_vals else 1
    fig.add_trace(go.Bar(
        x=[d.get(x_key) for d in items],
        y=y_vals,
        marker=dict(
            color=[min(200, max(50, int(v / max(max_val, 1) * 100))) for v in y_vals],
            colorscale="Purples",
            showscale=False,
        ),
        text=[str(d.get(y_key, "")) for d in items],
        textposition="outside",
    ))

    fig.update_layout(
        template="plotly_dark",
        title=dict(text=title, font=dict(size=14, color="#E0E0E0")),
        xaxis=dict(title=x_label or x_key, showgrid=False),
        yaxis=dict(title=y_label or y_key, showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        height=300,
        margin=dict(l=40, r=20, t=40, b=80),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=11),
    )
    return fig


def _render_pie_chart(data: list[dict], title: str = "", x_label: str = "", y_label: str = "") -> go.Figure:
    """渲染饼图（x_label = 名称列, y_label = 数值列）"""
    if not data:
        return None
    keys = list(data[0].keys()) if data else []
    numeric_cols = _find_numeric_columns(data, keys)
    non_numeric = [k for k in keys if k not in numeric_cols]

    _name_key = x_label if x_label in keys else (non_numeric[0] if non_numeric else keys[0])
    _value_key = y_label if y_label in numeric_cols else (numeric_cols[0] if numeric_cols else keys[-1])

    fig = go.Figure(go.Pie(
        labels=[d.get(_name_key, "") for d in data],
        values=[float(d.get(_value_key, 0) or 0) for d in data],
        textinfo="label+percent",
        marker=dict(colors=px.colors.sequential.Purples_r),
        hole=0.4,
    ))
    fig.update_layout(
        template="plotly_dark",
        title=dict(text=title, font=dict(size=14, color="#E0E0E0")),
        height=350,
        margin=dict(l=20, r=20, t=40, b=20),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=11),
        legend=dict(orientation="h", y=-0.1),
    )
    return fig


def _render_data_table(data: list[dict], title: str = "") -> pd.DataFrame:
    """将数据列表转为 DataFrame，供 Streamlit 原生表格渲染。

    返回 DataFrame 而非 Plotly Figure，使用户可以选中/复制文本、排序列。
    """
    if not data:
        return None
    df = pd.DataFrame(data)
    if title:
        df.attrs["title"] = title
    return df


CHART_RENDERERS = {
    "line": _render_line_chart,
    "bar": _render_bar_chart,
    "pie": _render_pie_chart,
    "table": _render_data_table,
}


def _has_numeric_values(data: list[dict], key: str) -> bool:
    """检查数据列的取值是否可转为 float。"""
    for d in data[:5]:
        v = d.get(key)
        if v is not None and v != "":
            try:
                float(v)
                return True
            except (ValueError, TypeError):
                return False
    return False


def _auto_detect_chart_type(data: list[dict]) -> str:
    """根据数据自动判断最适合的图表类型"""
    if not data:
        return "table"
    keys = list(data[0].keys())
    # 单数值列 → pie（需确认值列为数值）
    if len(keys) <= 2:
        val_key = keys[1] if len(keys) > 1 else keys[0]
        if _has_numeric_values(data, val_key):
            return "pie"
        return "table"
    # 有日期字段 → line
    date_keywords = {"date", "day", "time", "pubdate", "pub_time"}
    if any(k in date_keywords for k in keys):
        return "line"
    # 有 count/pct → bar
    count_keywords = {"count", "views", "heat_index", "pct", "view_count"}
    if any(k in count_keywords for k in keys):
        val_key = keys[1] if len(keys) > 1 else keys[0]
        if _has_numeric_values(data, val_key):
            return "bar"
        return "table"
    return "table"


def _try_render_chart(data_str: str, chart_type: str = None, params: dict = None) -> tuple:
    """尝试从 JSON 字符串渲染图表或表格。

    表格类型返回 DataFrame（支持复制），其他图表类型返回 Plotly Figure。

    Returns:
        (figure_or_None, dataframe_or_None)
    """
    try:
        data = json.loads(data_str)
    except (json.JSONDecodeError, TypeError):
        return None, None
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not data:
        return None, None

    chart_type = chart_type or _auto_detect_chart_type(data)
    params = params or {}

    # 表格 → 返回 DataFrame（支持选中/复制）
    if chart_type == "table":
        return None, _render_data_table(data, title=params.get("title", ""))

    # 图表 → 返回 Plotly Figure
    renderer = CHART_RENDERERS.get(chart_type)
    if renderer is None:
        return None, _render_data_table(data, title=params.get("title", ""))
    try:
        return renderer(
            data,
            title=params.get("title", ""),
            x_label=params.get("x_label", ""),
            y_label=params.get("y_label", ""),
        ), None
    except Exception as e:
        logger.warning(f"图表渲染失败 ({chart_type}): {e}，回退为表格")
        return None, _render_data_table(data, title=params.get("title", ""))


def _process_agent_result(result: dict) -> tuple:
    """处理 Agent 返回结果，解析文本和图表/表格。

    优先使用 result["data"]（直接从工具输出提取的结构化数据），
    兜底从 LLM 回答文本中正则提取 JSON。

    Returns:
        (display_text, figure, table_df)
        - display_text: str, 清理后的回答文本
        - figure: go.Figure | None, Plotly 图表（line/bar/pie）
        - table_df: pd.DataFrame | None, 表格数据（用于 st.dataframe）
    """
    answer = result.get("answer", "")
    if not answer:
        return "抱歉，没有得到有效回答，请重试。", None, None

    # 解析 CHART 标记
    clean_answer, chart_type, params = _parse_chart_mark(answer)

    figure = None
    table_df = None
    data = result.get("data")
    if data and chart_type:
        figure, table_df = _try_render_chart(json.dumps(data), chart_type, params)

    # 兜底：从 LLM 回答文本中提取 JSON
    if figure is None and table_df is None and chart_type:
        json_match = re.search(r'```json\n(.+?)\n```', clean_answer, re.DOTALL)
        if json_match:
            figure, table_df = _try_render_chart(json_match.group(1), chart_type, params)
        else:
            array_match = re.search(r'\[[\s\S]*?\]', clean_answer)
            if array_match:
                figure, table_df = _try_render_chart(array_match.group(), chart_type, params)

    return clean_answer, figure, table_df


def render():
    # 强制覆盖 chat input 暗色样式（页面级，补充全局 CSS）
    st.markdown("""
<style>
    /* 全面覆盖 chat input 所有层级 - 最高优先级 */
    [data-testid="stChatFloatingWrapper"],
    [data-testid="stChatFloatingWrapper"] *,
    [data-testid="stChatInput"],
    [data-testid="stChatInput"] * {
        background-color: #1A1A2E !important;
    }
    [data-testid="stChatInput"] {
        border: 1px solid rgba(123, 45, 142, 0.25) !important;
        border-radius: 10px !important;
    }
    [data-testid="stChatInput"] textarea {
        color: #E0E0E0 !important;
        caret-color: #F5C518 !important;
    }
    [data-testid="stChatInput"] textarea::placeholder {
        color: #666680 !important;
        opacity: 1 !important;
    }
</style>
""", unsafe_allow_html=True)

    st.markdown('<div class="section-title">💡 对话分析</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">用自然语言提问 · AI 自动查询数据并生成可视化图表</div>',
        unsafe_allow_html=True,
    )

    # ── 初始化 session state ──
    if "chatbi_messages" not in st.session_state:
        st.session_state.chatbi_messages = []
    if "chatbi_history" not in st.session_state:
        st.session_state.chatbi_history = []
    if "chatbi_context" not in st.session_state:
        st.session_state.chatbi_context = {}

    # ── 示例问题按钮行 ──
    ex_cols = st.columns(len(EXAMPLE_QUESTIONS))
    for i, q in enumerate(EXAMPLE_QUESTIONS):
        with ex_cols[i]:
            if st.button(q, use_container_width=True, key=f"chatbi_ex_{i}"):
                st.session_state.chatbi_pending = q
                st.rerun()

    st.markdown("---")

    # ── 对话区域 ──
    chat_container = st.container()

    # ── 输入区域（固定在底部） ──
    prompt = st.chat_input("输入您的问题，例如：近7天最火的视频有哪些？")

    # 处理示例问题点击
    if "chatbi_pending" in st.session_state and st.session_state.chatbi_pending:
        prompt = st.session_state.chatbi_pending
        st.session_state.chatbi_pending = None

    # ── 执行查询 ──
    if prompt:
        # 添加用户消息
        st.session_state.chatbi_messages.append({"role": "user", "content": prompt, "figure": None})
        st.session_state.chatbi_history.append({"role": "user", "content": prompt})

        # 带步骤展示的状态指示器 — 后台线程查询，前台实时更新步骤
        status = st.status("🤔 分析中...", expanded=True)
        status.write("⏳ 正在加载 AI 模型...（首次使用约需 1 分钟）")

        # 懒导入 Agent（首次需加载 openai SDK + 各模块，缓存后即瞬间）
        from src.analysis.chatbi_agent import run_agent

        status.write("🔍 正在理解问题...")
        result_holder = {}

        # 捕获 session state 值（默认参数在定义时求值，避免子线程中访问 st.session_state）
        _history = list(st.session_state.chatbi_history)
        _context = dict(st.session_state.chatbi_context)

        def _run(_history=_history, _context=_context):
            try:
                result_holder["result"] = run_agent(
                    prompt,
                    _history,
                    _context,
                )
            except Exception as e:
                result_holder["error"] = str(e)
                logger.exception("Agent 线程异常")

        t = threading.Thread(target=_run, daemon=True)
        t.start()

        # 轮询等待 Agent 完成，无硬超时，期间更新耗时让用户感知进度
        start_time = time.time()
        status.write("📊 正在查询数据...")
        while t.is_alive():
            elapsed = int(time.time() - start_time)
            status.write(f"⏳ 正在查询数据... ({elapsed}s)")
            t.join(timeout=2)

        status.write("💡 生成分析结果...")
        time.sleep(0.3)
        result = result_holder.get("result")
        if result is None:
            err = result_holder.get("error", "未知错误")
            logger.error(f"Agent 未返回结果: {err}")
            result = {"answer": f"抱歉，分析过程出现异常：{err[:200]}。请重试或换个问题。",
                      "data": None, "chart_type": None, "steps": [], "success": False}
        display_text, figure, table_df = _process_agent_result(result)

        status.write("✅ 分析完成")
        status.update(label="✅ 分析完成", state="complete", expanded=False)
        time.sleep(0.5)

        # 保存上下文（供下一轮追问/制图使用）
        last_tool_calls = [
            {"tool": s.get("tool"), "input": s.get("input", "")}
            for s in result.get("steps", [])
            if s.get("status") == "done"
        ]
        st.session_state.chatbi_context = {
            "last_question": prompt,
            "last_summary": display_text[:500] if display_text else "",
            "has_data": result.get("data") is not None,
            "last_data": result.get("data"),
            "last_tool_calls": last_tool_calls,
        }

        # 添加助手消息
        st.session_state.chatbi_messages.append({
            "role": "assistant",
            "content": display_text,
            "figure": figure,
            "table_df": table_df,
        })
        st.session_state.chatbi_history.append({"role": "assistant", "content": display_text})
        st.rerun()

    # ── 展示消息历史 ──
    with chat_container:
        for i, msg in enumerate(st.session_state.chatbi_messages):
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

                # 表格数据 → st.dataframe 原生渲染（支持选中/复制/排序）
                table_df = msg.get("table_df")
                if table_df is not None:
                    st.dataframe(
                        table_df,
                        use_container_width=True,
                        hide_index=True,
                    )
                    # CSV 下载按钮
                    csv_data = table_df.to_csv(index=False).encode("utf-8-sig")
                    st.download_button(
                        label="📥 下载 CSV",
                        data=csv_data,
                        file_name=f"chatbi_data_{i}.csv",
                        mime="text/csv",
                        key=f"csv_dl_{i}",
                        help="下载表格数据为 CSV 文件",
                    )

                # 图表 → Plotly 渲染（line/bar/pie）
                if msg.get("figure"):
                    st.plotly_chart(
                        msg["figure"],
                        use_container_width=True,
                        config={"displayModeBar": False},
                        key=f"chatbi_chart_{i}",
                    )

    # ── 清空按钮 ──
    if st.session_state.chatbi_messages:
        st.markdown("---")
        if st.button("🗑️ 清空对话"):
            st.session_state.chatbi_messages = []
            st.session_state.chatbi_history = []
            st.rerun()

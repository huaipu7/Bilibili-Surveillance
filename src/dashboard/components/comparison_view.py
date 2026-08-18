"""
通用对比视图组件 (Comparison View)

支持时段对比 / UP主对比 / 分类对比。
提供双栏并排卡片和图表渲染。
"""
import streamlit as st
import plotly.graph_objects as go


def render_comparison_view(
    left_data: dict,
    right_data: dict,
    left_label: str = "本期",
    right_label: str = "上期",
    metrics: list[dict] = None,
    charts: list[tuple] = None,
):
    """
    渲染双栏对比视图。

    Args:
        left_data: 左侧数据源（含 KPI 字段）
        right_data: 右侧数据源
        left_label: 左侧标签
        right_label: 右侧标签
        metrics: KPI 指标列表 [{"label": "播放量", "left_key": "views", "right_key": "views", "fmt": "{:,}"}, ...]
        charts: 图表列表 [(title, left_fig, right_fig), ...]
    """
    metrics = metrics or []
    charts = charts or []

    # 对比标题
    col_header_l, col_header_r = st.columns(2)
    with col_header_l:
        st.markdown(
            f'<div style="color:#00D4FF;font-size:1.1rem;font-weight:600;padding:0.3rem 0;">⬅ {left_label}</div>',
            unsafe_allow_html=True,
        )
    with col_header_r:
        st.markdown(
            f'<div style="color:#F5C518;font-size:1.1rem;font-weight:600;padding:0.3rem 0;">➡ {right_label}</div>',
            unsafe_allow_html=True,
        )

    # KPI 对比行
    if metrics:
        # 每组 2 个 KPI，左右并排
        for metric in metrics:
            cols = st.columns(2)
            left_val = _safe_get(left_data, metric.get("left_key", metric.get("key", "")))
            right_val = _safe_get(right_data, metric.get("right_key", metric.get("key", "")))
            fmt = metric.get("fmt", "{}")

            with cols[0]:
                st.metric(
                    label=metric["label"],
                    value=fmt.format(left_val) if left_val is not None else "—",
                )
            with cols[1]:
                delta = None
                if left_val is not None and right_val is not None and right_val != 0:
                    if metric.get("higher_is_better", True):
                        delta = round((left_val - right_val) / right_val * 100, 1)
                    else:
                        delta = round((right_val - left_val) / right_val * 100, 1)
                st.metric(
                    label=metric["label"],
                    value=fmt.format(right_val) if right_val is not None else "—",
                    delta=f"{delta:+.1f}%" if delta is not None else None,
                )

    # 图表对比
    for title, left_fig, right_fig in charts:
        st.markdown(
            f'<div style="color:#E0E0E0;font-size:0.9rem;font-weight:500;margin:0.5rem 0 0.3rem 0;">{title}</div>',
            unsafe_allow_html=True,
        )
        c_l, c_r = st.columns(2)
        with c_l:
            if left_fig:
                st.plotly_chart(left_fig, use_container_width=True, config={"displayModeBar": False})
            else:
                st.markdown('<div style="color:#666;">无数据</div>', unsafe_allow_html=True)
        with c_r:
            if right_fig:
                st.plotly_chart(right_fig, use_container_width=True, config={"displayModeBar": False})
            else:
                st.markdown('<div style="color:#666;">无数据</div>', unsafe_allow_html=True)


def _safe_get(data: dict, key: str):
    """安全获取嵌套 key（支持点号分隔）"""
    if "." in key:
        parts = key.split(".")
        for p in parts:
            if isinstance(data, dict):
                data = data.get(p, {})
            else:
                return None
        return data if data != {} else None
    return data.get(key)


def make_comparison_fig(
    left_values: list,
    right_values: list,
    labels: list[str],
    title: str = "",
    left_label: str = "本期",
    right_label: str = "上期",
) -> tuple[go.Figure, go.Figure]:
    """生成左右两个条形图用于对比"""
    fig_l = go.Figure(data=[go.Bar(
        x=left_values, y=labels, orientation="h",
        marker_color="#00D4FF", text=[f"{v}" for v in left_values],
        textposition="outside",
    )])
    fig_l.update_layout(
        template="plotly_dark", height=250,
        margin=dict(l=0, r=30, t=10, b=20),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=10),
        xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        yaxis=dict(showgrid=False, autorange="reversed"),
        title=dict(text=left_label, font=dict(size=12, color="#00D4FF")),
    )

    fig_r = go.Figure(data=[go.Bar(
        x=right_values, y=labels, orientation="h",
        marker_color="#F5C518", text=[f"{v}" for v in right_values],
        textposition="outside",
    )])
    fig_r.update_layout(
        template="plotly_dark", height=250,
        margin=dict(l=0, r=30, t=10, b=20),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=10),
        xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        yaxis=dict(showgrid=False, autorange="reversed"),
        title=dict(text=right_label, font=dict(size=12, color="#F5C518")),
    )
    return fig_l, fig_r

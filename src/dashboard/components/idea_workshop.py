"""
选题工坊（Idea Workshop）— Streamlit 页面

展示 BERTopic/TF-IDF 聚类产出的社区热点话题，
结合 LLM 自动生成爆款视频选题建议和社媒文案。
"""

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px

from src.dashboard.theme import COLORS
from src.analysis.topic_modeling import extract_topics_from_comments, load_latest_topics, save_topics
from src.analysis.llm_generator import generate_content_ideas, generate_xiaohongshu_copy

TOPIC_COLORS = px.colors.qualitative.Plotly + px.colors.qualitative.Set2


def render():
    st.markdown('<div class="section-title">💡 选题工坊 · AIGC爆款选题助手</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">基于社区评论实时聚类 → AI自动生成爆款选题 · 数据驱动内容创作</div>',
        unsafe_allow_html=True,
    )

    # ── 操作栏 ──
    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        days = st.selectbox("分析窗口", [3, 7, 14, 30], index=1, format_func=lambda d: f"近{d}天")
    with c2:
        max_comments = st.selectbox("评论采样", [500, 1000, 2000, 5000], index=2, format_func=lambda x: f"{x}条")
    with c3:
        st.markdown('<div style="height:1.5rem;"></div>', unsafe_allow_html=True)
        run_btn = st.button("🚀 重新挖掘热点话题", use_container_width=True, type="primary")

    # ── 加载话题数据 ──
    if run_btn:
        with st.spinner("正在聚类分析社区评论..."):
            result = extract_topics_from_comments(days=days, max_comments=max_comments)
            if result.topics:
                save_topics(result)
                st.session_state.topic_result = result
                # 清除旧的 LLM 生成结果
                st.session_state.pop("llm_ideas", None)
                st.session_state.pop("llm_copies", None)
            else:
                st.warning("评论数据不足，请先确保已采集视频评论。")
                st.session_state.topic_result = None
    else:
        if "topic_result" not in st.session_state:
            cached = load_latest_topics()
            st.session_state.topic_result = cached
        result = st.session_state.topic_result

    if not result or not result.topics:
        st.info("💡 暂无话题数据。请先点击「重新挖掘热点话题」按钮，或确保定时采集已开启。")
        return

    # ── KPI 卡片 ──
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric("总评论数", str(result.total_comments))
    with k2:
        st.metric("热门话题", str(result.n_clusters))
    with k3:
        st.metric("聚类质量", f"{result.silhouette:.2f}", help="轮廓系数(-1~1)，越接近1聚类效果越好")
    with k4:
        top_heat = max((t.heat_index for t in result.topics), default=0)
        st.metric("最高热度", f"{top_heat:.1f}")

    # ── 话题词云可视化（条形图替代） ──
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:1rem 0 0.5rem 0;">📊 热点话题分布</div>',
        unsafe_allow_html=True,
    )

    # 准备话题数据
    topic_names = [f"#{t.topic_id + 1} {'·'.join(t.keywords[:3])}" for t in result.topics]
    topic_heats = [t.heat_index for t in result.topics]
    topic_counts = [t.doc_count for t in result.topics]

    fig_bar = go.Figure()
    fig_bar.add_trace(go.Bar(
        x=topic_heats,
        y=topic_names,
        orientation="h",
        marker=dict(
            color=topic_heats,
            colorscale="Viridis",
            line=dict(color="#1A1A2E", width=1),
        ),
        text=[f"热度 {h} · {c}条评论" for h, c in zip(topic_heats, topic_counts)],
        textposition="outside",
        hovertemplate="%{y}<br>热度: %{x}<br>评论数: %{customdata[0]}<extra></extra>",
        customdata=[[c] for c in topic_counts],
    ))
    fig_bar.update_layout(
        template="plotly_dark",
        height=320,
        margin=dict(l=10, r=10, t=10, b=30),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=11),
        xaxis=dict(title="热度指数", showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
        yaxis=dict(autorange="reversed"),
    )
    st.plotly_chart(fig_bar, use_container_width=True, config={"displayModeBar": False})

    # ── 话题详情（展开式） ──
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:1rem 0 0.5rem 0;">🔍 话题详情</div>',
        unsafe_allow_html=True,
    )
    for i, topic in enumerate(result.topics[:10]):
        with st.expander(
            f"#{topic.topic_id + 1} {' · '.join(topic.keywords[:5])}  "
            f"(热度 {topic.heat_index} · {topic.proportion}%)",
            expanded=i == 0,
        ):
            cols = st.columns([2, 1])
            with cols[0]:
                st.markdown("**关键词**：" + "、".join(topic.keywords))
                st.markdown(f"**讨论量**：{topic.doc_count} 条评论（占比 {topic.proportion}%）")
                st.markdown(f"**平均情感分**：{topic.sentiment_distribution['avg_score']:.3f}")
                st.markdown("**代表评论**：")
                for c in topic.representative_comments:
                    st.markdown(f"> {c}")
            with cols[1]:
                # 情感分布迷你饼图
                sd = topic.sentiment_distribution
                fig_mini = go.Figure(go.Pie(
                    values=[sd["positive"], sd["neutral"], sd["negative"]],
                    labels=["正面", "中性", "负面"],
                    marker=dict(colors=["#00FF88", "#888", "#FF4444"]),
                    hole=0.6,
                    textinfo="percent",
                    textfont=dict(size=10),
                ))
                fig_mini.update_layout(
                    template="plotly_dark",
                    height=150,
                    margin=dict(l=0, r=0, t=0, b=0),
                    paper_bgcolor="rgba(0,0,0,0)",
                    showlegend=False,
                )
                st.plotly_chart(fig_mini, use_container_width=True, config={"displayModeBar": False}, key=f"sentiment_pie_{topic.topic_id}")

    # ── 话题演化追踪（Phase 3） ──
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:1rem 0 0.5rem 0;">📈 话题演化追踪</div>',
        unsafe_allow_html=True,
    )
    from src.analysis.topic_modeling import compute_topic_evolution, list_topic_history
    evolution = compute_topic_evolution()
    topic_history = list_topic_history()

    if evolution:
        status_colors = {"emerging": "#00D4FF", "trending": "#00FF88",
                         "declining": "#FF8800", "stable": "#888"}
        status_labels = {"emerging": "🆕 新兴", "trending": "📈 上升",
                         "declining": "📉 下降", "stable": "➡️ 稳定"}

        ev_cols = st.columns(min(4, len(evolution)))
        for i, ev in enumerate(evolution[:4]):
            with ev_cols[i]:
                sc = status_colors.get(ev["status"], "#888")
                sl = status_labels.get(ev["status"], ev["status"])
                heat = ev["heat_index"]
                change = ev.get("heat_change_pct")
                change_str = f" ({change:+.0%})" if change else ""
                st.markdown(
                    f'<div style="background:#1A1A2E;border:1px solid rgba(255,255,255,0.05);'
                    f'border-radius:8px;padding:0.6rem;text-align:center;">'
                    f'<div style="color:{sc};font-size:0.8rem;font-weight:600;">{sl}</div>'
                    f'<div style="color:#E0E0E0;font-size:0.85rem;margin:0.3rem 0;">'
                    f'{" · ".join(ev["keywords"][:3])}</div>'
                    f'<div style="color:#888;font-size:0.75rem;">热度 {heat}{change_str}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

        # 话题历史时间线
        if len(topic_history) >= 2:
            with st.expander("📅 查看话题历史时间线"):
                dates = [h["date"] for h in topic_history]
                n_topics = [h["n_clusters"] for h in topic_history]
                n_comments = [h["total_comments"] for h in topic_history]

                fig_hist = go.Figure()
                fig_hist.add_trace(go.Scatter(
                    x=dates, y=n_topics,
                    mode="lines+markers",
                    name="话题数",
                    line=dict(color="#00D4FF", width=2),
                    marker=dict(size=8),
                ))
                fig_hist.add_trace(go.Scatter(
                    x=dates, y=n_comments,
                    mode="lines+markers",
                    name="评论数",
                    line=dict(color="#F5C518", width=2),
                    marker=dict(size=8),
                    yaxis="y2",
                ))
                fig_hist.update_layout(
                    template="plotly_dark", height=200,
                    margin=dict(l=0, r=0, t=10, b=20),
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color="#888", size=10),
                    xaxis=dict(showgrid=False),
                    yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)",
                               title="话题数", dtick=1),
                    yaxis2=dict(showgrid=False, overlaying="y", side="right",
                                title="评论数"),
                    hovermode="x unified",
                    legend=dict(orientation="h", y=1.1, x=0),
                )
                st.plotly_chart(fig_hist, use_container_width=True, config={"displayModeBar": False})
    else:
        st.markdown(
            '<div style="color:#666;font-size:0.85rem;padding:0.5rem 0;">'
            '暂无历史数据。话题挖掘运行多次后将自动展示话题演化趋势。</div>',
            unsafe_allow_html=True,
        )

    # ── LLM 选题生成区 ──
    st.markdown("---")
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:1rem 0 0.5rem 0;">🤖 AI 爆款选题建议</div>',
        unsafe_allow_html=True,
    )

    btn_col1, btn_col2, _ = st.columns([1, 1, 3])
    with btn_col1:
        gen_ideas = st.button("✨ 生成选题建议", use_container_width=True)
    with btn_col2:
        gen_copy = st.button("📝 生成社媒文案", use_container_width=True)

    # 选题建议
    if gen_ideas:
        with st.spinner("AI 正在根据热点话题生成选题..."):
            ideas = generate_content_ideas(result)
            if ideas:
                st.session_state.llm_ideas = ideas
            else:
                st.error("选题生成失败，请检查 LLM API 配置或稍后重试")

    if st.session_state.get("llm_ideas"):
        st.markdown(
            '<div style="color:#00D4FF;font-size:0.9rem;margin:0.5rem 0;">🎯 基于真实社区话题的AI选题建议</div>',
            unsafe_allow_html=True,
        )
        for i, idea in enumerate(st.session_state.llm_ideas):
            heat_color = "#00FF88" if idea.get("heat", 5) >= 7 else "#F5C518"
            with st.container():
                st.markdown(
                    f"<div style='background:#1A1A2E;border:1px solid rgba(123,45,142,0.2);"
                    f"border-radius:10px;padding:1rem;margin-bottom:0.6rem;'>"
                    f"<div style='display:flex;justify-content:space-between;align-items:center;'>"
                    f"<span style='color:#F5C518;font-weight:600;'>选题 {i + 1}</span>"
                    f"<span style='color:{heat_color};font-weight:600;'>🔥 热度 {idea.get('heat', '?')}/10</span>"
                    f"</div>"
                    f"<div style='color:#FFF;font-size:1.1rem;font-weight:500;margin:0.5rem 0;'>"
                    f"{idea.get('title', '')}</div>"
                    f"<div style='color:#B0B0B0;font-size:0.85rem;margin:0.3rem 0;'>"
                    f"📌 切入角度：{idea.get('angle', '')}</div>"
                    f"<div style='color:#888;font-size:0.8rem;display:flex;gap:1rem;'>"
                    f"<span>👥 {idea.get('audience', '')}</span>"
                    f"<span>💬 {idea.get('interaction', '')}</span>"
                    f"</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

    # 社媒文案
    if gen_copy:
        with st.spinner("AI 正在生成社媒文案..."):
            copies = generate_xiaohongshu_copy(result)
            if copies:
                st.session_state.llm_copies = copies
            else:
                st.error("文案生成失败，请检查 LLM API 配置或稍后重试")

    if st.session_state.get("llm_copies"):
        st.markdown(
            '<div style="color:#FF6B9D;font-size:0.9rem;margin:1rem 0 0.5rem 0;">📱 AI 生成的社媒文案</div>',
            unsafe_allow_html=True,
        )
        for i, cp in enumerate(st.session_state.llm_copies):
            platform_icon = "📕" if cp.get("platform") == "小红书" else "📺"
            platform_color = "#FF6B9D" if cp.get("platform") == "小红书" else "#00D4FF"
            with st.container():
                st.markdown(
                    f"<div style='background:#1A1A2E;border:1px solid rgba(123,45,142,0.2);"
                    f"border-radius:10px;padding:1rem;margin-bottom:0.6rem;'>"
                    f"<div style='display:flex;justify-content:space-between;align-items:center;'>"
                    f"<span style='color:{platform_color};font-weight:600;'>{platform_icon} {cp.get('platform', '')}</span>"
                    f"</div>"
                    f"<div style='color:#E0E0E0;font-size:0.95rem;margin:0.5rem 0;line-height:1.5;'>"
                    f"{cp.get('content', '')}</div>"
                    f"<div style='color:#00D4FF;font-size:0.8rem;'>"
                    f"{' '.join(cp.get('tags', []))}</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

    # ── 底部说明 ──
    st.markdown("---")
    st.markdown(
        f'<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        f"数据来源：数据库 · {result.total_comments} 条评论参与聚类 · "
        f"生成时间：{result.generated_at[:19] if result.generated_at else 'N/A'}"
        f"</div>",
        unsafe_allow_html=True,
    )

"""
情感分析板块 — Phase 5 增强版
Plotly 实时图表：趋势 / 热词热度图 / 情感-关键词关联 / 方面级情感 / 意图分类
"""
import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
from src.dashboard.theme import COLORS
from src.dashboard.data_provider import (
    get_sentiment_overview,
    get_negative_comments,
    get_sentiment_trend,
    get_hot_words_trend,
    get_keyword_sentiment_association,
    get_aspect_sentiment,
    get_comment_distribution,
)


def render():
    st.markdown('<div class="section-title">💬 评论情感分析</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">基于 SnowNLP 的情感评分（0~1）· 正面 ≥ 0.6 · 负面 ≤ 0.4</div>',
        unsafe_allow_html=True,
    )

    sent = get_sentiment_overview()
    has_data = sent["total"] > 0

    # ---- KPI row ----
    k1, k2, k3, k4 = st.columns(4)
    if has_data:
        with k1:
            st.metric("评论总量", f"{sent['total']:,}")
        with k2:
            st.metric("正面占比", f'{sent["positive_pct"]}%',
                      f'+{sent["positive_pct"]}%' if sent["positive_pct"] > 0 else "0%")
        with k3:
            st.metric("负面占比", f'{sent["negative_pct"]}%')
        with k4:
            st.metric("平均情感分", f'{sent["avg_score"]:.2f}')
    else:
        for k in [k1, k2, k3, k4]:
            with k:
                st.metric("—", "暂无数据")

    # ── 方面级情感分析（Phase 3） ──
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.3rem;margin-top:0.5rem;">🎯 方面级情感</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div style="color:#666;font-size:0.75rem;margin-bottom:0.5rem;">各维度情感分 · 基于关键词匹配 + SnowNLP 加权</div>',
        unsafe_allow_html=True,
    )
    aspect_data = get_aspect_sentiment()
    has_aspect = any(a["mention_count"] > 0 for a in aspect_data)

    if has_aspect:
        aspects = [a["aspect"] for a in aspect_data]
        scores = [a["avg_score"] for a in aspect_data]
        mentions = [a["mention_count"] for a in aspect_data]

        # 颜色映射：分数从低(红)到高(绿)
        colors = [
            f"rgb({int(255*(1-s))}, {int(200*s + 55)}, 80)"
            for s in scores
        ]

        fig_aspect = go.Figure()
        fig_aspect.add_trace(go.Bar(
            x=scores,
            y=aspects,
            orientation="h",
            marker_color=colors,
            text=[f"{s:.2f}" for s in scores],
            textposition="outside",
            hovertemplate="<b>%{y}</b><br>情感分: %{x:.3f}<br>提及数: %{customdata}<extra></extra>",
            customdata=[[m] for m in mentions],
        ))
        fig_aspect.update_layout(
            template="plotly_dark",
            height=220,
            margin=dict(l=0, r=0, t=5, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#888", size=11),
            xaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)",
                       title="情感分 (0=负面, 1=正面)"),
            yaxis=dict(showgrid=False, autorange="reversed"),
            hovermode="y",
            dragmode=False,
        )
        st.plotly_chart(fig_aspect, use_container_width=True, config={"displayModeBar": False})

        # 方面详情：点击展开趋势（Expander）
        with st.expander("📈 查看各维度情感趋势"):
            tabs = st.tabs([a["aspect"] for a in aspect_data if a["mention_count"] > 0])
            for tab, a in zip(tabs, [a for a in aspect_data if a["mention_count"] > 0]):
                with tab:
                    st.markdown(f"**{a['aspect']}** — 提及 {a['mention_count']} 条评论")
                    dist = a["distribution"]
                    st.markdown(
                        f'<span style="color:#00CC66">正面 {dist["positive"]}</span> '
                        f'<span style="color:#888">中性 {dist["neutral"]}</span> '
                        f'<span style="color:#FF4444">负面 {dist["negative"]}</span>',
                        unsafe_allow_html=True,
                    )
                    if a["keywords_top"]:
                        st.markdown(f'高频词: {" · ".join(a["keywords_top"])}')
                    if a["trend"]:
                        fig_t = go.Figure()
                        fig_t.add_trace(go.Scatter(
                            x=[t["date"] for t in a["trend"]],
                            y=[t["score"] for t in a["trend"]],
                            mode="lines+markers",
                            line=dict(color="#F5C518", width=2),
                            marker=dict(size=4),
                        ))
                        fig_t.add_hline(y=0.6, line_dash="dash", line_color="#00CC66", opacity=0.3)
                        fig_t.add_hline(y=0.4, line_dash="dash", line_color="#FF4444", opacity=0.3)
                        fig_t.update_layout(
                            template="plotly_dark", height=180,
                            margin=dict(l=0, r=0, t=5, b=20),
                            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                            font=dict(color="#888", size=10),
                            xaxis=dict(showgrid=False),
                            yaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                        )
                        st.plotly_chart(fig_t, use_container_width=True, config={"displayModeBar": False})
    else:
        st.markdown(
            '<div class="chart-placeholder chart-placeholder-sm">💡 评论数据采集后自动分析各维度情感</div>',
            unsafe_allow_html=True,
        )

    # ── 评论意图 + 情绪分布（Phase 3） ──
    cdist = get_comment_distribution()
    if cdist["total"] > 0:
        c1_intent, c2_emotion = st.columns(2)
        with c1_intent:
            st.markdown(
                '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.3rem;">💡 评论意图分布</div>',
                unsafe_allow_html=True,
            )
            intent_dist = cdist["intent_distribution"]
            # 过滤掉零值
            intent_dist = {k: v for k, v in intent_dist.items() if v > 0}
            if intent_dist:
                intent_colors = {
                    "提问": "#00D4FF", "建议": "#F5C518", "抱怨": "#FF4444",
                    "称赞": "#00CC66", "分享": "#AA66FF", "讨论": "#888",
                }
                colors_i = [intent_colors.get(k, "#888") for k in intent_dist.keys()]
                fig_intent = go.Figure(data=[go.Pie(
                    labels=list(intent_dist.keys()),
                    values=list(intent_dist.values()),
                    marker_colors=colors_i,
                    textinfo="label+percent",
                    textposition="outside",
                    hovertemplate="<b>%{label}</b>: %{value} 条 (%{percent})<extra></extra>",
                )])
                fig_intent.update_layout(
                    template="plotly_dark", height=280,
                    margin=dict(l=0, r=0, t=5, b=20),
                    paper_bgcolor="rgba(0,0,0,0)", font=dict(color="#888", size=11),
                    showlegend=False,
                )
                st.plotly_chart(fig_intent, use_container_width=True, config={"displayModeBar": False})
            else:
                st.markdown('<div style="color:#666;font-size:0.85rem;">暂无意图数据</div>',
                            unsafe_allow_html=True)

        with c2_emotion:
            st.markdown(
                '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.3rem;">😊 评论情绪分布</div>',
                unsafe_allow_html=True,
            )
            emotion_dist = cdist["emotion_distribution"]
            emotion_dist = {k: v for k, v in emotion_dist.items() if v > 0}
            if emotion_dist:
                emotion_colors = {
                    "期待": "#00D4FF", "满意": "#00CC66", "失望": "#FF8800",
                    "愤怒": "#FF4444", "疑惑": "#AA66FF", "中性": "#888",
                }
                colors_e = [emotion_colors.get(k, "#888") for k in emotion_dist.keys()]
                fig_emotion = go.Figure(data=[go.Pie(
                    labels=list(emotion_dist.keys()),
                    values=list(emotion_dist.values()),
                    marker_colors=colors_e,
                    textinfo="label+percent",
                    textposition="outside",
                    hovertemplate="<b>%{label}</b>: %{value} 条 (%{percent})<extra></extra>",
                )])
                fig_emotion.update_layout(
                    template="plotly_dark", height=280,
                    margin=dict(l=0, r=0, t=5, b=20),
                    paper_bgcolor="rgba(0,0,0,0)", font=dict(color="#888", size=11),
                    showlegend=False,
                )
                st.plotly_chart(fig_emotion, use_container_width=True, config={"displayModeBar": False})
            else:
                st.markdown('<div style="color:#666;font-size:0.85rem;">暂无情绪数据</div>',
                            unsafe_allow_html=True)

    st.markdown("---")

    # 1) 情感时序趋势 — Plotly 折线图
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.3rem;">📈 情感时序趋势</div>',
        unsafe_allow_html=True,
    )
    st_data = get_sentiment_trend(30)
    if st_data and any(s["avg_score"] is not None for s in st_data):
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=[s["date"] for s in st_data],
            y=[s["avg_score"] for s in st_data],
            fill="tozeroy",
            name="平均情感分",
            line=dict(color="#F5C518", width=2),
            fillcolor="rgba(245,197,24,0.1)",
        ))
        # 阈值参考线
        fig.add_hline(y=0.6, line_dash="dash", line_color="#00CC66", opacity=0.5,
                      annotation_text="正面阈值")
        fig.add_hline(y=0.4, line_dash="dash", line_color="#FF4444", opacity=0.5,
                      annotation_text="负面阈值")
        fig.update_layout(
            template="plotly_dark",
            height=300,
            margin=dict(l=0, r=0, t=10, b=30),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#888", size=11),
            xaxis=dict(showgrid=False),
            yaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
            hovermode="x unified",
            legend=dict(orientation="h", y=1.1, x=0),
        )
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    else:
        st.markdown(
            '<div class="chart-placeholder">💡 评论数据尚未采集 · 开启每日爬取后将自动分析展示</div>',
            unsafe_allow_html=True,
        )

    # 2) 热词热度图 + 情感-关键词关联
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.3rem;">🔥 热词热度图（近7日）</div>',
            unsafe_allow_html=True,
        )
        hm = get_hot_words_trend(7)
        if hm["matrix"] and hm["dates"] and hm["words"]:
            fig = go.Figure(data=go.Heatmap(
                z=hm["matrix"],
                x=hm["dates"],
                y=hm["words"],
                colorscale="Purples",
                hoverongaps=False,
            ))
            fig.update_layout(
                template="plotly_dark",
                height=400,
                margin=dict(l=0, r=0, t=10, b=30),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(showgrid=False, side="top"),
                yaxis=dict(showgrid=False),
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown(
                '<div class="chart-placeholder chart-placeholder-sm">💡 待评论数据采集后展示</div>',
                unsafe_allow_html=True,
            )
    with c2:
        st.markdown(
            '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.3rem;">📊 情感-关键词关联</div>',
            unsafe_allow_html=True,
        )
        kw = get_keyword_sentiment_association(10)
        if kw:
            fig = go.Figure()
            words = [k["word"] for k in kw]
            fig.add_trace(go.Bar(
                name="正面", y=words, x=[k["positive"] for k in kw],
                orientation="h", marker_color="#00CC66",
            ))
            fig.add_trace(go.Bar(
                name="中性", y=words, x=[k["neutral"] for k in kw],
                orientation="h", marker_color="#888",
            ))
            fig.add_trace(go.Bar(
                name="负面", y=words, x=[k["negative"] for k in kw],
                orientation="h", marker_color="#FF4444",
            ))
            fig.update_layout(
                template="plotly_dark",
                height=400,
                barmode="stack",
                margin=dict(l=0, r=0, t=10, b=30),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                yaxis=dict(showgrid=False),
                legend=dict(orientation="h", y=1.1, x=0),
                hovermode="y unified",
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown(
                '<div class="chart-placeholder chart-placeholder-sm">💡 待评论数据采集后展示</div>',
                unsafe_allow_html=True,
            )

    # 3) 负面评论快照
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.5rem;margin-top:0.5rem;">⚠️ 负面评论快照</div>',
        unsafe_allow_html=True,
    )

    neg_comments = get_negative_comments(limit=10)

    if neg_comments:
        import datetime
        rows = ""
        for nc in neg_comments:
            dt = datetime.datetime.fromtimestamp(nc["pub_time"]).strftime("%Y-%m-%d") if nc["pub_time"] else "--"
            rows += (
                f"<tr><td style='max-width:400px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;'>{nc['content']}</td>"
                f"<td style='color:#FF4444'>{nc['score']:.2f}</td>"
                f"<td style='color:#888'>{dt}</td></tr>"
            )
        st.markdown(
            "<table class='data-table'>"
            "<tr><th>评论内容</th><th style='width:80px'>情感分</th><th style='width:100px'>日期</th></tr>"
            + rows
            + "</table>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div style="color:#666;font-size:0.85rem;padding:1rem 0;">'
            '暂无负面评论数据。评论采集并完成情感分析后将在此展示。</div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        '<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        f'来源：数据库 · {sent["total"] if has_data else 0} 条评论'
        "</div>",
        unsafe_allow_html=True,
    )

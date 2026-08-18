"""
AI营销洞察简报 — Streamlit 仪表盘页面
显示综合评分、关键发现、舆情风向标、健康度、机会信号、策略建议
"""
import datetime
import json
import streamlit as st
import plotly.graph_objects as go
from src.dashboard.theme import COLORS
from src.analysis.insight_engine import MarketingInsight, InsightReport
from src.reports.insight_report import generate_markdown, save_report_md
from src.dashboard.data_provider import get_sentiment_trend, get_view_trend, get_overview_stats, get_sentiment_overview


def _severity_color(s: str) -> str:
    return {"high": "#FF4444", "medium": "#F5C518", "low": "#00FF88"}.get(s, "#888")


def _severity_icon(s: str) -> str:
    return {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(s, "⚪")


def _trend_icon(s: str) -> str:
    return {"improving": "📈", "stable": "➡️", "declining": "📉"}.get(s, "❓")


def render():
    st.markdown('<div class="section-title">📊 AI营销洞察简报</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">LLM驱动多维数据分析 · 自动识别异常 · 生成策略建议</div>',
        unsafe_allow_html=True,
    )

    engine = MarketingInsight()
    report = engine.load_latest_report()

    # ── 控制栏 ──
    window_opts = {"最近 7 天": 7, "最近 14 天": 14, "最近 30 天": 30, "最近 90 天": 90}
    col_days, col_gen, col_save = st.columns([1.5, 1.2, 1.2])
    with col_days:
        selected_window = st.selectbox("📅 分析窗口", list(window_opts.keys()), index=1,
                                       help="选择洞察分析的时间范围，点击「生成洞察简报」后生效")
    with col_gen:
        if st.button("🚀 生成洞察简报", use_container_width=True, type="primary"):
            with st.spinner("正在聚合数据并调用 DeepSeek 分析..."):
                try:
                    new_report = engine.generate_insight_report(days=window_opts[selected_window])
                    engine.save_report(new_report)
                    st.session_state.insight_report = new_report
                    st.toast("✅ 洞察简报生成完成")
                    st.rerun()
                except Exception as e:
                    st.error(f"生成失败: {e}")

    with col_save:
        if report:
            md = generate_markdown(report)
            st.download_button(
                "📥 导出 Markdown",
                data=md,
                file_name=f"insight_{datetime.datetime.now().strftime('%Y%m%d')}.md",
                mime="text/markdown",
                use_container_width=True,
            )

    # ── 加载报告 ──
    if "insight_report" not in st.session_state and report:
        st.session_state.insight_report = report

    report = st.session_state.get("insight_report")

    if not report:
        st.info("💡 尚未生成洞察简报，点击上方「生成洞察简报」按钮开始分析")
        # 展示占位图
        c1, c2 = st.columns(2)
        with c1:
            st.markdown('<div class="chart-placeholder">📊 综合评分将在此展示</div>', unsafe_allow_html=True)
        with c2:
            st.markdown('<div class="chart-placeholder">📈 关键发现将在此展示</div>', unsafe_allow_html=True)
        return

    # ── 来源提示 ──
    if report.source == "fallback":
        st.warning("⚙️ 当前为规则回退模式（LLM不可用），分析深度受限。请检查API配置后重新生成。")

    # ============================================================
    # KPI 卡片行
    # ============================================================
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        score = report.overall_score
        color = "#00FF88" if score >= 70 else ("#F5C518" if score >= 40 else "#FF4444")
        st.markdown(
            f'<div class="card" style="text-align:center;">'
            f'<div class="card-label">综合健康评分</div>'
            f'<div style="font-size:2.5rem;font-weight:700;color:{color};">{score:.0f}</div>'
            f'<div class="card-label">/ 100</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with k2:
        sentiment_pct = report.sentiment_avg * 100
        st.metric(
            "平均情感分",
            f"{report.sentiment_avg:.2f}",
            delta=f"{report.sentiment_positive_pct:.0f}% 正面",
            delta_color="normal",
        )
    with k3:
        st.metric("舆情趋势", _trend_icon(report.sentiment_trend), delta_color="off")
    with k4:
        st.metric("分析窗口", f"{report.data_window_days}天")

    # ── 数据来源概览 ──
    st.markdown("---")
    ds_stats = get_overview_stats()
    ds_sentiment = get_sentiment_overview()
    st.markdown(
        '<div style="color:#E0E0E0;font-size:0.9rem;font-weight:500;margin-bottom:0.5rem;">📊 数据来源</div>',
        unsafe_allow_html=True,
    )
    d1, d2, d3, d4, d5 = st.columns(5)
    with d1:
        st.metric("📹 视频总数", f"{ds_stats['total_videos']:,}")
    with d2:
        st.metric("💬 评论总数", f"{ds_sentiment['total']:,}")
    with d3:
        st.metric("👥 追踪UP主", str(ds_stats["total_owners"]))
    with d4:
        st.metric("📈 平均互动率", f"{ds_stats['avg_engagement']}%")
    with d5:
        st.metric("😊 正面评论比", f"{ds_sentiment.get('positive_pct', 0):.0f}%")

    # ============================================================
    # 关键发现
    # ============================================================
    st.markdown("---")
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1.1rem;font-weight:500;margin-bottom:0.8rem;">🔍 关键发现</div>',
        unsafe_allow_html=True,
    )

    if report.key_findings:
        cols = st.columns(len(report.key_findings[:3]))
        for i, finding in enumerate(report.key_findings[:3]):
            with cols[i]:
                color = _severity_color(finding.severity)
                icon = _severity_icon(finding.severity)
                st.markdown(
                    f'<div class="card" style="border-left: 4px solid {color};">'
                    f'<div style="color:{color};font-size:0.8rem;font-weight:600;">{icon} {finding.category}</div>'
                    f'<div style="color:#FFF;font-size:0.9rem;font-weight:500;margin:0.3rem 0;">{finding.title}</div>'
                    f'<div style="color:#999;font-size:0.8rem;">{finding.detail}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
        if len(report.key_findings) > 3:
            with st.expander(f"查看全部 {len(report.key_findings)} 条发现"):
                for f in report.key_findings:
                    color = _severity_color(f.severity)
                    st.markdown(
                        f'<div style="padding:0.5rem;margin:0.3rem 0;border-left:3px solid {color};'
                        f'background:rgba(255,255,255,0.02);border-radius:4px;">'
                        f'<span style="color:{color};font-weight:600;">[{f.category}]</span> '
                        f'<span style="color:#FFF;">{f.title}</span><br>'
                        f'<span style="color:#888;font-size:0.85rem;">{f.detail}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
    else:
        st.markdown('<div style="color:#666;">暂无关键发现。</div>', unsafe_allow_html=True)

    # ============================================================
    # 舆情趋势图 + 播放量趋势
    # ============================================================
    st.markdown("---")
    c_trend, c_view = st.columns(2)

    with c_trend:
        st.markdown(
            '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.5rem;">💬 情感评分趋势</div>',
            unsafe_allow_html=True,
        )
        s_data = get_sentiment_trend(report.data_window_days)
        if s_data and any(s["avg_score"] is not None for s in s_data):
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=[s["date"] for s in s_data],
                y=[s["avg_score"] for s in s_data],
                fill="tozeroy", name="情感分",
                line=dict(color="#F5C518", width=2),
                fillcolor="rgba(245,197,24,0.1)",
            ))
            fig.add_hline(y=0.6, line_dash="dash", line_color="#00CC66", opacity=0.5)
            fig.add_hline(y=0.4, line_dash="dash", line_color="#FF4444", opacity=0.5)
            fig.update_layout(
                template="plotly_dark", height=220,
                margin=dict(l=0, r=0, t=10, b=20),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(showgrid=False),
                yaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                hovermode="x unified",
                showlegend=False,
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown('<div class="chart-placeholder" style="height:180px;">暂无情感趋势数据</div>',
                        unsafe_allow_html=True)

    with c_view:
        st.markdown(
            '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.5rem;">📈 播放量趋势</div>',
            unsafe_allow_html=True,
        )
        v_data = get_view_trend(report.data_window_days)
        if v_data and any(v["views"] > 0 for v in v_data):
            fig = go.Figure()
            fig.add_trace(go.Bar(
                x=[v["date"] for v in v_data],
                y=[v["views"] for v in v_data],
                name="播放量",
                marker_color="#7B2D8E",
                opacity=0.8,
            ))
            fig.update_layout(
                template="plotly_dark", height=220,
                margin=dict(l=0, r=0, t=10, b=20),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(showgrid=False),
                yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                hovermode="x unified",
                showlegend=False,
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown('<div class="chart-placeholder" style="height:180px;">暂无播放量趋势数据</div>',
                        unsafe_allow_html=True)

    # ============================================================
    # 内容生态健康度
    # ============================================================
    st.markdown("---")
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1.1rem;font-weight:500;margin-bottom:0.8rem;">🏥 内容生态健康度</div>',
        unsafe_allow_html=True,
    )

    health = report.content_health
    if health:
        h_cols = st.columns(len(health))
        dim_labels = {
            "category_diversity": "内容多样性",
            "engagement_quality": "互动质量",
            "creator_activity": "创作者活跃度",
            "trending_alignment": "热点契合度",
        }
        for i, (dim, metric) in enumerate(health.items()):
            with h_cols[i]:
                score = metric.get("score", 0)
                color = "#00FF88" if score >= 70 else ("#F5C518" if score >= 40 else "#FF4444")
                st.markdown(
                    f'<div class="card" style="text-align:center;">'
                    f'<div class="card-label">{dim_labels.get(dim, dim)}</div>'
                    f'<div style="font-size:2rem;font-weight:700;color:{color};">{score}</div>'
                    f'<div style="font-size:0.7rem;color:#888;margin-top:0.3rem;">{metric.get("comment", "")}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
    else:
        st.markdown('<div style="color:#666;">暂无健康度数据。</div>', unsafe_allow_html=True)

    # ============================================================
    # 机会信号
    # ============================================================
    st.markdown("---")
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1.1rem;font-weight:500;margin-bottom:0.8rem;">🚀 机会信号</div>',
        unsafe_allow_html=True,
    )

    if report.opportunity_signals:
        for opp in report.opportunity_signals:
            with st.container():
                st.markdown(
                    f'<div class="card">'
                    f'<div style="color:#00D4FF;font-weight:500;">🎯 {opp.signal}</div>'
                    f'<div style="color:#999;font-size:0.85rem;margin-top:0.3rem;">📊 {opp.evidence}</div>'
                    f'<div style="color:#B0B0B0;font-size:0.85rem;margin-top:0.2rem;">💡 {opp.suggested_action}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
    else:
        st.markdown('<div style="color:#666;">暂无机会信号。</div>', unsafe_allow_html=True)

    # ============================================================
    # 策略建议
    # ============================================================
    st.markdown("---")
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1.1rem;font-weight:500;margin-bottom:0.8rem;">💡 策略建议</div>',
        unsafe_allow_html=True,
    )

    if report.strategic_recommendations:
        for rec in report.strategic_recommendations:
            p_color = {"high": "#FF4444", "medium": "#F5C518", "low": "#00FF88"}.get(rec.priority, "#888")
            st.markdown(
                f'<div class="card" style="border-left: 4px solid {p_color};">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<span style="color:#FFF;font-weight:500;">{rec.recommendation}</span>'
                f'<span style="color:{p_color};font-size:0.75rem;font-weight:600;">{rec.priority.upper()}</span>'
                f'</div>'
                f'<div style="color:#999;font-size:0.85rem;margin-top:0.3rem;">📈 {rec.expected_impact}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
    else:
        st.markdown('<div style="color:#666;">暂无策略建议。</div>', unsafe_allow_html=True)

    # ============================================================
    # 原始数据
    # ============================================================
    with st.expander("📋 查看原始分析数据（JSON）"):
        data = {
            "generated_at": report.generated_at,
            "source": report.source,
            "overall_score": report.overall_score,
            "sentiment_trend": report.sentiment_trend,
            "key_findings_count": len(report.key_findings),
            "opportunity_signals_count": len(report.opportunity_signals),
            "recommendations_count": len(report.strategic_recommendations),
        }
        st.json(data)

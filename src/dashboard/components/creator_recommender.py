"""
创作者智能推荐看板 (Creator Recommender)

根据营销目标智能匹配最合适的创作者。
支持按粉丝层级筛选、画像重建、匹配详情展开。
"""

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px

from src.dashboard.theme import COLORS
from src.analysis.creator_matcher import match_creators, get_goals, GOAL_CONFIGS

TIER_LABELS = {"high": "头部 (≥100万)", "mid": "腰部 (10-100万)", "low": "尾部 (<10万)", "viral": "💥 爆品"}


def render():
    st.markdown('<div class="section-title">🎯 创作者智能匹配</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">基于内容风格画像 + 互动效能数据，智能推荐最适合营销目标的创作者</div>',
        unsafe_allow_html=True,
    )

    # ── 控制栏 ──
    c1, c2, c3, c4 = st.columns([2, 1.5, 1.5, 1])
    with c1:
        goals = get_goals()
        goal_options = {f"{label} — {desc[:20]}...": key for key, label, desc in goals}
        selected_goal_label = st.selectbox(
            "🎯 营销目标",
            options=list(goal_options.keys()),
            index=0,
        )
        selected_goal = goal_options[selected_goal_label]

    with c2:
        tier_filter = st.multiselect(
            "👥 粉丝层级",
            options=["high", "mid", "low"],
            format_func=lambda t: TIER_LABELS.get(t, t),
            default=[],
            help="不选则匹配全部层级",
        )

    with c3:
        top_n = st.selectbox("📊 推荐数量", [5, 10, 15, 20], index=1)

    with c4:
        st.markdown('<div style="height:1.5rem;"></div>', unsafe_allow_html=True)
        rebuild = st.button("🔄 重建画像", type="primary", use_container_width=True,
                            help="从数据库重新构建所有创作者画像")

    # ── 执行匹配 ──
    if "creator_matches" not in st.session_state or rebuild:
        with st.spinner("正在分析创作者画像并计算匹配度..."):
            matches = match_creators(
                goal=selected_goal,
                top_n=top_n,
                tier_filter=tier_filter if tier_filter else None,
                rebuild=rebuild,
            )
            st.session_state.creator_matches = matches
            st.session_state.creator_goal = selected_goal

    matches = st.session_state.creator_matches
    current_goal = st.session_state.get("creator_goal")

    # 如果切换了目标或筛选条件，重新匹配
    goal_changed = current_goal != selected_goal
    if goal_changed or (tier_filter and st.session_state.get("creator_tier_filter") != tier_filter):
        with st.spinner("重新匹配..."):
            matches = match_creators(
                goal=selected_goal,
                top_n=top_n,
                tier_filter=tier_filter if tier_filter else None,
                rebuild=False,
            )
            st.session_state.creator_matches = matches
            st.session_state.creator_goal = selected_goal
            st.session_state.creator_tier_filter = tier_filter

    if not matches:
        st.info("💡 暂无匹配结果。请先确保已采集视频数据并追踪 UP 主。")
        # 显示画像构建指引
        with st.expander("📖 如何使用创作者匹配功能"):
            st.markdown("""
            **前置条件：**
            1. 确保「任务控制」中的每日数据采集已开启并完成至少一次运行
            2. 在「UP主管理」中追踪至少几位 UP 主
            3. 点击「重建画像」按钮从数据库构建创作者内容指纹

            **匹配原理：**
            - 系统分析每个 UP 主的所有视频标题/描述，提取内容分类分布
            - 根据营销目标偏好的内容类型计算匹配度
            - 综合互动率、粉丝层级等多维度评分
            """)
        return

    # ── 统计概览 ──
    st.markdown("---")
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric("匹配创作者", str(len(matches)))
    with k2:
        high_count = sum(1 for m in matches if m.profile.tier == "high")
        st.metric("头部创作者", str(high_count))
    with k3:
        avg_score = sum(m.overall_score for m in matches) / len(matches)
        st.metric("平均匹配分", f"{avg_score:.2f}")
    with k4:
        avg_eng = sum(m.profile.avg_engagement_rate for m in matches) / len(matches)
        st.metric("平均互动率", f"{avg_eng:.1f}%")

    # ── 匹配结果列表 ──
    st.markdown(
        f'<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:1rem 0 0.5rem 0;">'
        f'🏆 Top {len(matches)} 创作者推荐</div>',
        unsafe_allow_html=True,
    )

    for i, m in enumerate(matches):
        p = m.profile
        tier_color = {"high": "#F5C518", "mid": "#00D4FF", "low": "#888", "viral": "#00FF88"}.get(p.tier, "#888")
        score_pct = int(m.overall_score * 100)

        with st.container():
            st.markdown(
                f'<div style="background:#1A1A2E;border:1px solid rgba(123,45,142,0.2);'
                f'border-radius:12px;padding:1rem 1.2rem;margin-bottom:0.6rem;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<div style="display:flex;align-items:center;gap:0.8rem;">'
                f'<span style="font-size:1.2rem;font-weight:700;color:#F5C518;">#{i + 1}</span>'
                f'<span style="font-size:1.1rem;font-weight:600;color:#FFF;">{p.name}</span>'
                f'<span style="color:{tier_color};font-size:0.75rem;background:rgba(255,255,255,0.05);'
                f'padding:0.15rem 0.6rem;border-radius:10px;">{TIER_LABELS.get(p.tier, p.tier)}</span>'
                f'<span style="color:#B0B0B0;font-size:0.8rem;">🏷️ {p.archetype}</span>'
                f'</div>'
                f'<div style="display:flex;align-items:center;gap:1rem;">'
                f'<span style="color:#00FF88;font-size:1.3rem;font-weight:700;">{score_pct}分</span>'
                f'</div>'
                f'</div>'
                f'<div style="display:flex;gap:1.5rem;margin-top:0.5rem;flex-wrap:wrap;">'
                f'<span style="color:#888;font-size:0.8rem;">📹 {p.video_count} 视频</span>'
                f'<span style="color:#888;font-size:0.8rem;">👁️ {_fmt_views(p.avg_views)} 均播放</span>'
                f'<span style="color:#888;font-size:0.8rem;">📈 {p.avg_engagement_rate:.1f}% 互动率</span>'
                f'<span style="color:#888;font-size:0.8rem;">👥 {_fmt_followers(p.follower_count)} 粉丝</span>'
                f'</div>'
                f'<div style="margin-top:0.4rem;">'
                f'{_render_reasons(m.match_reasons)}'
                f'</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

            # 展开详情
            with st.expander(f"📊 {p.name} 的详细画像"):
                col_a, col_b = st.columns([1, 1])
                with col_a:
                    st.markdown("**内容分类分布**")
                    if p.category_distribution:
                        fig_cat = _make_category_bar(p.category_distribution)
                        st.plotly_chart(fig_cat, use_container_width=True,
                                        key=f"cat_bar_{p.mid}")
                    st.markdown(f"**高频关键词**：{'、'.join(p.top_keywords[:10])}")
                with col_b:
                    st.markdown("**匹配分维度明细**")
                    dims = {
                        "分类匹配": m.category_score,
                        "原型匹配": m.archetype_score,
                        "互动效能": m.engagement_score,
                        "粉丝层级": m.tier_score,
                    }
                    fig_dim = _make_dimension_gauge(dims)
                    st.plotly_chart(fig_dim, use_container_width=True,
                                    key=f"dim_gauge_{p.mid}")

    # ── 底部说明 ──
    st.markdown("---")
    st.markdown(
        f'<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        f"匹配算法：内容分类 × 原型 × 互动率 × 粉丝层级加权 · "
        f"数据来源：数据库 UP 主 & 视频表"
        f"</div>",
        unsafe_allow_html=True,
    )


def _fmt_views(v: int) -> str:
    if v >= 10000:
        return f"{v / 10000:.1f}万"
    return str(v)


def _fmt_followers(v: int) -> str:
    if v >= 10000:
        return f"{v / 10000:.0f}万"
    return str(v)


def _render_reasons(reasons: list[str]) -> str:
    if not reasons:
        return ""
    badges = "".join(
        f'<span style="display:inline-block;background:rgba(0,212,255,0.12);color:#00D4FF;'
        f'font-size:0.75rem;padding:0.15rem 0.6rem;border-radius:10px;margin-right:0.4rem;">✓ {r}</span>'
        for r in reasons
    )
    return f'<div style="display:flex;gap:0.3rem;flex-wrap:wrap;">{badges}</div>'


def _make_category_bar(cat_dist: dict[str, float]) -> go.Figure:
    """内容分类水平条形图"""
    cats = list(cat_dist.keys())
    vals = [cat_dist[c] * 100 for c in cats]
    colors = px.colors.qualitative.Plotly[:len(cats)]

    fig = go.Figure(go.Bar(
        x=vals,
        y=cats,
        orientation="h",
        marker=dict(color=colors, line=dict(color="#1A1A2E", width=1)),
        text=[f"{v:.0f}%" for v in vals],
        textposition="outside",
    ))
    fig.update_layout(
        template="plotly_dark",
        height=160,
        margin=dict(l=10, r=30, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=10),
        xaxis=dict(range=[0, 100], showgrid=False, visible=False),
        yaxis=dict(autorange="reversed", showgrid=False),
        showlegend=False,
    )
    return fig


def _make_dimension_gauge(dims: dict[str, float]) -> go.Figure:
    """匹配维度雷达图"""
    categories = list(dims.keys())
    values = list(dims.values())
    # 闭合雷达图
    categories_closed = categories + [categories[0]]
    values_closed = values + [values[0]]

    fig = go.Figure(go.Scatterpolar(
        r=values_closed,
        theta=categories_closed,
        fill="toself",
        fillcolor="rgba(0,212,255,0.15)",
        line=dict(color="#00D4FF", width=2),
    ))
    fig.update_layout(
        template="plotly_dark",
        height=200,
        margin=dict(l=50, r=50, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=10),
        polar=dict(
            radialaxis=dict(range=[0, 1], showticklabels=False, gridcolor="rgba(255,255,255,0.08)"),
            angularaxis=dict(gridcolor="rgba(255,255,255,0.08)"),
            bgcolor="rgba(0,0,0,0)",
        ),
        showlegend=False,
    )
    return fig

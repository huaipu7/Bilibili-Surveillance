"""
爆款潜力预测与分发优化看板 (Prediction Dashboard)

展示视频爆款潜力排行、分维度评分、SHAP 归因分析、加推策略建议。
"""

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
import numpy as np

from src.dashboard.theme import COLORS
from src.prediction.predictor import ViralPredictor, run_prediction, train_model
from src.prediction.optimizer import DistributionOptimizer
from src.analysis.llm_generator import generate_trend_ideas

PRIORITY_COLORS = {
    "high": "#00FF88",
    "medium": "#F5C518",
    "low": "#888",
    "very_high": "#FF6B6B",
}


def render():
    st.markdown('<div class="section-title">🚀 爆款潜力预测</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">基于多维特征分析 + LightGBM 模型，预测视频爆款潜力并生成分发优化建议</div>',
        unsafe_allow_html=True,
    )

    # ── 控制栏 ──
    c1, c2, c3, c4 = st.columns([1.5, 1.5, 1.5, 1])
    with c1:
        window_opts = {"最近 7 天": 7, "最近 14 天": 14, "最近 30 天": 30, "最近 90 天": 90, "全部": 3650}
        days = st.selectbox("📅 分析窗口", list(window_opts.keys()), index=2,
                            help="分析最近 N 天发布的视频；选「全部」使用所有视频")
    with c2:
        top_n = st.selectbox("🏆 展示数量", [10, 20, 30], index=0)
    with c3:
        st.markdown('<div style="height:1.5rem;"></div>', unsafe_allow_html=True)
        run_btn = st.button("🔮 运行预测", type="primary", use_container_width=True)
    with c4:
        st.markdown('<div style="height:1.5rem;"></div>', unsafe_allow_html=True)
        train_btn = st.button("🤖 训练模型", use_container_width=True,
                              help="用历史数据训练 LightGBM（需 ≥50 个样本）")

    # ── 训练模式 ──
    if train_btn:
        with st.spinner("正在训练 LightGBM 模型..."):
            ok = train_model()
        if ok:
            st.toast("✅ LightGBM 模型训练成功！")
            st.rerun()
        else:
            st.warning("训练跳过：数据不足 50 条，将继续使用启发式评分模式")

    # ── Session 状态管理 ──
    if "prediction_result" not in st.session_state or run_btn:
        with st.spinner("正在提取特征并计算爆款潜力..."):
            result = run_prediction(days=window_opts[days], top_n=top_n)
            st.session_state.prediction_result = result
        with st.spinner("正在生成分发优化建议..."):
            opt = DistributionOptimizer(result)
            opt_result = opt.optimize()
            st.session_state.optimization_result = opt_result
        st.session_state.pred_days = window_opts[days]
        st.rerun()

    result = st.session_state.prediction_result
    opt_result = st.session_state.optimization_result

    if not result or not result.predictions:
        st.info("💡 暂无近期数据。请先确认已采集视频数据并追踪 UP 主。")
        with st.expander("📖 如何使用爆款预测"):
            st.markdown("""
            **前置条件：**
            1. 在「任务控制」中开启每日数据采集
            2. 在「UP主管理」中追踪至少几位 UP 主
            3. 拥有足够的历史视频数据（建议 ≥ 20 个视频）

            **预测原理：**
            - 系统从每个视频中提取 100+ 维特征（标题/时间/内容/UP主历史/互动比率/评论情感）
            - 使用 LightGBM（数据充足时）或启发式加权算法（数据不足时）计算爆款潜力
            - 综合评分 0~1，越高代表潜力越大

            **分发优化：**
            - 基于预测结果自动生成加推策略建议
            - 含优先级、预算、目标受众、预期 ROI
            """)
        return

    # ── 模型状态横幅 ──
    mode_icon = "🤖" if result.model_mode == "lightgbm" else "📐"
    mode_label = "LightGBM 模型" if result.model_mode == "lightgbm" else "启发式评分"
    st.info(f"{mode_icon} 当前模式：**{mode_label}** ｜ 分析样本：{result.n_samples} 个视频 ｜ 特征维度：{result.n_features}")

    # ── KPI 概览 ──
    st.markdown("---")
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        st.metric("分析视频", str(result.n_samples))
    with k2:
        high_priority = opt_result.n_high_priority if opt_result else 0
        st.metric("🔥 高优先级加推", str(high_priority))
    with k3:
        avg_score = sum(p.viral_score for p in result.predictions) / len(result.predictions)
        st.metric("平均爆款分", f"{avg_score:.2f}")
    with k4:
        viral_count = sum(1 for p in result.predictions if p.is_viral)
        st.metric("💥 已确认爆款", str(viral_count))
    with k5:
        high_conf = sum(1 for p in result.predictions if p.confidence >= 0.5)
        st.metric("高置信度", str(high_conf))

    # ── 双栏布局：预测列表 + 优化建议 ──
    pred_tab, opt_tab, trend_tab, ai_ideas_tab, insight_tab = st.tabs(["🏆 爆款潜力排行", "📋 加推策略建议", "🔥 内容趋势", "🤖 AI选题建议", "📊 多维分析看板"])

    # ════════════════════════════════════════
    # TAB 1: 爆款潜力排行
    # ════════════════════════════════════════
    with pred_tab:
        # 仅显示 14 天内的视频（避免旧爆品占据排行）
        FRESH_DAYS = 14
        fresh_preds = [p for p in result.predictions if p.days_since_pub <= FRESH_DAYS]
        n_filtered = len(result.predictions) - len(fresh_preds)

        if not fresh_preds:
            st.markdown(
                f'<div style="color:#666;font-size:0.9rem;text-align:center;padding:2rem 0;">'
                f'暂无 14 天内发布的视频，请缩小分析窗口后重试</div>',
                unsafe_allow_html=True,
            )
            st.stop()

        st.markdown(
            f'<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:0.5rem 0;">'
            f'Top {len(fresh_preds)} 视频爆款潜力排行</div>'
            + (f'<div style="color:#666;font-size:0.75rem;margin:-0.3rem 0 0.5rem 0;">'
               f'已过滤 {n_filtered} 个超过 {FRESH_DAYS} 天的历史视频</div>' if n_filtered > 0 else ''),
            unsafe_allow_html=True,
        )

        for i, p in enumerate(fresh_preds):
            # 爆款标签
            viral_badge = ""
            if p.is_viral:
                viral_badge = '<span style="background:rgba(255,107,107,0.2);color:#FF6B6B;font-size:0.7rem;padding:0.1rem 0.5rem;border-radius:8px;margin-left:0.5rem;">💥 爆款</span>'

            # 趋势标签
            trend_badge = ""
            if p.trend_themes:
                theme_str = "🔥 ".join(p.trend_themes[:3])
                trend_badge = f'<span style="background:rgba(255,165,0,0.15);color:#FFA500;font-size:0.7rem;padding:0.1rem 0.5rem;border-radius:8px;margin-left:0.3rem;">🔥 {theme_str}</span>'

            # 进度条颜色
            bar_color = "#00FF88" if p.viral_score >= 0.7 else "#F5C518" if p.viral_score >= 0.5 else "#888"

            with st.container():
                st.markdown(
                    f'<div style="background:#1A1A2E;border:1px solid rgba(123,45,142,0.2);'
                    f'border-radius:12px;padding:1rem 1.2rem;margin-bottom:0.5rem;">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                    f'<div style="display:flex;align-items:center;gap:0.6rem;flex:1;min-width:0;">'
                    f'<span style="font-size:1.1rem;font-weight:700;color:#F5C518;">#{i + 1}</span>'
                    f'<div style="min-width:0;">'
                    f'<span style="font-size:0.95rem;font-weight:500;color:#FFF;">{p.title[:40]}</span>'
                    f'{viral_badge}'
                    f'{trend_badge}'
                    f'</div>'
                    f'<span style="color:#888;font-size:0.75rem;">@{p.author}</span>'
                    f'<span style="color:#666;font-size:0.7rem;background:rgba(255,255,255,0.05);padding:0.1rem 0.5rem;border-radius:8px;">{p.category}</span>'
                    f'<span style="color:#00D4FF;font-size:0.7rem;background:rgba(0,212,255,0.08);padding:0.1rem 0.4rem;border-radius:8px;margin-left:0.3rem;">{p.tier_label}</span>'
                    f'</div>'
                    f'<div style="text-align:right;min-width:100px;">'
                    f'<div style="color:{bar_color};font-size:1.2rem;font-weight:700;">{p.viral_score:.0%}</div>'
                    f'<div style="color:#666;font-size:0.65rem;">置信度 {p.confidence:.0%}</div>'
                    f'</div>'
                    f'</div>'
                    f'<div style="margin-top:0.5rem;background:rgba(255,255,255,0.03);border-radius:6px;height:4px;overflow:hidden;">'
                    f'<div style="width:{p.viral_score*100:.0f}%;height:100%;background:{bar_color};border-radius:6px;transition:width 0.3s;"></div>'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                # 展开详情
                with st.expander(f"📊 {p.title[:30]}… 详细分析"):
                    col1, col2 = st.columns([1.2, 1])

                    with col1:
                        # 六维雷达图
                        _render_radar(p, key=f"radar_{i}")

                    with col2:
                        # 特征贡献柱状图
                        _render_feature_contrib(p, key=f"feat_{i}")

                    # 底部数据行
                    st.markdown("---")
                    meta_cols = st.columns(7)
                    with meta_cols[0]:
                        st.markdown(f'<span style="color:#888;font-size:0.75rem;">实际播放</span><br><span style="color:#FFF;">{p.actual_views:,}</span>', unsafe_allow_html=True)
                    with meta_cols[1]:
                        st.markdown(f'<span style="color:#888;font-size:0.75rem;">爆款系数</span><br><span style="color:#FF6B6B;">{p.viral_coeff:.1f}x</span>', unsafe_allow_html=True)
                    with meta_cols[2]:
                        st.markdown(f'<span style="color:#888;font-size:0.75rem;">发布天数</span><br><span style="color:#FFF;">{p.days_since_pub:.0f}天</span>', unsafe_allow_html=True)
                    with meta_cols[3]:
                        st.markdown(f'<span style="color:#888;font-size:0.75rem;">粉丝层级</span><br><span style="color:#00D4FF;">{p.tier_label}</span>', unsafe_allow_html=True)
                    with meta_cols[4]:
                        pred_views = int(10 ** p.pred_log_views)
                        st.markdown(f'<span style="color:#888;font-size:0.75rem;">预估播放</span><br><span style="color:#00FF88;">{pred_views:,}</span>', unsafe_allow_html=True)
                    with meta_cols[5]:
                        st.markdown(f'<span style="color:#888;font-size:0.75rem;">互动率</span><br><span style="color:#F5C518;">{p.engagement_score:.0%}</span>', unsafe_allow_html=True)
                    with meta_cols[6]:
                        theme_str = "🔥 ".join(p.trend_themes[:3]) if p.trend_themes else "—"
                        st.markdown(f'<span style="color:#888;font-size:0.75rem;">内容趋势</span><br><span style="color:#FFA500;">{p.trend_score:.2f} {theme_str}</span>', unsafe_allow_html=True)

    # ════════════════════════════════════════
    # TAB 2: 加推策略建议
    # ════════════════════════════════════════
    with opt_tab:
        if not opt_result or not opt_result.suggestions:
            st.info("暂无加推建议")
        else:
            st.markdown(
                f'<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:0.5rem 0;">'
                f'分发优化策略建议</div>',
                unsafe_allow_html=True,
            )

            # 策略概览卡片
            oc1, oc2, oc3, oc4 = st.columns(4)
            with oc1:
                st.metric("🔴 紧急加推", opt_result.n_high_priority)
            with oc2:
                st.metric("🟡 观察加推", opt_result.n_medium_priority)
            with oc3:
                st.metric("⚪ 维持自然", opt_result.n_low_priority)
            with oc4:
                total_suggestions = len(opt_result.suggestions)
                st.metric("📋 总建议数", str(total_suggestions))

            st.markdown("---")

            for s in opt_result.suggestions:
                pcolor = PRIORITY_COLORS.get(s.priority, "#888")
                priority_label = {"high": "🔴 紧急加推", "medium": "🟡 观察加推", "low": "⚪ 维持自然"}.get(s.priority, s.priority)

                with st.container():
                    st.markdown(
                        f'<div style="background:#1A1A2E;border:1px solid rgba(123,45,142,0.2);'
                        f'border-radius:12px;padding:1rem 1.2rem;margin-bottom:0.5rem;'
                        f'border-left:4px solid {pcolor};">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                        f'<div>'
                        f'<span style="font-size:0.95rem;font-weight:500;color:#FFF;">{s.title[:40]}</span>'
                        f'<span style="color:#888;font-size:0.75rem;margin-left:0.5rem;">@{s.author}</span>'
                        f'</div>'
                        f'<span style="color:{pcolor};font-size:0.85rem;font-weight:600;">{priority_label}</span>'
                        f'</div>'
                        f'<div style="margin-top:0.5rem;color:#CCC;font-size:0.85rem;">'
                        f'💡 {s.suggested_action}'
                        f'</div>'
                        f'<div style="display:flex;gap:1.5rem;margin-top:0.4rem;flex-wrap:wrap;">'
                        f'<span style="color:#888;font-size:0.75rem;">🎯 {s.target_audience}</span>'
                        f'<span style="color:#888;font-size:0.75rem;">💰 预算: {s.budget_tier}</span>'
                        f'<span style="color:#888;font-size:0.75rem;">📈 {s.expected_roi}</span>'
                        f'<span style="color:#888;font-size:0.75rem;">⏰ {s.timing}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

                    # 理由标签
                    if s.reasons:
                        badges = "".join(
                            f'<span style="display:inline-block;background:rgba(0,212,255,0.1);color:#00D4FF;'
                            f'font-size:0.7rem;padding:0.1rem 0.5rem;border-radius:8px;margin-right:0.3rem;margin-top:0.3rem;">✓ {r}</span>'
                            for r in s.reasons
                        )
                        st.markdown(
                            f'<div style="display:flex;gap:0.2rem;flex-wrap:wrap;margin-top:0.3rem;">{badges}</div>',
                            unsafe_allow_html=True,
                        )

    # ════════════════════════════════════════
        # ════════════════════════════════════════
    # TAB 3: 内容趋势
    # ════════════════════════════════════════
    with trend_tab:
        st.markdown(
            '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:0.5rem 0;">'
            "🔥 热门内容主题趋势</div>",
            unsafe_allow_html=True,
        )

        from src.analysis.trend_analyzer import TrendAnalyzer
        _ta = TrendAnalyzer()
        _trend_report = _ta.analyze(days=30, min_views=1000)

        if _trend_report.themes:
            tk1, tk2, tk3, tk4 = st.columns(4)
            with tk1:
                st.metric("📊 活跃主题", str(len(_trend_report.themes)))
            with tk2:
                top_theme = _trend_report.themes[0].name
                st.metric("🏆 最热主题", top_theme)
            with tk3:
                avg_potential = sum(t.viral_potential for t in _trend_report.themes) / len(_trend_report.themes)
                st.metric("🔥 平均潜力", f"{avg_potential:.2f}")
            with tk4:
                hot_combos = len(_trend_report.combinations)
                st.metric("🔗 主题组合", str(hot_combos))

            st.markdown("---")

            st.markdown(
                '<div style="color:#CCC;font-size:0.9rem;font-weight:500;margin:0.3rem 0;">'
                "📈 热门主题排行</div>",
                unsafe_allow_html=True,
            )
            top_themes = [t for t in _trend_report.themes if t.avg_views >= 10000][:15]
            type_colors = {
                "character": "#FF6B6B", "mechanic": "#00D4FF",
                "version": "#F5C518", "content_type": "#AA66FF",
            }
            type_labels = {
                "character": "角色", "mechanic": "机制",
                "version": "版本", "content_type": "类型",
            }

            th_cells = st.columns([1.5, 0.6, 0.8, 0.8, 1, 0.8, 1.2])
            th_labels = ["主题", "类型", "出现次数", "增长率", "平均互动率", "平均播放", "爆款潜力"]
            for lbl, col in zip(th_labels, th_cells):
                col.markdown(f'<div style="color:#888;font-size:0.7rem;font-weight:600;">{lbl}</div>',
                            unsafe_allow_html=True)

            for j, theme in enumerate(top_themes):
                bg = "rgba(255,255,255,0.02)" if j % 2 == 0 else "transparent"
                tc = type_colors.get(theme.type, "#888")
                tl = type_labels.get(theme.type, theme.type)
                growth_str = f"+{theme.growth_rate:.0%}" if theme.growth_rate > 0 else f"{theme.growth_rate:.0%}"
                growth_color = "#00FF88" if theme.growth_rate > 0.2 else "#F5C518" if theme.growth_rate > 0 else "#FF4444"

                cells = st.columns([1.5, 0.6, 0.8, 0.8, 1, 0.8, 1.2])
                with cells[0]:
                    st.markdown(f'<div style="color:#FFF;font-size:0.85rem;background:{bg};padding:0.15rem 0;">{theme.name}</div>', unsafe_allow_html=True)
                with cells[1]:
                    st.markdown(f'<div style="color:{tc};font-size:0.75rem;background:{bg};padding:0.15rem 0;">{tl}</div>', unsafe_allow_html=True)
                with cells[2]:
                    st.markdown(f'<div style="color:#FFF;font-size:0.85rem;background:{bg};padding:0.15rem 0;">{theme.frequency}</div>', unsafe_allow_html=True)
                with cells[3]:
                    st.markdown(f'<div style="color:{growth_color};font-size:0.85rem;background:{bg};padding:0.15rem 0;">{growth_str}</div>', unsafe_allow_html=True)
                with cells[4]:
                    st.markdown(f'<div style="color:#FFF;font-size:0.85rem;background:{bg};padding:0.15rem 0;">{theme.avg_engagement:.1f}%</div>', unsafe_allow_html=True)
                with cells[5]:
                    st.markdown(f'<div style="color:#00D4FF;font-size:0.85rem;background:{bg};padding:0.15rem 0;">{theme.avg_views:,.0f}</div>', unsafe_allow_html=True)
                with cells[6]:
                    bar_w = max(10, int(theme.viral_potential * 100))
                    st.markdown(
                        f'<div style="background:{bg};padding:0.15rem 0;">'
                        f'<div style="display:flex;align-items:center;gap:0.3rem;">'
                        f'<div style="flex:1;background:rgba(255,255,255,0.05);border-radius:4px;height:6px;overflow:hidden;">'
                        f'<div style="width:{bar_w}%;height:100%;background:linear-gradient(90deg,#FFA500,#FF6B6B);border-radius:4px;"></div>'
                        f'</div>'
                        f'<span style="color:#FFA500;font-size:0.75rem;min-width:2.5rem;">{theme.viral_potential:.2f}</span>'
                        f'</div></div>', unsafe_allow_html=True)

            st.markdown("---")

            if _trend_report.combinations:
                st.markdown(
                    '<div style="color:#CCC;font-size:0.9rem;font-weight:500;margin:0.3rem 0;">'
                    "🔗 热门主题组合（共现分析）</div>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    '<div style="color:#666;font-size:0.75rem;margin-bottom:0.5rem;">'
                    "同时出现在同一视频标题中的主题对 — 组合爆款潜力 = 单体潜力之和 + 1.2 倍加成</div>",
                    unsafe_allow_html=True,
                )
                top_combos = _trend_report.combinations[:10]
                for combo in top_combos:
                    st.markdown(
                        f'<div style="background:#1A1A2E;border:1px solid rgba(255,165,0,0.15);'
                        f'border-radius:8px;padding:0.6rem 1rem;margin-bottom:0.3rem;'
                        f'display:flex;justify-content:space-between;align-items:center;">'
                        f'<div>'
                        f'<span style="color:#FF6B6B;font-weight:500;">{combo.theme_a}</span>'
                        f'<span style="color:#666;margin:0 0.3rem;">+</span>'
                        f'<span style="color:#00D4FF;font-weight:500;">{combo.theme_b}</span>'
                        f'<span style="color:#888;font-size:0.75rem;margin-left:0.5rem;">'
                        f"共现 {combo.frequency} 次</span>"
                        f'</div>'
                        f'<span style="color:#FFA500;font-weight:600;">{combo.viral_potential:.2f}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

            st.markdown("---")
            st.markdown(
                '<div style="color:#CCC;font-size:0.9rem;font-weight:500;margin:0.3rem 0;">'
                "📊 主题爆款潜力排行</div>",
                unsafe_allow_html=True,
            )
            top10 = [t for t in _trend_report.themes if t.avg_views >= 10000][:10]
            import plotly.graph_objects as go
            fig_trend = go.Figure(go.Bar(
                x=[t.viral_potential for t in top10],
                y=[t.name for t in top10],
                orientation="h",
                marker=dict(
                    color=[t.viral_potential for t in top10],
                    colorscale="Oranges",
                    line=dict(color="#1A1A2E", width=1),
                ),
                text=[f"{t.viral_potential:.2f}" for t in top10],
                textposition="outside",
                hovertemplate="<b>%{y}</b><br>潜力: %{x:.3f}<br>出现: %{customdata[0]}次<br>互动率: %{customdata[1]:.1f}%<extra></extra>",
                customdata=[[t.frequency, t.avg_engagement] for t in top10],
            ))
            fig_trend.update_layout(
                template="plotly_dark", height=350,
                margin=dict(l=10, r=40, t=10, b=10),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                yaxis=dict(autorange="reversed", showgrid=False),
                showlegend=False,
            )
            st.plotly_chart(fig_trend, use_container_width=True, config={"displayModeBar": False})

        else:
            st.info("💡 暂无内容趋势数据。请先确保有足够的视频数据（建议 >= 10 个视频）")

    # ════════════════════════════════════════
    # TAB 4: AI 选题建议
    # ════════════════════════════════════════
    with ai_ideas_tab:
        st.markdown(
            '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:0.5rem 0;">'
            "🤖 AI 爆款选题建议</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div style="color:#888;font-size:0.85rem;margin-bottom:1rem;">'
            "基于内容趋势数据 + LLM 自动生成 · 数据驱动内容创作 · 仅作参考</div>",
            unsafe_allow_html=True,
        )

        # 使用预测器中已计算的趋势报告
        _trend_report = result.trend_report if hasattr(result, 'trend_report') else None

        if not _trend_report or not _trend_report.themes:
            st.info("💡 暂无趋势数据。请先运行预测以获取内容趋势分析。")
        else:
            # KPI 统计
            ak1, ak2, ak3, ak4 = st.columns(4)
            with ak1:
                st.metric("📊 活跃主题", str(len(_trend_report.themes)))
            with ak2:
                st.metric("🏆 主题组合", str(len(_trend_report.combinations)))
            with ak3:
                cv = _trend_report.current_version_themes
                cv_label = "、".join(cv[:3]) + ("…" if len(cv) > 3 else "") if cv else "未检测"
                st.metric("🎯 版本热门", cv_label)
            with ak4:
                top_t = _trend_report.themes[0].name if _trend_report.themes else "—"
                st.metric("🔥 最热主题", top_t)

            st.markdown("---")

            # 生成按钮
            gen_col1, gen_col2, _ = st.columns([1, 1, 3])
            with gen_col1:
                gen_ideas_btn = st.button("✨ 生成选题建议", type="primary", use_container_width=True)
            with gen_col2:
                if st.button("🔄 重置", use_container_width=True):
                    st.session_state.pop("ai_trend_ideas", None)
                    st.rerun()

            if gen_ideas_btn:
                with st.spinner("AI 正在基于趋势数据分析并生成选题..."):
                    ideas = generate_trend_ideas(_trend_report)
                    if ideas:
                        st.session_state.ai_trend_ideas = ideas
                        st.toast(f"✅ 已生成 {len(ideas)} 个选题建议")
                    else:
                        st.error("选题生成失败，请检查 LLM API 配置或稍后重试")

            # 展示选题
            ideas = st.session_state.get("ai_trend_ideas")
            if ideas:
                st.markdown(
                    '<div style="color:#00D4FF;font-size:0.9rem;margin:0.5rem 0;">'
                    "🎯 基于真实趋势数据的AI选题建议</div>",
                    unsafe_allow_html=True,
                )
                for i, idea in enumerate(ideas):
                    heat_color = "#00FF88" if idea.get("heat", 5) >= 7 else "#F5C518"
                    with st.container():
                        st.markdown(
                            f'<div style="background:#1A1A2E;border:1px solid rgba(123,45,142,0.2);'
                            f'border-radius:10px;padding:1rem;margin-bottom:0.6rem;">'
                            f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                            f'<span style="color:#F5C518;font-weight:600;">选题 {i + 1}</span>'
                            f'<span style="color:{heat_color};font-weight:600;">🔥 热度 {idea.get("heat", "?")}/10</span>'
                            f'</div>'
                            f'<div style="color:#FFF;font-size:1.1rem;font-weight:500;margin:0.5rem 0;">'
                            f'{idea.get("title", "")}</div>'
                            f'<div style="color:#B0B0B0;font-size:0.85rem;margin:0.3rem 0;">'
                            f'📌 切入角度：{idea.get("angle", "")}</div>'
                            f'<div style="color:#888;font-size:0.8rem;display:flex;gap:1rem;">'
                            f'<span>👥 {idea.get("audience", "")}</span>'
                            f'<span>💬 {idea.get("interaction", "")}</span>'
                            f'</div>'
                            f'</div>',
                            unsafe_allow_html=True,
                        )
            else:
                st.info("💡 点击「生成选题建议」按钮，AI 将基于内容趋势数据自动生成爆款视频选题。")

            # 底部数据时间
            if _trend_report.generated_at:
                st.markdown("---")
                st.markdown(
                    f'<div style="text-align:right;font-size:0.75rem;color:#666;">'
                    f"趋势数据时间：{_trend_report.generated_at[:19]}"
                    f"</div>",
                    unsafe_allow_html=True,
                )

# TAB 4: 多维分析看板
    # ════════════════════════════════════════
    with insight_tab:
        st.markdown(
            '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin:0.5rem 0;">多维交叉分析</div>',
            unsafe_allow_html=True,
        )

        preds = result.predictions
        if not preds:
            st.info("暂无数据")
        else:
            # 整理为 DataFrame
            rows = []
            for p in preds:
                rows.append({
                    "title": p.title[:20],
                    "author": p.author,
                    "category": p.category,
                    "viral_score": p.viral_score,
                    "confidence": p.confidence,
                    "engagement": p.engagement_score,
                    "up_history": p.up_history_score,
                    "category_score": p.category_score,
                    "title_score": p.title_score,
                    "timing": p.timing_score,
                    "sentiment": p.sentiment_score,
                    "is_viral": p.is_viral,
                    "tier": p.tier_label,
                })
            df = pd.DataFrame(rows)

            # 双栏
            ia, ib = st.columns(2)

            with ia:
                st.markdown("**📈 各类别平均爆款分**")
                if "category" in df.columns:
                    cat_score = df.groupby("category")["viral_score"].mean().reset_index()
                    cat_score.columns = ["category", "avg_score"]
                    fig = px.bar(
                        cat_score, x="category", y="avg_score",
                        color="avg_score", color_continuous_scale="viridis",
                        range_color=[0, 1],
                        text=cat_score["avg_score"].round(2),
                    )
                    fig.update_layout(
                        template="plotly_dark", height=250,
                        margin=dict(l=10, r=10, t=10, b=30),
                        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                        font=dict(color="#888", size=10),
                        xaxis=dict(showgrid=False),
                        yaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                        showlegend=False,
                    )
                    fig.update_traces(textposition="outside", textfont_size=10)
                    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

            with ib:
                st.markdown("**🎯 各维度平均评分**")
                dims = ["engagement", "up_history", "category_score", "title_score", "timing", "sentiment"]
                dim_labels = ["互动率", "UP主历史", "内容热度", "标题质量", "发布时间", "评论情感"]
                avg_dims = [df[d].mean() for d in dims]

                fig = go.Figure(go.Bar(
                    x=avg_dims, y=dim_labels, orientation="h",
                    marker=dict(
                        color=avg_dims,
                        colorscale="Viridis",
                        line=dict(color="#1A1A2E", width=1),
                    ),
                    text=[f"{v:.2f}" for v in avg_dims],
                    textposition="outside",
                ))
                fig.update_layout(
                    template="plotly_dark", height=250,
                    margin=dict(l=10, r=30, t=10, b=10),
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color="#888", size=10),
                    xaxis=dict(range=[0, 1], showgrid=False),
                    yaxis=dict(autorange="reversed", showgrid=False),
                    showlegend=False,
                )
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

            # 散点图：置信度 vs 爆款分
            st.markdown("**💫 置信度 vs 爆款分分布**")
            fig_scatter = px.scatter(
                df, x="viral_score", y="confidence",
                color="category", size=[1] * len(df),
                hover_data=["title", "author"],
                color_discrete_sequence=px.colors.qualitative.Plotly,
            )
            fig_scatter.add_vline(x=0.5, line_dash="dash", line_color="#888", opacity=0.3)
            fig_scatter.add_hline(y=0.5, line_dash="dash", line_color="#888", opacity=0.3)
            fig_scatter.update_layout(
                template="plotly_dark", height=300,
                margin=dict(l=10, r=10, t=10, b=30),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                yaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                legend=dict(font=dict(size=9), orientation="h", y=1.1),
            )
            st.plotly_chart(fig_scatter, use_container_width=True, config={"displayModeBar": False})

    # ════════════════════════════════════════
    # 模型性能看板（Phase 3）
    # ════════════════════════════════════════
    with st.expander("📊 模型性能 · 预测精度追踪", expanded=False):
        from src.dashboard.data_provider import get_prediction_accuracy
        acc = get_prediction_accuracy()
        if acc["n_samples"] > 0:
            ak1, ak2, ak3, ak4 = st.columns(4)
            with ak1:
                st.metric("📏 MAPE", f'{acc["mape"]:.1%}' if acc["mape"] else "—")
            with ak2:
                st.metric("📐 MAE", f'{acc["mae"]:,}' if acc["mae"] else "—")
            with ak3:
                st.metric("📊 验证样本", str(acc["n_samples"]))
            with ak4:
                best_tier = min(acc["by_tier"].items(), key=lambda x: x[1]) if acc["by_tier"] else None
                st.metric("🏆 最佳层级", f'{best_tier[0]} ({best_tier[1]:.1%})' if best_tier else "—")

            if acc["by_tier"]:
                st.markdown("**分层级精度 (MAPE)**")
                tiers = list(acc["by_tier"].keys())
                tier_errs = [acc["by_tier"][t] for t in tiers]
                fig_tier = go.Figure(data=[go.Bar(
                    x=tiers, y=tier_errs,
                    marker_color=["#00FF88", "#F5C518", "#FF4444"][:len(tiers)],
                    text=[f"{e:.1%}" for e in tier_errs],
                    textposition="outside",
                )])
                fig_tier.update_layout(
                    template="plotly_dark", height=200,
                    margin=dict(l=0, r=0, t=10, b=20),
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color="#888", size=11),
                    xaxis=dict(showgrid=False),
                    yaxis=dict(range=[0, max(tier_errs) * 1.3 if tier_errs else 1],
                               showgrid=True, gridcolor="rgba(255,255,255,0.05)",
                               tickformat=".0%"),
                )
                st.plotly_chart(fig_tier, use_container_width=True, config={"displayModeBar": False})

                # mid 层 MAPE 偏高时显示警告
                mid_mape = acc["by_tier"].get("mid") if acc.get("by_tier") else None
                if mid_mape and mid_mape > 0.8:
                    st.warning(f"⚠️ mid 层级 MAPE ({mid_mape:.1%}) 偏高。建议收集更多 mid 层级 UP 主数据后重新训练模型。")
                elif mid_mape and mid_mape > 0.5:
                    st.info(f"ℹ️ mid 层级 MAPE ({mid_mape:.1%}) 处于中等水平。")

            # 预测 vs 实际散点图
            import json
            from pathlib import Path
            from config import PREDICTION
            fb_path = Path(PREDICTION["model_data_dir"]) / "prediction_feedback.json"
            if fb_path.exists():
                try:
                    with open(fb_path, "r", encoding="utf-8") as f:
                        feedback = json.load(f)
                    valid_fb = [fb for fb in feedback if fb.get("actual_views", 0) > 0 and fb.get("predicted_views", 0) > 0 and fb.get("tier", "") in ("mid", "high")]
                    if valid_fb:
                        st.markdown("**预测 vs 实际播放量**")
                        fb_df = pd.DataFrame(valid_fb[:100])  # 最近 100 条
                        max_val = max(fb_df["actual_views"].max(), fb_df["predicted_views"].max())
                        fig_fb = px.scatter(
                            fb_df, x="actual_views", y="predicted_views",
                            hover_data=["title", "author", "tier", "error_pct"],
                            color="tier",
                            opacity=0.7,
                            labels={"actual_views": "实际播放量", "predicted_views": "预测播放量"},
                        )
                        fig_fb.add_trace(go.Scatter(
                            x=[0, max_val], y=[0, max_val],
                            mode="lines", line=dict(dash="dash", color="#888", width=1),
                            showlegend=False, name="理想线",
                        ))
                        fig_fb.update_layout(
                            template="plotly_dark", height=300,
                            margin=dict(l=0, r=0, t=10, b=30),
                            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                            font=dict(color="#888", size=10),
                            xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                            legend=dict(orientation="h", y=1.1, x=0),
                        )
                        st.plotly_chart(fig_fb, use_container_width=True, config={"displayModeBar": False})

                        # 最近预测记录表
                        st.markdown("**最近预测记录**")
                        records = valid_fb[:20][::-1]  # 最近 20 条，最新的在前
                        rows = ""
                        for fb in records:
                            ep = fb.get("error_pct", 0)
                            ep_color = "#00FF88" if ep < 0.3 else ("#F5C518" if ep < 0.7 else "#FF4444")
                            rows += (
                                f"<tr>"
                                f"<td>{fb.get('title', '')[:25]}</td>"
                                f"<td>{fb.get('author', '')}</td>"
                                f"<td style='color:#00D4FF'>{fb.get('predicted_views', 0):,}</td>"
                                f"<td>{fb.get('actual_views', 0):,}</td>"
                                f"<td style='color:{ep_color}'>{ep:.1%}</td>"
                                f"<td style='color:#888'>{fb.get('tier', '')}</td>"
                                f"</tr>"
                            )
                        st.markdown(
                            "<table class='data-table' style='font-size:0.8rem;'>"
                            "<tr><th>标题</th><th>UP主</th><th>预测</th><th>实际</th><th>误差</th><th>层级</th></tr>"
                            + rows + "</table>",
                            unsafe_allow_html=True,
                        )
                except Exception as e:
                    st.markdown(f'<div style="color:#666;">加载反馈数据失败: {e}</div>',
                                unsafe_allow_html=True)
        else:
            st.markdown(
                '<div style="color:#666;font-size:0.85rem;padding:1rem 0;">'
                '暂无精度数据。预测运行数次后将自动收集反馈并展示模型性能。</div>',
                unsafe_allow_html=True,
            )

    # ── 底部说明 ──
    st.markdown("---")
    st.markdown(
        f'<div style="display:flex;justify-content:space-between;font-size:0.75rem;color:#666;">'
        f"<span>模型: {result.model_mode.upper()} ｜ 特征数: {result.n_features} ｜ 样本数: {result.n_samples}</span>"
        f"<span>生成时间: {result.generated_at}</span>"
        f"</div>",
        unsafe_allow_html=True,
    )


# ─── 辅助组件 ───

def _render_radar(pred, key="radar"):
    """六维雷达图"""
    categories = ["互动率", "UP主\n历史", "内容\n热度", "标题\n质量", "发布\n时间", "评论\n情感"]
    values = [
        pred.engagement_score,
        pred.up_history_score,
        pred.category_score,
        pred.title_score,
        pred.timing_score,
        pred.sentiment_score,
    ]
    categories_closed = categories + [categories[0]]
    values_closed = values + [values[0]]

    fig = go.Figure(go.Scatterpolar(
        r=values_closed,
        theta=categories_closed,
        fill="toself",
        fillcolor="rgba(0,212,255,0.12)",
        line=dict(color="#00D4FF", width=2),
    ))
    fig.update_layout(
        template="plotly_dark", height=220,
        margin=dict(l=40, r=40, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=9),
        polar=dict(
            radialaxis=dict(range=[0, 1], showticklabels=False,
                            gridcolor="rgba(255,255,255,0.06)"),
            angularaxis=dict(gridcolor="rgba(255,255,255,0.06)"),
            bgcolor="rgba(0,0,0,0)",
        ),
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key=key)


def _render_feature_contrib(pred, key="feat"):
    """特征贡献条形图"""
    if not pred.top_features:
        st.info("暂无特征贡献数据")
        return

    names = [f["name"] for f in pred.top_features]
    contribs = [f["contribution"] for f in pred.top_features]

    fig = go.Figure(go.Bar(
        x=contribs,
        y=names,
        orientation="h",
        marker=dict(
            color=contribs,
            colorscale="Viridis",
            line=dict(color="#1A1A2E", width=1),
        ),
        text=[f"{c:.2f}" for c in contribs],
        textposition="outside",
    ))
    fig.update_layout(
        template="plotly_dark", height=220,
        margin=dict(l=10, r=40, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#888", size=10),
        xaxis=dict(range=[0, max(contribs) * 1.3 if contribs else 0.5],
                    showgrid=False, visible=False),
        yaxis=dict(autorange="reversed", showgrid=False),
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key=key)

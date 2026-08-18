"""
崩铁·B站营销数据看板 —  Streamlit 入口
Phase 4.1 线框图：空壳布局审核版
"""
import sys
from pathlib import Path
from datetime import datetime

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px

# ── 路径 ──
BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

# ── Page 配置（必须是第一条 st 命令） ──
st.set_page_config(
    page_title="崩铁·B站营销数据看板",
    page_icon="🚄",
    layout="wide",
    initial_sidebar_state="expanded",
)

from src.dashboard.theme import apply_theme, COLORS, NAV_STRUCTURE
from src.dashboard.data_provider import (
    get_overview_stats, get_total_views_str, get_view_trend,
    get_sentiment_trend, get_collection_stats, get_data_health,
    get_category_distribution, get_category_trend,
)
from src.dashboard.components import (
    hot_videos,
    sentiment,
    creator_matrix,
    version_pulse,
    task_control,
    alert_panel,
    database_view,
    owner_management,
    insight_brief,
    creator_recommender,
    prediction_dashboard,
    chatbi,
)

# ── 初始化任务管理器（单例，仅首次创建） ──
if "task_manager" not in st.session_state:
    from src.tasks.manager import TaskManager

    tm = TaskManager()
    tm.start()
    st.session_state.task_manager = tm

apply_theme()

# ── Session state ──
if "page" not in st.session_state:
    st.session_state.page = "overview"

# ============================================================
# BANNER
# ============================================================
now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
st.markdown(
    f"""
    <div class="banner">
        <div>
            <div class="banner-title">🚄 崩铁 · <span>B站营销数据看板</span></div>
            <div class="banner-sub">Honkai: Star Rail — Bilibili Ecosystem Analytics</div>
        </div>
        <div class="banner-clock">
            <div>🕐 {now_str}</div>
            <div>上次更新：--  |  自动刷新：--</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ============================================================
# SIDEBAR NAV
# ============================================================
with st.sidebar:
    st.markdown(
        '<div class="sidebar-logo">'
        '<div>🚄</div>'
        '<div>崩铁看板</div>'
        "</div>",
        unsafe_allow_html=True,
    )

    # ── 导航分隔 ──
    st.markdown(
        '<div style="color:#666;font-size:0.75rem;padding:0.5rem 1rem 0.2rem 1rem;">导航</div>',
        unsafe_allow_html=True,
    )

    # ── 层级导航渲染 ──
    _active_page = st.session_state.page

    def _is_child_of(group: dict) -> bool:
        return any(c["key"] == _active_page for c in group.get("children", []))

    for item in NAV_STRUCTURE:
        if item["type"] == "page":
            # ── 单页 ──
            active = _active_page == item["key"]
            if st.button(item["label"], key=f"nav_{item['key']}",
                         use_container_width=True):
                st.session_state.page = item["key"]
                # 切换页面时清理旧页面的缓存数据，防止 session state 膨胀
                _cleanup_keys = ["prediction_result", "optimization_result", "insight_report",
                                 "creator_matches", "creator_goal", "creator_tier_filter",
                                 "db_sort", "db_filter", "db_page"]
                for k in _cleanup_keys:
                    st.session_state.pop(k, None)
                st.rerun()
            if active:
                st.markdown(
                    f'<style>div[data-testid="stSidebar"] button[key="nav_{item["key"]}"]'
                    f'{{ background: rgba(123,45,142,0.2) !important; color: #FFF !important; font-weight: 600 !important; }}</style>',
                    unsafe_allow_html=True,
                )

        elif item["type"] == "group":
            # ── 分组 ──
            group_key = f"_grp_{item['label'].strip()}"
            active_child = _is_child_of(item)

            # 如果有子页面激活，自动展开
            if active_child:
                st.session_state.setdefault(group_key, True)
            else:
                st.session_state.setdefault(group_key, False)

            expanded = st.session_state[group_key]
            arrow = "▶" if not expanded else "▾"

            # 分组标题
            if st.button(
                f"{arrow}  {item['label']}",
                key=f"hdr_{group_key}",
                use_container_width=True,
            ):
                st.session_state[group_key] = not expanded
                st.rerun()

            # 子项
            if expanded:
                st.markdown('<div class="nav-sub-items">', unsafe_allow_html=True)
                for child in item["children"]:
                    c_active = _active_page == child["key"]
                    if st.button(
                        child["label"],
                        key=f"nav_{child['key']}",
                        use_container_width=True,
                    ):
                        st.session_state.page = child["key"]
                        # 切换页面时清理旧页面的缓存数据
                        _cleanup_keys = ["prediction_result", "optimization_result", "insight_report",
                                         "creator_matches", "creator_goal", "creator_tier_filter",
                                         "db_sort", "db_filter", "db_page"]
                        for k in _cleanup_keys:
                            st.session_state.pop(k, None)
                        st.rerun()
                    if c_active:
                        st.markdown(
                            f'<style>div[data-testid="stSidebar"] button[key="nav_{child["key"]}"]'
                            f'{{ background: rgba(123,45,142,0.2) !important; color: #FFF !important; font-weight: 600 !important; }}</style>',
                            unsafe_allow_html=True,
                        )
                st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("---")
    st.markdown(
        '<div style="color:#444;font-size:0.7rem;text-align:center;padding:0.5rem;">'
        "Phase 4.1 · 线框图审核版"
        "</div>",
        unsafe_allow_html=True,
    )

# ============================================================
# PAGE ROUTING
# ============================================================
page = st.session_state.page

if page == "overview":
    # ── 数据总览 ──
    st.markdown('<div class="section-title">🏠 数据总览</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">崩铁B站生态关键指标一览 · 数据每日更新</div>',
        unsafe_allow_html=True,
    )

    stats = get_overview_stats()
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric("追踪UP主", str(stats["total_owners"]))
    with k2:
        st.metric("累计视频", str(stats["total_videos"]))
    with k3:
        st.metric("总播放量", get_total_views_str(stats["total_views"]))
    with k4:
        st.metric("平均互动率", f'{stats["avg_engagement"]}%')

    # ── 数据质量指示器（Phase 3） ──
    health = get_data_health()
    h1, h2, h3, h4 = st.columns(4)
    with h1:
        st.metric("📅 数据覆盖", f'{health["coverage_days"]} 天')
    with h2:
        status_icon = {"healthy": "🟢", "warning": "🟡", "stale": "🔴"}
        status_label = {"healthy": "正常", "warning": "延迟", "stale": "异常"}
        st.metric("📡 采集状态",
                  f'{status_icon.get(health["health"], "⚪")} {status_label.get(health["health"], "未知")}')
    with h3:
        hs = health["hours_since_update"]
        if hs < 1:
            freshness = "刚刚更新"
        elif hs < 24:
            freshness = f"{hs:.0f} 小时前"
        else:
            freshness = f"{hs/24:.1f} 天前"
        st.metric("🕐 最后更新", freshness)
    with h4:
        act_icon = "✅" if health["has_today_activity"] else "⏸️"
        act_label = "今日活跃" if health["has_today_activity"] else "今日无采集"
        st.metric("📊 日采集活动", act_label)

    # ── 双栏：播放量趋势 + 情感趋势（含异常标注） ──
    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="card-title">📈 播放量趋势（近30日）</div>', unsafe_allow_html=True)
        vt = get_view_trend(30)
        if vt and any(v["views"] > 0 for v in vt):
            from src.analysis.time_series import detect_anomalies
            vt_anomaly = detect_anomalies(vt, value_key="views")
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=[v["date"] for v in vt_anomaly],
                y=[v["views"] for v in vt_anomaly],
                fill="tozeroy",
                name="播放量",
                line=dict(color="#00D4FF", width=2),
                fillcolor="rgba(0,212,255,0.1)",
            ))
            # 异常点标注
            anomaly_points = [v for v in vt_anomaly if v.get("anomaly")]
            if anomaly_points:
                colors_ano = ["#FF4444" if v["anomaly_direction"] == "down" else "#00FF88"
                              for v in anomaly_points]
                fig.add_trace(go.Scatter(
                    x=[v["date"] for v in anomaly_points],
                    y=[v["views"] for v in anomaly_points],
                    mode="markers",
                    name="异常",
                    marker=dict(size=10, color=colors_ano, symbol="diamond",
                                line=dict(width=1, color="white")),
                    hovertemplate="<b>异常</b><br>实际: %{y}<br>期望: %{customdata[0]:,}<br>标准差: %{customdata[1]:.0f}<extra></extra>",
                    customdata=[[v.get("expected", 0), v.get("std", 0)] for v in anomaly_points],
                ))
            fig.update_layout(
                template="plotly_dark", height=250,
                margin=dict(l=0, r=0, t=10, b=30),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=11),
                xaxis=dict(showgrid=False),
                yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                hovermode="x unified",
                legend=dict(orientation="h", y=1.1, x=0),
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown(
                '<div class="chart-placeholder">💡 暂无播放量数据 · 开启每日采集后自动填充</div>',
                unsafe_allow_html=True,
            )
    with c2:
        st.markdown('<div class="card-title">💬 情感评分趋势（近30日）</div>', unsafe_allow_html=True)
        st_data = get_sentiment_trend(30)
        if st_data and any(s["avg_score"] is not None for s in st_data):
            from src.analysis.time_series import detect_sentiment_anomalies
            st_anomaly = detect_sentiment_anomalies(st_data, value_key="avg_score")
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=[s["date"] for s in st_anomaly],
                y=[s["avg_score"] for s in st_anomaly],
                fill="tozeroy",
                name="平均情感分",
                line=dict(color="#F5C518", width=2),
                fillcolor="rgba(245,197,24,0.1)",
            ))
            # 异常点标注
            a_points = [s for s in st_anomaly if s.get("anomaly") and s["avg_score"] is not None]
            if a_points:
                colors_ano = ["#FF4444" if s["anomaly_direction"] == "down" else "#00FF88"
                              for s in a_points]
                fig.add_trace(go.Scatter(
                    x=[s["date"] for s in a_points],
                    y=[s["avg_score"] for s in a_points],
                    mode="markers",
                    name="异常",
                    marker=dict(size=10, color=colors_ano, symbol="diamond",
                                line=dict(width=1, color="white")),
                    hovertemplate="<b>异常</b><br>实际: %{y:.3f}<br>期望: %{customdata[0]:.3f}<extra></extra>",
                    customdata=[[s.get("expected", 0)] for s in a_points],
                ))
            fig.add_hline(y=0.6, line_dash="dash", line_color="#00CC66", opacity=0.5)
            fig.add_hline(y=0.4, line_dash="dash", line_color="#FF4444", opacity=0.5)
            fig.update_layout(
                template="plotly_dark", height=250,
                margin=dict(l=0, r=0, t=10, b=30),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=11),
                xaxis=dict(showgrid=False),
                yaxis=dict(range=[0, 1], showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                hovermode="x unified",
                legend=dict(orientation="h", y=1.1, x=0),
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown(
                '<div class="chart-placeholder">💡 暂无情感数据 · 评论采集分析后自动填充</div>',
                unsafe_allow_html=True,
            )

    # ── 双栏：分类分布 + UP主活跃排行 ──
    c3, c4 = st.columns(2)
    with c3:
        st.markdown('<div class="card-title">📊 内容分类分布（近7日）</div>', unsafe_allow_html=True)
        cat_trend = get_category_trend(7)
        if cat_trend["series"] and cat_trend["dates"]:
            fig_cat = go.Figure()
            cat_colors = ["#00D4FF", "#F5C518", "#AA66FF", "#00CC66",
                          "#FF8800", "#FF4444", "#FF69B4", "#7B2D8E",
                          "#00BFFF", "#32CD32"]
            for i, cat in enumerate(cat_trend["categories"]):
                fig_cat.add_trace(go.Scatter(
                    x=cat_trend["dates"],
                    y=cat_trend["series"][cat],
                    mode="lines",
                    stackgroup="one",
                    name=cat,
                    line=dict(width=0.5, color=cat_colors[i % len(cat_colors)]),
                ))
            fig_cat.update_layout(
                template="plotly_dark", height=250,
                margin=dict(l=0, r=0, t=10, b=30),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(showgrid=False),
                yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)",
                           tickformat="d", nticks=10),
                hovermode="x unified",
                legend=dict(orientation="h", y=1.1, x=0, font=dict(size=9)),
            )
            st.plotly_chart(fig_cat, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown(
                '<div class="chart-placeholder chart-placeholder-sm">💡 暂无分类数据</div>',
                unsafe_allow_html=True,
            )
    with c4:
        st.markdown('<div class="card-title">🏆 UP主活跃排行</div>', unsafe_allow_html=True)
        # 从 creator_matrix 取 Top 10
        from src.dashboard.data_provider import get_creator_matrix
        matrix = get_creator_matrix()
        if matrix:
            sorted_m = sorted(matrix, key=lambda x: x["video_count"], reverse=True)[:10]
            names = [m["name"] for m in sorted_m][::-1]
            vcounts = [m["video_count"] for m in sorted_m][::-1]
            fig_up = go.Figure(data=[go.Bar(
                x=vcounts, y=names, orientation="h",
                marker=dict(
                    color=[min(200, max(50, int(m["engagement_rate"] * 20))) for m in sorted_m[::-1]],
                    colorscale="Purples",
                    showscale=False,
                ),
                text=[str(v) for v in vcounts],
                textposition="outside",
                hovertemplate="<b>%{y}</b><br>视频数: %{x}<br>互动率: %{customdata}%<extra></extra>",
                customdata=[[m["engagement_rate"]] for m in sorted_m[::-1]],
            )])
            fig_up.update_layout(
                template="plotly_dark", height=250,
                margin=dict(l=0, r=30, t=10, b=20),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888", size=10),
                xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)"),
                yaxis=dict(showgrid=False, autorange="reversed"),
            )
            st.plotly_chart(fig_up, use_container_width=True, config={"displayModeBar": False})
        else:
            st.markdown(
                '<div class="chart-placeholder chart-placeholder-sm">💡 暂无UP主数据</div>',
                unsafe_allow_html=True,
            )

    st.markdown(
        '<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        f"  数据源: 数据库 · {stats['total_videos']} 个视频 / {stats['total_owners']} 个UP主"
        "</div>",
        unsafe_allow_html=True,
    )

elif page == "hot_videos":
    hot_videos.render()

elif page == "sentiment":
    sentiment.render()

elif page == "creators":
    creator_matrix.render()
elif page == "owner_manage":
    owner_management.render()

elif page == "categories":
    version_pulse.render()

elif page == "control":
    task_control.render()
elif page == "insight_brief":
    insight_brief.render()
elif page == "creator_recommender":
    creator_recommender.render()
elif page == "prediction":
    prediction_dashboard.render()
elif page == "alert_center":
    alert_panel.render()
elif page == "database":
    database_view.render()
elif page == "chatbi":
    chatbi.render()

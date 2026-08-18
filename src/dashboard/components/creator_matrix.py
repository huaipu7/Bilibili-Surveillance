"""
UP主效能矩阵 — 数据绑定版
从数据库读取真实UP主及其视频统计数据。
"""
import streamlit as st
from src.dashboard.theme import COLORS
from src.dashboard.data_provider import get_creator_matrix, get_total_views_str

TIER_LABELS = {
    "high": ("🔴 高粉丝", "#FF4444"),
    "mid": ("🟡 中粉丝", "#F5C518"),
    "low": ("🟢 低粉丝", "#00FF88"),
    "viral": ("💥 爆品", "#00D4FF"),
}
TIER_ORDER = ["high", "mid", "low", "viral"]


def render():
    st.markdown('<div class="section-title">👤 UP主效能矩阵</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">基于数据库追踪池 · 效能评级综合粉丝数/互动率</div>',
        unsafe_allow_html=True,
    )

    matrix = get_creator_matrix()

    if not matrix:
        st.info("暂无UP主数据，请先初始化数据库。")
        return

    # KPI row
    total_followers = sum(m["follower_count"] for m in matrix)
    total_videos = sum(m["video_count"] for m in matrix)
    active = [m for m in matrix if m["video_count"] > 0]
    avg_er = round(
        sum(m["engagement_rate"] for m in active) / max(len(active), 1), 1
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric("追踪UP主", str(len(matrix)))
    with k2:
        st.metric("总粉丝数", get_total_views_str(total_followers))
    with k3:
        st.metric("累计视频", str(total_videos))
    with k4:
        st.metric("平均互动率", f"{avg_er}%")

    st.markdown("---")

    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.5rem;">📋 UP主效能详情</div>',
        unsafe_allow_html=True,
    )

    rows = ""
    for tier in TIER_ORDER:
        tier_owners = [m for m in matrix if m["tier"] == tier]
        if not tier_owners:
            continue
        label, color = TIER_LABELS.get(tier, ("其他", "#888"))
        for m in tier_owners:
            rows += (
                f"<tr>"
                f"<td style='color:{color}'>{label}</td>"
                f"<td>{m['name']}</td>"
                f"<td>{m['follower_count']:,}</td>"
                f"<td>{m['video_count']}</td>"
                f"<td>{get_total_views_str(m['avg_views'])}</td>"
                f"<td style='color:#00D4FF'>{m['engagement_rate']}%</td>"
                f"<td style='color:#F5C518;font-weight:600;'>{m['grade']}</td>"
                f"</tr>"
            )

    st.markdown(
        "<table class='data-table'>"
        "<tr><th>层级</th><th>UP主</th><th>粉丝数</th><th>视频数</th><th>平均播放</th><th>互动率</th><th>评级</th></tr>"
        + rows
        + "</table>",
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        "评级基准：高粉丝 S≥8% A≥5% | 中粉丝 A≥8% B+≥4% | 低粉丝 B+≥10% B≥5%"
        "</div>",
        unsafe_allow_html=True,
    )

"""
预警中心面板 — 展示5个维度的预警记录
"""
import streamlit as st
from src.dashboard.theme import COLORS
from src.database import repository as repo


SEVERITY_STYLES = {
    "critical": {"icon": "🔴", "color": "#FF4444", "bg": "rgba(255,68,68,0.08)"},
    "warning": {"icon": "🟡", "color": "#F5C518", "bg": "rgba(245,197,24,0.08)"},
    "info": {"icon": "🔵", "color": "#00D4FF", "bg": "rgba(0,212,255,0.05)"},
}

ALERT_TYPE_LABELS = {
    "keyword_trigger": "关键词触发",
    "view_spike": "播放量异常",
    "comment_surge": "评论激增",
    "fav_view_ratio": "收藏比异常",
    "follower_drop": "UP主掉粉",
}


def render():
    st.markdown('<div class="section-title">🚨 预警中心</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">数据采集后自动检测 · 5个维度 · 实时记录</div>',
        unsafe_allow_html=True,
    )

    # 筛选器
    c1, c2 = st.columns([2, 1])
    with c1:
        type_filter = st.selectbox(
            "筛选类型",
            options=["全部"] + list(ALERT_TYPE_LABELS.keys()),
            format_func=lambda x: "全部" if x == "全部" else ALERT_TYPE_LABELS.get(x, x),
            key="alert_type_filter",
        )
    with c2:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("📖 全部标记已读", use_container_width=True):
            for a in repo.list_alerts(limit=200):
                if not a["is_read"]:
                    repo.mark_alert_read(a["id"])
            st.rerun()

    # 获取预警数据
    alert_type = None if type_filter == "全部" else type_filter
    alerts = repo.list_alerts(limit=100, alert_type=alert_type)

    if not alerts:
        st.markdown(
            '<div style="color:#666;font-size:0.9rem;padding:2rem 0;text-align:center;">'
            "✅ 暂无预警记录</div>",
            unsafe_allow_html=True,
        )
        return

    # 渲染预警卡片
    for a in alerts:
        style = SEVERITY_STYLES.get(a["severity"], SEVERITY_STYLES["info"])
        type_label = ALERT_TYPE_LABELS.get(a["alert_type"], a["alert_type"])
        read_opacity = "0.5" if a["is_read"] else "1.0"

        card = f"""
        <div style="background:{style['bg']};border-left:3px solid {style['color']};
                    border-radius:8px;padding:0.7rem 1rem;margin-bottom:0.5rem;
                    opacity:{read_opacity};transition:opacity 0.2s;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <div>
                    <span style="font-size:0.8rem;color:{style['color']};font-weight:600;">
                        {style['icon']} {type_label}
                    </span>
                    <span style="font-size:0.75rem;color:#666;margin-left:0.5rem;">
                        {a['created_at']}
                    </span>
                </div>
                <div style="font-size:0.75rem;color:#888;">
                    {a['severity'].upper()}
                </div>
            </div>
            <div style="color:#E0E0E0;font-size:0.85rem;margin-top:0.3rem;">
                {a['message']}
            </div>
        </div>
        """

        # 已读按钮
        cols = st.columns([20, 1])
        with cols[0]:
            st.markdown(card, unsafe_allow_html=True)
        with cols[1]:
            if not a["is_read"]:
                if st.button("✅", key=f"read_{a['id']}", help="标记已读"):
                    repo.mark_alert_read(a["id"])
                    st.rerun()

    st.markdown(
        '<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.5rem;">'
        f"共 {len(alerts)} 条记录"
        "</div>",
        unsafe_allow_html=True,
    )

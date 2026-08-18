"""
UP主管理页面 — 浏览所有已发现UP主，开关追踪状态
"""
from itertools import groupby

import streamlit as st
from sqlalchemy import func
from src.dashboard.theme import COLORS
from src.database.models import get_session, Video
from src.database.repository import list_all_owners, set_up_owner_tracked, update_owner_follower
from src.crawler.bilibili_api import get_up_follower
from src.analysis.creator_profiler import build_creator_profile, save_profiles, load_profiles

TIER_LABELS = {
    "high": ("🔴 高粉丝", "#FF4444"),
    "mid": ("🟡 中粉丝", "#F5C518"),
    "low": ("🟢 低粉丝", "#00FF88"),
    "viral": ("💥 爆品", "#00D4FF"),
}


@st.cache_data(ttl=300)
def _get_video_counts() -> dict:
    """获取每个UP主的视频数 {mid: count}"""
    session = get_session()
    try:
        rows = session.query(Video.mid, func.count(Video.id)).group_by(Video.mid).all()
        return {mid: count for mid, count in rows}
    finally:
        session.close()


def _build_profile_for_owner(mid: int):
    """构建单个UP主的创作者画像并保存到画像文件，实现与创作者匹配的联动"""
    try:
        profile = build_creator_profile(mid)
        if profile:
            profiles = load_profiles()
            # 替换已存在的同mid画像或追加
            profiles = [p for p in profiles if p.mid != mid]
            profiles.append(profile)
            save_profiles(profiles)
    except Exception as e:
        from src.logger import setup_logger
        setup_logger("owner_management").warning(f"画像构建失败 mid={mid}: {e}")


def render():
    st.markdown('<div class="section-title">📋 UP主管理</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">管理所有已发现的UP主 · 开关追踪状态 · 刷新粉丝数</div>',
        unsafe_allow_html=True,
    )

    # 筛选栏
    col_f1, col_f2, col_f3, col_f4 = st.columns([1, 1, 1, 2])
    with col_f1:
        tier_filter = st.selectbox(
            "层级筛选", ["全部", "high", "mid", "low", "viral"],
            format_func=lambda x: {"全部": "全部", "high": "🔴 高粉丝",
                                    "mid": "🟡 中粉丝", "low": "🟢 低粉丝",
                                    "viral": "💥 爆品"}.get(x, x),
            key="owner_tier_filter",
        )
    with col_f2:
        tracking_filter = st.selectbox(
            "追踪状态", ["全部", "已追踪", "未追踪"],
            key="owner_tracking_filter",
        )
    with col_f3:
        search = st.text_input("🔍 搜索UP主", placeholder="输入名称...", key="owner_search")
    with col_f4:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("🔄 刷新所有粉丝数", use_container_width=True, type="primary"):
            with st.spinner("正在刷新粉丝数..."):
                owners = list_all_owners(tracked_only=True)
                updated = 0
                for o in owners:
                    follower = get_up_follower(o.mid)
                    if follower and follower != o.follower_count:
                        update_owner_follower(o.mid, follower)
                        updated += 1
                if updated:
                    st.toast(f"已更新 {updated} 个UP主的粉丝数")
                    st.rerun()
                else:
                    st.toast("所有粉丝数已是最新")

    # 获取数据
    tier = tier_filter if tier_filter != "全部" else None
    owners = list_all_owners(tier=tier)
    # 按层级优先排序（high→mid→low→viral），同层内按粉丝数降序
    tier_order = {"high": 0, "mid": 1, "low": 2, "viral": 3}
    owners.sort(key=lambda o: (tier_order.get(o.tier, 99), -o.follower_count))
    # 每个层级取粉丝数前 33 名 + 所有已追踪UP主（保证用户手动追踪的不会被隐藏）
    tracked_mids = {o.mid for o in owners if o.is_tracked}
    filtered = []
    for _tier_key, group in groupby(owners, key=lambda o: tier_order.get(o.tier, 99)):
        group_list = list(group)
        # 取前33名
        top33 = group_list[:33]
        # 补充该层中已追踪但不在前33的
        extra_tracked = [o for o in group_list[33:] if o.mid in tracked_mids]
        filtered.extend(top33 + extra_tracked)
    owners = filtered
    video_counts = _get_video_counts()

    # 客户端过滤
    if tracking_filter == "已追踪":
        owners = [o for o in owners if o.is_tracked]
    elif tracking_filter == "未追踪":
        owners = [o for o in owners if not o.is_tracked]
    if search:
        owners = [o for o in owners if search.lower() in o.name.lower()]

    # KPI
    tracked = [o for o in owners if o.is_tracked]
    total_followers = sum(o.follower_count for o in tracked)
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.metric("UP主总数", str(len(owners)))
    with k2:
        st.metric("追踪中", str(len(tracked)))
    with k3:
        st.metric("未追踪", str(len(owners) - len(tracked)))
    with k4:
        st.metric("追踪UP主总粉丝", f"{total_followers/10000:.0f}万" if total_followers >= 10000 else str(total_followers))

    st.markdown("---")

    if not owners:
        st.info("暂无UP主数据，请先采集B站数据。")
        return

    # ── 统一交互式列表 (Streamlit 原生按钮，支持操作) ──
    header_cols = st.columns([0.4, 1.8, 0.8, 1, 2, 1.2, 1.5])
    header_labels = ["#", "UP主", "层级", "粉丝数", "视频数", "状态", "操作"]
    for label, col in zip(header_labels, header_cols):
        col.markdown(
            f'<div style="color:#888;font-size:0.75rem;font-weight:600;padding:0.2rem 0;">{label}</div>',
            unsafe_allow_html=True,
        )

    for idx, o in enumerate(owners, 1):
        tier_label, tier_color = TIER_LABELS.get(o.tier, ("其他", "#888"))
        vcount = video_counts.get(o.mid, 0)
        follower_str = f"{o.follower_count:,}" if o.follower_count > 0 else "-"

        # 行背景色交替
        bg = "rgba(255,255,255,0.02)" if idx % 2 == 0 else "transparent"
        st.markdown(
            f'<div style="height:1px;background:rgba(255,255,255,0.04);margin:0;"></div>',
            unsafe_allow_html=True,
        )

        cols = st.columns([0.4, 1.8, 0.8, 1, 2, 1.2, 1.5])
        with cols[0]:
            st.markdown(
                f'<div style="color:#666;font-size:0.8rem;padding:0.25rem 0;">{idx}</div>',
                unsafe_allow_html=True,
            )
        with cols[1]:
            st.markdown(
                f'<div style="font-weight:500;color:#FFF;font-size:0.9rem;padding:0.25rem 0;">{o.name}</div>',
                unsafe_allow_html=True,
            )
        with cols[2]:
            st.markdown(
                f'<div style="color:{tier_color};font-size:0.8rem;padding:0.25rem 0;">{tier_label}</div>',
                unsafe_allow_html=True,
            )
        with cols[3]:
            st.markdown(
                f'<div style="color:#888;font-size:0.8rem;padding:0.25rem 0;">{follower_str}</div>',
                unsafe_allow_html=True,
            )
        with cols[4]:
            st.markdown(
                f'<div style="color:#888;font-size:0.8rem;padding:0.25rem 0;">'
                f'<span style="color:#00D4FF;">{vcount}</span> 个视频</div>',
                unsafe_allow_html=True,
            )
        with cols[5]:
            badge = "🟢 追踪中" if o.is_tracked else "⚪ 未追踪"
            badge_color = "#00FF88" if o.is_tracked else "#666"
            st.markdown(
                f'<div style="color:{badge_color};font-size:0.8rem;padding:0.25rem 0;">{badge}</div>',
                unsafe_allow_html=True,
            )
        with cols[6]:
            btn_label = "取消追踪" if o.is_tracked else "启用追踪"
            btn_type = "primary" if not o.is_tracked else "secondary"
            if st.button(btn_label, key=f"toggle_{o.mid}",
                         use_container_width=True, type=btn_type):
                new_state = not o.is_tracked
                if set_up_owner_tracked(o.mid, new_state):
                    # 联动：启用追踪时立即构建创作者画像
                    if new_state:
                        _build_profile_for_owner(o.mid)
                    st.toast(f"✅ 已{'启用' if new_state else '取消'}{o.name}的追踪")
                    st.rerun()
                else:
                    st.toast("操作失败，未找到该UP主")
        # 每行后加一个薄分隔线
        st.markdown(
            f'<div style="height:1px;background:rgba(255,255,255,0.04);margin:0;"></div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        '<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:1rem;">'
        f"每层级显示前33名 · 共{len(owners)}条记录 · 启用追踪后自动添加至UP主矩阵和创作者匹配"
        "</div>",
        unsafe_allow_html=True,
    )

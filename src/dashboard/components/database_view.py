"""
数据库数据浏览 — 分页展示所有视频原始数据 + 新鲜度可视化
"""
import datetime
import streamlit as st
from src.dashboard.data_provider import get_total_views_str
from src.database.repository import list_videos
from src.database.models import get_session, Video
from src.crawler.covers import get_cover_html
from sqlalchemy import func

PAGE_SIZE = 20


def _get_total_count(updated_within_hours: int = None) -> int:
    session = get_session()
    try:
        q = session.query(func.count(Video.id))
        if updated_within_hours is not None:
            cutoff = datetime.datetime.utcnow() - datetime.timedelta(hours=updated_within_hours)
            q = q.filter(Video.updated_at >= cutoff)
        return q.scalar() or 0
    finally:
        session.close()


def _freshness_badge(updated_at: datetime.datetime) -> str:
    """根据 updated_at 返回带颜色徽标的 HTML"""
    if updated_at is None:
        return '<span style="color:#555;font-size:0.75rem;">未知</span>'

    now = datetime.datetime.utcnow()
    delta = now - updated_at
    hours = delta.total_seconds() / 3600

    if hours < 1:
        return '<span style="color:#FF4444;font-weight:600;">🔴 刚刚</span>'
    elif hours < 6:
        return '<span style="color:#FF7744;font-weight:500;">🟠 %d小时前</span>' % int(hours)
    elif hours < 24:
        return '<span style="color:#F5C518;font-weight:500;">🟡 今日</span>'
    elif hours < 72:
        return '<span style="color:#00D4FF;font-weight:500;">🔵 %d天前</span>' % int(hours / 24)
    elif hours < 168:
        return '<span style="color:#888;font-weight:400;">🟢 本周</span>'
    else:
        days = int(hours / 24)
        return '<span style="color:#555;font-weight:400;">⚪ %d天前</span>' % days


def render():
    st.markdown('<div class="section-title">🗄️ 数据库</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">浏览已采集的视频原始数据 · 新鲜度可视化 · 页面自动保留排序和筛选状态</div>',
        unsafe_allow_html=True,
    )

    # ── 筛选与排序控件 ──
    if "db_sort" not in st.session_state:
        st.session_state.db_sort = "updated_at"
    if "db_filter" not in st.session_state:
        st.session_state.db_filter = "all"
    if "db_page" not in st.session_state:
        st.session_state.db_page = 0

    filter_cols = st.columns([1, 1, 3])
    with filter_cols[0]:
        sort_key = st.selectbox(
            "排序方式",
            options=[("updated_at", "⏱ 更新时间"), ("pubdate", "📅 发布时间"), ("view_count", "👁 播放量")],
            format_func=lambda x: x[1],
            key="db_sort_sel",
        )
        if sort_key[0] != st.session_state.db_sort:
            st.session_state.db_sort = sort_key[0]
            st.session_state.db_page = 0
            st.rerun()

    with filter_cols[1]:
        filter_key = st.selectbox(
            "新鲜度筛选",
            options=[
                ("all", "全部"),
                (1, "最近1小时"),
                (6, "最近6小时"),
                (24, "最近24小时"),
                (72, "最近3天"),
                (168, "最近7天"),
            ],
            format_func=lambda x: x[1],
            key="db_filter_sel",
        )
        if filter_key[0] != st.session_state.db_filter:
            st.session_state.db_filter = filter_key[0]
            st.session_state.db_page = 0
            st.rerun()

    filter_hours = st.session_state.db_filter
    active_filter = filter_hours != "all"
    total = _get_total_count(updated_within_hours=filter_hours if active_filter else None)

    if total == 0:
        if active_filter:
            st.info(f"💡 当前筛选条件下无数据 · 试试扩大时间范围")
        else:
            st.info("💡 暂无视频数据，请先在 ⚙️ 任务控制 中点击「立即采集」开始收集。")
        return

    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

    # 概要统计
    session = get_session()
    try:
        stats = session.query(
            func.sum(Video.view_count),
            func.sum(Video.like_count),
            func.sum(Video.coin_count),
            func.sum(Video.favorite_count),
            func.sum(Video.danmaku_count),
            func.sum(Video.reply_count),
        ).first()
    finally:
        session.close()

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1:
        st.metric("🎬 视频总数", str(total))
    with k2:
        st.metric("📺 总播放", get_total_views_str(stats[0] or 0))
    with k3:
        st.metric("👍 总点赞", f"{(stats[1] or 0):,}")
    with k4:
        st.metric("🪙 总硬币", f"{(stats[2] or 0):,}")
    with k5:
        st.metric("⭐ 总收藏", f"{(stats[3] or 0):,}")
    with k6:
        st.metric("💬 总评论", f"{(stats[5] or 0):,}")

    st.markdown("---")

    # 分页导航
    nav_cols = st.columns([1, 2, 1, 1, 1])
    with nav_cols[0]:
        if st.button("◀ 上一页", disabled=st.session_state.db_page == 0,
                     use_container_width=True):
            st.session_state.db_page -= 1
            st.rerun()
    with nav_cols[1]:
        st.markdown(
            f'<div style="text-align:center;color:#B0B0B0;padding:0.3rem 0;">'
            f'第 {st.session_state.db_page + 1} 页 / 共 {total_pages} 页（共 {total} 条）'
            f'</div>',
            unsafe_allow_html=True,
        )
    with nav_cols[2]:
        page_input = st.number_input(
            "跳转", min_value=1, max_value=total_pages,
            value=st.session_state.db_page + 1,
            label_visibility="collapsed",
        )
        if page_input != st.session_state.db_page + 1:
            st.session_state.db_page = page_input - 1
            st.rerun()
    with nav_cols[3]:
        if st.button("下一页 ▶", disabled=st.session_state.db_page >= total_pages - 1,
                     use_container_width=True):
            st.session_state.db_page += 1
            st.rerun()

    # 读取当前页数据
    offset = st.session_state.db_page * PAGE_SIZE
    videos = list_videos(
        limit=PAGE_SIZE,
        offset=offset,
        order_by=st.session_state.db_sort,
        updated_within_hours=filter_hours if active_filter else None,
    )

    # 表格
    rows = ""
    for v in videos:
        pubdate_str = (
            datetime.datetime.fromtimestamp(v.pubdate).strftime("%Y-%m-%d %H:%M")
            if v.pubdate else "-"
        )
        pic_html = ""
        if v.pic_url:
            pic_html = get_cover_html(v.pic_url)

        title_short = v.title[:60] + ("..." if len(v.title) > 60 else "")
        badge = _freshness_badge(v.updated_at)
        updated_str = v.updated_at.strftime("%Y-%m-%d %H:%M") if v.updated_at else "-"
        created_str = v.created_at.strftime("%Y-%m-%d %H:%M") if v.created_at else "-"
        rows += (
            f"<tr>"
            f"<td>{pic_html}</td>"
            f"<td style='max-width:240px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;' title='{v.title}'>{title_short}</td>"
            f"<td>{v.author}</td>"
            f"<td style='color:#F5C518;'>{get_total_views_str(v.view_count)}</td>"
            f"<td style='color:#00D4FF;'>{v.like_count:,}</td>"
            f"<td>{v.coin_count:,}</td>"
            f"<td style='color:#FFD700;'>{v.favorite_count:,}</td>"
            f"<td>{v.danmaku_count:,}</td>"
            f"<td>{v.reply_count:,}</td>"
            f"<td style='color:#888;font-size:0.8rem;'>{pubdate_str}</td>"
            f"<td>{badge}</td>"
            f"<td style='color:#666;font-size:0.75rem;' title='入库: {created_str}'>{updated_str}</td>"
            f"</tr>"
        )

    st.markdown(
        f"<table class='data-table'>"
        f"<tr>"
        f"<th style='width:80px;'>封面</th><th>标题</th><th>UP主</th><th>播放</th><th>点赞</th><th>硬币</th><th>收藏</th><th>弹幕</th><th>评论</th>"
        f"<th>发布时间</th><th style='width:80px;'>新鲜度</th><th style='width:130px;'>更新时间</th>"
        f"</tr>"
        f"{rows}"
        f"</table>",
        unsafe_allow_html=True,
    )

    # 底部页码
    st.markdown(
        f'<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        f'第 {st.session_state.db_page + 1}/{total_pages} 页 · 每页 {PAGE_SIZE} 条'
        f'</div>',
        unsafe_allow_html=True,
    )

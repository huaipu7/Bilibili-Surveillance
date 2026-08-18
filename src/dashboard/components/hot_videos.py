"""
热门视频排行 — 数据绑定版
从数据库读取真实视频排行，按热度指数排序。
"""
import streamlit as st
from src.dashboard.data_provider import get_hot_videos, get_total_views_str
from src.crawler.covers import get_cover_html


def render():
    st.markdown('<div class="section-title">🔥 热门视频排行</div>', unsafe_allow_html=True)

    # 排行逻辑说明
    with st.expander("📊 排行逻辑说明", expanded=False):
        st.markdown("""
        **热度指数公式**（综合加权 + 时间衰减）：
        ```
        热度 = 播放×0.30 + 点赞×0.25 + 评论×0.15 + 弹幕×0.10 + 硬币×0.10 + 收藏×0.10
               × e^(-0.05 × 发布天数)
        ```
        - 📌 **播放量**权重最高（30%），反映视频触达广度
        - ❤️ **点赞**次之（25%），代表用户认可度
        - 💬 **评论+弹幕**（共25%），衡量互动深度
        - 🪙 **硬币+收藏**（共20%），体现内容收藏价值
        - ⏱ **时间衰减**：7天衰减≈30%，30天衰减≈78%，新视频有天然优势
        - 🏆 **互动率** = (点赞+评论+弹幕) / 播放量 × 100%
        - ⭐ **视频评分** = 点赞率/3%×35 + 收藏率/2%×35 + 硬币率/1%×30（满分100）
        """)

    st.markdown(
        '<div class="section-sub">按热度指数综合排序 · 播放/点赞/评论/弹幕/硬币/收藏加权含时间衰减</div>',
        unsafe_allow_html=True,
    )

    videos = get_hot_videos(limit=20)

    if not videos:
        st.info("暂无视频数据，请先在任务控制中开启每日数据采集。")
        return

    rows = ""
    for i, v in enumerate(videos[:20]):
        rank = i + 1
        if rank == 1:
            badge = '<span class="rank-badge rank-1">1</span>'
        elif rank == 2:
            badge = '<span class="rank-badge rank-2">2</span>'
        elif rank == 3:
            badge = '<span class="rank-badge rank-3">3</span>'
        else:
            badge = f'<span class="rank-badge rank-n">{rank}</span>'

        title_short = v["title"][:55] + ("..." if len(v["title"]) > 55 else "")
        views_str = get_total_views_str(v["view_count"])

        pic_html = ""
        if v.get("pic_url"):
            pic_html = get_cover_html(v["pic_url"])
        rows += (
            f"<tr>"
            f"<td style='text-align:center;'>{badge}</td>"
            f"<td>{pic_html}</td>"
            f"<td style='max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;' title='{v['title']}'>{title_short}</td>"
            f"<td>{v['author']}</td>"
            f"<td style='color:#F5C518;'>{views_str}</td>"
            f"<td style='color:#FF6B6B;font-weight:600;'>{v['heat_index']:,.0f}</td>"
            f"<td style='color:#00D4FF;'>{v['engagement_rate']}%</td>"
            f"<td style='color:#888;font-size:0.8rem;'>{v['video_score']}</td>"
            f"</tr>"
        )

    st.markdown(
        f"<table class='data-table'>"
        f"<tr><th style='width:36px;text-align:center;'>#</th><th style='width:90px;'>封面</th><th>标题</th><th>UP主</th><th>播放量</th><th style='color:#FF6B6B;'>🔥 热度指数</th><th>互动率</th><th>视频评分</th></tr>"
        f"{rows}"
        f"</table>",
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        f"来源：数据库 · 共 {len(videos)} 个视频参与排行"
        "</div>",
        unsafe_allow_html=True,
    )

"""
内容分类 / 版本脉搏 — 数据绑定版
从数据库读取视频并基于分类引擎进行实时分类。
"""
import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
from src.dashboard.theme import COLORS
from src.dashboard.data_provider import get_category_distribution, get_category_trend

CATEGORY_COLORS = {
    "官方动态": "#00FF88",
    "版本资讯": "#FF8844",
    "攻略解说": "#00D4FF",
    "二创同人": "#7B2D8E",
    "剧情分析": "#F5C518",
    "日常分享": "#FF8C42",
    "整活趣味": "#FF6B9D",
    "角色二创": "#AA66FF",
    "游戏音乐": "#32CD32",
    "其他": "#666",
}
CATEGORY_TAGS = {
    "官方动态": "前瞻/角色展示/PV",
    "版本资讯": "爆料/复刻/联动/Fate",
    "攻略解说": "配队/抽卡/养成/强度",
    "二创同人": "手书/MMD/同人/美图",
    "剧情分析": "剧情/解析/考据/彩蛋",
    "日常分享": "代肝/直播/Vlog/周边",
    "整活趣味": "搞笑/群聊/整活",
    "角色二创": "银狼/流萤/黄泉/砂金",
    "游戏音乐": "BGM/OST/HOYO-MiX",
    "其他": "杂项",
}


def render():
    st.markdown('<div class="section-title">📂 内容分类 · 版本脉搏</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">基于标题/描述关键词实时分类 · 崩铁内容生态分布</div>',
        unsafe_allow_html=True,
    )

    categories = get_category_distribution()

    if not categories:
        st.info("暂无视频数据，请先在任务控制中开启每日数据采集。")
        return

    c1, c2 = st.columns([1, 1.2])
    with c1:
        # 环形图
        labels = [c["category"] for c in categories]
        values = [c["count"] for c in categories]
        colors = [CATEGORY_COLORS.get(cat, "#666") for cat in labels]

        fig_pie = go.Figure(go.Pie(
            labels=labels,
            values=values,
            hole=0.55,
            marker=dict(colors=colors, line=dict(color="#1A1A2E", width=2)),
            textinfo="label+percent",
            textfont=dict(color="#FFF", size=12),
            hoverinfo="label+value+percent",
            hovertemplate="%{label}<br>%{value} 个视频 (%{percent})<extra></extra>",
        ))
        fig_pie.update_layout(
            template="plotly_dark",
            height=300,
            margin=dict(l=10, r=10, t=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            showlegend=False,
        )
        st.plotly_chart(fig_pie, use_container_width=True, config={"displayModeBar": False})

    with c2:
        total = sum(c["count"] for c in categories)
        st.markdown(
            "<table class='data-table'>"
            "<tr><th>分类</th><th>视频数</th><th>占比</th><th>示例</th></tr>"
            + "".join(
                f"<tr>"
                f"<td style='color:{CATEGORY_COLORS.get(c['category'], '#888')};font-weight:500;'>{c['category']}</td>"
                f"<td>{c['count']}</td>"
                f"<td style='color:#F5C518;'>{c['pct']}%</td>"
                f"<td style='color:#888;font-size:0.75rem;max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;'>{'、'.join(c['samples'])}</td>"
                f"</tr>"
                for c in categories
            )
            + "</table>",
            unsafe_allow_html=True,
        )

    st.markdown("---")

    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.3rem;">📊 各分类视频发布趋势（近7日）</div>',
        unsafe_allow_html=True,
    )

    trend = get_category_trend(7)
    if trend["dates"] and trend["categories"]:
        fig_trend = go.Figure()
        for cat in trend["categories"]:
            color = CATEGORY_COLORS.get(cat, "#666")
            fig_trend.add_trace(go.Scatter(
                x=trend["dates"],
                y=trend["series"][cat],
                mode="lines+markers",
                name=cat,
                line=dict(color=color, width=2),
                marker=dict(size=6),
                connectgaps=False,
            ))
        fig_trend.update_layout(
            template="plotly_dark",
            height=280,
            margin=dict(l=0, r=0, t=10, b=30),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#888", size=11),
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="right",
                x=1,
                font=dict(color="#B0B0B0", size=11),
            ),
            xaxis=dict(showgrid=False),
            yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)", dtick=1),
            hovermode="x unified",
        )
        st.plotly_chart(fig_trend, use_container_width=True, config={"displayModeBar": False})
    else:
        st.markdown(
            '<div class="chart-placeholder chart-placeholder-sm">近7日暂无发布数据</div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        '<div style="text-align:right;font-size:0.75rem;color:#666;margin-top:0.3rem;">'
        f"来源：数据库 · {total} 个视频参与分类"
        "</div>",
        unsafe_allow_html=True,
    )

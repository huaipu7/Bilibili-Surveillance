"""
看板主题配置
崩铁主题色：#7B2D8E 星穹紫 / #F5C518 金 / #00D4FF 星轨蓝
"""

COLORS = {
    "primary": "#7B2D8E",
    "primary_light": "#9B4DBA",
    "primary_dark": "#5B1D6E",
    "gold": "#F5C518",
    "gold_light": "#FFD700",
    "accent": "#00D4FF",
    "bg": "#0A0A1A",
    "card_bg": "#1A1A2E",
    "card_border": "rgba(123, 45, 142, 0.25)",
    "text": "#FFFFFF",
    "text_secondary": "#B0B0B0",
    "text_muted": "#666680",
    "success": "#00FF88",
    "warning": "#F5C518",
    "danger": "#FF4444",
}

NAV_STRUCTURE = [
    {
        "type": "group",
        "label": "🏠  数据总览",
        "children": [
            {"key": "overview", "label": "核心指标"},
            {"key": "hot_videos", "label": "热门视频"},
            {"key": "categories", "label": "内容分类"},
        ],
    },
    {"type": "page", "key": "sentiment", "label": "💬  情感分析"},
    {
        "type": "group",
        "label": "👤  UP主中心",
        "children": [
            {"key": "creators", "label": "UP主矩阵"},
            {"key": "owner_manage", "label": "UP主管理"},
        ],
    },
    {
        "type": "group",
        "label": "🎯  AI智能分析",
        "children": [
            {"key": "creator_recommender", "label": "创作者匹配"},
            {"key": "prediction", "label": "爆款预测"},
            {"key": "insight_brief", "label": "营销洞察"},
            {"key": "chatbi", "label": "💡 对话分析"},
        ],
    },
    {
        "type": "group",
        "label": "⚙️  系统管理",
        "children": [
            {"key": "control", "label": "任务控制"},
            {"key": "alert_center", "label": "预警中心"},
            {"key": "database", "label": "数据库"},
        ],
    },
]

# 保持向后兼容 — 从 NAV_STRUCTURE 推出 flat NAV_ITEMS
NAV_ITEMS = {}
for item in NAV_STRUCTURE:
    if item["type"] == "page":
        NAV_ITEMS[item["key"]] = item["label"]
    else:
        for child in item["children"]:
            NAV_ITEMS[child["key"]] = child["label"]

CSS = """
<style>
    /* ── 全局 ── */
    .stApp {
        background: #0A0A1A;
        color: #E0E0E0;
    }
    /* 消灭顶部白条 */
    header[data-testid="stHeader"] { display: none; }
    div[data-testid="stToolbar"] { display: none; }
    div[data-testid="stDecoration"] { display: none; }
    #MainMenu { display: none; }
    section[data-testid="stAppViewBlockContainer"] {
        padding-top: 0 !important;
        padding-left: 1.5rem;
        padding-right: 1.5rem;
    }
    div.block-container { padding-top: 0 !important; }
    .main > div:first-child { padding-top: 0 !important; }

    /* ── Banner ── */
    .banner {
        background: linear-gradient(135deg, #7B2D8E 0%, #1A1A2E 55%, #0A0A1A 100%);
        padding: 1.2rem 2rem;
        border-bottom: 1px solid rgba(245, 197, 24, 0.12);
        margin-bottom: 1rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .banner-title {
        color: #FFF;
        font-size: 1.6rem;
        font-weight: 700;
        letter-spacing: 1px;
    }
    .banner-title span {
        color: #F5C518;
    }
    .banner-sub {
        color: #CCCCCC;
        font-size: 0.8rem;
        margin-top: 2px;
    }
    .banner-clock {
        color: #00D4FF;
        font-size: 0.95rem;
        font-family: monospace;
        text-align: right;
    }
    .banner-clock div:last-child {
        color: #AAAAAA;
        font-size: 0.75rem;
        margin-top: 2px;
    }

    /* ── 板块标题 ── */
    .section-title {
        color: #F5C518;
        font-size: 1.3rem;
        font-weight: 600;
        margin: 1.2rem 0 0.8rem 0;
        padding-bottom: 0.4rem;
        border-bottom: 2px solid rgba(245, 197, 24, 0.15);
    }
    .section-sub {
        color: #CCCCCC;
        font-size: 0.85rem;
        margin-top: -0.4rem;
        margin-bottom: 1rem;
    }

    /* ── 卡片 ── */
    .card {
        background: #1A1A2E;
        border-radius: 12px;
        border: 1px solid rgba(123, 45, 142, 0.2);
        padding: 1.2rem 1.5rem;
        margin-bottom: 1rem;
        transition: border-color 0.2s;
    }
    .card:hover {
        border-color: rgba(123, 45, 142, 0.5);
    }
    .card-title {
        color: #E0E0E0;
        font-size: 0.9rem;
        font-weight: 500;
        margin-bottom: 0.5rem;
    }
    .card-value {
        color: #F5C518;
        font-size: 1.8rem;
        font-weight: 700;
    }
    .card-label {
        color: #AAAAAA;
        font-size: 0.8rem;
    }

    /* ── 占位图框 ── */
    .chart-placeholder {
        background: rgba(26, 26, 46, 0.6);
        border: 1px dashed rgba(123, 45, 142, 0.3);
        border-radius: 10px;
        height: 280px;
        display: flex;
        align-items: center;
        justify-content: center;
        color: #999;
        font-size: 0.9rem;
        margin-bottom: 1rem;
    }
    .chart-placeholder-sm {
        height: 180px;
    }

    /* ── 表格 ── */
    .data-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.85rem;
    }
    .data-table th {
        color: #D0D0D0;
        text-align: left;
        padding: 0.6rem 0.8rem;
        border-bottom: 1px solid rgba(123, 45, 142, 0.2);
        font-weight: 500;
    }
    .data-table td {
        padding: 0.5rem 0.8rem;
        border-bottom: 1px solid rgba(255,255,255,0.04);
        color: #E8E8E8;
    }
    .data-table tr:hover td {
        background: rgba(123, 45, 142, 0.08);
    }
    .rank-badge {
        display: inline-block;
        width: 22px;
        height: 22px;
        line-height: 22px;
        text-align: center;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
    }
    .rank-1 { background: #F5C518; color: #000; }
    .rank-2 { background: #C0C0C0; color: #000; }
    .rank-3 { background: #CD7F32; color: #000; }
    .rank-n { background: rgba(255,255,255,0.08); color: #AAAAAA; }

    /* ── 切换开关占位 ── */
    .toggle-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 0.7rem 0;
        border-bottom: 1px solid rgba(255,255,255,0.04);
    }
    .toggle-row:last-child { border-bottom: none; }
    .toggle-label { color: #E0E0E0; font-size: 0.9rem; }
    .toggle-desc { color: #AAAAAA; font-size: 0.75rem; }
    .toggle-badge {
        display: inline-block;
        padding: 0.2rem 0.8rem;
        border-radius: 20px;
        font-size: 0.75rem;
        font-weight: 500;
    }
    .toggle-badge.on { background: rgba(0,255,136,0.15); color: #00FF88; }
    .toggle-badge.off { background: rgba(255,68,68,0.15); color: #FF4444; }

    /* ── Sidebar ── */
    section[data-testid="stSidebar"] {
        background: #12121E;
        border-right: 1px solid rgba(123, 45, 142, 0.15);
    }
    section[data-testid="stSidebar"] .stButton button {
        width: 100%;
        text-align: left;
        background: transparent;
        border: none;
        color: #BBBBBB;
        padding: 0.65rem 1rem;
        border-radius: 8px;
        font-size: 0.9rem;
        transition: all 0.15s;
    }
    section[data-testid="stSidebar"] .stButton button:hover {
        background: rgba(123, 45, 142, 0.15);
        color: #FFF;
    }
    section[data-testid="stSidebar"] .stButton button.active-page {
        background: rgba(123, 45, 142, 0.2) !important;
        color: #FFF !important;
        font-weight: 600 !important;
    }

    /* ── 二级导航分组标题（非按钮，纯文本） ── */
    .nav-group-header {
        display: flex;
        align-items: center;
        gap: 6px;
        padding: 0.55rem 1rem 0.55rem 1rem;
        color: #CCC;
        font-size: 0.85rem;
        font-weight: 600;
        cursor: pointer;
        border-radius: 8px;
        transition: all 0.15s;
        user-select: none;
    }
    .nav-group-header:hover {
        background: rgba(123, 45, 142, 0.12);
        color: #FFF;
    }
    .nav-group-header .arrow {
        color: #666;
        font-size: 0.65rem;
        transition: transform 0.2s;
        display: inline-block;
    }
    .nav-group-header .arrow.open {
        transform: rotate(90deg);
    }

    /* ── 二级导航子项容器 ── */
    .nav-sub-items {
        margin-left: 0.5rem;
        border-left: 1px solid rgba(123, 45, 142, 0.12);
        padding-left: 0.5rem;
    }

    section[data-testid="stSidebar"] .sidebar-logo {
        text-align: center;
        padding: 1.2rem 0.5rem;
        border-bottom: 1px solid rgba(123, 45, 142, 0.15);
        margin-bottom: 0.5rem;
    }
    section[data-testid="stSidebar"] .sidebar-logo div:first-child {
        font-size: 2rem;
    }
    section[data-testid="stSidebar"] .sidebar-logo div:last-child {
        color: #F5C518;
        font-size: 0.9rem;
        font-weight: 600;
        margin-top: 0.3rem;
    }

    /* ── Streamlit overrides ── */
    /* st.metric DOM:
       div[data-testid="stMetric"]          ← outer (height:100% from Streamlit)
         └── div (inner wrapper, no testid)
               ├── div[data-testid="stMetricLabel"]   ← label text
               ├── div[data-testid="stMetricValue"]   ← value text
               └── div → div[data-testid="stMetricDelta"]  ← delta
    */
    div[data-testid="stMetric"] {
        background: #1A1A2E !important;
        border: 1px solid rgba(123, 45, 142, 0.2) !important;
        border-radius: 10px !important;
        padding: 0.8rem 1.2rem !important;
        height: 115px !important;
        display: flex !important;
        flex-direction: column !important;
        justify-content: center !important;
        box-sizing: border-box !important;
    }
    div[data-testid="stMetricLabel"] {
        color: #D0D0D0 !important;
        font-size: 0.85rem !important;
        font-weight: 500 !important;
        padding-bottom: 0.2rem !important;
        line-height: 1.3 !important;
        opacity: 1 !important;
    }
    div[data-testid="stMetricLabel"] span {
        color: #D0D0D0 !important;
        font-size: 0.85rem !important;
        font-weight: 500 !important;
        opacity: 1 !important;
    }
    div[data-testid="stMetricValue"] {
        color: #F5C518 !important;
        font-size: 2rem !important;
        font-weight: 700 !important;
        line-height: 1.2 !important;
        white-space: nowrap !important;
    }
    div[data-testid="stMetricValue"] span {
        color: #F5C518 !important;
        font-size: inherit !important;
        font-weight: 700 !important;
    }
    div[data-testid="stMetric"] svg { fill: #F5C518; }
    /* 卡片内 delta 文字 */
    div[data-testid="stMetricDelta"] {
        color: #00FF88 !important;
        font-size: 0.8rem !important;
        line-height: 1.2 !important;
    }
    div[data-testid="column"] {
        gap: 0.8rem;
    }

    .stDataFrame { background: transparent; }
    .stDataFrame td { color: #E0E0E0; }

    /* ── Chat Input 暗色主题覆盖（全部层级 + 强制 inline style） ── */
    div[data-testid="stChatFloatingWrapper"],
    div[data-testid="stChatFloatingWrapper"] > div,
    div[data-testid="stChatFloatingWrapper"] > div > div,
    div[data-testid="stChatInput"],
    div[data-testid="stChatInput"] > div,
    div[data-testid="stChatInput"] > div > div {
        background-color: #1A1A2E !important;
        background: #1A1A2E !important;
    }
    div[data-testid="stChatInput"] {
        border: 1px solid rgba(123, 45, 142, 0.25) !important;
        border-radius: 10px !important;
    }
    div[data-testid="stChatInput"] textarea {
        color: #E0E0E0 !important;
        background-color: #1A1A2E !important;
        caret-color: #F5C518 !important;
        border: none !important;
        box-shadow: none !important;
        outline: none !important;
    }
    div[data-testid="stChatInput"] textarea::placeholder {
        color: #666680 !important;
        opacity: 1 !important;
    }
    div[data-testid="stChatInput"] textarea:focus,
    div[data-testid="stChatInput"] textarea:active {
        background-color: #1A1A2E !important;
        border: none !important;
        box-shadow: none !important;
        outline: none !important;
    }

    /* scrollbar */
    ::-webkit-scrollbar { width: 6px; }
    ::-webkit-scrollbar-track { background: #0A0A1A; }
    ::-webkit-scrollbar-thumb { background: #333; border-radius: 3px; }
    ::-webkit-scrollbar-thumb:hover { background: #555; }
</style>
"""


def apply_theme():
    """Inject all dashboard CSS into Streamlit."""
    import streamlit as st
    st.markdown(CSS, unsafe_allow_html=True)

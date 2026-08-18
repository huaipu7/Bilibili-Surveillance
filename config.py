"""
全局配置模块
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ─── 路径配置 ───
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
REPORTS_DIR = BASE_DIR / "reports"
DB_PATH = DATA_DIR / "starrail.db"

for d in [DATA_DIR, LOGS_DIR, REPORTS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ─── B站爬虫配置 ───
BILIBILI = {
    "search_keywords": [
        "崩坏星穹铁道", "崩铁",
        "流萤", "黄泉", "砂金", "知更鸟", "周日哥", "飞霄", "乱破", "银狼",
        "崩铁3.0", "崩铁3.1", "崩铁3.2", "崩铁3.3", "崩铁3.4",
        "星穹铁道剧情", "崩铁攻略",
    ],
    "search_days_ago": 14,               # 搜索近N天视频（B站API实际不支持，保留为占位）
    "comment_pages": 3,                  # 每个视频采集多少页评论（每页20条，默认3页≈60条热评）
    "request_interval": (2, 5),           # 请求间隔范围（秒）
    "max_retries": 3,                     # 失败重试次数
    "timeout": 15,                        # 单次请求超时（秒）
    "base_url": "https://api.bilibili.com",
    "search_url": "https://api.bilibili.com/x/web-interface/search/type",
    "video_info_url": "https://api.bilibili.com/x/web-interface/view",
    "comment_url": "https://api.bilibili.com/x/v2/medialist/resource/comments",
    "user_agents": [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Edge/120.0.0.0",
    ],
}

# ─── 合规性声明 ───
# 本爬虫仅调用B站公开Web接口（api.bilibili.com），
# 不模拟登录、不使用任何需要企业资质的OAuth SDK、
# 不绕过反爬机制、严格遵守合理请求频率。
# 获取的数据仅限本项目内部学术研究与可视化展示使用。

# ─── UP主追踪配置 ───
CREATOR_TRACKING = {
    "high_follower_min": 1_000_000,       # 高粉丝阈值
    "mid_follower_min": 100_000,          # 中粉丝阈值
    "low_follower_max": 100_000,          # 低粉丝上限
    "top_n_per_tier": 5,                  # 每层追踪数量
    "viral_threshold": 5.0,              # 爆品判断：播放量/粉丝数 >= 此值
    "viral_top_n": 3,                     # 爆品追踪数量
}

# ─── 分析配置 ───
ANALYSIS = {
    "sentiment_positive_threshold": 0.6,
    "sentiment_negative_threshold": 0.4,
    "wordcloud_max_words": 100,
    "wordcloud_width": 800,
    "wordcloud_height": 400,
    "stopwords": [
        "哈哈", "哈哈哈", "呵呵", "233", "666", "hhh", "确实",
        "真的", "这个", "那个", "什么", "怎么", "可以", "没有",
        "不是", "就是", "还是", "因为", "所以", "但是", "而且",
    ],
    "hot_words_top_k": 20,               # 热度图展示词数
}

# ─── 视频分类规则 ───
CLASSIFIER = {
    "official_up_name": "崩坏星穹铁道",
    "categories": {
        "官方动态": ["走近星穹", "前瞻", "特别节目", "角色展示", "角色演示",
                      "角色PV", "千冶", "sp砂金", "sp知更鸟",
                      "实机演示", "技能展示", "Boss战", "新boss",
                      "千星纪游", "流光定影", "浮光映影", "星旅一瞬",
                      "银河抛瓦", "官方", "EP", "OP", "动画短片",
                      "《崩坏：星穹铁道》", "明信片套组", "与你同行的回忆"],
        "版本资讯": ["爆料", "内鬼", "复刻", "联动", "卡池",
                      "Fate", "Saber", "远坂凛", "新版本",
                      "测试服", "自选限定", "免费送", "黑暗森林",
                      "V3", "V4", "V5", "技能改动", "加强名单",
                      "新增", "延期", "立绘公开", "版本活动",
                      "即将结束", "新五星", "老角色加强", "V2",
                      "版本新增", "4.2", "4.3", "4.4", "4.5", "4.6",
                      "3.0", "3.1", "3.2", "3.3", "3.4", "3.5",
                      "3.6", "3.7", "3.8", "版本", "下版本"],
        "攻略解说": ["攻略", "抽卡", "配队", "养成", "强度", "阵容",
                      "教学", "指南", "机制", "命座", "实测", "实战",
                      "推荐", "评测", "对比", "测评", "培养",
                      "通关", "流派", "性价比", "满星", "平民",
                      "0命", "6命", "专武", "光锥", "遗器",
                      "毕业", "面板", "输出", "配速", "循环",
                      "新人入坑", "入坑", "新手", "开荒",
                      "主C", "辅助", "打伤害", "dps", "DPS",
                      "深渊", "虚构叙事", "混沌", "忘却", "末日",
                      "高配", "低配", "打榜", "核爆", "大数字"],
        "二创同人": ["手书", "翻唱", "MMD", "手绘", "同人", "二创",
                      "美图", "自制", "鬼畜", "原创", "漫画", "动画",
                      "oc", "仿妆", "AI模拟",
                      "小剧场", "AI绘画", "AI生成",
                      "MME",
                      "插画", "壁纸", "画师", "约稿",
                      "捏脸", "模型", "渲染", "绑骨",
                      "搓了个大的", "oc"],
        "剧情分析": ["剧情", "解析", "深度", "细节", "考据", "彩蛋",
                      "叙事", "主线", "隐藏", "分析", "杂谈",
                      "锐评", "盘点", "角色分析", "角色贬值",
                      "早期", "崩铁玩久", "种姓制度", "米哈游气笑",
                      "四视图", "战力党", "战力", "理论", "世界观",
                      "设定", "故事", "伏笔", "刀子", "刀与糖",
                      "猜想", "猜测", "预测", "前瞻分析",
                      "会对崩铁产生冲击", "比崩铁", "崩铁 vs"],
        "日常分享": ["代肝", "回放", "直播", "日常", "Vlog", "vlog",
                      "记录", "打卡", "签名", "开箱", "周边",
                      "cos", "Cos", "COS", "漫展", "谷子", "吧唧"],
        "整活趣味": ["笑死", "搞笑", "沙雕", "群聊", "离谱", "整活",
                      "入狱照", "哭了", "难绷", "无语", "沉默了",
                      "恶作剧", "纯享", "沉浸式", "ASMR",
                      "不对劲", "愣住", "护食", "福利", "但是",
                      "打至跪地", "拿下了", "小姨", "干得出来",
                      "何时来的", "果体", "令人忍俊不禁",
                      "蚌埠住了", "绷不住", "绷", "笑不活了",
                      "发癫", "发病", "魔性", "上头",
                      "免费十抽", "抽出来了", "连金", "双金",
                      "欧皇", "非酋", "吸欧", "吸吸", "吸一口"],
        "角色二创": ["银狼", "流萤", "黄泉", "砂金", "知更鸟", "星期日",
                      "飞霄", "乱破", "灵砂", "云璃", "椒丘",
                      "貊泽", "呼雷", "三月七", "丹恒", "景元",
                      "符玄", "镜流", "刃", "卡芙卡", "希儿",
                      "布洛妮娅", "姬子", "克拉拉", "罗刹", "白露",
                      "彦卿", "素裳", "虎克", "娜塔莎", "希露瓦",
                      "桑博", "佩拉", "卢卡", "青雀", "停云",
                      "驭空", "艾丝妲", "阿兰", "黑塔", "螺丝咕姆",
                      "阮梅", "真理医生", "雪衣", "寒鸦", "米沙",
                      "花火", "黑天鹅", "加拉赫", "波提欧",
                      "翡翠", "萤", "萨姆", "昔涟", "爱莉希雅",
                      "sp", "SP", "新角色", "角色"],
        "游戏音乐": ["音乐", "BGM", "OST", "HOYO-MiX", "战斗曲",
                      "主题曲", "配乐", "曲子", "歌曲", "纯音乐",
                      "交响", "乐谱", "翻弹", "演奏", "钢琴",
                      "Hi-Res", "音效"],
    },
}

# ─── AI 配置（方案一：AIGC爆款选题助手） ───
AI = {
    # LLM API 配置（兼容 OpenAI 协议，支持 DeepSeek / 通义千问 / GPT）
    "llm_api_key": os.environ.get("LLM_API_KEY", ""),                              # 从环境变量 LLM_API_KEY 读取（勿硬编码）
    "llm_base_url": "https://api.deepseek.com",  # API 端点
    "llm_model": "deepseek-v4-flash",                    # 模型名
    "llm_max_tokens": 2048,
    "llm_temperature": 0.8,

    # 话题挖掘配置
    "topic_min_docs": 5,                         # 最小聚类文档数
    "topic_max_clusters": 12,                    # 最大聚类数
    "topic_top_n_words": 8,                      # 每个话题展示的关键词数
    "topic_sentiment_topics": 6,                 # 选题生成时使用的话题数

    # 定时任务
    "topic_mining_interval_hours": 24,           # 话题挖掘间隔

    # 数据路径
    "topics_data_dir": "data/topics",
}

# ─── 定时任务配置 ───
SCHEDULER = {
    "daily_crawl_time": "02:00",
    "weekly_report_day": "sun",
    "weekly_report_time": "05:00",
    "competitor_sync_day": "sun",
    "competitor_sync_time": "04:00",
    "alert_negative_surge_threshold": 0.20,  # 负面占比激增阈值
    "alert_window_minutes": 60,              # 监控时间窗口
}

# ─── 竞品配置 ───
COMPETITORS = {
    "keywords": {
        "原神": "原神",
        "绝区零": "绝区零",
        "鸣潮": "鸣潮",
    }
}

# ─── AI 配置（方案二：AI营销洞察简报） ───
INSIGHT = {
    "analysis_window_days": 7,          # 分析窗口（近N天）
    "llm_temperature": 0.3,             # 分析用温度（低=一致性高）
    "llm_max_tokens": 4096,             # 分析用 max_tokens

    # 规则回退阈值
    "fallback_sentiment_low": 0.4,      # 情感低于此值→负面警告
    "fallback_engagement_high": 8.0,    # 互动率高于此值→高互动发现
    "fallback_hotword_change": 0.3,     # 热词变化率高于此值→趋势提示

    # 数据路径
    "insight_data_dir": "data/insights",
}

# ─── AI 配置（方案三：创作者生态智能匹配引擎） ───
CREATOR_MATCHING = {
    "profiles_data_dir": "data/profiles",
    "top_n_default": 10,
    "weights_default": {
        "category": 0.35,
        "archetype": 0.20,
        "engagement": 0.25,
        "tier": 0.20,
    },
}

# ─── 方面级情感分析配置（Phase 3） ───
ASPECT_SENTIMENT = {
    "analysis_window_days": 30,
    "max_comments": 5000,
    "aspects": ["character", "story", "combat", "gacha", "art", "operation"],
}

# ─── 评论意图/情绪分类配置（Phase 3） ───
COMMENT_CLASSIFIER = {
    "analysis_window_days": 30,
    "max_comments": 5000,
}

# ─── 时序异常检测配置（Phase 3） ───
TIME_SERIES = {
    "anomaly_window": 7,
    "anomaly_sigma": 2.0,
}

# ─── AI 配置（方案四：爆款潜力预测与分发优化引擎） ───
PREDICTION = {
    "model_data_dir": "data/models",
    "analysis_days": 7,
    "top_n_default": 20,
    "min_train_samples": 50,
    "retrain_interval_hours": 168,  # 每周自动重训练
    "heuristic_weights": {
        "engagement": 0.30,
        "up_history": 0.25,
        "category_hotness": 0.15,
        "title_quality": 0.10,
        "timing": 0.10,
        "sentiment": 0.10,
    },
}

# ─── 内容趋势分析配置 ───
TREND_ANALYSIS = {
    "analysis_window_days": 30,
    "growth_comparison_days": 60,
    "min_frequency": 2,
    "combination_bonus": 1.2,
    "top_n_themes": 20,
    "top_n_combinations": 10,
}

# ─── 看板配置 ───
DASHBOARD = {
    "title": "崩铁·B站营销数据看板",
    "page_icon": "🚄",
    "layout": "wide",
    "theme_color_primary": "#7B2D8E",
    "theme_color_gold": "#F5C518",
    "theme_color_accent": "#00D4FF",
    "theme_color_bg": "#0A0A1A",
    "theme_color_card_bg": "#1A1A2E",
    "sidebar_state": "expanded",
}

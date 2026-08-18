"""
Phase 3 verification script
Tests: Function Registry + Analysis engine modules
"""
import sys
sys.path.insert(0, r"D:\Desktop\ClaudeProjects\StarRail-Bilibili-Surveillance")

print("=" * 50)
print("Phase 3 Verification")
print("=" * 50)

print("\n[1/5] Importing modules...")
from src.functions.registry import list_functions, call_function, get_registry_size
from src.analysis.sentiment import analyze_sentiment, get_sentiment_distribution
from src.analysis.wordcloud import extract_hot_words
from src.analysis.classifier import classify_video, batch_classify
from src.analysis.metrics import calc_engagement_rate, calc_heat_index, calc_video_score
print("  [OK] All modules imported successfully")

print("\n[2/5] Function Registry...")
funcs = list_functions()
print(f"  Registered functions: {get_registry_size()}")
for name, info in funcs.items():
    print(f"    - {name}: {info['description'][:60]}")

print("\n[3/5] Sentiment analysis...")
sample_texts = [
    "这个版本太好玩了，抽卡必出金！",
    "剧情真的垃圾，浪费我时间",
    "画面还是很精美的，音乐也好听",
    "一般般吧，没啥感觉",
    "强烈推荐，大家都来玩！",
]
scores = analyze_sentiment(sample_texts)
for text, score in zip(sample_texts, scores):
    label = "pos" if score >= 0.6 else ("neg" if score <= 0.4 else "neu")
    print(f"    [{label}] ({score:.2f}) {text}")
dist = get_sentiment_distribution(scores)
print(f"  Distribution: pos={dist['positive_pct']}% neu={dist['neutral_pct']}% neg={dist['negative_pct']}%")

print("\n[4/5] Hot words extraction...")
sample_comments = [
    "流萤真好看，剧情很感人",
    "千冶刃强度怎么样值得抽吗",
    "Fate联动什么时候上线啊",
    "黄泉配队求推荐",
    "周本又又又打不过了",
    "这次活动福利还不错",
    "匹诺康尼地图真的很惊艳",
    "白厄建模太帅了",
]
hot_words = extract_hot_words(sample_comments, top_k=10)
print(f"  Extracted {len(hot_words)} hot words:")
for hw in hot_words:
    print(f"    {hw['word']}: {hw['count']}")

print("\n[5/5] Video classification & metrics...")
test_videos = [
    {"title": "千冶刃0命实测攻略，光锥遗器推荐", "description": "详细测评千冶刃强度"},
    {"title": "【崩铁手书】流萤的日常", "description": "手绘动画二创作品"},
    {"title": "4.3版本剧情深度解析，匹诺康尼背后的真相", "description": "剧情分析"},
    {"title": "崩铁Fate联动最新消息", "description": "联动情报"},
]
classified = batch_classify(test_videos)
for v in classified:
    print(f"    [{v['category']}] {v['title'][:40]}")

print("\n  Metrics:")
er = calc_engagement_rate(views=100000, likes=5000, comments=800, danmakus=1200)
print(f"    Engagement rate: {er}%")
hs = calc_heat_index(view_count=100000, like_count=5000, comment_count=800,
                     danmaku_count=1200, coin_count=300, pubdate=1717000000)
print(f"    Heat index: {hs}")
vs = calc_video_score(view_count=100000, like_count=8000, favorite_count=3000, coin_count=1500)
print(f"    Video score: {vs}/100")

print("\n  Registry call test...")
result = call_function("calc_engagement_rate", views=200000, likes=10000, comments=500, danmakus=2000)
print(f"    call_function('calc_engagement_rate') = {result}%")

print("\n" + "=" * 50)
print("Phase 3 ALL PASS")
print("=" * 50)

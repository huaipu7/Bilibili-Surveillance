"""
APScheduler 可调用的任务作业函数
每个函数独立创建 session，无状态、可并发安全调用。
"""
import datetime

from src.logger import setup_logger
from src.crawler.scheduler import crawl_by_keywords, hot_tracking
from src.crawler.covers import download_cover
from src.crawler.bilibili_api import get_up_follower
from src.database.models import get_session, Comment
from src.database.repository import (
    upsert_video,
    upsert_discovered_owner,
    update_owner_follower,
    batch_upsert_comments,
    update_comment_sentiment,
)
from src.analysis.sentiment import analyze_sentiment


def daily_crawl():
    """作业①：每日数据采集 — 搜索关键词 → 获取详情 → 入库"""
    logger = setup_logger("job_crawl")
    logger.info("开始每日数据采集...")
    try:
        videos = crawl_by_keywords(pages=3)
        saved = 0
        for v in videos:
            result = upsert_video(
                bvid=v["bvid"], title=v["title"], author=v.get("author", ""),
                mid=v.get("mid", 0), view_count=v.get("view", 0),
                like_count=v.get("like", 0), coin_count=v.get("coin", 0),
                favorite_count=v.get("favorite", 0), danmaku_count=v.get("danmaku", 0),
                reply_count=v.get("reply", 0), description=v.get("description", ""),
                pic_url=v.get("pic", ""), pubdate=v.get("pubdate", 0),
                duration=v.get("duration", 0),
            )
            # 下载封面到本地
            if v.get("pic"):
                download_cover(v["pic"], v["bvid"])
            if v.get("mid"):
                upsert_discovered_owner(
                    mid=v["mid"], name=v.get("author", f"UP{v['mid']}"),
                    follower_count=v.get("follower", 0),
                )
                # B站视频详情接口不返回粉丝数，单独获取
                if v.get("follower", 0) == 0:
                    real_follower = get_up_follower(v["mid"])
                    if real_follower:
                        from src.database.repository import update_owner_follower
                        update_owner_follower(v["mid"], real_follower)
            # 保存评论到数据库
            if v.get("comments"):
                added = batch_upsert_comments(v["comments"])
                if added:
                    logger.info(f"  {v['bvid']}: 新增 {added} 条评论")
            saved += 1
        logger.info(f"采集完成: {saved} 个视频")

        # 自动触发情感分析
        logger.info("自动运行情感分析...")
        sentiment_scan()

        # 自动触发预警检测
        logger.info("自动运行预警检测...")
        from src.tasks.alert import run_all_checks
        run_all_checks()

        return {"status": "success", "detail": f"采集 {saved} 个视频 + 情感分析 + 预警检测"}
    except Exception as e:
        logger.error(f"采集失败: {e}")
        return {"status": "failed", "detail": str(e)}


def sentiment_scan():
    """作业②：评论情感分析 — 扫描未分析评论并打分"""
    logger = setup_logger("job_sentiment")
    logger.info("开始评论情感分析...")
    try:
        session = get_session()
        try:
            comments = (
                session.query(Comment)
                .filter(Comment.sentiment_score.is_(None))
                .limit(2000)
                .all()
            )
        finally:
            session.close()

        if not comments:
            logger.info("无待分析评论")
            return {"status": "success", "detail": "无待分析评论"}

        updated = 0
        for c in comments:
            results = analyze_sentiment([c.content])
            score = results[0] if results else None
            if score is not None:
                update_comment_sentiment(c.rpid, score)
                updated += 1

        logger.info(f"情感分析完成: {updated}/{len(comments)} 条")
        return {"status": "success", "detail": f"分析 {updated}/{len(comments)} 条"}
    except Exception as e:
        logger.error(f"情感分析失败: {e}")
        return {"status": "failed", "detail": str(e)}


def alert_check():
    """作业③：舆情预警监控 — 检查负面评论占比是否超过阈值"""
    logger = setup_logger("job_alert")
    try:
        from config import SCHEDULER

        threshold = SCHEDULER["alert_negative_surge_threshold"]
        window = SCHEDULER["alert_window_minutes"]
        cutoff = int(datetime.datetime.utcnow().timestamp()) - window * 60

        session = get_session()
        try:
            total = (
                session.query(Comment)
                .filter(Comment.pub_time >= cutoff)
                .count()
            )
            negative = (
                session.query(Comment)
                .filter(
                    Comment.pub_time >= cutoff,
                    Comment.sentiment_score.isnot(None),
                    Comment.sentiment_score < 0.4,
                )
                .count()
            )
        finally:
            session.close()

        ratio = negative / total if total > 0 else 0
        if ratio > threshold:
            logger.warning(
                f"负面评论占比 {ratio:.1%} 超过阈值 {threshold:.0%}"
            )
            return {
                "status": "warning",
                "detail": f"负面占比 {ratio:.1%}，请关注",
            }
        logger.info(f"舆情正常，负面占比 {ratio:.1%}")
        return {"status": "success", "detail": f"负面占比 {ratio:.1%}"}
    except Exception as e:
        logger.error(f"预警检查失败: {e}")
        return {"status": "failed", "detail": str(e)}


def weekly_report():
    """作业④：周报自动生成 — 汇总周数据输出 Markdown"""
    logger = setup_logger("job_report")
    logger.info("开始生成周报...")
    try:
        from src.reports.weekly_report import generate

        path = generate()
        logger.info(f"周报已生成: {path}")
        return {"status": "success", "detail": f"周报已生成"}
    except Exception as e:
        logger.error(f"周报生成失败: {e}")
        return {"status": "failed", "detail": str(e)}


def insight_report():
    """作业⑥：洞察简报 — 聚合多维数据 → LLM 分析 → 输出简报"""
    logger = setup_logger("job_insight")
    logger.info("开始生成洞察简报...")
    try:
        from src.analysis.insight_engine import MarketingInsight
        from src.reports.insight_report import save_report_md

        engine = MarketingInsight()
        report = engine.generate_insight_report()
        engine.save_report(report)
        md_path = save_report_md(report)
        logger.info(f"洞察简报已生成: {md_path}")
        return {"status": "success", "detail": f"简报已生成，来源: {report.source}"}
    except Exception as e:
        logger.error(f"洞察简报生成失败: {e}")
        return {"status": "failed", "detail": str(e)}


def topic_mining():
    """作业⑤：话题挖掘 — 评论聚类 + 持久化，供选题工坊使用"""
    logger = setup_logger("job_topic_mining")
    logger.info("开始话题挖掘...")
    try:
        from src.analysis.topic_modeling import extract_topics_from_comments, save_topics

        result = extract_topics_from_comments(days=7, max_comments=2000)
        if result.topics:
            save_topics(result)
            logger.info(f"话题挖掘完成: {result.n_clusters} 个话题, {result.total_comments} 条评论")
            return {"status": "success", "detail": f"{result.n_clusters} 个话题"}
        else:
            logger.info("话题挖掘: 评论数据不足")
            return {"status": "success", "detail": "评论数据不足"}
    except Exception as e:
        logger.error(f"话题挖掘失败: {e}")
        return {"status": "failed", "detail": str(e)}


def viral_prediction():
    """作业⑦：爆款潜力预测 — 重建特征 → 预测 → 持久化"""
    logger = setup_logger("job_prediction")
    logger.info("开始爆款潜力预测...")
    try:
        from src.prediction.predictor import ViralPredictor
        predictor = ViralPredictor()
        result = predictor.predict(days=7, top_n=30)

        # 持久化预测结果
        import json
        from pathlib import Path
        from config import PREDICTION

        model_dir = Path(__file__).parent.parent.parent / PREDICTION["model_data_dir"]
        model_dir.mkdir(parents=True, exist_ok=True)
        out_path = model_dir / "latest_prediction.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)

        # 尝试自动训练
        if predictor.model_mode == "heuristic":
            logger.info("尝试自动训练 LightGBM...")
            predictor.train()

        logger.info(f"爆款预测完成: {result.n_samples} 视频, 模式={result.model_mode}")
        return {"status": "success", "detail": f"{result.n_samples} 视频, 模式={result.model_mode}"}
    except Exception as e:
        logger.error(f"爆款预测失败: {e}")
        return {"status": "failed", "detail": str(e)}


def hot_tracking_job():
    """作业⑧：热门追踪 — 扫描B站热门榜单 → 过滤崩铁内容 → 入库"""
    logger = setup_logger("job_hot_tracking")
    logger.info("🔥 开始热门追踪...")
    try:
        videos = hot_tracking()
        saved = 0
        for v in videos:
            upsert_video(
                bvid=v["bvid"], title=v["title"], author=v.get("author", ""),
                mid=v.get("mid", 0), view_count=v.get("view", 0),
                like_count=v.get("like", 0), coin_count=v.get("coin", 0),
                favorite_count=v.get("favorite", 0), danmaku_count=v.get("danmaku", 0),
                reply_count=v.get("reply", 0), description=v.get("description", ""),
                pic_url=v.get("pic", ""), pubdate=v.get("pubdate", 0),
                duration=v.get("duration", 0),
            )
            if v.get("pic"):
                download_cover(v["pic"], v["bvid"])
            if v.get("mid"):
                upsert_discovered_owner(
                    mid=v["mid"], name=v.get("author", f"UP{v['mid']}"),
                    follower_count=v.get("follower", 0),
                )
                if v.get("follower", 0) == 0:
                    real_follower = get_up_follower(v["mid"])
                    if real_follower:
                        update_owner_follower(v["mid"], real_follower)
            if v.get("comments"):
                added = batch_upsert_comments(v["comments"])
                if added:
                    logger.info(f"  🔥{v['bvid']}: 新增 {added} 条评论")
            saved += 1

        logger.info(f"热门追踪完成: {saved} 个视频")
        if saved > 0:
            logger.info("自动运行情感分析...")
            sentiment_scan()

        return {"status": "success", "detail": f"热门追踪: {saved} 个崩铁视频"}
    except Exception as e:
        logger.error(f"热门追踪失败: {e}")
        return {"status": "failed", "detail": str(e)}

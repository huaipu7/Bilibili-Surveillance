"""
TaskManager — 自动化任务调度管理器
APScheduler 后台调度 + 数据库开关同步
"""
import datetime
import threading

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from src.logger import setup_logger
from src.database.repository import get_setting, set_setting
from src.tasks.jobs import daily_crawl, sentiment_scan, alert_check, weekly_report, topic_mining, insight_report, viral_prediction, hot_tracking_job

# ─── 任务注册表 ───
TASK_DEFS = {
    "task_daily_crawl": {
        "name": "每日数据采集",
        "fn": daily_crawl,
        "trigger": {"type": "cron", "hour": 2, "minute": 0},
    },
    "task_sentiment": {
        "name": "评论情感分析",
        "fn": sentiment_scan,
        "trigger": {"type": "interval", "hours": 6},
    },
    "task_alert": {
        "name": "舆情预警监控",
        "fn": alert_check,
        "trigger": {"type": "interval", "minutes": 60},
    },
    "task_weekly_report": {
        "name": "周报自动生成",
        "fn": weekly_report,
        "trigger": {"type": "cron", "day_of_week": "sun", "hour": 5, "minute": 0},
    },
    "task_topic_mining": {
        "name": "话题挖掘",
        "fn": topic_mining,
        "trigger": {"type": "interval", "hours": 24},
    },
    "task_insight_report": {
        "name": "洞察简报",
        "fn": insight_report,
        "trigger": {"type": "cron", "day_of_week": "mon,thu", "hour": 6, "minute": 0},
    },
    "task_prediction": {
        "name": "爆款预测",
        "fn": viral_prediction,
        "trigger": {"type": "interval", "hours": 12},
    },
    "task_hot_tracking": {
        "name": "热门追踪",
        "fn": hot_tracking_job,
        "trigger": {"type": "interval", "hours": 6},
    },
}


def _build_trigger(cfg: dict):
    """根据任务配置构建 APScheduler trigger"""
    t = cfg["trigger"]
    if t["type"] == "interval":
        kwargs = {k: t[k] for k in ("hours", "minutes", "seconds") if k in t}
        return IntervalTrigger(**kwargs)
    kwargs = {k: t[k] for k in ("hour", "minute", "day_of_week") if k in t}
    return CronTrigger(**kwargs, timezone="Asia/Shanghai")


class TaskManager:
    """任务管理器 — 单例使用"""

    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self.logger = setup_logger("task_manager")
        self.execution_logs: list[dict] = []
        self._started = False
        self._running_tasks: set[str] = set()

    def start(self):
        """启动调度器并同步DB开关状态"""
        if self._started:
            return
        self.scheduler.start()
        self._started = True
        self._sync_from_db()
        self.logger.info("TaskManager 已启动")

    def _sync_from_db(self):
        """读取DB中所有 on 状态的任务，注册定时器"""
        for key, cfg in TASK_DEFS.items():
            if get_setting(key, "off") == "on":
                self._register_job(key, cfg)

    def _register_job(self, key: str, cfg: dict):
        """注册定时任务（幂等）"""
        job_id = f"job_{key}"
        if self.scheduler.get_job(job_id):
            return
        self.scheduler.add_job(
            func=self._run_wrapper,
            trigger=_build_trigger(cfg),
            args=[key, cfg],
            id=job_id,
            replace_existing=True,
        )
        self.logger.info(f"定时任务已注册: {cfg['name']}")

    def _run_wrapper(self, key: str, cfg: dict):
        """包装作业执行，自动记录日志"""
        result = cfg["fn"]()
        log = {
            "task_key": key,
            "task_name": cfg["name"],
            "status": result.get("status", "unknown"),
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "detail": result.get("detail", ""),
        }
        self.execution_logs.insert(0, log)
        if len(self.execution_logs) > 200:
            self.execution_logs.pop()
        return result

    # ─── 外部 API ───

    def start_task(self, key: str) -> bool:
        """开启一个任务：更新DB + 注册定时器"""
        if key not in TASK_DEFS:
            return False
        set_setting(key, "on")
        self._register_job(key, TASK_DEFS[key])
        self.logger.info(f"任务已开启: {TASK_DEFS[key]['name']}")
        return True

    def stop_task(self, key: str) -> bool:
        """关闭一个任务：更新DB + 移除定时器"""
        job_id = f"job_{key}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
        set_setting(key, "off")
        name = TASK_DEFS.get(key, {}).get("name", key)
        self.logger.info(f"任务已关闭: {name}")
        return True

    def is_running(self, key: str) -> bool:
        return key in self._running_tasks

    def get_running_tasks(self) -> set[str]:
        return self._running_tasks.copy()

    def run_once(self, key: str):
        """立即执行一次（后台线程，不阻塞调用方）"""
        cfg = TASK_DEFS.get(key)
        if not cfg:
            self.logger.warning(f"未知任务 key: {key}")
            return
        if key in self._running_tasks:
            self.logger.info(f"任务已在运行: {cfg['name']}")
            return
        self._running_tasks.add(key)
        self.logger.info(f"手动触发（后台）: {cfg['name']}")
        t = threading.Thread(target=self._run_and_clear, args=[key, cfg], daemon=True)
        t.start()

    def _run_and_clear(self, key: str, cfg: dict):
        """执行任务，完成后标记清除"""
        try:
            self._run_wrapper(key, cfg)
        finally:
            self._running_tasks.discard(key)

    def get_logs(self, limit: int = 20) -> list[dict]:
        return self.execution_logs[:limit]

    def shutdown(self):
        if self._started:
            self.scheduler.shutdown(wait=False)
            self._started = False
            self.logger.info("TaskManager 已关闭")

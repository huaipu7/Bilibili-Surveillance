"""
User-Agent 轮换池
"""
import random
from config import BILIBILI


def random_ua() -> str:
    """返回一个随机 User-Agent"""
    return random.choice(BILIBILI["user_agents"])


def build_headers(referer: str = "https://www.bilibili.com") -> dict:
    """构建标准请求头"""
    return {
        "User-Agent": random_ua(),
        "Referer": referer,
        "Origin": "https://www.bilibili.com",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    }

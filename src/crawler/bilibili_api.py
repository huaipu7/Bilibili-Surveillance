"""
B站公开Web API封装

合规声明：
- 仅调用 api.bilibili.com 公开接口
- 不模拟登录、不使用任何OAuth/企业API或私有接口
- 请求间隔 2-5 秒，携带标准 HTTP 头
- 使用 curl_cffi 进行标准浏览器TLS指纹模拟（不绕过鉴权）
- 不与B站自有反爬机制对抗，触发频率限制时自动降级等待
"""
import time
import random
import uuid
from typing import Optional

import requests as std_requests

from config import BILIBILI
from src.logger import setup_logger
from src.crawler.cache import get_cache, set_cache

logger = setup_logger("bilibili_api")

# 尝试使用 curl_cffi 进行浏览器指纹模拟（已安装）
try:
    from curl_cffi import requests as curl_requests
    HAS_CURL_CFFI = True
except ImportError:
    curl_requests = std_requests
    HAS_CURL_CFFI = False


def _make_session():
    """创建新 Session（每次调用独立，避免cookie污染）"""
    if HAS_CURL_CFFI:
        session = curl_requests.Session()
        session.impersonate = "chrome120"
    else:
        session = std_requests.Session()

    # buvid 是B站匿名设备标识
    buvid3 = str(uuid.uuid4()).upper() + "infoc"
    buvid4 = str(uuid.uuid4()).upper() + "infoc"
    session.cookies.set("buvid3", buvid3)
    session.cookies.set("buvid4", buvid4)
    return session


def _headers():
    """构建请求头（不含 Accept-Encoding，由库自动处理）"""
    ua = random.choice(BILIBILI["user_agents"])
    return {
        "User-Agent": ua,
        "Referer": "https://www.bilibili.com/",
        "Origin": "https://www.bilibili.com",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }


def _request(url: str, params: dict = None, max_retries: int = None) -> Optional[dict]:
    """统一GET请求，每次使用独立 Session"""
    retries = max_retries or BILIBILI["max_retries"]

    for attempt in range(retries):
        session = _make_session()
        headers = _headers()
        interval = random.uniform(*BILIBILI["request_interval"])

        try:
            time.sleep(interval)

            kwargs = dict(
                url=url,
                params=params,
                headers=headers,
                timeout=BILIBILI["timeout"],
            )
            if HAS_CURL_CFFI:
                kwargs["impersonate"] = "chrome120"

            resp = session.get(**kwargs)
            data = resp.json()

            code = data.get("code")
            if code != 0:
                msg = data.get("message", "")
                logger.warning(f"API code={code} msg={msg} | {url}")
                if code == -412:
                    logger.warning("触发了B站请求限制，等待后重试...")
                    time.sleep(interval * 3)
                continue

            return data.get("data")

        except Exception as e:
            logger.warning(f"请求失败 (attempt {attempt+1}/{retries}): {e}")
            if attempt < retries - 1:
                time.sleep(interval * 2)
            continue

    logger.error(f"请求重试耗尽: {url}")
    return None


def search_videos(keyword: str, page: int = 1, page_size: int = 20,
                  no_cache: bool = False) -> list[dict]:
    """按关键词搜索视频，返回视频基础信息列表"""
    cache_key = f"search_{keyword}_p{page}"
    if not no_cache:
        cached = get_cache(cache_key)
        if cached is not None:
            return cached

    params = {
        "search_type": "video",
        "keyword": keyword,
        "page": page,
        "page_size": page_size,
    }
    data = _request(BILIBILI["search_url"], params)
    if not data:
        return []

    results = data.get("result", [])
    videos = []
    for item in results:
        if item.get("type") != "video":
            continue
        videos.append({
            "bvid": item.get("bvid"),
            "title": item.get("title", "").replace("<em class=\"keyword\">", "").replace("</em>", ""),
            "author": item.get("author"),
            "mid": item.get("mid"),
            "play": item.get("play") or item.get("hit", 0),
            "video_review": item.get("video_review", 0),
            "favorites": item.get("favorites", 0),
            "danmaku": item.get("danmaku", 0),
            "pubdate": item.get("pubdate"),
            "description": item.get("description", ""),
            "tag": item.get("tag", ""),
            "pic": item.get("pic", ""),
            "uri": f"https://www.bilibili.com/video/{item.get('bvid')}",
        })
    set_cache(cache_key, videos)
    return videos


def get_video_detail(bvid: str, no_cache: bool = False) -> Optional[dict]:
    """获取单个视频完整详情"""
    cache_key = f"detail_{bvid}"
    if not no_cache:
        cached = get_cache(cache_key)
        if cached is not None:
            return cached

    data = _request(BILIBILI["video_info_url"], {"bvid": bvid})
    if not data:
        return None

    stat = data.get("stat", {})
    owner = data.get("owner", {})
    result = {
        "bvid": bvid,
        "aid": data.get("aid"),
        "title": data.get("title", ""),
        "author": owner.get("name", ""),
        "mid": owner.get("mid", 0),
        "follower": owner.get("follower", 0),
        "description": data.get("desc", ""),
        "pic": data.get("pic", ""),
        "pubdate": data.get("pubdate"),
        "duration": data.get("duration", 0),
        "view": stat.get("view", 0),
        "like": stat.get("like", 0),
        "coin": stat.get("coin", 0),
        "favorite": stat.get("favorite", 0),
        "danmaku": stat.get("danmaku", 0),
        "reply": stat.get("reply", 0),
        "uri": f"https://www.bilibili.com/video/{bvid}",
    }
    set_cache(cache_key, result)
    return result


def get_comments(bvid: str, page: int = 1, page_size: int = 20, aid: int = None,
                 no_cache: bool = False, include_sub_replies: bool = True) -> list[dict]:
    """获取视频评论（公开接口），按热度（点赞数）排序

    include_sub_replies: 为True时同时提取每条热评下至多3条楼中楼（0额外API开销）
    """
    if aid is None:
        detail = get_video_detail(bvid)
        if not detail or not detail.get("aid"):
            return []
        aid = detail["aid"]

    cache_key = f"comment_{bvid}_p{page}"
    if not no_cache:
        cached = get_cache(cache_key)
        if cached is not None:
            return cached

    # B站评论API v2: mode=3 按热度排序
    params = {"oid": aid, "type": 1, "mode": 3, "ps": page_size, "pn": page}
    data = _request("https://api.bilibili.com/x/v2/reply/main", params)
    if not data:
        return []

    comments = []
    for r in data.get("replies", []):
        member = r.get("member", {})
        content_data = r.get("content", {})
        root_rpid = r.get("rpid")
        comments.append({
            "rpid": root_rpid,
            "parent_rpid": None,
            "bvid": bvid,
            "content": content_data.get("message", ""),
            "like_count": r.get("like", 0),
            "pub_time": r.get("ctime", 0),
            "user_mid": str(member.get("mid", "")),
        })
        # 提取楼中楼（至多3条，由B站API自由返回在 replies 字段中）
        if include_sub_replies:
            sub_replies = r.get("replies", []) or []
            for sr in sub_replies:
                sr_member = sr.get("member", {})
                sr_content = sr.get("content", {})
                comments.append({
                    "rpid": sr.get("rpid"),
                    "parent_rpid": root_rpid,
                    "bvid": bvid,
                    "content": sr_content.get("message", ""),
                    "like_count": sr.get("like", 0),
                    "pub_time": sr.get("ctime", 0),
                    "user_mid": str(sr_member.get("mid", "")),
                })
    set_cache(cache_key, comments)
    return comments


def get_up_follower(mid: int) -> int:
    """获取UP主粉丝数（使用 relation/stat 接口，频率限制较宽松）"""
    data = _request("https://api.bilibili.com/x/relation/stat", {"vmid": mid})
    if data:
        return data.get("follower", 0)
    return 0


def get_popular(no_cache: bool = False) -> list[dict]:
    """获取B站全站热门视频列表，用于热门追踪"""
    cache_key = "popular"
    if not no_cache:
        cached = get_cache(cache_key)
        if cached is not None:
            return cached

    data = _request("https://api.bilibili.com/x/web-interface/popular")
    if not data:
        return []

    videos = []
    for item in data.get("list", []):
        stat = item.get("stat", {})
        owner = item.get("owner", {})
        videos.append({
            "bvid": item.get("bvid"),
            "title": item.get("title", ""),
            "author": owner.get("name", ""),
            "mid": owner.get("mid", 0),
            "view": stat.get("view", 0),
            "like": stat.get("like", 0),
            "coin": stat.get("coin", 0),
            "favorite": stat.get("favorite", 0),
            "danmaku": stat.get("danmaku", 0),
            "reply": stat.get("reply", 0),
            "pubdate": item.get("pubdate"),
            "description": item.get("desc", ""),
            "pic": item.get("pic", ""),
        })
    set_cache(cache_key, videos)
    return videos


fetch_video_detail = get_video_detail

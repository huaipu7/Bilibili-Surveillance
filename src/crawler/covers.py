"""
封面图本地缓存 — 下载B站封面到本地，base64内嵌显示
"""
import base64
import hashlib
from pathlib import Path
from typing import Optional

COVERS_DIR = Path(__file__).resolve().parent.parent.parent / "database" / "covers"


def _ensure_dir():
    COVERS_DIR.mkdir(parents=True, exist_ok=True)


def _url_to_filename(pic_url: str) -> str:
    ext = ".jpg"
    if ".png" in pic_url:
        ext = ".png"
    elif ".webp" in pic_url:
        ext = ".webp"
    return hashlib.md5(pic_url.encode()).hexdigest() + ext


def download_cover(pic_url: str, bvid: str = "") -> Optional[Path]:
    """下载封面到本地缓存，返回本地路径。如果已缓存则直接返回。"""
    if not pic_url:
        return None

    _ensure_dir()
    filename = _url_to_filename(pic_url)
    local_path = COVERS_DIR / filename

    if local_path.exists():
        return local_path

    import urllib.request
    try:
        # B站CDN支持HTTPS
        https_url = pic_url.replace("http://", "https://")
        req = urllib.request.Request(
            https_url,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        resp = urllib.request.urlopen(req, timeout=15)
        data = resp.read()
        local_path.write_bytes(data)
        return local_path
    except Exception:
        # 下载失败不影响主流程
        return None


def get_cover_html(pic_url: str, bvid: str = "",
                   width: int = 80, height: int = 50) -> str:
    """获取封面HTML img标签，优先使用本地缓存（base64），回退远程URL。"""
    if not pic_url:
        return ""

    local_path = download_cover(pic_url, bvid)

    if local_path and local_path.exists():
        try:
            data = local_path.read_bytes()
            ext = local_path.suffix.lstrip(".") or "jpg"
            mime = f"image/{'jpeg' if ext == 'jpg' else ext}"
            b64 = base64.b64encode(data).decode()
            src = f"data:{mime};base64,{b64}"
        except Exception:
            src = pic_url
    else:
        # 回退到HTTPS URL
        src = pic_url.replace("http://", "https://")

    return (f"<img src='{src}' style='width:{width}px;height:{height}px;"
            f"object-fit:cover;border-radius:6px;'>")

# -*- coding: utf-8 -*-
"""Kiểm tra phiên bản mới trên GitHub Releases khi app mở."""
import re
import threading

import requests

APP_VERSION = "4.0.3"
REPO = "ngphatwork-art/signgen-studio"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD_URL = f"https://github.com/{REPO}/releases/latest"

_cache = {}
_lock = threading.Lock()


def _parse(tag):
    """'v4.1.0' -> (4, 1, 0); không đọc được -> None."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", tag or "")
    return tuple(int(x) for x in m.groups()) if m else None


def check(timeout=6):
    """Trả về dict {'latest': 'v4.1.0', 'url': ..., 'notes': ...} nếu có bản
    mới hơn APP_VERSION, ngược lại None. Lỗi mạng -> None (im lặng)."""
    with _lock:
        if "result" in _cache:
            return _cache["result"]
    try:
        r = requests.get(RELEASES_API, timeout=timeout,
                         headers={"User-Agent": "SignGenStudio"})
        if r.status_code != 200:
            return None
        data = r.json()
        if data.get("draft") or data.get("prerelease"):
            latest = None
        else:
            latest = data.get("tag_name", "")
        cur = _parse(APP_VERSION)
        new = _parse(latest)
        result = None
        if cur and new and new > cur:
            assets = [a for a in data.get("assets", [])
                      if a["name"].lower().endswith(".exe")]
            result = {
                "latest": latest,
                "url": data.get("html_url") or DOWNLOAD_URL,
                "notes": (data.get("body") or "")[:400],
                "exe": assets[0]["browser_download_url"] if assets else "",
            }
    except Exception:  # noqa: BLE001 - offline / rate limit -> bỏ qua
        result = None
    with _lock:
        _cache["result"] = result
    return result


def check_async(callback):
    """Chạy check ở thread nền, xong gọi callback(result) trên thread đó."""
    threading.Thread(target=lambda: callback(check()), daemon=True).start()

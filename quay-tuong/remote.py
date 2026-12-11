"""
remote.py
=========
Cấu hình từ xa: popup, quảng cáo, donate, thông báo cập nhật, khoá khẩn cấp, giá trị mặc định.

File từ xa có dạng {"payload": {...}, "sig": "<base64 Ed25519>"}; chữ ký tính trên
canonical(payload). Sai chữ ký / chưa đặt khoá công khai -> bỏ qua file.
File chỉ chứa DỮ LIỆU (chữ, ảnh, link, một số cài đặt cho phép) - không chạy được lệnh gì.
"""

import base64
import hashlib
import io
import json
import logging
import os
import threading
import time

import requests

import config_store as cs
import endpoints
from i18n import get_language

log = logging.getLogger("quay_tuong")

CACHE_FILE = os.path.join(cs.APP_DIR, "remote_cache.json")
IMG_DIR = os.path.join(cs.APP_DIR, "remote_cache")
UA = {"User-Agent": f"QuayTuong/{endpoints.APP_VERSION}"}

# Cài đặt được phép đổi từ xa (chỉ áp dụng khi người dùng CHƯA tự đổi giá trị đó)
ALLOWED_DEFAULTS = {
    ("burst",), ("click_gap",), ("after_burst",), ("after_confirm",), ("confirm_wait",),
    ("name_width",), ("gem_per_refresh",),
    ("thresholds", "refresh"), ("thresholds", "his_icon"), ("thresholds", "confirm"),
    ("thresholds", "recruit"), ("thresholds", "name"),
}


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def verify(doc, public_key_b64):
    """payload nếu chữ ký đúng, ngược lại None."""
    if not public_key_b64 or not isinstance(doc, dict) or "payload" not in doc or "sig" not in doc:
        return None
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        key.verify(base64.b64decode(doc["sig"]), canonical(doc["payload"]))
        return doc["payload"]
    except Exception:
        return None


def text(value, default=""):
    """Chữ theo ngôn ngữ: nhận chuỗi hoặc {"vi": ..., "en": ...}."""
    if isinstance(value, dict):
        return value.get(get_language()) or value.get("vi") or value.get("en") or default
    return value if isinstance(value, str) else default


def version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def newer(a, b):
    """a mới hơn b?"""
    return version_tuple(a) > version_tuple(b)


def in_window(item, now=None):
    """Mục có hiệu lực theo start/end (ISO 'YYYY-MM-DD[THH:MM]') và min/max_version?"""
    now = now or time.strftime("%Y-%m-%dT%H:%M")
    if item.get("start") and now < item["start"]:
        return False
    if item.get("end") and now > item["end"]:
        return False
    if item.get("min_version") and newer(item["min_version"], endpoints.APP_VERSION):
        return False
    if item.get("max_version") and newer(endpoints.APP_VERSION, item["max_version"]):
        return False
    return True


class Remote:
    """Giữ cấu hình từ xa mới nhất; tải lại định kỳ ở luồng nền."""

    def __init__(self, on_update=None):
        self.payload = {}
        self.on_update = on_update or (lambda payload: None)
        self._lock = threading.Lock()
        cached = self._load_cache()
        if cached:
            self.payload = cached

    # --- tải / cache
    def _load_cache(self):
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                return verify(json.load(f), endpoints.CONFIG_PUBLIC_KEY) or {}
        except (OSError, ValueError):
            return {}

    def fetch_once(self):
        urls = [u for u in endpoints.CONFIG_URLS if u]
        if not urls or not endpoints.CONFIG_PUBLIC_KEY:
            return False
        for url in urls:
            try:
                r = requests.get(url, headers=UA, timeout=10, params={"t": int(time.time() // 60)})
                r.raise_for_status()
                doc = r.json()
            except Exception as e:
                log.debug(f"remote config {url}: {e}")
                continue
            payload = verify(doc, endpoints.CONFIG_PUBLIC_KEY)
            if payload is None:
                log.warning(f"Cấu hình từ xa sai chữ ký, bỏ qua: {url}")
                continue
            with self._lock:
                self.payload = payload
            try:
                with open(CACHE_FILE, "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False)
            except OSError:
                pass
            return True
        return False

    def start(self):
        def loop():
            while True:
                if self.fetch_once():
                    self.on_update(self.payload)
                time.sleep(endpoints.CONFIG_REFRESH)
        threading.Thread(target=loop, daemon=True).start()

    # --- đọc
    def get(self, key, default=None):
        with self._lock:
            return self.payload.get(key, default)

    def kill_switch(self):
        ks = self.get("kill_switch") or {}
        if ks.get("enabled") and in_window(ks):
            return text(ks.get("message"), "Tạm khoá")
        return None

    def update_info(self):
        """Thông tin bản mới (dict) hoặc None nếu đang dùng bản mới nhất.
        Khoá: latest, force, notes, download_url, guide_url, package_url, package_sha256, package_size."""
        up = self.get("update") or {}
        latest = up.get("latest_version")
        if not latest or not newer(latest, endpoints.APP_VERSION):
            return None
        return {
            "latest": latest,
            "force": bool(up.get("min_version") and newer(up["min_version"], endpoints.APP_VERSION)),
            "notes": text(up.get("notes")),
            "download_url": up.get("download_url", ""),
            "guide_url": text(up.get("guide_url")) or up.get("download_url", ""),
            "package_url": up.get("package_url", ""),
            "package_sha256": up.get("package_sha256", ""),
            "package_size": up.get("package_size", 0),
        }

    def popups(self):
        return [p for p in (self.get("popups") or []) if isinstance(p, dict) and p.get("id") and in_window(p)]

    def ads(self):
        return [a for a in (self.get("ads") or []) if isinstance(a, dict) and in_window(a)]

    def donate(self):
        return self.get("donate") or {}

    def apply_defaults(self, settings):
        """Áp các giá trị mặc định từ xa vào những cài đặt người dùng CHƯA tự đổi. Trả về số mục đã áp."""
        remote = self.get("config_defaults") or {}
        default = cs.default_settings()
        n = 0
        for path in ALLOWED_DEFAULTS:
            rv, dv, cur = remote, default, settings
            try:
                for p in path[:-1]:
                    rv, dv, cur = rv[p], dv[p], cur[p]
            except (KeyError, TypeError):
                continue
            k = path[-1]
            if k not in rv or not isinstance(rv[k], (int, float)) or isinstance(rv[k], bool):
                continue
            if cur.get(k) == dv.get(k) and cur.get(k) != rv[k]:
                cur[k] = rv[k]
                n += 1
        return n


# ----------------------------------------------------------------------------- ảnh từ xa
def image_path(url):
    """Tải ảnh (https) về cache, trả về đường dẫn file hoặc None."""
    if not url or not str(url).startswith("https://"):
        return None
    os.makedirs(IMG_DIR, exist_ok=True)
    ext = os.path.splitext(url.split("?")[0])[1].lower()
    ext = ext if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp") else ".img"
    path = os.path.join(IMG_DIR, hashlib.sha1(url.encode()).hexdigest()[:16] + ext)
    if os.path.exists(path):
        return path
    try:
        r = requests.get(url, headers=UA, timeout=15)
        r.raise_for_status()
        if len(r.content) > 5 * 1024 * 1024:
            return None
        from PIL import Image
        with Image.open(io.BytesIO(r.content)) as im:   # chỉ nhận ảnh thường (png/jpg/gif/webp), không nhận SVG/HTML
            im.verify()
        with open(path, "wb") as f:
            f.write(r.content)
        return path
    except Exception as e:
        log.debug(f"remote image {url}: {e}")
        return None

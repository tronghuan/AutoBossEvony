"""
telemetry.py
============
Thống kê sử dụng ẨN DANH (chỉ khi người dùng đồng ý: settings["telemetry"] == True).

Gửi: mã máy ngẫu nhiên (uuid, tạo lần đầu), phiên bản app, Windows, màn hình, ngôn ngữ, múi giờ,
các phiên chạy (thời gian, số lần làm mới, gem, tốc độ, tỉ lệ game, lý do dừng), tướng gặp/tuyển,
lỗi, tính năng được dùng.
KHÔNG gửi: tên user/máy Windows, ảnh chụp màn hình, tên nhân vật game, token Telegram, đường dẫn file.

Sự kiện được xếp hàng vào telemetry_queue.jsonl và gửi theo lô (mất mạng thì gửi lần sau).
"""

import ctypes
import json
import logging
import os
import platform
import sys
import threading
import time
import uuid

import requests

import config_store as cs
import endpoints

log = logging.getLogger("quay_tuong")

ID_FILE = os.path.join(cs.APP_DIR, "telemetry_id.txt")
QUEUE_FILE = os.path.join(cs.APP_DIR, "telemetry_queue.jsonl")
MAX_QUEUE = 5000
BATCH = 500


def install_id():
    try:
        with open(ID_FILE, encoding="utf-8") as f:
            v = f.read().strip()
            if v:
                return v
    except OSError:
        pass
    v = uuid.uuid4().hex
    try:
        with open(ID_FILE, "w", encoding="utf-8") as f:
            f.write(v)
    except OSError:
        pass
    return v


def monitors():
    """[{w, h, dpi, primary}] của mọi màn hình."""
    out = []
    try:
        import win32api
        for hmon, _, rect in win32api.EnumDisplayMonitors():
            info = win32api.GetMonitorInfo(hmon)
            l, t, r, b = info["Monitor"]
            dx, dy = ctypes.c_uint(), ctypes.c_uint()
            try:
                ctypes.windll.shcore.GetDpiForMonitor(int(hmon), 0, ctypes.byref(dx), ctypes.byref(dy))
                dpi = dx.value
            except Exception:
                dpi = 0
            out.append({"w": r - l, "h": b - t, "dpi": dpi, "scale": round(dpi / 96 * 100) if dpi else 0,
                        "primary": bool(info.get("Flags", 0) & 1)})
    except Exception:
        pass
    return out


def system_info(settings):
    try:
        import psutil
        ram = round(psutil.virtual_memory().total / 2 ** 30)
    except Exception:
        ram = 0
    try:
        build = sys.getwindowsversion().build
    except Exception:
        build = 0
    return {
        "os": platform.system(), "os_release": platform.release(), "os_build": build,
        "arch": platform.machine(), "cpu_count": os.cpu_count(), "ram_gb": ram,
        "monitors": monitors(), "lang": settings.get("language"), "appearance": settings.get("appearance"),
        "tz_offset_min": -time.timezone // 60 if not time.daylight else -time.altzone // 60,
        "frozen": bool(getattr(sys, "frozen", False)),
    }


class Telemetry:
    def __init__(self, settings):
        self.settings = settings
        self.id = install_id()
        self.session = uuid.uuid4().hex[:12]
        self.t_open = time.time()
        self._lock = threading.Lock()

    @property
    def enabled(self):
        return bool(endpoints.TELEMETRY_URL) and self.settings.get("telemetry") is True

    def track(self, event, **data):
        if not self.enabled:
            return
        item = {"t": round(time.time(), 1), "type": event, "session": self.session, "data": data}
        with self._lock:
            try:
                with open(QUEUE_FILE, "a", encoding="utf-8") as f:
                    f.write(json.dumps(item, ensure_ascii=False) + "\n")
            except OSError:
                pass

    def _read_queue(self):
        try:
            with open(QUEUE_FILE, encoding="utf-8") as f:
                items = [json.loads(line) for line in f if line.strip()]
        except (OSError, ValueError):
            return []
        return items[-MAX_QUEUE:]

    def flush(self, timeout=15):
        """Gửi hàng đợi. True nếu gửi hết."""
        if not self.enabled:
            return False
        with self._lock:
            items = self._read_queue()
            if not items:
                return True
            sent = 0
            try:
                for i in range(0, len(items), BATCH):
                    body = {"install_id": self.id, "app_version": endpoints.APP_VERSION,
                            "events": items[i:i + BATCH]}
                    r = requests.post(endpoints.TELEMETRY_URL, json=body, timeout=timeout,
                                      headers={"User-Agent": f"QuayTuong/{endpoints.APP_VERSION}"})
                    r.raise_for_status()
                    sent = i + BATCH
            except Exception as e:
                log.debug(f"telemetry: {e}")
            rest = items[sent:]
            try:
                with open(QUEUE_FILE, "w", encoding="utf-8") as f:
                    for it in rest:
                        f.write(json.dumps(it, ensure_ascii=False) + "\n")
            except OSError:
                pass
            return not rest

    def start(self):
        def loop():
            while True:
                time.sleep(endpoints.TELEMETRY_FLUSH)
                self.flush()
        threading.Thread(target=loop, daemon=True).start()

    def forget_queue(self):
        """Người dùng tắt thống kê -> xoá dữ liệu chưa gửi."""
        with self._lock:
            try:
                os.remove(QUEUE_FILE)
            except OSError:
                pass

    # --- sự kiện chuẩn
    def app_open(self):
        self.track("app_open", **system_info(self.settings))

    def app_close(self):
        self.track("app_close", duration_s=round(time.time() - self.t_open))

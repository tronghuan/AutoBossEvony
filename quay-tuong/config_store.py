"""
config_store.py
===============
Đường dẫn + đọc/ghi settings.json (cấu hình) và state.json (số đã tuyển, lịch sử...).

Chạy từ mã nguồn: mọi file nằm trong thư mục quay-tuong/.
Chạy bản đóng gói (PyInstaller): settings/state/logs/my_templates nằm CẠNH QuayTuong.exe,
ảnh mẫu mặc định nằm bên trong gói (_internal/templates).
"""

import copy
import json
import os
import sys
import threading

FROZEN = getattr(sys, "frozen", False)
APP_DIR = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
BUNDLE_DIR = getattr(sys, "_MEIPASS", APP_DIR)

DEFAULT_TPL_DIR = os.path.join(BUNDLE_DIR, "templates")
USER_TPL_DIR = os.path.join(APP_DIR, "my_templates")
LOG_DIR = os.path.join(APP_DIR, "logs")
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")
STATE_FILE = os.path.join(APP_DIR, "state.json")

# Mục ảnh mẫu -> file mặc định (trong templates/)
TEMPLATE_FILES = {
    "refresh": "F5.png",
    "his_icon": "His.png",
    "his_plate": "HisGen.png",
    "confirm": "Confirm.png",
    "cancel": "Cancel.png",
    "buy": "BuyGenToken.png",
    "portrait": "Queen.png",
}

STOP_KEY_CHOICES = [f"F{i}" for i in range(1, 13)]

DEFAULT_SETTINGS = {
    "language": "vi",
    "appearance": "dark",
    "process_name": "evony.exe",
    "targets": [{"name": "Queen Boudica", "need": 6}],
    "auto_buy": True,
    "burst": 10,
    "click_gap": 0.5,
    "after_burst": 0.5,
    "after_confirm": 0.8,
    "confirm_wait": 2.0,
    "gem_per_refresh": 50,
    "gem_limit": 0,
    "thresholds": {
        "refresh": 0.80,
        "his_icon": 0.70,
        "confirm": 0.80,
        "recruit": 0.80,
        "name": 0.80,
    },
    "name_width": 330,
    "scale": 0.0,          # tỉ lệ giao diện game; 0 = tự dò
    "telemetry": None,     # thống kê ẩn danh: None = chưa hỏi, True/False = người dùng chọn
    "stop_keys": ["F4", "F8"],
    "sound": {"enabled": True, "on_recruit": True, "on_stop": True},
    "telegram": {
        "enabled": False,
        "token": "",
        "chat_id": "",
        "on_recruit": True,
        "on_found": True,
        "on_stop": True,
        "send_photo": True,
    },
    # mục ảnh mẫu -> danh sách ảnh THÊM của người dùng (ngoài ảnh mặc định)
    "templates": {},
}

DEFAULT_STATE = {
    "recruited": {},                 # tên tướng -> số đã tuyển
    "portrait_offset": [300, -772],  # vị trí bấm ảnh tướng, tính từ góc trên-trái nút Làm mới
    "history": [],                   # các tướng Historic đã gặp (mới nhất ở cuối)
    "totals": {"refreshes": 0, "skipped": 0},
}

HISTORY_LIMIT = 500
_lock = threading.RLock()


def _merge(default, loaded):
    """Giá trị đã lưu đè lên mặc định; khóa mới (bản cập nhật) lấy theo mặc định."""
    if not isinstance(default, dict) or not isinstance(loaded, dict):
        return copy.deepcopy(loaded)
    out = copy.deepcopy(default)
    for k, v in loaded.items():
        out[k] = _merge(default[k], v) if k in default and isinstance(default[k], dict) else copy.deepcopy(v)
    return out


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_settings():
    with _lock:
        return _merge(DEFAULT_SETTINGS, _read(SETTINGS_FILE) or {})


def save_settings(settings):
    with _lock:
        _write(SETTINGS_FILE, settings)


def default_settings():
    return copy.deepcopy(DEFAULT_SETTINGS)


def load_state():
    with _lock:
        return _merge(DEFAULT_STATE, _read(STATE_FILE) or {})


def save_state(state):
    with _lock:
        state["history"] = state["history"][-HISTORY_LIMIT:]
        _write(STATE_FILE, state)


def default_template(key):
    return os.path.join(DEFAULT_TPL_DIR, TEMPLATE_FILES[key])


def template_paths(settings, key):
    """Ảnh mặc định + ảnh người dùng thêm (chỉ những file còn tồn tại)."""
    paths = [default_template(key)] + list(settings.get("templates", {}).get(key, []))
    return [p for p in paths if os.path.exists(p)]


def ensure_dirs():
    os.makedirs(LOG_DIR, exist_ok=True)
    os.makedirs(USER_TPL_DIR, exist_ok=True)

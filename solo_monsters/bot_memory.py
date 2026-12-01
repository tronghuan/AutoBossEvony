"""
bot_memory.py
=============
Những thứ bot cần NHỚ giữa các lần chạy (lưu file JSON cạnh script):

1. HuntHistory - các tọa độ boss đã đánh (hunted_history.json):
   dừng bot rồi chạy lại sẽ không đánh lại boss đã xử lý trong
   config.HUNTED_MEMORY_MINUTES phút gần nhất.

2. PositionMemory - vị trí các nút cố định đã học (learned_positions.json):
   nút được tìm bằng ảnh và ghi lại vị trí; đủ config.LEARN_CONFIRM_COUNT lần
   liên tiếp cùng vị trí thì từ lần sau click thẳng theo tọa độ (không chụp
   màn hình). Cứ config.LEARN_RECHECK_EVERY lần lại kiểm tra bằng ảnh 1 lần.
   Vị trí lưu theo góc cửa sổ game + kích thước cửa sổ, nên di chuyển cửa sổ
   vẫn đúng; đổi kích thước cửa sổ -> học lại từ đầu.

HuntHistory dùng CHUNG cho mọi tài khoản: boss đã có tài khoản bay tới thì các
tài khoản khác không đi nữa.
"""

import json
import logging
import os
import time

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


class HuntHistory:
    """Tọa độ boss đã đánh -> thời điểm đánh (bỏ qua trong ttl phút)."""

    def __init__(self, ttl_minutes, path=os.path.join(BASE_DIR, "hunted_history.json")):
        self.path = path
        self.ttl = ttl_minutes * 60
        now = time.time()
        self.data = {k: t for k, t in _load(path).items() if now - t < self.ttl}

    @staticmethod
    def _key(x, y):
        return f"{x},{y}"

    def done_ago(self, x, y):
        """Số phút trước đã đánh (x, y), None nếu chưa đánh / đã quá hạn."""
        t = self.data.get(self._key(x, y))
        if t is None or time.time() - t >= self.ttl:
            return None
        return (time.time() - t) / 60

    def add(self, x, y):
        self.data[self._key(x, y)] = time.time()
        _save(self.path, self.data)

    def recent(self):
        """Tập (x, y) đã đánh còn trong thời hạn."""
        now = time.time()
        return {tuple(map(int, k.split(","))) for k, t in self.data.items()
                if now - t < self.ttl}


class PositionMemory:
    """Học vị trí các nút cố định để click thẳng, bỏ qua bước tìm ảnh."""

    def __init__(self, confirm_count, recheck_every, tolerance=3,
                 path=os.path.join(BASE_DIR, "learned_positions.json")):
        self.path = path
        self.confirm = confirm_count
        self.recheck_every = recheck_every
        self.tol = tolerance
        self.data = _load(path)

    @staticmethod
    def _key(name, gw):
        return f"{name}@{gw.width}x{gw.height}"

    def learned(self, name, gw):
        """
        Tọa độ MÀN HÌNH của nút nếu đã học chắc chắn, ngược lại None.
        Trả None định kỳ (mỗi recheck_every lần) để kiểm tra lại bằng ảnh.
        """
        e = self.data.get(self._key(name, gw))
        if not e or e["count"] < self.confirm:
            return None
        e["uses"] = e.get("uses", 0) + 1
        if self.recheck_every and e["uses"] % self.recheck_every == 0:
            _save(self.path, self.data)
            return None
        _save(self.path, self.data)
        return (gw.left + e["pos"][0], gw.top + e["pos"][1])

    def record(self, name, gw, screen_pos):
        """Ghi nhận nút được tìm thấy bằng ảnh tại screen_pos."""
        key = self._key(name, gw)
        rel = [screen_pos[0] - gw.left, screen_pos[1] - gw.top]
        e = self.data.get(key)
        if e and abs(e["pos"][0] - rel[0]) <= self.tol and abs(e["pos"][1] - rel[1]) <= self.tol:
            e["count"] += 1
            if e["count"] == self.confirm:
                logger.info(f"Đã học xong vị trí {name} {tuple(e['pos'])} "
                            f"-> từ lần sau click thẳng theo tọa độ.")
        else:
            if e and e["count"] >= self.confirm:
                logger.warning(f"Vị trí {name} đã đổi {tuple(e['pos'])} -> {tuple(rel)}, học lại.")
            self.data[key] = {"pos": rel, "count": 1, "uses": 0}
        _save(self.path, self.data)

    def forget(self, name, gw):
        """Không tìm thấy nút bằng ảnh -> xóa vị trí đã học."""
        if self.data.pop(self._key(name, gw), None) is not None:
            _save(self.path, self.data)

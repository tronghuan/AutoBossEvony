"""
position_memory.py
==================
Học vị trí các nút cố định (vd. nút Back) để click thẳng theo tọa độ, lưu ở
learned_positions.json cạnh script.

Nút được tìm bằng ảnh và ghi lại vị trí; đủ confirm_count lần liên tiếp cùng
vị trí thì từ lần sau click thẳng (không cần tìm ảnh). Cứ recheck_every lần lại
kiểm tra bằng ảnh 1 lần. Vị trí lưu theo góc cửa sổ game + kích thước cửa sổ:
di chuyển cửa sổ vẫn đúng, đổi kích thước cửa sổ -> học lại từ đầu.
"""

import json
import logging
import os

logger = logging.getLogger(__name__)

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "learned_positions.json")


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


class PositionMemory:
    """Học vị trí các nút cố định để click thẳng, bỏ qua bước tìm ảnh."""

    def __init__(self, confirm_count, recheck_every, tolerance=3, path=DEFAULT_PATH):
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
        _save(self.path, self.data)
        if self.recheck_every and e["uses"] % self.recheck_every == 0:
            return None
        return (gw.left + e["pos"][0], gw.top + e["pos"][1])

    def record(self, name, gw, screen_pos):
        """Ghi nhận nút được tìm thấy bằng ảnh tại screen_pos."""
        key = self._key(name, gw)
        rel = [screen_pos[0] - gw.left, screen_pos[1] - gw.top]
        e = self.data.get(key)
        if e and abs(e["pos"][0] - rel[0]) <= self.tol and abs(e["pos"][1] - rel[1]) <= self.tol:
            if e["count"] >= self.confirm:
                return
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
        """Click theo vị trí đã học không ăn -> xóa để học lại."""
        if self.data.pop(self._key(name, gw), None) is not None:
            _save(self.path, self.data)

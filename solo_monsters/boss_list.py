"""
boss_list.py
============
Danh sách boss cho bot SOLO MONSTERS:

  - Đọc text nhiều định dạng (dashboard evonai.app, clipboard, input.txt):
        Lv.3 Excellent Bayar Knight X:698 Y:551
        382 878  Yêu tinh Vàng
        Golem 687:795
    -> tách tên, level, tọa độ; bỏ dòng rác và tọa độ trùng.
  - Loại boss (boss_catalog) + ảnh boss để nhận diện trên bản đồ.
  - Lưu / đọc boss_list.json kèm thời điểm lấy (để biết danh sách đã cũ chưa).
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import asdict, dataclass

import boss_catalog
import config

MAP_MIN, MAP_MAX = 1, 1199

LEVEL_RE = re.compile(r"(?:\bLv|\bLevel|\bCấp)\.?\s*(\d{1,2})\b", re.IGNORECASE)
XY_RE = re.compile(r"\bX\s*:?\s*(\d{1,4})\s*[,;]?\s*Y\s*:?\s*(\d{1,4})", re.IGNORECASE)
PAIR_RE = re.compile(r"(?<![\d.])(\d{1,4})\s*(?:[:,;/]\s*|\s+)(\d{1,4})(?![\d.])")
NOISE_RE = re.compile(r"\(\s*boss\s*\)|\bxy\s*:|[|()\[\]]", re.IGNORECASE)


@dataclass
class Boss:
    name: str               # tên đã làm sạch, vd "Excellent Bayar Knight"
    level: int | None
    x: int
    y: int

    @property
    def xy(self):
        return (self.x, self.y)

    @property
    def label(self):
        return f"Lv.{self.level} {self.name}" if self.level else self.name

    @property
    def category(self):
        return boss_catalog.category_of(canonical_name(self.name))


def distance(a, b):
    return math.dist(a, b)


# ======================================================
# ĐỌC TEXT
# ======================================================
def _clean_name(text):
    text = NOISE_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t-–—:,;.")


def _valid(x, y):
    return MAP_MIN <= x <= MAP_MAX and MAP_MIN <= y <= MAP_MAX


def parse_line(line):
    """1 dòng text -> Boss, hoặc None nếu không có cặp tọa độ hợp lệ."""
    text = line.strip()
    if not text:
        return None

    level = None
    m = LEVEL_RE.search(text)
    if m:
        level = int(m.group(1))
        text = text[:m.start()] + " " + text[m.end():]

    m = XY_RE.search(text) or PAIR_RE.search(text)
    if not m:
        return None
    x, y = int(m.group(1)), int(m.group(2))
    if not _valid(x, y):
        return None
    name = _clean_name(text[:m.start()] + " " + text[m.end():])
    return Boss(name or "?", level, x, y)


def parse_text(text):
    """Nhiều dòng -> danh sách Boss, bỏ dòng rác và tọa độ trùng (giữ dòng đầu)."""
    seen = set()
    bosses = []
    for line in (text or "").splitlines():
        boss = parse_line(line)
        if boss and boss.xy not in seen:
            seen.add(boss.xy)
            bosses.append(boss)
    return bosses


def from_dashboard(label, x, y):
    """Tên trên dashboard ('Lv.13 (Boss) Fafnir') + tọa độ -> Boss."""
    level = None
    m = LEVEL_RE.search(label)
    if m:
        level = int(m.group(1))
        label = label[:m.start()] + " " + label[m.end():]
    return Boss(_clean_name(label) or "?", level, x, y)


# ======================================================
# TÊN, LOẠI, ẢNH BOSS
# ======================================================
def canonical_name(name):
    """Đổi tên tiếng Việt sang tên trong game (config.BOSS_ALIASES)."""
    return config.BOSS_ALIASES.get(name.strip().lower(), name)


def image_candidates(boss):
    """Tên file ảnh có thể dùng cho boss, theo thứ tự ưu tiên."""
    name = canonical_name(boss.name)
    names = [config.BOSS_IMAGES.get(name), f"{name}.png"]
    if boss.category != boss_catalog.BOSS_CATEGORY:   # loại "Boss" gồm nhiều boss khác nhau
        names.append(config.BOSS_IMAGES.get(boss.category))
        names.append(f"{boss.category}.png")
    return [n for n in dict.fromkeys(names) if n]


def find_image_file(name):
    """Đường dẫn file ảnh `name` trong templates/bosses/ rồi templates/, None nếu không có."""
    for folder in config.BOSS_IMAGE_DIRS:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            return path
    return None


def image_path(boss):
    """Ảnh HÌNH boss đầu tiên tìm thấy, None nếu chưa có."""
    for name in image_candidates(boss):
        path = find_image_file(name)
        if path:
            return path
    return None


def label_name(boss):
    """Tên file ảnh NHÃN boss theo (loại, level) trong config.BOSS_LABELS, None nếu chưa khai báo."""
    if boss.level is None:
        return None
    return config.BOSS_LABELS.get((boss.category, boss.level))


def label_path(boss):
    """Đường dẫn ảnh NHÃN boss (vòng số level + tên), None nếu chưa có."""
    name = label_name(boss)
    return find_image_file(name) if name else None


def sibling_label_paths(label):
    """Ảnh nhãn các level KHÁC cùng loại boss với ảnh `label` (để so vòng số level)."""
    name = os.path.basename(label)
    cats = {cat for (cat, _), f in config.BOSS_LABELS.items() if f == name}
    out = []
    for (cat, _), f in config.BOSS_LABELS.items():
        if cat in cats and f != name:
            path = find_image_file(f)
            if path and path not in out:
                out.append(path)
    return out


# ======================================================
# LƯU / ĐỌC boss_list.json
# ======================================================
def save(bosses, fetched_at=None, path=None):
    path = path or config.BOSS_LIST_FILE
    fetched_at = time.time() if fetched_at is None else fetched_at
    data = {
        "fetched_at": fetched_at,
        "fetched_at_text": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(fetched_at)),
        "bosses": [asdict(b) for b in bosses],
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load(path=None):
    """Trả về (danh sách Boss, thời điểm lấy) hoặc ([], None) nếu chưa có file."""
    path = path or config.BOSS_LIST_FILE
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        bosses = [Boss(b["name"], b.get("level"), b["x"], b["y"]) for b in data["bosses"]]
        return bosses, float(data["fetched_at"])
    except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return [], None


def age_minutes(fetched_at):
    return None if fetched_at is None else (time.time() - fetched_at) / 60

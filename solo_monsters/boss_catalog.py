"""
boss_catalog.py
===============
Các loại boss và level có trên evonai.app (theo bộ lọc của trang dashboard),
dùng cho UI chọn boss cho từng đạo quân.

Tên boss trong danh sách tọa độ không luôn trùng tên loại trong bộ lọc
("Excellent Bayar Knight" thuộc loại "Bayard Knight"; Phoenix / Fafnir /
Behemoth thuộc loại "Boss"), nên category_of() so khớp theo TỪ: mỗi từ trong tên
loại phải có 1 từ trong tên boss trùng 5 chữ cái đầu (từ ngắn hơn 5 chữ phải
trùng hẳn). Không khớp loại nào -> "Boss".
"""

import re

BOSS_CATEGORY = "Boss"

# (loại boss, các level) - thêm/sửa ở đây khi evonai.app có loại mới
CATALOG = [
    ("Aglaope", [1]),
    ("Bayard Knight", list(range(1, 6))),
    (BOSS_CATEGORY, list(range(1, 24))),
    ("Cerberus", list(range(1, 6))),
    ("Golden Goblin", [7]),
    ("Golem", list(range(1, 8))),
    ("Greedy Goblin", [1, 4]),
    ("Hydra", list(range(1, 7))),
    ("Lava Turtle", list(range(1, 8))),
    ("Nian", list(range(1, 7))),
    ("Pan (Ground)", list(range(1, 8))),
    ("Pan (Mounted)", list(range(1, 8))),
    ("Pan (Ranged)", list(range(1, 8))),
    ("Pumpkin Monster", list(range(1, 9))),
    ("Sphinx", list(range(1, 9))),
    ("Taotie", list(range(1, 4))),
    ("Warlord", list(range(1, 8))),
    ("Witch", list(range(1, 8))),
    ("Ymir", list(range(1, 8))),
]
CATEGORIES = [c for c, _ in CATALOG]
LEVELS = dict(CATALOG)


def _words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def _same_word(a, b):
    if len(a) < 5 or len(b) < 5:
        return a == b
    return a[:5] == b[:5]


# Loại nhiều từ được thử trước ("Golden Goblin" trước những loại 1 từ)
_MATCH_ORDER = sorted((c for c in CATEGORIES if c != BOSS_CATEGORY),
                      key=lambda c: -len(_words(c)))


def category_of(name):
    """Tên boss (vd 'Excellent Bayar Knight') -> loại boss trong CATALOG."""
    words = _words(name)
    for cat in _MATCH_ORDER:
        if all(any(_same_word(cw, w) for w in words) for cw in _words(cat)):
            return cat
    return BOSS_CATEGORY


def format_levels(levels):
    """{1,2,3,5,7,8} -> 'Lv.1-3, 5, 7-8'."""
    levels = sorted(levels)
    if not levels:
        return ""
    parts, start, prev = [], levels[0], levels[0]
    for lv in levels[1:] + [None]:
        if lv is not None and lv == prev + 1:
            prev = lv
            continue
        parts.append(f"{start}" if start == prev else f"{start}-{prev}")
        if lv is not None:
            start = prev = lv
    return "Lv." + ", ".join(parts)

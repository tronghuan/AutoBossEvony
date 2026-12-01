"""
accounts.py
===========
Cấu hình nhiều tài khoản + cài đặt chung, lưu ở bot_settings.json (UI bot_ui.py
sửa file này). Mỗi tài khoản:
  - user   : tài khoản Windows đang chạy evony.exe của nick đó (mở bằng
             quick_launch: "kenvin.no1"...). Để trống = user Windows hiện tại.
  - city   : tọa độ thành (bot cập nhật sau mỗi lần bạn nhảy theo gợi ý).
  - armies : đạo quân 1-4, mỗi đạo 1 tập {loại boss: các level} sẽ đánh.
"""

from __future__ import annotations

import getpass
import json
import os
from dataclasses import dataclass, field, fields

import boss_catalog
import config

ARMY_NUMBERS = (1, 2, 3, 4)


@dataclass
class Settings:
    k: int = config.PLAN_K                                    # số cụm khi phân cụm
    jump_skip_distance: int = config.JUMP_SKIP_DISTANCE       # tâm cụm gần thành hơn -> không nhảy
    min_jump_bosses: int = config.MIN_JUMP_BOSSES             # cụm ít boss hơn -> không nhảy
    share_radius: int = config.SHARE_RADIUS                   # tài khoản khác trong bán kính này = cùng khu
    max_age_minutes: int = config.BOSS_LIST_MAX_AGE_MINUTES   # danh sách boss cũ hơn -> lấy mới
    hunted_minutes: int = config.HUNTED_MEMORY_MINUTES        # boss đã đi đánh -> bỏ qua bấy nhiêu phút
    max_march_seconds: int = config.MAX_MARCH_SECONDS         # hành quân 1 chiều lâu hơn -> bỏ qua (0 = tắt)
    no_jump: bool = False                                     # không phân cụm/nhảy, đánh từ chỗ thành đang ở
    viking_display: str = ""                                  # thư mục ảnh màn hình trong templates/Vikings/


VIKING_MODES = ("hard", "hell")    # easy / normal làm sau
VIKING_MAX_LEVEL = 50


def _empty_armies():
    return {n: {} for n in ARMY_NUMBERS}


def _default_viking():
    """on: có chạy solo Viking; mode; levels {chế độ: [level sẽ đánh tiếp, level tối đa]}."""
    return {"on": False, "mode": "hard",
            "levels": {m: [1, VIKING_MAX_LEVEL] for m in VIKING_MODES}}


def _viking_from_json(d):
    v = _default_viking()
    if isinstance(d, dict):
        v["on"] = bool(d.get("on", False))
        if d.get("mode") in VIKING_MODES:
            v["mode"] = d["mode"]
        for m, pair in (d.get("levels") or {}).items():
            if m in VIKING_MODES and len(pair) == 2:
                v["levels"][m] = [int(pair[0]), int(pair[1])]
    return v


@dataclass
class Account:
    name: str
    user: str = ""
    enabled: bool = True
    city: tuple | None = None
    armies: dict = field(default_factory=_empty_armies)   # {1: {"Boss": {13, 14}}, ...}
    image_folder: str = ""   # thư mục trong templates/ chứa March<N>/Ready.png, Waiting.png
    # Thứ tự ưu tiên của từng đạo: {1: [("Bayard Knight", 3), ("Cerberus", 2)], ...}.
    # Không có / rỗng = tắt (boss gần trước). Mục đã chọn mà chưa xếp -> đứng cuối.
    priority: dict = field(default_factory=dict)
    viking: dict = field(default_factory=_default_viking)   # solo Viking (viking.py)
    # Lực chiến tối đa của boss mỗi đạo được đánh, vd {1: "300M", 2: "120M"} (đọc ở popup)
    max_power: dict = field(default_factory=lambda: {n: config.DEFAULT_MAX_POWER
                                                     for n in ARMY_NUMBERS})

    @property
    def windows_user(self):
        return self.user.strip() or getpass.getuser()

    def army_dir(self):
        """Thư mục ảnh Ready/Waiting của tài khoản; để trống -> thư mục trùng tên tài khoản (nếu có)."""
        folder = self.image_folder.strip() or self.name.strip()
        path = os.path.join(config.TEMPLATES_DIR, folder)
        return path if folder and os.path.isdir(path) else None

    def army_state_images(self, n):
        """(Ready.png, Waiting.png) của đạo n, None nếu thiếu 1 trong 2 file."""
        base = self.army_dir()
        if not base:
            return None
        ready = os.path.join(base, f"March{n}", "Ready.png")
        waiting = os.path.join(base, f"March{n}", "Waiting.png")
        return (ready, waiting) if os.path.isfile(ready) and os.path.isfile(waiting) else None

    def armies_for(self, boss):
        """Các đạo quân (theo thứ tự 1-4) được giao đánh loại + level của boss này."""
        cat = boss.category
        out = []
        for n in ARMY_NUMBERS:
            levels = self.armies.get(n, {}).get(cat)
            if levels and (boss.level is None or boss.level in levels):
                out.append(n)
        return out

    def can_hit(self, boss):
        return bool(self.armies_for(boss))

    # -------------------- thứ tự ưu tiên --------------------
    def chosen_keys(self, n):
        """Các (loại, level) đạo n được giao, theo thứ tự trong bảng chọn boss."""
        chosen = self.armies.get(n, {})
        return [(cat, lv) for cat, levels in boss_catalog.CATALOG for lv in levels
                if lv in chosen.get(cat, ())]

    def uses_priority(self, n):
        return bool(self.priority.get(n))

    def priority_order(self, n):
        """Thứ tự ưu tiên hiện tại của đạo n: mục đã xếp trước, mục mới chọn sau."""
        chosen = self.chosen_keys(n)
        stored = [k for k in self.priority.get(n, []) if k in chosen]
        return stored + [k for k in chosen if k not in stored]

    def rank_map(self, n):
        """{(loại, level): hạng} của đạo n (0 = đánh trước nhất), None nếu đạo không dùng ưu tiên."""
        if not self.uses_priority(n):
            return None
        return {k: i for i, k in enumerate(self.priority_order(n))}

    def priority_summary(self, n):
        return " > ".join(f"{cat} {lv}" for cat, lv in self.priority_order(n))

    def power_limit(self, n):
        """Lực chiến tối đa (số) đạo n được đánh; ô trống / sai -> mặc định."""
        import boss_popup
        value = boss_popup.parse_power(self.max_power.get(n))
        return value if value is not None else boss_popup.parse_power(config.DEFAULT_MAX_POWER)

    # -------------------- solo Viking --------------------
    @property
    def viking_levels(self):
        """[level sẽ đánh tiếp, level tối đa] của chế độ Viking đang chọn (sửa trực tiếp được)."""
        return self.viking["levels"][self.viking["mode"]]

    def viking_left(self):
        nxt, mx = self.viking_levels
        return max(0, mx - nxt + 1)

    def army_summary(self, n):
        chosen = self.armies.get(n, {})
        parts = [f"{cat} {boss_catalog.format_levels(chosen[cat])}"
                 for cat in boss_catalog.CATEGORIES if chosen.get(cat)]
        return ", ".join(parts) or "(chưa chọn boss)"


def list_image_folders():
    """Các thư mục trong templates/ có thư mục con March<N> (ảnh trạng thái đạo quân)."""
    out = []
    for name in sorted(os.listdir(config.TEMPLATES_DIR), key=str.lower):
        path = os.path.join(config.TEMPLATES_DIR, name)
        if os.path.isdir(path) and any(os.path.isdir(os.path.join(path, f"March{n}"))
                                       for n in ARMY_NUMBERS):
            out.append(name)
    return out


def default_account():
    acc = Account("Tài khoản chính")
    acc.armies[1] = {boss_catalog.BOSS_CATEGORY: {15}, "Bayard Knight": {3}}
    return acc


# ======================================================
# ĐỌC / GHI bot_settings.json
# ======================================================
def _account_from_json(d):
    armies = _empty_armies()
    for key, chosen in (d.get("armies") or {}).items():
        n = int(key)
        if n in armies:
            armies[n] = {cat: set(levels) for cat, levels in chosen.items() if levels}
    city = d.get("city")
    priority = {}
    for key, order in (d.get("priority") or {}).items():
        if int(key) in armies and order:
            priority[int(key)] = [(cat, int(lv)) for cat, lv in order]
    return Account(name=d.get("name") or "?", user=d.get("user") or "",
                   enabled=bool(d.get("enabled", True)),
                   city=tuple(city) if city else None, armies=armies,
                   image_folder=d.get("image_folder") or "", priority=priority,
                   viking=_viking_from_json(d.get("viking")),
                   max_power={n: str((d.get("max_power") or {}).get(str(n), config.DEFAULT_MAX_POWER))
                              for n in ARMY_NUMBERS})


def _account_to_json(acc):
    return {
        "name": acc.name,
        "user": acc.user,
        "enabled": acc.enabled,
        "city": list(acc.city) if acc.city else None,
        "image_folder": acc.image_folder,
        "armies": {str(n): {cat: sorted(levels) for cat, levels in chosen.items() if levels}
                   for n, chosen in acc.armies.items()},
        "priority": {str(n): [list(k) for k in acc.priority_order(n)]
                     for n in ARMY_NUMBERS if acc.uses_priority(n)},
        "viking": acc.viking,
        "max_power": {str(n): v for n, v in acc.max_power.items()},
    }


def load(path=None):
    """Trả về (Settings, [Account]). Chưa có file -> 1 tài khoản mặc định."""
    path = path or config.SETTINGS_FILE
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return Settings(), [default_account()]
    names = {f.name for f in fields(Settings)}
    settings = Settings(**{k: v for k, v in (data.get("settings") or {}).items() if k in names})
    accounts = [_account_from_json(a) for a in data.get("accounts") or []]
    return settings, accounts


def save(settings, accounts, path=None):
    path = path or config.SETTINGS_FILE
    data = {
        "settings": {f.name: getattr(settings, f.name) for f in fields(Settings)},
        "accounts": [_account_to_json(a) for a in accounts],
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

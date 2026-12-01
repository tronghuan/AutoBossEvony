"""
attack_stats.py
===============
Thống kê boss mỗi tài khoản đã đánh (= đã bấm Hành quân), hiện ở tab "Chạy bot".

Lưu attack_stats.jsonl (mỗi dòng 1 lần đánh), giữ KEEP_DAYS ngày gần nhất.
Lần đầu chưa có file -> nhập lại các lần đánh từ log cũ trong logs/.
"""

from __future__ import annotations

import glob
import json
import logging
import os
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field

import boss_list
import config

logger = logging.getLogger(__name__)

STATS_FILE = os.path.join(config.BASE_DIR, "attack_stats.jsonl")
LOG_DIR = os.path.join(config.BASE_DIR, "logs")
KEEP_DAYS = 90

# Dòng log của evony_bot: "--- Lv.4 Golem X:658 Y:433 (...) -> đạo quân 1 ..." rồi "Đã xuất quân."
_TS = r"(?P<t>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[\w+\] \[(?P<acc>[^\]]+)\] "
_HUNT_RE = re.compile(_TS + r"--- (?P<label>.+?) X:(?P<x>\d+) Y:(?P<y>\d+).*-> đạo quân (?P<army>\d)")
_SENT_RE = re.compile(_TS + r"Đã xuất quân\.")
_LABEL_RE = re.compile(r"^Lv\.(\d+) (.+)$")


@dataclass
class Entry:
    """Thống kê 1 (loại boss, level) của 1 tài khoản."""
    count: int = 0
    armies: Counter = field(default_factory=Counter)
    last: float = 0.0
    name: str = ""


def _record(t, acc, boss, army):
    return {"t": round(t, 1), "acc": acc, "cat": boss.category, "lv": boss.level,
            "name": boss.name, "x": boss.x, "y": boss.y, "army": army}


def import_logs(log_dir=LOG_DIR):
    """Đọc lại các lần đánh từ log cũ (bot_*.log)."""
    out = []
    for path in sorted(glob.glob(os.path.join(log_dir, "bot_*.log"))):
        current = {}   # tài khoản -> (boss, đạo) đang đánh
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = _HUNT_RE.match(line)
                if m:
                    lm = _LABEL_RE.match(m["label"])
                    level, name = (int(lm[1]), lm[2]) if lm else (None, m["label"])
                    current[m["acc"]] = (boss_list.Boss(name, level, int(m["x"]), int(m["y"])),
                                         int(m["army"]))
                    continue
                m = _SENT_RE.match(line)
                if m and m["acc"] in current:
                    boss, army = current.pop(m["acc"])
                    t = time.mktime(time.strptime(m["t"], "%Y-%m-%d %H:%M:%S"))
                    out.append(_record(t, m["acc"], boss, army))
    out.sort(key=lambda r: r["t"])
    return out


class AttackStats:
    """Dùng chung giữa bot (ghi) và UI (đọc) - an toàn luồng."""

    def __init__(self, path=STATS_FILE, log_dir=LOG_DIR):
        self.path = path
        self._lock = threading.Lock()
        self.version = 0          # tăng mỗi lần thêm -> UI biết khi nào vẽ lại
        self.imported = 0         # số lần đánh nhập từ log cũ (lần đầu tạo file)
        if os.path.isfile(path):
            self.records = self._load()
        else:
            try:
                self.records = import_logs(log_dir)
            except Exception as e:
                logger.warning(f"Không đọc được log cũ để thống kê: {e}")
                self.records = []
            self.imported = len(self.records)
            self._rewrite()

    def _load(self):
        records, cutoff = [], time.time() - KEEP_DAYS * 86400
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("t", 0) >= cutoff:
                    records.append(r)
        return records

    def _rewrite(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for r in self.records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)

    def add(self, account, boss, army, power=None):
        """Ghi 1 lần đánh (gọi sau khi đã bấm Hành quân). power = lực chiến đọc ở popup."""
        r = _record(time.time(), account, boss, army)
        if power is not None:
            r["power"] = power
        with self._lock:
            self.records.append(r)
            self.version += 1
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def summary(self, since=0.0):
        """{tài khoản: {(loại, level): Entry}} của các lần đánh từ `since` (epoch giây)."""
        out = {}
        with self._lock:
            records = [r for r in self.records if r["t"] >= since]
        for r in records:
            e = out.setdefault(r["acc"], {}).setdefault((r["cat"], r["lv"]), Entry())
            e.count += 1
            e.armies[r["army"]] += 1
            if r["t"] >= e.last:
                e.last, e.name = r["t"], r["name"]
        return out

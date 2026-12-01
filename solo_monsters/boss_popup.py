"""
boss_popup.py
=============
Đọc popup thông tin boss (hiện sau khi bấm Tấn công - Step7): vòng "Lv N", tên, lực
chiến (icon 2 thanh kiếm + "22.3M") và tọa độ "(X:709 Y:845)".

Đọc bằng RapidOCR (offline) trên vùng giữa cửa sổ game; thiếu thông tin -> hỏi Gemini.
Popup to nhỏ theo kích thước cửa sổ nên chỉ cắt theo TỈ LỆ cửa sổ, không cần ảnh mẫu.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import threading
from dataclasses import dataclass

import cv2
import requests

import march_time_reader as mtr

logger = logging.getLogger(__name__)

# Vùng chứa phần trên popup (Lv, tên, lực chiến, tọa độ), theo tỉ lệ vùng client cửa sổ
POPUP_AREA = (0.30, 0.12, 0.72, 0.50)   # (trái, trên, phải, dưới)

_POWER_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*([KMB])\b", re.I)
_COORD_RE = re.compile(r"X\s*[:：;.]?\s*(\d{1,4})\D{0,4}Y\s*[:：;.]?\s*(\d{1,4})", re.I)
_UNITS = {"K": 1e3, "M": 1e6, "B": 1e9}


def parse_power(text):
    """'22.3M' / '850K' / '1.2B' / '300' -> số (float), None nếu không đọc được."""
    if text is None:
        return None
    s = str(text).strip().upper().replace(",", ".")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMB]?)", s)
    if not m:
        return None
    return float(m[1]) * _UNITS.get(m[2], 1)


def format_power(value):
    if value is None:
        return "?"
    for unit in ("B", "M", "K"):
        if value >= _UNITS[unit]:
            return f"{value / _UNITS[unit]:.4g}{unit}"
    return f"{value:.0f}"


@dataclass
class BossInfo:
    level: int | None = None
    power: float | None = None
    x: int | None = None
    y: int | None = None
    name: str = ""
    source: str = ""

    @property
    def complete(self):
        return None not in (self.level, self.power, self.x, self.y)

    def __str__(self):
        return (f"Lv.{self.level if self.level is not None else '?'} {self.name or '?'}, "
                f"lực chiến {format_power(self.power)}, "
                f"X:{self.x if self.x is not None else '?'} Y:{self.y if self.y is not None else '?'}"
                f" ({self.source})")


def crop_popup(client_bgr):
    h, w = client_bgr.shape[:2]
    l, t, r, b = POPUP_AREA
    return client_bgr[int(t * h):int(b * h), int(l * w):int(r * w)]


def _center(box):
    return (sum(p[0] for p in box) / 4, sum(p[1] for p in box) / 4)


def _ocr_big(engine, img, scale=2):
    if img is None or img.size == 0:
        return []
    big = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    result, _ = engine(big)
    return [t.strip() for _, t, _ in (result or [])]


def _read_badge(engine, badge_bgr):
    """Số level trong vòng 'Lv' (ảnh đã cắt quanh vòng)."""
    for t in _ocr_big(engine, badge_bgr):
        m = re.fullmatch(r"(?:l[vy]\s*)?(\d{1,2})", t, re.I)
        if m:
            return int(m[1])
    return None


def _read_power(engine, crop_bgr, box):
    """Đọc lại riêng cụm lực chiến phóng to 2x."""
    x0, y0 = min(p[0] for p in box), min(p[1] for p in box)
    x1, y1 = max(p[0] for p in box), max(p[1] for p in box)
    pad = (y1 - y0) * 0.8   # cắt hẹp (0.4) thì đọc "22.3M" thành "22." + "2.3M"
    part = crop_bgr[max(0, int(y0 - pad)):int(y1 + pad), max(0, int(x0 - pad)):int(x1 + pad)]
    for t in _ocr_big(engine, part):
        m = _POWER_RE.search(t)
        if m:
            return parse_power(m[1] + m[2])
    return None


def read_ocr(crop_bgr):
    """Đọc popup bằng RapidOCR. Trả về BossInfo (có thể thiếu trường)."""
    info = BossInfo(source="RapidOCR")
    engine = mtr._get_engine()
    if not engine:
        return info
    result, _ = engine(crop_bgr)
    if not result:
        return info
    items = [(_center(box), text.strip(), box) for box, text, _score in result]

    # Tọa độ: có thể tách nhiều cụm -> ghép cả dòng
    joined = " ".join(t for _, t, _ in items)
    m = _COORD_RE.search(joined)
    if m:
        info.x, info.y = int(m[1]), int(m[2])

    # Vòng level: cụm "Lv" (có thể dính số "Lv2"/"Lv 6"), số nằm ngay dưới
    lv = next(((c, t, b) for c, t, b in items if re.match(r"^l[vy]", t, re.I)), None)
    if lv:
        (cx, cy), text, box = lv
        x0, y0 = min(p[0] for p in box), min(p[1] for p in box)
        x1, y1 = max(p[0] for p in box), max(p[1] for p in box)
        height = y1 - y0
        # Level: đọc lại riêng vòng "Lv" phóng to 2x (đọc cả popup từng nhầm 6 thành 9)
        badge = crop_bgr[max(0, int(y0 - 0.3 * height)):int(y1 + 2.2 * height),
                         max(0, int(x0 - 0.5 * height)):int(x1 + 0.5 * height)]
        info.level = _read_badge(engine, badge)
        # Lực chiến: cụm K/M/B gần vòng Lv (bên phải, cùng khoảng cao) - tránh "5,520M" ở dưới
        cands = []
        for (px, py), t, pbox in items:
            pm = _POWER_RE.search(t)
            if pm and px > cx and -height < py - cy < 4 * height:
                cands.append((abs(py - cy) + abs(px - cx) / 4, pm, pbox))
        if cands:
            _, pm, pbox = min(cands, key=lambda c: c[0])
            first = parse_power(pm[1] + pm[2])
            again = _read_power(engine, crop_bgr, pbox)
            if again == first:
                info.power = first
            else:   # 2 lần đọc lệch nhau -> không tin, để Gemini đọc
                logger.info(f"Lực chiến đọc 2 lần lệch nhau ({format_power(first)} / "
                            f"{format_power(again)}) -> hỏi Gemini.")
        # Tên: cụm chữ bên phải vòng Lv, ngang hàng
        names = [(abs(c[1] - cy), t) for c, t, _ in items
                 if c[0] > cx and abs(c[1] - cy) < 1.5 * height and not _POWER_RE.search(t)
                 and not re.search(r"\d", t)]
        if names:
            info.name = min(names)[1]
    return info


def read_gemini(crop_bgr):
    """Hỏi Gemini (cần GEMINI_API_KEY) - dùng khi RapidOCR đọc thiếu."""
    info = BossInfo(source="Gemini")
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return info
    ok, buf = cv2.imencode(".png", crop_bgr)
    if not ok:
        return info
    prompt = ("Đây là popup thông tin quái vật trong game Evony. Đọc: level (số trong ô 'Lv' "
              "màu đỏ), tên quái, lực chiến (số cạnh icon 2 thanh kiếm, ví dụ '22.3M'), tọa độ "
              "(X:.. Y:..). Chỉ trả về JSON: {\"level\": 2, \"name\": \"...\", \"power\": \"22.3M\", "
              "\"x\": 709, \"y\": 845}. Không đọc được trường nào thì để null.")
    payload = {"contents": [{"parts": [
        {"text": prompt},
        {"inline_data": {"mime_type": "image/png",
                         "data": base64.b64encode(buf.tobytes()).decode()}}]}]}
    try:
        resp = requests.post(f"{mtr.GEMINI_API_BASE}/{mtr.GEMINI_MODEL}:generateContent",
                             json=payload, params={"key": key}, timeout=30)
        if resp.status_code != 200:
            logger.warning(f"Gemini HTTP {resp.status_code}: {resp.text[:200]}")
            return info
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        data = json.loads(re.search(r"\{.*\}", text, re.S)[0])
    except Exception as e:
        logger.warning(f"Lỗi đọc popup bằng Gemini: {e}")
        return info
    to_int = lambda v: int(v) if v is not None and str(v).strip().isdigit() else None
    info.level, info.x, info.y = to_int(data.get("level")), to_int(data.get("x")), to_int(data.get("y"))
    info.power = parse_power(data.get("power"))
    info.name = data.get("name") or ""
    return info


class PowerMemory:
    """
    Lực chiến đã thấy của từng (loại boss, level) - mỗi loại boss lực chiến không đổi,
    nên lực chiến khác lần trước = bấm nhầm boss khác. Lưu boss_power.json (sửa / xóa
    dòng trong file nếu lỡ ghi sai).
    """

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        try:
            with open(path, encoding="utf-8") as f:
                self.data = {k: float(v) for k, v in json.load(f).items()}
        except (OSError, ValueError):
            self.data = {}

    @staticmethod
    def _key(category, level):
        return f"{category}|{level}"

    def get(self, category, level):
        return self.data.get(self._key(category, level))

    def learn(self, category, level, power):
        key = self._key(category, level)
        with self._lock:
            if self.data.get(key) == power:
                return
            self.data[key] = power
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1, sort_keys=True)
            os.replace(tmp, self.path)


def read_boss_info(client_bgr):
    """RapidOCR trước; thiếu level / lực chiến / tọa độ -> Gemini bổ sung chỗ thiếu."""
    crop = crop_popup(client_bgr)
    info = read_ocr(crop)
    if info.complete:
        return info
    extra = read_gemini(crop)
    for f in ("level", "power", "x", "y"):
        if getattr(info, f) is None and getattr(extra, f) is not None:
            setattr(info, f, getattr(extra, f))
            info.source = "RapidOCR+Gemini"
    info.name = info.name or extra.name
    return info

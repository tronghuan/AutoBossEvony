"""
march_time_reader.py
====================
Đọc thời gian hành quân 1 chiều từ nút "Hành quân" (Step11).

Cơ chế:
  1. Chụp vùng client cửa sổ game.
  2. Template matching tìm icon đồng hồ (config.CLOCK_ICON_TEMPLATE = hq4.png).
  3. Cắt vùng số thời gian ngay bên phải icon.
  4. Đọc bằng Gemini Vision (nếu có GEMINI_API_KEY trong .env), lỗi thì
     fallback sang RapidOCR (offline).
  5. Trả về tổng số giây.
"""

import base64
import logging
import os
import re

import cv2
import requests
from dotenv import load_dotenv

import config
import image_processor as img_proc

load_dotenv()  # đọc GEMINI_API_KEY từ file .env (tìm ngược lên thư mục cha)

logger = logging.getLogger(__name__)

# Vùng số thời gian so với TÂM icon đồng hồ (pixel ở TEMPLATE_SCALE = 1.0)
CLOCK_ICON_X_OFFSET = 5
CLOCK_ICON_Y_OFFSET = -15
TIME_REGION_W = 100
TIME_REGION_H = 30
CLOCK_ICON_CONFIDENCE = 0.8

GEMINI_MODEL = "gemini-3.6-flash"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

_engine = None


def _get_engine():
    """RapidOCR - load lười, None nếu chưa cài."""
    global _engine
    if _engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR()
        except Exception as e:
            logger.error(f"Không load được RapidOCR ({e}).")
            _engine = False
    return _engine or None


def extract_seconds(text):
    """'HH:MM:SS' / 'MM:SS' / 'SS' -> tổng số giây."""
    parts = [p for p in re.sub(r"[^0-9:]", "", text or "").split(":") if p]
    if not 1 <= len(parts) <= 3:
        return None
    seconds = 0
    for p in parts:
        seconds = seconds * 60 + int(p)
    return seconds


def _read_with_gemini(crop_bgr):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    big = cv2.resize(crop_bgr, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    ok, buf = cv2.imencode(".png", big)
    if not ok:
        return None
    payload = {"contents": [{"parts": [
        {"text": ("Đây là ảnh con số thời gian hành quân của game Evony "
                  "(nền vàng, chữ số trắng). Hãy đọc CHÍNH XÁC con số thời "
                  "gian dạng HH:MM:SS hoặc MM:SS hoặc M:SS trong ảnh. "
                  "Chỉ trả về đúng chuỗi thời gian, không giải thích gì thêm.")},
        {"inline_data": {"mime_type": "image/png",
                         "data": base64.b64encode(buf.tobytes()).decode("utf-8")}},
    ]}]}
    try:
        resp = requests.post(f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent",
                             json=payload, params={"key": api_key}, timeout=30)
        if resp.status_code != 200:
            logger.warning(f"Gemini HTTP {resp.status_code}: {resp.text[:200]}")
            return None
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        logger.warning(f"Lỗi gọi Gemini: {e}")
        return None

    seconds = extract_seconds(text)
    logger.info(f"Gemini đọc thời gian: {text!r} -> {seconds}s")
    return seconds


def _read_with_rapidocr(crop_bgr):
    engine = _get_engine()
    if not engine:
        return None
    big = cv2.resize(crop_bgr, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    result, _ = engine(big)
    if not result:
        logger.warning("RapidOCR không đọc được chữ trong vùng thời gian.")
        return None
    # Ưu tiên dòng có nhiều dấu ':' và dài nhất (vd '00:04:29')
    text = max((r[1] for r in result), key=lambda t: (t.count(":"), len(t)))
    seconds = extract_seconds(text)
    logger.info(f"RapidOCR đọc thời gian: {text!r} -> {seconds}s")
    return seconds


COUNT_RE = re.compile(r"(\d+)\s*/\s*(\d+)")


def march_panel_area(region):
    """Vùng góc trên-trái màn hình game chứa bảng "Hành quân" (tối đa 6 dòng)."""
    x, y, w, h = region
    s = config.TEMPLATE_SCALE
    return (x, y, min(w, int(600 * s)), min(h, int(650 * s)))


def count_march_icons(panel_bgr):
    """
    Đếm số đạo quân trên bảng Hành quân theo icon ở cuối mỗi dòng
    (▶▶ đang trở về, « đang huy động). None nếu chưa có ảnh icon nào.
    """
    icons = [p for p in config.MARCH_ICON_TEMPLATES if os.path.isfile(p)]
    if not icons:
        return None
    return sum(img_proc.count_template(panel_bgr, p, config.MARCH_ICON_CONFIDENCE)
               for p in icons)


def read_march_count(panel_bgr):
    """
    Đọc bộ đếm "Hành quân x/y" trong ảnh vùng bảng Hành quân.

    Tìm dòng chữ "Hành quân" bằng OCR, rồi lấy cụm "số/số" nằm cùng hàng
    (tránh nhầm với các cụm khác như thể lực "640/500" phía trên).

    Returns:
        (đang đi, tối đa) vd (4, 6), hoặc None nếu không đọc được.
    """
    engine = _get_engine()
    if not engine:
        return None
    s = config.TEMPLATE_SCALE
    result, _ = engine(panel_bgr)
    if not result:
        return None

    def center_y(box):
        return sum(p[1] for p in box) / len(box)

    anchors = [r for r in result if "quan" in r[1].lower() or "quân" in r[1].lower()]
    for anchor in anchors:
        m = COUNT_RE.search(anchor[1])          # OCR gộp "Hanh quan 4/6" thành 1 cụm
        if m:
            return int(m.group(1)), int(m.group(2))
        ay = center_y(anchor[0])
        same_row = [r for r in result
                    if COUNT_RE.fullmatch(r[1].strip()) and abs(center_y(r[0]) - ay) < 20 * s]
        if same_row:
            m = COUNT_RE.fullmatch(same_row[0][1].strip())
            return int(m.group(1)), int(m.group(2))
    return None


def read_march_time(region):
    """
    Đọc thời gian hành quân 1 chiều trong vùng client game region (x, y, w, h).
    Returns: số giây, hoặc None nếu không đọc được.
    """
    screen = img_proc.take_screenshot(region)
    score, icon = img_proc.match_template(screen, config.CLOCK_ICON_TEMPLATE)
    if icon is None or score < CLOCK_ICON_CONFIDENCE:
        logger.warning(f"Không tìm thấy icon đồng hồ (conf={score:.2f}).")
        return None

    s = config.TEMPLATE_SCALE
    x = icon[0] + int(CLOCK_ICON_X_OFFSET * s)
    y = icon[1] + int(CLOCK_ICON_Y_OFFSET * s)
    crop = screen[max(0, y):y + int(TIME_REGION_H * s), max(0, x):x + int(TIME_REGION_W * s)]
    if crop.size == 0:
        return None

    seconds = _read_with_gemini(crop)
    if seconds is None:
        seconds = _read_with_rapidocr(crop)
    return seconds

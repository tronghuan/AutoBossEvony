"""
march_time_reader.py
====================
Đọc thời gian hành quân từ nút "Hành quân" trong màn hình chuẩn bị xuất quân
bằng RapidOCR.

Cơ chế:
  1. Chụp ảnh client area của cửa sổ game (theo PID trong config.GAME_PID).
  2. Template matching tìm icon đồng hồ `hq4.png` (27x21) - icon cố định.
  3. Từ vị trí icon, tính vùng số thời gian nằm ngay bên phải icon.
  4. Dùng RapidOCR (offline, onnxruntime) để đọc dãy số `HH:MM:SS` hoặc `MM:SS`.
  5. Trả về tổng số giây (thời gian 1 chiều).

Yêu cầu:
  pip install rapidocr_onnxruntime
"""

import logging
import re
import base64
import os

import cv2
import numpy as np
import pyautogui
import requests
from dotenv import load_dotenv

import config
import window_locator

load_dotenv()  # đọc GEMINI_API_KEY từ file .env


# RapidOCR - import lười để tránh crash nếu chưa cài
_engine = None
def _get_engine():
    global _engine
    if _engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _engine = RapidOCR()
        except Exception as e:
            logging.getLogger(__name__).error(
                f"Không load được RapidOCR ({e}). Cài: "
                f"uv pip install rapidocr_onnxruntime")
            _engine = False
    return _engine if _engine else None


# Offset từ TÂM icon đồng hồ -> vùng số thời gian (hệ tọa độ client).
# Đo được: icon center (1060,952), vùng số thực tế x[1071,1147], y[941,962].
# Vì module tìm icon trong client area rồi áp offset tương đối, giá trị
# này là hằng số UI (không đổi dù kích thước cửa sổ đổi).
CLOCK_ICON_X_OFFSET = 5    # padding trái (trước chữ số) so với tâm icon
CLOCK_ICON_Y_OFFSET = -15  # padding trên so với tâm icon
# Kích thước vùng cắt chứa số thời gian (rộng, cao) - có padding, rộng hơn
# để RapidOCR không bị cắt chữ. Sau đó sẽ upscale trước khi OCR.
TIME_REGION_W = 100
TIME_REGION_H = 30

logger = logging.getLogger(__name__)


def _get_clock_icon_template():
    """Đường dẫn template icon đồng hồ, mặc định templates/hq4.png."""
    return getattr(config, "CLOCK_ICON_TEMPLATE",
                   config.TEMPLATES_DIR + "/hq4.png")


def _find_clock_icon(gw):
    """
    Tìm vị trí icon đồng hồ trong cửa sổ game.
    Chụp client area của cửa sổ game, template match hq4.png.

    Returns:
        (cx, cy, w, h) tâm & kích thước icon trong tọa độ CLIENT,
        hoặc None nếu không tìm thấy.
    """
    tpl_path = _get_clock_icon_template()
    tpl = cv2.imread(tpl_path)
    if tpl is None:
        logger.error(f"Không đọc được template icon đồng hồ: {tpl_path}")
        return None

    # Chụp client area của cửa sổ game theo PID
    region = (gw.left, gw.top, gw.width, gw.height)
    shot = pyautogui.screenshot(region=region)
    screen = cv2.cvtColor(np.array(shot), cv2.COLOR_RGB2BGR)

    tpl_gray = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY)
    screen_gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
    res = cv2.matchTemplate(screen_gray, tpl_gray, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)

    logger.debug(f"Icon đồng hồ confidence: {max_val:.3f}")
    if max_val < 0.8:
        logger.warning(f"Icon đồng hồ không khớp (conf={max_val:.2f}). "
                       f"Threshold 0.8.")
        return None, None

    h, w = tpl_gray.shape
    cx = max_loc[0] + w // 2
    cy = max_loc[1] + h // 2
    # Trả về cả ảnh client area + vị trí icon để tái sử dụng (tránh chụp lại)
    return (cx, cy, w, h), screen


def extract_seconds(text):
    """
    Chuyển chuỗi thời gian 'HH:MM:SS' / 'MM:SS' sang tổng số giây.
    Chỉ giữ các ký tự số và dấu hai chấm.
    """
    if not text:
        return None
    digits = re.sub(r"[^0-9:]", "", text)
    parts = digits.split(":")
    parts = [p for p in parts if p]  # bỏ rỗng
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        logger.warning(f"Không parse được thời gian: {text!r}")
        return None

    if len(nums) == 3:      # HH:MM:SS
        return nums[0]*3600 + nums[1]*60 + nums[2]
    elif len(nums) == 2:    # MM:SS
        return nums[0]*60 + nums[1]
    elif len(nums) == 1:    # SS (không có :)
        return nums[0]
    else:
        logger.warning(f"Định dạng thời gian không hợp lệ: {text!r}")
        return None


GEMINI_MODEL = "gemini-3.6-flash"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _read_with_gemini(crop_bgr):
    """
    Dùng Gemini Vision đọc con số thời gian từ ảnh vùng số (BGR, chưa cắt).
    Đọc ngữ nghĩa nên chính xác hơn RapidOCR với chữ số nhỏ trên nền game.

    Args:
        crop_bgr: ảnh numpy BGR vùng chứa dãy thời gian.

    Returns:
        int (tổng số giây 1 chiều) nếu đọc được, ngược lại None.
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        logger.warning("Không có GEMINI_API_KEY -> bỏ qua Gemini.")
        return None

    # Upscale 3x để Gemini nhìn rõ hơn
    import cv2 as _cv2
    big = _cv2.resize(crop_bgr, None, fx=3, fy=3, interpolation=_cv2.INTER_CUBIC)

    # Mã hóa ảnh base64
    ok, buf = _cv2.imencode(".png", big)
    if not ok:
        logger.warning("Không encode được ảnh cho Gemini.")
        return None
    b64 = base64.b64encode(buf.tobytes()).decode("utf-8")
    mime = "image/png"

    url = f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent"
    headers = {"Content-Type": "application/json"}
    params = {"key": api_key}
    payload = {
        "contents": [{
            "parts": [
                {"text": (
                    "Đây là ảnh con số thời gian hành quân của game Evony "
                    "(nền vàng, chữ số trắng). Hãy đọc CHÍNH XÁC con số thời "
                    "gian dạng HH:MM:SS hoặc MM:SS hoặc M:SS trong ảnh. "
                    "Chỉ trả về đúng chuỗi thời gian, không giải thích gì thêm.")},
                {"inline_data": {"mime_type": mime, "data": b64}},
            ]
        }]
    }

    try:
        resp = requests.post(url, json=payload, headers=headers,
                             params=params, timeout=30)
        if resp.status_code != 200:
            logger.warning(f"Gemini HTTP {resp.status_code}: {resp.text[:200]}")
            return None
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        logger.warning(f"Lỗi gọi Gemini: {e}")
        return None

    seconds = extract_seconds(text)
    if seconds is not None:
        logger.info(f"Gemini đọc thời gian: {text!r} -> {seconds}s")
    else:
        logger.warning(f"Gemini trả không parse được: {text!r}")
    return seconds


def read_march_time(gw=None):
    """
    Đọc thời gian hành quân (1 chiều) từ nút "Hành quân".

    Ưu tiên dùng Gemini Vision (đọc ngữ nghĩa, chính xác). Nếu Gemini
    không có key / lỗi / đọc thất bại -> fallback sang RapidOCR.

    Args:
        gw: GameWindow từ window_locator. None -> tự tìm theo PID.

    Returns:
        int (tổng số giây 1 chiều) nếu đọc được, ngược lại None.
    """
    if gw is None:
        gw = window_locator.get_active_window_rect()
    if gw is None:
        logger.warning("Không có cửa sổ game để đọc thời gian.")
        return None

    icon, screen = _find_clock_icon(gw)
    if icon is None:
        logger.warning("Không tìm thấy icon đồng hồ -> không đọc được thời gian.")
        return None
    cx, cy, _, _ = icon

    # Tính vùng số thời gian (tọa độ client trong ảnh client area)
    tx = cx + CLOCK_ICON_X_OFFSET
    ty = cy + CLOCK_ICON_Y_OFFSET
    x, y, w, h = tx, ty, TIME_REGION_W, TIME_REGION_H

    # Cắt vùng số từ ảnh client area đã chụp (tái sử dụng screen)
    crop = screen[max(0, y):y+h, max(0, x):x+w]
    if crop.size == 0:
        logger.warning("Vùng cắt số thời gian rỗng.")
        return None

    # 1) ƯU TIÊN: dùng Gemini Vision đọc (ngữ nghĩa, chính xác hơn)
    seconds = _read_with_gemini(crop)
    if seconds is not None:
        return seconds

    # 2) FALLBACK: dùng RapidOCR
    engine = _get_engine()
    if not engine:
        logger.error("RapidOCR chưa sẵn sàng.")
        return None

    # Upscale 3x để RapidOCR nhận diện chữ số tốt hơn (ảnh nhỏ khó đọc)
    crop_big = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    tmp = "hq_time_tmp.png"
    cv2.imwrite(tmp, crop_big)
    result, _ = engine(tmp)

    if not result:
        logger.warning("RapidOCR không đọc được chữ trong vùng thời gian.")
        return None

    # Lấy dòng text là dãy thời gian: ưu tiên dòng có nhiều dấu ':' nhất
    # và nhiều chữ số nhất (thường là '00:04:29' / '04:29').
    texts = [r[1] for r in result]
    def score(t):
        return (t.count(':'), len(t))
    full = max(texts, key=score) if texts else ""
    seconds = extract_seconds(full)
    if seconds is not None:
        logger.info(f"RapidOCR đọc thời gian: {full!r} -> {seconds}s")
    else:
        logger.warning(f"Không trích được giây từ: {texts}")
    return seconds

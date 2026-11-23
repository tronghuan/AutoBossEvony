"""
image_processor.py
==================
Chụp màn hình & tìm ảnh mẫu (template matching) bằng OpenCV, so khớp theo ẢNH MÀU
(icon Chào sẵn sàng / hoàn thành giống nhau về hình, khác nhau về màu vàng / bạc).

Chụp theo tọa độ màn hình ảo (all_screens=True) nên game đặt ở màn hình
nào (laptop hay màn hình rời) cũng chụp được.
"""

import logging
import os
from functools import lru_cache

import cv2
import numpy as np
from PIL import ImageGrab

import config

logger = logging.getLogger(__name__)


def take_screenshot(region):
    """Chụp vùng (x, y, w, h) theo tọa độ màn hình, trả về ảnh BGR."""
    x, y, w, h = region
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


@lru_cache(maxsize=None)
def load_template(path, scale=1.0, rows=None):
    """
    Đọc template (ảnh màu BGR), chỉ lấy `rows` hàng phía trên nếu có, phóng theo scale.
    None nếu không đọc được.
    """
    if not os.path.exists(path):
        return None
    # imdecode thay cho imread: đọc được cả đường dẫn có dấu
    tpl = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if tpl is None:
        logger.error(f"Không thể đọc template: {path}")
        return None
    if rows:
        tpl = tpl[:rows]
    if scale != 1.0:
        tpl = cv2.resize(tpl, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return tpl


def match_template(screen_bgr, template_path, scale=None, rows=None):
    """Trả về (độ khớp, (x, y) tâm trong ảnh) của chỗ khớp nhất."""
    tpl = load_template(template_path, config.TEMPLATE_SCALE if scale is None else scale, rows)
    if tpl is None or tpl.shape[0] > screen_bgr.shape[0] or tpl.shape[1] > screen_bgr.shape[1]:
        return 0.0, None
    res = cv2.matchTemplate(screen_bgr, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    h, w = tpl.shape[:2]
    return max_val, (max_loc[0] + w // 2, max_loc[1] + h // 2)


def match_any_scale(screen_bgr, template_path, scales, rows=None):
    """Thử ảnh mẫu ở nhiều tỉ lệ. Trả về (độ khớp, (x, y) tâm, scale) của tỉ lệ khớp nhất."""
    best = (0.0, None, None)
    for s in scales:
        score, pos = match_template(screen_bgr, template_path, s, rows)
        if score > best[0]:
            best = (score, pos, s)
    return best

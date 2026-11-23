"""
image_processor.py
==================
Chụp màn hình & tìm ảnh mẫu (template matching) bằng OpenCV.

Chụp theo tọa độ màn hình ảo (all_screens=True) nên game đặt ở màn hình
nào (laptop hay màn hình rời) cũng chụp được.
"""

import logging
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
def load_template(path, scale=1.0):
    """Đọc template (ảnh xám), phóng theo scale. None nếu không đọc được."""
    tpl = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if tpl is None:
        logger.error(f"Không thể đọc template: {path}")
        return None
    if scale != 1.0:
        tpl = cv2.resize(tpl, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return tpl


@lru_cache(maxsize=None)
def load_template_bgr(path, scale=None):
    """Đọc template dạng ảnh màu (dùng làm 'màn hình' khi tìm ảnh con trong ảnh)."""
    img = cv2.imread(path)
    s = config.TEMPLATE_SCALE if scale is None else scale
    if img is not None and s != 1.0:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img


def match_template(screen_bgr, template_path, scale=None):
    """Trả về (độ khớp, (x, y) tâm trong ảnh) của template tốt nhất."""
    tpl = load_template(template_path, config.TEMPLATE_SCALE if scale is None else scale)
    if tpl is None:
        return 0.0, None
    gray = cv2.cvtColor(screen_bgr, cv2.COLOR_BGR2GRAY)
    if tpl.shape[0] > gray.shape[0] or tpl.shape[1] > gray.shape[1]:
        return 0.0, None
    res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    h, w = tpl.shape
    return max_val, (max_loc[0] + w // 2, max_loc[1] + h // 2)


def count_template(screen_bgr, template_path, confidence):
    """Đếm số chỗ template xuất hiện trong ảnh (mỗi chỗ chỉ tính 1 lần)."""
    tpl = load_template(template_path, config.TEMPLATE_SCALE)
    if tpl is None:
        return 0
    gray = cv2.cvtColor(screen_bgr, cv2.COLOR_BGR2GRAY)
    if tpl.shape[0] > gray.shape[0] or tpl.shape[1] > gray.shape[1]:
        return 0
    res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
    h, w = tpl.shape
    count = 0
    while True:
        _, max_val, _, (mx, my) = cv2.minMaxLoc(res)
        if max_val < confidence:
            return count
        count += 1
        # xóa vùng quanh điểm vừa đếm để không đếm trùng
        res[max(0, my - h // 2):my + h // 2 + 1, max(0, mx - w // 2):mx + w // 2 + 1] = -1


def find_image_on_screen(template_path, region, confidence=0.85):
    """
    Tìm template trong vùng region (x, y, w, h) trên màn hình.

    Returns:
        (x, y) tọa độ MÀN HÌNH của tâm template nếu độ khớp >= confidence,
        ngược lại None.
    """
    screen = take_screenshot(region)
    score, pos = match_template(screen, template_path)
    logger.debug(f"Template {template_path}: {score:.3f} (ngưỡng {confidence})")
    if pos is None or score < confidence:
        return None
    center = (pos[0] + region[0], pos[1] + region[1])
    logger.info(f"Tìm thấy image tại {center} với confidence {score:.2f}")
    return center

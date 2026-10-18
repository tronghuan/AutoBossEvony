"""
image_processor.py
==================
Chụp màn hình & tìm ảnh mẫu (template matching) bằng OpenCV.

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
def load_template(path, scale=1.0):
    """Đọc template (ảnh xám), phóng theo scale. None nếu không đọc được."""
    if not os.path.exists(path):
        return None
    tpl = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if tpl is None:
        logger.error(f"Không thể đọc template: {path}")
        return None
    if scale != 1.0:
        tpl = cv2.resize(tpl, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return tpl


def _match(screen_bgr, template_path, scale):
    """Trả về (bản đồ độ khớp, (w, h) template) hoặc (None, None)."""
    tpl = load_template(template_path, config.TEMPLATE_SCALE if scale is None else scale)
    if tpl is None:
        return None, None
    gray = cv2.cvtColor(screen_bgr, cv2.COLOR_BGR2GRAY)
    if tpl.shape[0] > gray.shape[0] or tpl.shape[1] > gray.shape[1]:
        return None, None
    h, w = tpl.shape
    return cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED), (w, h)


def match_template(screen_bgr, template_path, scale=None):
    """Trả về (độ khớp, (x, y) tâm trong ảnh) của chỗ khớp nhất."""
    res, size = _match(screen_bgr, template_path, scale)
    if res is None:
        return 0.0, None
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    w, h = size
    return max_val, (max_loc[0] + w // 2, max_loc[1] + h // 2)


def find_all(screen_bgr, template_path, confidence):
    """
    Mọi chỗ template xuất hiện trong ảnh (mỗi chỗ chỉ tính 1 lần).
    Trả về list (độ khớp, (x, y) tâm, (w, h)) theo thứ tự đọc: trên->dưới, trái->phải.
    """
    res, size = _match(screen_bgr, template_path, None)
    if res is None:
        return []
    w, h = size
    found = []
    while True:
        _, max_val, _, (mx, my) = cv2.minMaxLoc(res)
        if max_val < confidence:
            break
        found.append((max_val, (mx + w // 2, my + h // 2), size))
        # xóa vùng quanh điểm vừa tìm để không tính trùng
        res[max(0, my - h // 2):my + h // 2 + 1, max(0, mx - w // 2):mx + w // 2 + 1] = -1
    # gom theo hàng (lệch nhau < nửa chiều cao nút coi như cùng hàng)
    found.sort(key=lambda f: (f[1][1] // max(1, h // 2), f[1][0]))
    return found


def changed_ratio(before_bgr, after_bgr, pixel_threshold=40):
    """Tỉ lệ điểm ảnh khác nhau rõ rệt giữa 2 ảnh cùng kích thước (0..1)."""
    if before_bgr.shape != after_bgr.shape:
        return 1.0
    diff = cv2.absdiff(cv2.cvtColor(before_bgr, cv2.COLOR_BGR2GRAY),
                       cv2.cvtColor(after_bgr, cv2.COLOR_BGR2GRAY))
    return float((diff > pixel_threshold).mean())


def mean_saturation(screen_bgr, center, size):
    """Độ bão hòa màu trung bình (0-255) của vùng kích thước size quanh center."""
    (cx, cy), (w, h) = center, size
    crop = screen_bgr[max(0, cy - h // 2):cy + h // 2, max(0, cx - w // 2):cx + w // 2]
    if crop.size == 0:
        return 0.0
    return float(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)[..., 1].mean())


def match_any_scale(screen_bgr, template_path, scales):
    """
    Thử ảnh mẫu ở nhiều tỉ lệ (mỗi user Windows có thể để cửa sổ game kích thước
    khác nhau). Trả về (độ khớp, (x, y) tâm, scale) của tỉ lệ khớp nhất.
    """
    best = (0.0, None, None)
    for s in scales:
        score, pos = match_template(screen_bgr, template_path, s)
        if score > best[0]:
            best = (score, pos, s)
    return best

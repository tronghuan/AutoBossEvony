"""
image_processor.py
==================
Chụp màn hình & tìm ảnh mẫu (template matching) bằng OpenCV.

Chụp theo tọa độ màn hình ảo (all_screens=True) nên game đặt ở màn hình
nào (laptop hay màn hình rời) cũng chụp được.
"""

import logging
import os
from collections import namedtuple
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


def _frange(lo, hi, step):
    n = int(round((hi - lo) / step))
    return [round(lo + i * step, 4) for i in range(n + 1)]


def match_multiscale(gray, template_path, lo, hi, coarse=0.02, fine=0.0025, blur=1.0):
    """
    Tìm template ở nhiều tỉ lệ (vd nhãn boss: mỗi cửa sổ game zoom bản đồ khác nhau).
    Dò thô từ lo -> hi (bước `coarse`) rồi dò mịn quanh chỗ tốt nhất (bước `fine`).
    Làm mờ nhẹ cả 2 ảnh trước khi so: chữ game vẽ ở zoom khác không giống hệt ảnh
    mẫu thu nhỏ (đo được: không mờ 0.82, mờ 1.0 -> 0.96; nhãn sai vẫn <= 0.74).

    Returns: (độ khớp, góc trên-trái trong `gray`, tỉ lệ, template xám KHÔNG làm mờ ở tỉ lệ đó)
    """
    g = cv2.GaussianBlur(gray, (0, 0), blur) if blur else gray

    def at(s):
        tpl = load_template(template_path, s)
        if tpl is None or tpl.shape[0] > g.shape[0] or tpl.shape[1] > g.shape[1]:
            return (0.0, None, s, None)
        t = cv2.GaussianBlur(tpl, (0, 0), blur) if blur else tpl
        _, v, _, loc = cv2.minMaxLoc(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED))
        return (float(v), loc, s, tpl)

    best = max((at(s) for s in _frange(lo, hi, coarse)), key=lambda r: r[0])
    s0 = best[2]
    around = _frange(max(lo, s0 - coarse), min(hi, s0 + coarse), fine)
    return max([best] + [at(s) for s in around], key=lambda r: r[0])


def badge_score(gray, tpl, loc, pad=3):
    """
    Độ khớp RIÊNG vòng số level (phần đầu bên trái của ảnh nhãn tên boss), đo
    tại chỗ nhãn vừa tìm thấy (`loc` = góc trên-trái nhãn trong ảnh xám `gray`).
    Nhãn cùng tên khác level vẫn khớp cả nhãn ~0.9 nhưng vòng số chỉ ~0.3-0.55.
    """
    h = tpl.shape[0]
    bw = min(h + 4, tpl.shape[1])
    x, y = loc
    patch = gray[max(0, y - pad):y + h + pad, max(0, x - pad):x + bw + pad]
    if patch.shape[0] < h or patch.shape[1] < bw:
        return 0.0
    return float(cv2.matchTemplate(patch, tpl[:, :bw], cv2.TM_CCOEFF_NORMED).max())


# ok: là nhãn này; rival: (ảnh level khác cùng loại, điểm vòng số) khớp vòng số hơn, hoặc None
LabelMatch = namedtuple("LabelMatch", "ok score badge scale loc tpl rival")


def match_label(gray, label_path, lo, hi, siblings=(), label_conf=0.85, level_conf=0.80,
                rival_margin=0.0):
    """
    Tìm nhãn boss (vòng số level + tên) trong ảnh xám `gray`:
      1. cả nhãn khớp >= label_conf (dò tỉ lệ lo..hi),
      2. riêng vòng số khớp >= level_conf,
      3. không ảnh nhãn level KHÁC cùng loại (`siblings`) nào khớp vòng số hơn quá
         rival_margin - mỗi ảnh được dò ở tỉ lệ đúng của nó, trong vùng nhỏ quanh nhãn.
    Bước 3 cần vì vài chữ số rất giống nhau ở vòng số nhỏ (Người đá 3 và 5 khớp
    chéo 0.80-0.82), và nhãn khác level có thể khớp nhầm ở tỉ lệ sai.
    """
    score, loc, scale, tpl = match_multiscale(gray, label_path, lo, hi)
    if tpl is None:
        return LabelMatch(False, 0.0, 0.0, scale, None, None, None)
    badge = badge_score(gray, tpl, loc)
    if score < label_conf or badge < level_conf:
        return LabelMatch(False, score, badge, scale, loc, tpl, None)
    h, w = tpl.shape
    x0, y0 = max(0, loc[0] - w // 2), max(0, loc[1] - h)
    patch = gray[y0:loc[1] + 2 * h, x0:loc[0] + w + w // 2]
    for path in siblings:
        _, s_loc, _, s_tpl = match_multiscale(patch, path, lo, hi)
        if s_tpl is None:
            continue
        s_badge = badge_score(patch, s_tpl, s_loc)
        if s_badge > badge + rival_margin:
            return LabelMatch(False, score, badge, scale, loc, tpl,
                              (os.path.basename(path), s_badge))
    return LabelMatch(True, score, badge, scale, loc, tpl, None)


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

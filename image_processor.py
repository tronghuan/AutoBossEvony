"""
image_processor.py
==================
Xử lý ảnh & OCR cho Evony Auto Bot.
Dùng OpenCV (cv2) + numpy để tiền xử lý ảnh và pytesseract để đọc chữ.
"""

import cv2
import numpy as np
import pytesseract
import pyautogui
import logging
import re
import config

logger = logging.getLogger(__name__)

# Nếu tesseract không nằm trong PATH hệ thống, gỡ comment dòng dưới
# and chỉnh đường dẫn phù hợp:
# if hasattr(config, 'TESSERACT_CMD'):
#     pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD


def take_screenshot(region=None):
    """
    Chụp màn hình. Nếu region có giá trị (x, y, w, h) thì chỉ chụp vùng đó
    để tối ưu tốc độ.
    """
    if region:
        region_bgr = pyautogui.screenshot(region=region)
    else:
        region_bgr = pyautogui.screenshot()

    # Chuyển PIL Image sang OpenCV BGR format
    img = cv2.cvtColor(np.array(region_bgr), cv2.COLOR_RGB2BGR)
    return img


def preprocess_image_for_ocr(image):
    """
    Tiền xử lý ảnh trước khi đưa vào Tesseract OCR.

    Quy trình:
    1. Chuyển sang grayscale (ảnh xám)
    2. Áp dụng binary thresholding (chữ đen nền trắng / chữ trắng nền đen)
    3. Loại bỏ nhiễu dùng morphological operations

    Mục tiêu: Đảm bảo tỷ lệ đọc đúng ~100% dù nền game Evony có nhiều chi tiết lóa.

    Args:
        image: Ảnh dạng numpy array (BGR hoặc RGB)

    Returns:
        Ảnh nhị phân (binary) sẵn sàng cho OCR.
    """
    # Nếu ảnh có 3 kênh màu, chuyển sang grayscale
    if len(image.shape) == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image

    # Giảm nhiễu bằng Gaussian blur (có thể tune kernel size)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)

    # Binary thresholding - dùng THRESH_INV để chữ trắng trên nền đen
    # (Tesseract đọc tốt hơn với chữ sáng trên nền tối)
    # Thử nghiệm với cả THRESH thường và THRESH_OTSU nếu cần
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Morphological operation để nối các nét chữ bị đứt, làm chữ liền mạch
    kernel = np.ones((2, 2), np.uint8)
    processed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)

    logger.debug("Đã tiền xử lý ảnh cho OCR (grayscale + thresholding)")
    return processed


def ocr_read_text(image, region=None):
    """
    Đọc chữ từ ảnh dùng Tesseract sau khi tiền xử lý.

    Args:
        image: Ảnh numpy array.
        region: (x, y, w, h) nếu chỉ muốn đọc trong 1 vùng.

    Returns:
        Chuỗi text OCR đọc được.
    """
    if region is not None:
        x, y, w, h = region
        image = image[y:y+h, x:x+w]

    # Tiền xử lý ảnh
    processed = preprocess_image_for_ocr(image)

    # Cấu hình PSM: 7 = single line (danh sách ký tự cho giới hạn dạng yêu cầu)
    # Whitelist chỉ cho phép số và dấu 2 chấm để đọc thời gian chuẩn xác
    config_str = "--psm 7 -c tessedit_char_whitelist=0123456789:"

    # Nếu có TESSERACT_CMD trong config, gán đường dẫn
    if hasattr(config, 'TESSERACT_CMD'):
        pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD

    text = pytesseract.image_to_string(processed, config=config_str)
    logger.debug(f"OCR text đọc được: {text.strip()!r}")
    return text.strip()


def extract_march_time(text):
    """
    Trích xuất thời gian hành quân từ chuỗi OCR.

    Regex hỗ trợ cả 2 định dạng thời gian của Evony:
    - MM:SS  -> ví dụ "05:30"
    - HH:MM:SS -> ví dụ "00:05:45"

    Args:
        text: Chuỗi text OCR trả về.

    Returns:
        Tổng số giây (int) nếu tìm thấy, ngược lại trả về None.
    """
    # Pattern cho định dạng HH:MM:SS (ưu tiên kiểm tra trước)
    pattern_full = r"(\d{2,}):(\d{2}):(\d{2})"
    # Pattern cho định dạng MM:SS
    pattern_short = r"(?<!:)(\d{2}):(\d{2})(?!:)"
    # Pattern cho chỉ MM:SS hoặc HH:MM:SS - ánh xạ tên nhóm
    pattern_combined = r"(?:(\d{1,2}):)?(\d{2}):(\d{2})"

    # Thử định dạng đầy đủ trước
    m = re.search(pattern_full, text)
    if m:
        h, min_, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
        total = h * 3600 + min_ * 60 + s
        logger.info(f"Đọc được thời gian: {h:02d}:{min_:02d}:{s:02d} -> Chờ {total} giây")
        return total

    # Thử định dạng ngắn
    m = re.search(pattern_short, text)
    if m:
        min_, s = int(m.group(1)), int(m.group(2))
        total = min_ * 60 + s
        logger.info(f"Đọc được thời gian: {min_:02d}:{s:02d} -> Chờ {total} giây")
        return total

    logger.warning(f"Không nhận diện được định dạng thời gian từ: {text!r}")
    return None


def find_image_on_screen(template_path, region=None, confidence=0.85):
    """
    Tìm kiếm 1 template (ảnh mẫu) trên màn hình dùng Template Matching.

    Args:
        template_path: Đường dẫn đến file ảnh template (PNG).
        region: (x, y, w, h) vùng giới hạn tìm kiếm để tối ưu tốc độ.
                Đặt None để tìm trên toàn màn hình.
        confidence: Ngưỡng độ tin cậy (0.0 - 1.0). Càng cao càng khắt khe.

    Returns:
        Tuple (x, y) tọa độ tâm của template nếu tìm thấy, ngược lại None.
    """
    # Đọc template
    template = cv2.imread(template_path)
    if template is None:
        logger.error(f"Không thể đọc template: {template_path}")
        return None

    # Chụp màn hình (toàn màn hình hoặc theo region)
    screen = take_screenshot(region)

    template_gray = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
    if len(screen.shape) == 3:
        screen_gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
    else:
        screen_gray = screen

    # Template matching
    res = cv2.matchTemplate(screen_gray, template_gray, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)

    logger.debug(f"Template match confidence: {max_val:.3f} (threshold: {confidence})")

    if max_val >= confidence:
        h, w = template_gray.shape
        center_x = max_loc[0] + w // 2
        center_y = max_loc[1] + h // 2

        # Nếu có region, cộng offset vào tọa độ
        if region:
            center_x += region[0]
            center_y += region[1]

        logger.info(f"Tìm thấy image tại ({center_x}, {center_y}) với confidence {max_val:.2f}")
        return (center_x, center_y)

    logger.debug("Không tìm thấy template trên màn hình.")
    return None


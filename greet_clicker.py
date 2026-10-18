"""
greet_clicker.py
=================
Tự động tìm PID của Evony.exe, dùng Gemini Vision để kiểm tra màn hình game
hiện tại có khớp với ảnh mẫu `greet/greet.png` (icon lời chào/quà) không.

Nếu khớp, lặp lại (REPEAT_COUNT lần, mặc định 4) chu trình:
    1. Chờ X giây (tùy chỉnh bằng --wait, mặc định WAIT_SECONDS).
    2. Click vào đúng vị trí icon vừa khớp.
    3. Tìm & match `greet/step1.png` trên màn hình (chờ UI đổi trạng thái),
       rồi click vào vị trí phía TRÊN điểm đó 100px.
    4. Tìm & match `greet/step2.png` trên màn hình.
    5. Quay lại bước 1.

Cách dùng:
    uv run python greet_clicker.py
    uv run python greet_clicker.py --wait 90          # tùy chỉnh thời gian chờ X giây
    uv run python greet_clicker.py --wait 90 --repeat 6

Cấu hình:
    GEMINI_API_KEY phải có trong file .env (đã có sẵn trong project này).
"""

import argparse
import base64
import io
import logging
import os
import re
import sys
import time

import psutil
import pyautogui
import requests
from dotenv import load_dotenv

import image_processor
import window_locator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

PROCESS_NAME = "evony.exe"
GREET_DIR = os.path.join(os.path.dirname(__file__), "greet")
GREET_IMAGE_PATH = os.path.join(GREET_DIR, "greet.png")
STEP1_IMAGE_PATH = os.path.join(GREET_DIR, "step1.png")
STEP2_IMAGE_PATH = os.path.join(GREET_DIR, "step2.png")

GEMINI_MODEL = "gemini-3.6-flash"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

WAIT_SECONDS = 65        # X giây - thời gian chờ đầu mỗi chu trình, tùy chỉnh bằng --wait
ABOVE_OFFSET_Y = 100     # click lệch lên trên 100px so với điểm match
REPEAT_COUNT = 10         # số chu trình lặp lại, tùy chỉnh bằng --repeat
MAX_STEP2_CLICKS = 20    # giới hạn an toàn, tránh lặp vô hạn nếu step2.png luôn khớp

# Tìm & match template thay cho chờ cố định: thử tối đa WAIT_TEMPLATE_ATTEMPTS
# lần, mỗi lần cách nhau WAIT_TEMPLATE_DELAY giây.
WAIT_TEMPLATE_CONFIDENCE = 0.8
WAIT_TEMPLATE_ATTEMPTS = 10
WAIT_TEMPLATE_DELAY = 0.5


def find_pid_by_name(process_name: str):
    """Quét toàn bộ tiến trình đang chạy, tìm PID theo tên process (không phân biệt hoa thường)."""
    target = process_name.lower()
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info["name"] or "").lower()
            if name == target:
                return proc.info["pid"]
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return None


def get_api_key() -> str:
    load_dotenv()
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        logger.error("Thiếu GEMINI_API_KEY trong file .env")
        sys.exit(1)
    return key


def encode_png(path_or_image) -> str:
    """Trả về base64 của ảnh. Nhận đường dẫn file hoặc PIL.Image."""
    if isinstance(path_or_image, str):
        with open(path_or_image, "rb") as f:
            return base64.b64encode(f.read()).decode()
    buf = io.BytesIO()
    path_or_image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def ask_gemini_match(screenshot, greet_b64: str, api_key: str, region_offset):
    """
    Gửi screenshot + ảnh mẫu greet.png lên Gemini, hỏi xem icon trong ảnh mẫu
    có xuất hiện trên screenshot không, và nếu có thì ở tọa độ pixel nào
    (tính trên chính screenshot đã gửi).

    Returns:
        (x, y) tọa độ TRÊN SCREENSHOT nếu khớp, None nếu không khớp.
    """
    screenshot_b64 = encode_png(screenshot)

    prompt = (
        "Ảnh thứ 2 (ảnh mẫu) là một icon nhỏ cần tìm trong ảnh thứ 1 (screenshot game Evony).\n"
        f"Ảnh thứ 1 có kích thước {screenshot.width}x{screenshot.height} pixel "
        "(góc trên-trái = (0,0)).\n"
        "Hãy xác định icon trong ảnh thứ 2 có xuất hiện ở đâu đó trong ảnh thứ 1 không "
        "(cho phép khác biệt nhỏ về màu sắc/độ sáng/kích thước, miễn là cùng icon).\n"
        "Nếu CÓ, trả về tọa độ pixel (x, y) của TÂM icon đó trên ảnh thứ 1, "
        "theo đúng dạng: MATCH=(X,Y)\n"
        "Nếu KHÔNG xuất hiện, trả về: MATCH=NONE\n"
        "KHÔNG trả lời gì khác ngoài dòng kết quả trên."
    )

    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/png", "data": screenshot_b64}},
                {"inline_data": {"mime_type": "image/png", "data": greet_b64}},
            ]
        }]
    }

    try:
        resp = requests.post(
            GEMINI_URL, json=payload,
            headers={"Content-Type": "application/json"},
            params={"key": api_key}, timeout=120,
        )
        resp.raise_for_status()
    except Exception as e:
        logger.error(f"Lỗi gọi Gemini: {e}")
        return None

    try:
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError):
        logger.error(f"Phản hồi Gemini không có text: {resp.text[:2000]}")
        return None
    logger.info(f"Gemini trả về: {text.strip()}")

    m = re.search(r"MATCH\s*=\s*\((\d+)\s*,\s*(\d+)\)", text)
    if not m:
        return None

    x, y = int(m.group(1)), int(m.group(2))
    return (x, y)


def wait_for_template(template_path, region, desc):
    """
    Tìm 1 template trên màn hình, thử lại WAIT_TEMPLATE_ATTEMPTS lần
    (cách nhau WAIT_TEMPLATE_DELAY giây) cho tới khi khớp.
    Dùng thay cho việc chờ cố định (time.sleep) - chờ đúng tới khi UI đổi
    trạng thái thật, không chờ dư/thiếu thời gian.

    Returns:
        (x, y) tọa độ MÀN HÌNH nếu khớp, None nếu hết số lần thử mà vẫn
        không thấy (log cảnh báo nhưng không dừng script).
    """
    for _ in range(WAIT_TEMPLATE_ATTEMPTS):
        pos = image_processor.find_image_on_screen(
            template_path, region=region, confidence=WAIT_TEMPLATE_CONFIDENCE,
        )
        if pos:
            logger.info(f"Đã khớp {desc} tại {pos}")
            return pos
        time.sleep(WAIT_TEMPLATE_DELAY)

    logger.warning(
        f"Không khớp {desc} ({template_path}) sau "
        f"{WAIT_TEMPLATE_ATTEMPTS * WAIT_TEMPLATE_DELAY:.1f}s, vẫn tiếp tục."
    )
    return None


def parse_args():
    parser = argparse.ArgumentParser(description="Tự động click icon greet.png trong Evony")
    parser.add_argument("--wait", type=int, default=WAIT_SECONDS,
                        help=f"Số giây chờ (X) đầu mỗi chu trình trước khi click (mặc định {WAIT_SECONDS})")
    parser.add_argument("--repeat", type=int, default=REPEAT_COUNT,
                        help=f"Số chu trình lặp lại (mặc định {REPEAT_COUNT})")
    return parser.parse_args()


def main():
    args = parse_args()
    api_key = get_api_key()

    if not os.path.isfile(GREET_IMAGE_PATH):
        logger.error(f"Không tìm thấy ảnh mẫu: {GREET_IMAGE_PATH}")
        sys.exit(1)
    greet_b64 = encode_png(GREET_IMAGE_PATH)

    pid = find_pid_by_name(PROCESS_NAME)
    if pid is None:
        logger.error(f"Không tìm thấy tiến trình '{PROCESS_NAME}' đang chạy.")
        sys.exit(1)
    logger.info(f"Đã tìm thấy '{PROCESS_NAME}' với PID={pid}")

    game_window = window_locator.find_window_by_pid(pid)
    if game_window is None:
        logger.error("Không tìm thấy cửa sổ game theo PID. Dừng lại.")
        sys.exit(1)

    window_locator.activate_window(game_window)
    time.sleep(0.5)

    logger.info("Đang chụp màn hình cửa sổ game để so khớp với greet.png...")
    region = (game_window.left, game_window.top, game_window.width, game_window.height)
    screenshot = pyautogui.screenshot(region=region)

    match = ask_gemini_match(screenshot, greet_b64, api_key, region)
    if match is None:
        logger.info("Không khớp với greet.png trên màn hình hiện tại. Kết thúc.")
        return

    rel_x, rel_y = match
    # Tọa độ Gemini trả về là tương đối trong screenshot -> cộng offset cửa sổ
    # để ra tọa độ MÀN HÌNH thật.
    screen_x = game_window.left + rel_x
    screen_y = game_window.top + rel_y
    above_x, above_y = screen_x, screen_y - ABOVE_OFFSET_Y
    logger.info(f"Đã khớp greet.png tại tọa độ màn hình ({screen_x}, {screen_y})")

    for i in range(1, args.repeat + 1):
        logger.info(f"--- Chu trình {i}/{args.repeat} ---")

        logger.info(f"Chờ {args.wait}s...")
        time.sleep(args.wait)

        logger.info(f"Click vào vị trí match ({screen_x}, {screen_y})")
        pyautogui.moveTo(screen_x, screen_y, duration=0.2)
        pyautogui.click(screen_x, screen_y)

        wait_for_template(STEP1_IMAGE_PATH, region, "step1.png")

        logger.info(f"Click vào vị trí phía trên {ABOVE_OFFSET_Y}px: ({above_x}, {above_y})")
        pyautogui.moveTo(above_x, above_y, duration=0.2)
        pyautogui.click(above_x, above_y)

        step2_pos = wait_for_template(STEP2_IMAGE_PATH, region, "step2.png")
        if step2_pos is None:
            logger.info("Không khớp step2.png, click lại cùng vị trí rồi match lại (không sang chu trình mới)")
            pyautogui.moveTo(above_x, above_y, duration=0.2)
            pyautogui.click(above_x, above_y)
            step2_pos = wait_for_template(STEP2_IMAGE_PATH, region, "step2.png")

        clicks = 0
        while step2_pos and clicks < MAX_STEP2_CLICKS:
            step2_above_x, step2_above_y = step2_pos[0], step2_pos[1] - ABOVE_OFFSET_Y
            logger.info(f"Click vào vị trí phía trên {ABOVE_OFFSET_Y}px so với step2: ({step2_above_x}, {step2_above_y})")
            pyautogui.moveTo(step2_above_x, step2_above_y, duration=0.2)
            pyautogui.click(step2_above_x, step2_above_y)
            clicks += 1

            step2_pos = wait_for_template(STEP2_IMAGE_PATH, region, "step2.png")

        if clicks >= MAX_STEP2_CLICKS:
            logger.warning(f"Đã click {MAX_STEP2_CLICKS} lần mà step2.png vẫn khớp, dừng kiểm tra để tránh lặp vô hạn.")
        else:
            logger.info("step2.png không còn khớp, kết thúc kiểm tra.")

    logger.info("Hoàn tất.")


if __name__ == "__main__":
    main()

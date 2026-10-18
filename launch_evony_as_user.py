"""
launch_evony_as_user.py
=======================
Khởi động Evony bằng tài khoản Windows khác (tương đương Shift + chuột phải
-> "Run as different user" -> nhập user/password -> OK), sau đó chờ game load
xong và đưa cửa sổ game lên foreground.

Thay vì giả lập click menu (dễ hỏng khi đổi ngôn ngữ / vị trí cửa sổ), script
gọi thẳng API CreateProcessWithLogonW — đây chính là API mà hộp thoại
"Run as different user" dùng bên dưới.

Sau khi game ổn định, mở Black Market (thử tối đa 3 lần):
    nhấn M -> chờ vài giây -> nhấn M
    -> dùng Gemini tìm images/Market.png trên màn hình, nếu có thì click vào
    -> dùng Gemini tìm images/BlackMarket.png trên màn hình
    -> nếu khớp: click vào đó rồi chạy test_match_prices.py
    -> nếu hết 3 lần vẫn không khớp: báo lỗi và thoát.

Cách dùng:
    uv run python launch_evony_as_user.py
    uv run python launch_evony_as_user.py --timeout 180
    uv run python launch_evony_as_user.py --m-wait 5   # chờ 5s giữa 2 lần nhấn M
    uv run python launch_evony_as_user.py --capture-wait 8   # chờ 8s trước khi chụp màn hình

Cấu hình (.env):
    EVONY_RUNAS_USER=kenvin.no1
    EVONY_RUNAS_PASSWORD=...
"""

import argparse
import ctypes
import logging
import os
import subprocess
import sys
import time
from ctypes import wintypes

import psutil
import pyautogui
import win32gui
from dotenv import load_dotenv
from PIL import ImageGrab, ImageStat

import greet_clicker
import window_locator

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(PROJECT_DIR, "launch_evony.log")
DEBUG_DIR = os.path.join(PROJECT_DIR, "debug_launch")  # ảnh chụp đã gửi Gemini

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    handlers=[logging.StreamHandler(),
                              logging.FileHandler(LOG_FILE, encoding="utf-8")],
                    force=True)  # greet_clicker đã gọi basicConfig trước, phải ghi đè
logger = logging.getLogger(__name__)

EVONY_DIR = r"C:\Program Files (x86)\Evony"
EVONY_EXE = os.path.join(EVONY_DIR, "evony.exe")

MARKET_IMAGE = os.path.join(PROJECT_DIR, "images", "Market.png")
BLACK_MARKET_IMAGE = os.path.join(PROJECT_DIR, "images", "BlackMarket.png")
TEST_MATCH_PRICES = os.path.join(PROJECT_DIR, "test_match_prices.py")

M_WAIT_SECONDS = 3            # chờ giữa 2 lần nhấn M, tùy chỉnh bằng --m-wait
BEFORE_CLICK_WAIT = 3         # chờ sau khi di chuột tới Market rồi mới click
CLICK_HOLD = 0.15             # giữ chuột bao lâu giữa nhấn và nhả
AFTER_CLICK_WAIT = 2         # chờ UI cập nhật sau mỗi lần click
MAX_ATTEMPTS = 3
CAPTURE_WAIT_SECONDS = 5      # chờ game vẽ xong trước khi chụp, tùy chỉnh bằng --capture-wait
BLANK_RETRIES = 5             # số lần chụp lại khi ảnh trắng/đồng màu
BLANK_RETRY_WAIT = 2          # chờ giữa các lần chụp lại
BLANK_STDDEV = 5              # độ lệch chuẩn điểm ảnh dưới mức này = ảnh trơn (trắng/đen)

LOGON_WITH_PROFILE = 0x00000001
CREATE_NEW_CONSOLE = 0x00000010
CREATE_UNICODE_ENVIRONMENT = 0x00000400


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
    ]


def run_as_user(exe_path, username, password, domain="."):
    """
    Chạy exe_path dưới tài khoản username (domain "." = tài khoản local).

    Returns:
        PID của tiến trình vừa tạo.
    """
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(si)
    pi = PROCESS_INFORMATION()
    # Command line phải là buffer ghi được, exe có dấu cách nên bọc ngoặc kép
    cmdline = ctypes.create_unicode_buffer(f'"{exe_path}"')

    ok = advapi32.CreateProcessWithLogonW(
        username, domain, password,
        LOGON_WITH_PROFILE,
        None, cmdline,
        CREATE_NEW_CONSOLE | CREATE_UNICODE_ENVIRONMENT,
        None, os.path.dirname(exe_path),
        ctypes.byref(si), ctypes.byref(pi),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(err, f"CreateProcessWithLogonW thất bại: "
                           f"{ctypes.FormatError(err)}")

    kernel32.CloseHandle(pi.hThread)
    kernel32.CloseHandle(pi.hProcess)
    return pi.dwProcessId


def _candidate_pids(root_pid):
    """PID gốc + các tiến trình con (phòng khi evony.exe là launcher)."""
    pids = [root_pid]
    try:
        pids += [c.pid for c in psutil.Process(root_pid).children(recursive=True)]
    except psutil.NoSuchProcess:
        pass
    return pids


def _evony_pids_started_after(t0):
    """Fallback: mọi tiến trình evony.exe khởi động sau thời điểm t0."""
    pids = []
    for p in psutil.process_iter(["name", "create_time"]):
        name = (p.info["name"] or "").lower()
        if name == "evony.exe" and (p.info["create_time"] or 0) >= t0 - 1:
            pids.append(p.pid)
    return pids


def wait_for_game_window(root_pid, started_at, timeout, settle_seconds):
    """
    Chờ tới khi cửa sổ game xuất hiện và kích thước ổn định (game load xong
    splash -> cửa sổ chính) trong settle_seconds giây.
    """
    deadline = time.time() + timeout
    last_size, stable_since = None, None

    while time.time() < deadline:
        pids = set(_candidate_pids(root_pid)) | set(_evony_pids_started_after(started_at))
        windows = [w for w in (window_locator.find_window_by_pid(p) for p in pids) if w]
        if windows:
            win = max(windows, key=lambda w: w.width * w.height)
            size = (win.width, win.height)
            if size != last_size:
                last_size, stable_since = size, time.time()
            elif time.time() - stable_since >= settle_seconds:
                return win
        time.sleep(1)
    return None


def capture_window(hwnd):
    """
    Chụp vùng cửa sổ game. Dùng all_screens=True để chụp được cả khi cửa sổ
    nằm ở màn hình phụ (tọa độ âm).

    Returns:
        (ảnh PIL, left, top) — left/top để đổi tọa độ trong ảnh ra tọa độ màn hình.
    """
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    img = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
    return img, left, top


def game_click(x, y):
    """
    Click kiểu "người thật" cho game Unity: rê chuột vào điểm (lệch 1px rồi
    về đúng điểm để game nhận sự kiện di chuột), nhấn giữ CLICK_HOLD giây rồi
    nhả. pyautogui.click() nhấn-nhả gần như tức thì nên Unity hay bỏ qua.
    """
    pyautogui.moveTo(x + 1, y + 1)
    time.sleep(0.05)
    pyautogui.moveTo(x, y)
    time.sleep(0.1)
    pyautogui.mouseDown()
    time.sleep(CLICK_HOLD)
    pyautogui.mouseUp()


def _is_blank(img):
    """
    Ảnh gần như một màu (vd. màn hình trắng khi game đang chuyển cảnh).
    Chỉ xét phần giữa ảnh (bỏ 10% mỗi cạnh) để thanh tiêu đề / viền cửa sổ
    không làm sai kết quả.
    """
    w, h = img.size
    center = img.crop((w // 10, h // 10, w * 9 // 10, h * 9 // 10)).convert("RGB")
    return max(ImageStat.Stat(center).stddev) < BLANK_STDDEV


def capture_when_ready(hwnd, capture_wait):
    """
    Chờ capture_wait giây rồi chụp cửa sổ game. Nếu ảnh trắng trơn (game chưa
    vẽ xong) thì chờ thêm và chụp lại, tối đa BLANK_RETRIES lần.

    Returns:
        (ảnh PIL, left, top) như capture_window, hoặc None nếu ảnh vẫn trắng.
    """
    time.sleep(capture_wait)
    for i in range(1, BLANK_RETRIES + 1):
        screenshot, left, top = capture_window(hwnd)
        if not _is_blank(screenshot):
            return screenshot, left, top
        logger.warning(f"Ảnh chụp trắng trơn (lần {i}/{BLANK_RETRIES}), "
                       f"chờ {BLANK_RETRY_WAIT}s rồi chụp lại...")
        time.sleep(BLANK_RETRY_WAIT)
    return None


def find_and_click(hwnd, template_b64, name, api_key, capture_wait, wait_before_click=0):
    """
    Chờ game vẽ xong rồi chụp cửa sổ, hỏi Gemini vị trí ảnh mẫu; nếu khớp thì
    rê chuột tới, chờ wait_before_click giây rồi click.

    Returns:
        True nếu đã khớp và click, False nếu không khớp.
    """
    captured = capture_when_ready(hwnd, capture_wait)
    if captured is None:
        logger.warning(f"[{name}] Ảnh vẫn trắng sau {BLANK_RETRIES} lần chụp, bỏ qua lần này.")
        return False
    screenshot, left, top = captured

    # Debug: lưu ảnh đã gửi Gemini + trạng thái cửa sổ để tra nguyên nhân khi không khớp
    os.makedirs(DEBUG_DIR, exist_ok=True)
    shot_path = os.path.join(
        DEBUG_DIR, f"{time.strftime('%Y%m%d_%H%M%S')}_{os.path.splitext(name)[0]}.png")
    screenshot.save(shot_path)
    fg = win32gui.GetForegroundWindow()
    logger.info(
        f"[{name}] Ảnh gửi Gemini: {shot_path} "
        f"(size={screenshot.width}x{screenshot.height}, offset=({left},{top}), "
        f"game_foreground={fg == hwnd}, cửa_sổ_đang_active={win32gui.GetWindowText(fg)!r})")

    try:
        match = greet_clicker.ask_gemini_match(screenshot, template_b64, api_key, None)
    except Exception as e:
        logger.exception(f"[{name}] Không đọc được phản hồi Gemini: {e!r}")
        return False
    if match is None:
        logger.warning(f"Không khớp {name} trên màn hình. Xem ảnh: {shot_path}")
        return False

    screen_x, screen_y = left + match[0], top + match[1]
    logger.info(f"Đã khớp {name}, click tại ({screen_x}, {screen_y})"
                + (f" sau {wait_before_click}s" if wait_before_click else ""))
    pyautogui.moveTo(screen_x, screen_y)
    time.sleep(wait_before_click)
    game_click(screen_x, screen_y)
    time.sleep(AFTER_CLICK_WAIT)
    return True


def open_black_market(hwnd, m_wait, capture_wait):
    """
    Lặp tối đa MAX_ATTEMPTS lần: nhấn M -> chờ -> nhấn M -> Gemini tìm
    Market.png và click vào -> Gemini tìm BlackMarket.png và click vào.
    Bước nào không khớp thì sang lần thử tiếp theo (bắt đầu lại từ nhấn M).

    Returns:
        True nếu đã click được vào Black Market, False nếu hết số lần thử.
    """
    api_key = greet_clicker.get_api_key()
    market_b64 = greet_clicker.encode_png(MARKET_IMAGE)
    black_market_b64 = greet_clicker.encode_png(BLACK_MARKET_IMAGE)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        logger.info(f"--- Lần thử {attempt}/{MAX_ATTEMPTS} ---")
        window_locator.bring_window_to_front(hwnd)
        time.sleep(0.5)

        logger.info("Nhấn M")
        pyautogui.press("m")
        time.sleep(m_wait)
        logger.info("Nhấn M lần 2")
        pyautogui.press("m")
        time.sleep(1)

        if not find_and_click(hwnd, market_b64, "Market.png", api_key, capture_wait,
                              wait_before_click=BEFORE_CLICK_WAIT):
            continue
        if not find_and_click(hwnd, black_market_b64, "BlackMarket.png", api_key,
                              capture_wait):
            continue
        return True

    return False


def main():
    parser = argparse.ArgumentParser(description="Chạy Evony bằng tài khoản Windows khác")
    parser.add_argument("--timeout", type=int, default=120,
                        help="Thời gian tối đa chờ game khởi động (giây)")
    parser.add_argument("--settle", type=int, default=5,
                        help="Số giây cửa sổ phải ổn định mới coi là load xong")
    parser.add_argument("--m-wait", type=float, default=M_WAIT_SECONDS,
                        help="Số giây chờ giữa 2 lần nhấn phím M")
    parser.add_argument("--capture-wait", type=float, default=CAPTURE_WAIT_SECONDS,
                        help="Số giây chờ trước khi chụp màn hình gửi Gemini")
    args = parser.parse_args()

    load_dotenv()
    username = os.getenv("EVONY_RUNAS_USER")
    password = os.getenv("EVONY_RUNAS_PASSWORD")
    if not username or not password:
        logger.error("Thiếu EVONY_RUNAS_USER / EVONY_RUNAS_PASSWORD trong .env")
        sys.exit(1)
    if not os.path.isfile(EVONY_EXE):
        logger.error(f"Không tìm thấy {EVONY_EXE}")
        sys.exit(1)

    started_at = time.time()
    try:
        pid = run_as_user(EVONY_EXE, username, password)
    except OSError as e:
        logger.error(e)
        sys.exit(1)
    logger.info(f"Đã khởi động evony.exe dưới user {username!r}, PID={pid}")

    logger.info("Đang chờ game khởi động...")
    win = wait_for_game_window(pid, started_at, args.timeout, args.settle)
    if win is None:
        logger.error(f"Hết {args.timeout}s mà không thấy cửa sổ game.")
        sys.exit(1)

    if window_locator.bring_window_to_front(win.hwnd):
        logger.info(f"Đã đưa cửa sổ game lên màn hình: {win}")
    else:
        logger.warning("Không active được cửa sổ game.")

    if not open_black_market(win.hwnd, args.m_wait, args.capture_wait):
        logger.error(f"Không tìm thấy Black Market sau {MAX_ATTEMPTS} lần thử. Kết thúc.")
        sys.exit(1)

    logger.info("Chạy test_match_prices.py...")
    result = subprocess.run([sys.executable, TEST_MATCH_PRICES], cwd=PROJECT_DIR)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()

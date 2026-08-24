"""
click_test.py
=============
Tool test click chuột vào vị trí (X, Y) trên màn hình / trong cửa sổ game.

Cách dùng:
    uv run click_test.py [X] [Y]

Ví dụ (click vào 950, 506):
    uv run click_test.py 950 506

Các TÙY CHỌN (dòng lệnh):
    X, Y        : Tọa độ muốn click. Mặc định lấy CONFIG bên dưới.
    --absolute  : Click theo tọa độ MÀN HÌNH tuyệt đối (pyautogui).
    --window    : Click TRONG cửa sổ game dựa trên GAME_PID trong config.py
                  (dùng win32gui.PostMessage - không di chuyển chuột thật).
    --window-move: Click trong cửa sổ game nhưng KHÔNG active; chỉ in tọa độ.
    --list-windows: Liệt kê các cửa sổ tìm được theo PID.

Mặc định: nếu GAME_PID trong config.py > 0 thì dùng --window, ngược lại --absolute.
"""

import sys
import time
import logging

import pyautogui

import config
import window_locator

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)


# =======================================================
# GIÁ TRỊ MẶC ĐỊNH
# =======================================================
# Tọa độ bạn muốn click. Có thể đổi tại đây hoặc truyền qua dòng lệnh.
DEFAULT_X = 950
DEFAULT_Y = 506


def parse_args(argv):
    """Đọc tham số dòng lệnh đơn giản."""
    x, y = DEFAULT_X, DEFAULT_Y
    mode = None  # None = auto, 'absolute', 'window'

    for i, arg in enumerate(argv):
        if arg in ("--absolute",):
            mode = "absolute"
        elif arg in ("--window",):
            mode = "window"
        elif arg in ("--window-move",):
            mode = "window_move"
        elif arg in ("--list-windows",):
            return None, None, "list"
        else:
            try:
                val = int(arg)
                if i == 0:
                    x = val
                elif i == 1:
                    y = val
            except ValueError:
                pass

    return x, y, mode


def click_absolute(x, y):
    """Cách 1: Click theo tọa độ MÀN HÌNH tuyệt đối bằng pyautogui."""
    log.info(f"=> Click MÀN HÌNH tuyệt đối tại ({x}, {y})")
    pyautogui.moveTo(x, y, duration=0.2)
    time.sleep(0.3)
    pyautogui.click(x, y)
    log.info("   Đã click xong. Kiểm tra kết quả trên màn hình.")


def click_in_window(x, y):
    """Cách 2: Click TRONG cửa sổ game theo GAME_PID (không di chuột thật)."""
    gw = window_locator.get_active_window_rect()
    if gw is None:
        log.warning(
            "Không tìm thấy cửa sổ game (hoặc GAME_PID=0). "
            "Thử dùng --absolute."
        )
        return False

    log.info(f"=> Click TRONG cửa sổ game: {gw}")
    log.info(f"   Cửa sổ tại ({gw.left},{gw.top}), "
             f"kích thước {gw.width}x{gw.height}")

    # Tọa độ (X, Y) bạn đưa vào coi như tọa độ MÀN HÌNH.
    # Hàm click_window sẽ tự đổi sang client coord và click.
    window_locator.activate_window(gw)   # đưa cửa sổ lên foreground (nếu được)

    ok = window_locator.click_window(gw, x, y)
    if ok:
        log.info(f"   Đã gửi click màn hình ({x},{y}) -> cửa sổ game.")
    else:
        log.warning("   Click window thất bại (điểm ngoài client area).")
    return ok


def click_window_move(x, y):
    """Cách 3: Di chuyển & click trong cửa sổ nhưng in tọa độ client."""
    gw = window_locator.get_active_window_rect()
    if gw is None:
        log.warning("Không tìm thấy cửa sổ game.")
        return

    # Chuyển tọa độ MÀN HÌNH -> tọa độ CLIENT (tương đối trong cửa sổ)
    cx = x - gw.left
    cy = y - gw.top
    log.info(f"=> Cửa sổ game: {gw}")
    log.info(f"   Tọa độ màn hình ({x},{y}) -> client trong window: "
             f"({cx},{cy})")
    log.info("   Nếu muốn click ở vị trí CLIENT này, dùng pyautogui absolute "
             "với tọa độ màn hình thực tế.")


def list_windows():
    """Liệt kê các cửa sổ khớp với GAME_PID."""
    pid = getattr(config, "GAME_PID", 0)
    log.info(f"GAME_PID đang cấu hình = {pid}")
    gw = window_locator.find_window_by_pid(pid)
    if gw:
        log.info(f"Tìm thấy: {gw}")
        log.info(f"  -> Tọa độ màn hình click ({DEFAULT_X},{DEFAULT_Y}) "
                 f"nằm trong cửa sổ: "
                 f"{gw.left <= DEFAULT_X <= gw.right}, "
                 f"{gw.top <= DEFAULT_Y <= gw.bottom}")
    else:
        log.warning("Không tìm thấy cửa sổ theo PID này.")


def main():
    x, y, mode = parse_args(sys.argv[1:])

    if mode == "list":
        list_windows()
        return

    # Tự chọn mode nếu không chỉ định
    if mode is None:
        mode = "window" if getattr(config, "GAME_PID", 0) else "absolute"

    log.info("=" * 50)
    log.info(f"Click chuột tới vị trí ({x}, {y})")
    log.info(f"PID cấu hình: {getattr(config, 'GAME_PID', 0)}")
    if config.ENABLE_FAILSAFE:
        log.info("Failsafe BẬT: đưa chuột lên góc trên-trái để hủy giữa chừng.")
    log.info("=" * 50)

    # Đếm ngược 3s để bạn sẵn sàng
    log.info("Bắt đầu sau 3 giây...")
    time.sleep(3)

    if mode == "absolute":
        click_absolute(x, y)
    elif mode == "window":
        click_in_window(x, y)
    elif mode == "window_move":
        click_window_move(x, y)
    else:
        log.error(f"Mode không hợp lệ: {mode}")

    log.info("Xong.")


if __name__ == "__main__":
    main()

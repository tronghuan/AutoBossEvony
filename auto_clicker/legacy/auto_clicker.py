"""
auto_clicker.py
===============
Thay thế "Auto Mouse Click by MurGee" cho Evony: The King's Return, chạy ổn định hơn nhờ:
    - DPI-aware: tọa độ là pixel thật, không bị lệch do Windows scale.
    - Trước mỗi click: kiểm tra điểm click đúng là cửa sổ evony.exe (không bị cửa sổ khác che),
      nếu không thì tự đưa game lên foreground rồi thử lại.
    - Click "giống người": di chuột -> chờ -> nhấn giữ vài chục ms -> nhả (game hay bỏ qua click quá nhanh).
    - Kiểm tra con trỏ đã tới đúng vị trí trước khi nhấn.
    - Phím tắt: F8 tạm dừng / tiếp tục, F9 dừng hẳn. Kéo chuột vào góc trên-trái màn hình cũng dừng.

Danh sách thao tác lưu trong auto_clicker_actions.json (tạo khi bạn chọn tọa độ lần đầu).
Tọa độ là tọa độ màn hình tuyệt đối (màn hình chính 2560x1440 bắt đầu tại 0,0) — giống MurGee.

Cách dùng:
    uv run python auto_clicker.py                 # chạy theo file actions, lặp "repeat" lần
    uv run python auto_clicker.py --repeat 0      # lặp vô hạn
    uv run python auto_clicker.py --pick          # chọn lại tọa độ ngay
    uv run python auto_clicker.py --yes           # dùng tọa độ đã lưu, chạy luôn không hỏi

Chọn tọa độ (tool KHÔNG bắt click chuột — bạn vẫn click trong game để mở menu/hiện nút):
    F6 = đánh dấu vị trí con trỏ, F7 = lưu cho vị trí thứ N, F6 lại = chọn chỗ khác,
    F10 = xong & lưu file, F9 = hủy.
    uv run python auto_clicker.py --actions other.json

Lưu ý: nếu game chạy bằng quyền Administrator thì terminal chạy script cũng phải "Run as administrator",
nếu không Windows sẽ chặn click (UIPI).
"""

import argparse
import ctypes
import json
import logging
import os
import sys
import time
import winsound

import psutil
import win32api
import win32con
import win32gui
import win32process

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("auto_clicker")

PROCESS_NAME = "evony.exe"
DEFAULT_ACTIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "auto_clicker_actions.json")

# Giống bảng MurGee trong ảnh: 4 click trái, mỗi click chờ 1000ms, lặp 100 lần
DEFAULT_CONFIG = {
    "repeat": 100,
    "delay_between_rounds_ms": 0,
    "actions": [
        {"x": 1071, "y": 590, "delay_ms": 4000, "button": "left", "comment": "Evony: The King's Return"},
        {"x": 997, "y": 392, "delay_ms": 1000, "button": "left", "comment": "Evony: The King's Return"},
        {"x": 1293, "y": 1041, "delay_ms": 1000, "button": "left", "comment": "Evony: The King's Return"},
        {"x": 1472, "y": 1278, "delay_ms": 1000, "button": "left", "comment": "Evony: The King's Return"},
    ],
}

KEY_PICK = win32con.VK_F6
KEY_PAUSE = win32con.VK_F8
KEY_STOP = win32con.VK_F9
KEY_SAVE = win32con.VK_F7
KEY_DONE = win32con.VK_F10

PRESS_HOLD_SEC = 0.06    # thời gian giữ chuột khi click
SETTLE_SEC = 0.08        # chờ sau khi di chuột, trước khi nhấn
GA_ROOT = 2


class StopRequested(Exception):
    pass


def set_dpi_aware():
    """Để tọa độ chuột/cửa sổ là pixel vật lý (giống MurGee), không bị Windows scale."""
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()


def key_pressed(vk):
    """True nếu phím vừa được nhấn kể từ lần kiểm tra trước."""
    return bool(win32api.GetAsyncKeyState(vk) & 0x0001)


# ---------------------------------------------------------------- cửa sổ game

def evony_pids():
    pids = set()
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == PROCESS_NAME:
            pids.add(p.pid)
    return pids


def evony_windows(pids):
    """Các cửa sổ top-level đang hiển thị thuộc evony.exe."""
    result = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd):
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid in pids:
                result.append(hwnd)
        return True

    win32gui.EnumWindows(cb, None)
    return result


def window_at(x, y):
    hwnd = win32gui.WindowFromPoint((x, y))
    return ctypes.windll.user32.GetAncestor(hwnd, GA_ROOT) if hwnd else 0


def is_evony_at(x, y, pids):
    root = window_at(x, y)
    if not root:
        return False
    _, pid = win32process.GetWindowThreadProcessId(root)
    return pid in pids


def window_containing(x, y, hwnds):
    for hwnd in hwnds:
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        if left <= x < right and top <= y < bottom:
            return hwnd
    return hwnds[0] if hwnds else None


def bring_to_front(hwnd):
    """Đưa cửa sổ lên foreground; nhấn-nhả ALT để vượt foreground-lock của Windows."""
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        win32gui.SetForegroundWindow(hwnd)
    except Exception as e:
        logger.debug(f"SetForegroundWindow lỗi: {e}")
    time.sleep(0.3)


# ---------------------------------------------------------------- click

def check_failsafe():
    x, y = win32api.GetCursorPos()
    if x <= 0 and y <= 0:
        raise StopRequested("Chuột ở góc trên-trái (failsafe)")


def wait(seconds, state):
    """Ngủ nhưng vẫn nghe phím F8/F9 và failsafe."""
    end = time.monotonic() + seconds
    while True:
        if key_pressed(KEY_STOP):
            raise StopRequested("Nhấn F9")
        if key_pressed(KEY_PAUSE):
            state["paused"] = not state["paused"]
            logger.info("⏸  TẠM DỪNG (F8 để tiếp tục)" if state["paused"] else "▶  TIẾP TỤC")
        check_failsafe()
        if state["paused"]:
            end = time.monotonic() + seconds  # chờ đủ thời gian lại sau khi tiếp tục
        elif time.monotonic() >= end:
            return
        time.sleep(0.02)


def move_cursor(x, y, retries=5):
    for _ in range(retries):
        win32api.SetCursorPos((x, y))
        time.sleep(0.02)
        if win32api.GetCursorPos() == (x, y):
            return True
    return False


BUTTONS = {
    "left": (win32con.MOUSEEVENTF_LEFTDOWN, win32con.MOUSEEVENTF_LEFTUP),
    "right": (win32con.MOUSEEVENTF_RIGHTDOWN, win32con.MOUSEEVENTF_RIGHTUP),
}


def click(x, y, button="left"):
    down, up = BUTTONS[button]
    if not move_cursor(x, y):
        logger.warning(f"Không di được chuột tới ({x},{y}), con trỏ đang ở {win32api.GetCursorPos()}")
        return False
    time.sleep(SETTLE_SEC)
    win32api.mouse_event(down, 0, 0, 0, 0)
    time.sleep(PRESS_HOLD_SEC)
    win32api.mouse_event(up, 0, 0, 0, 0)
    return True


def ensure_game_at(x, y, state, attempts=5):
    """Đảm bảo điểm (x,y) đang nằm trên cửa sổ evony.exe; nếu bị che thì đưa game lên trước."""
    for i in range(attempts):
        pids = evony_pids()
        if not pids:
            logger.warning(f"Không thấy {PROCESS_NAME} đang chạy, chờ 5s...")
            wait(5, state)
            continue
        if is_evony_at(x, y, pids):
            return True
        hwnd = window_containing(x, y, evony_windows(pids))
        title = win32gui.GetWindowText(window_at(x, y)) or "?"
        logger.info(f"Điểm ({x},{y}) đang bị cửa sổ '{title}' che -> đưa game lên trước (lần {i + 1})")
        if hwnd:
            bring_to_front(hwnd)
        else:
            wait(1, state)
    return False


# ---------------------------------------------------------------- chạy

def load_config(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_config(path, config):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    logger.info(f"Đã lưu {len(config['actions'])} vị trí vào {path}")


def run(config, repeat):
    actions = config["actions"]
    round_delay = config.get("delay_between_rounds_ms", 0) / 1000
    state = {"paused": False}
    for vk in (KEY_PAUSE, KEY_STOP):
        key_pressed(vk)  # xóa trạng thái phím cũ

    logger.info(f"Bắt đầu: {len(actions)} thao tác, lặp {'vô hạn' if repeat == 0 else repeat} lần. "
                "F8 = tạm dừng/tiếp tục, F9 = dừng, chuột vào góc trên-trái = dừng khẩn.")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        logger.info("Script không chạy bằng Admin. Nếu click không có tác dụng, hãy mở terminal bằng 'Run as administrator'.")

    rnd = 0
    try:
        while repeat == 0 or rnd < repeat:
            rnd += 1
            for i, a in enumerate(actions, 1):
                wait(a.get("delay_ms", 1000) / 1000, state)  # "Delay before Action" giống MurGee
                x, y = int(a["x"]), int(a["y"])
                if not ensure_game_at(x, y, state):
                    logger.warning(f"[{rnd}] #{i} ({x},{y}) không nằm trên cửa sổ game -> bỏ qua click này")
                    continue
                for _ in range(int(a.get("repeat", 1))):
                    click(x, y, a.get("button", "left"))
                logger.info(f"[vòng {rnd}] #{i} click ({x},{y}) {a.get('comment', '')}")
            if round_delay:
                wait(round_delay, state)
        logger.info(f"Hoàn tất {rnd} vòng.")
    except StopRequested as e:
        logger.info(f"Đã dừng ({e}) ở vòng {rnd}.")


def beep(freq=1000, ms=120):
    try:
        winsound.Beep(freq, ms)
    except Exception:
        pass


def describe_point(x, y):
    root = window_at(x, y)
    _, pid = win32process.GetWindowThreadProcessId(root) if root else (0, 0)
    return "✔ trên game" if pid in evony_pids() else f"✘ KHÔNG phải game ('{win32gui.GetWindowText(root)}')"


def record_positions(default_delay_ms=1000):
    """
    Chọn tọa độ bằng phím tắt — tool KHÔNG bắt click chuột, bạn vẫn click trong game bình thường
    (vd. click mở menu để hiện nút cần lấy tọa độ).
        F6  = đánh dấu vị trí con trỏ hiện tại
        F7  = đồng ý lưu vị trí vừa đánh dấu cho vị trí thứ N
        F6  (lần nữa) = chọn lại chỗ khác thay cho vị trí vừa đánh dấu
        F10 = xong, lưu danh sách
        F9  = hủy, không lưu
    Trả về list actions hoặc None nếu hủy.
    """
    keys = (KEY_PICK, KEY_SAVE, KEY_DONE, KEY_STOP)
    for vk in keys:
        key_pressed(vk)  # xóa trạng thái phím cũ

    print()
    print("=" * 70)
    print(" CHỌN TỌA ĐỘ — bạn vẫn click/thao tác trong game bình thường, tool không bắt click.")
    print("   F6  : đánh dấu vị trí con trỏ chuột hiện tại")
    print("   F7  : LƯU vị trí vừa đánh dấu      (F6 lần nữa = chọn lại chỗ khác)")
    print("   F10 : xong, lưu danh sách           F9 : hủy")
    print("=" * 70)

    actions = []
    pending = None
    print(f"\n>> Rê chuột tới vị trí thứ {len(actions) + 1} rồi bấm F6...")
    while True:
        if key_pressed(KEY_STOP):
            beep(400, 300)
            print("Đã hủy, không lưu gì.")
            return None
        if key_pressed(KEY_DONE):
            if pending:
                print(f"(Bỏ qua vị trí đang đánh dấu {pending} vì chưa bấm F7)")
            beep(1500, 200)
            return actions
        if key_pressed(KEY_PICK):
            pending = win32api.GetCursorPos()
            beep(1000)
            print(f"   Đánh dấu {pending}  {describe_point(*pending)}")
            print(f"   ? Lưu tọa độ này cho VỊ TRÍ THỨ {len(actions) + 1}?  F7 = lưu, F6 = chọn lại chỗ khác")
        if key_pressed(KEY_SAVE):
            if not pending:
                print("   (Chưa đánh dấu vị trí nào — bấm F6 trước)")
            else:
                actions.append({"x": pending[0], "y": pending[1], "delay_ms": default_delay_ms,
                                "button": "left", "comment": f"Vị trí {len(actions) + 1}"})
                beep(1500)
                print(f"   ✔ Đã lưu vị trí {len(actions)}: {pending}")
                pending = None
                print(f"\n>> Rê chuột tới vị trí thứ {len(actions) + 1} rồi bấm F6 (hoặc F10 nếu đã xong)...")
        time.sleep(0.02)


def ask(prompt, default=""):
    try:
        ans = input(prompt).strip()
    except EOFError:
        sys.exit("\nKhông có bàn phím nhập (stdin đóng) -> thoát. Dùng --yes để chạy không hỏi.")
    return ans or default


def ask_int(prompt, default):
    while True:
        ans = ask(f"{prompt} [{default}]: ", str(default))
        if ans.isdigit():
            return int(ans)
        print("  Hãy nhập số nguyên.")


def setup_positions(path, config):
    """Ghi tọa độ mới, hỏi delay/số vòng rồi lưu file. Trả về config mới hoặc config cũ nếu hủy."""
    old = config or DEFAULT_CONFIG
    delay = ask_int("Delay trước mỗi click (ms)", old["actions"][0].get("delay_ms", 1000) if old["actions"] else 1000)
    actions = record_positions(delay)
    if not actions:
        if actions is not None:
            print("Không có vị trí nào được lưu.")
        return config
    repeat = ask_int("Số vòng lặp (0 = vô hạn)", old.get("repeat", 100))
    new = {"repeat": repeat, "delay_between_rounds_ms": old.get("delay_between_rounds_ms", 0), "actions": actions}
    save_config(path, new)
    return new


def print_actions(config):
    print(f"\nĐang có {len(config['actions'])} vị trí (lặp {config.get('repeat', 100)} vòng):")
    for i, a in enumerate(config["actions"], 1):
        print(f"  {i}. ({a['x']}, {a['y']})  chờ {a.get('delay_ms', 1000)}ms  {a.get('comment', '')}")


def main():
    parser = argparse.ArgumentParser(description="Auto click ổn định cho Evony")
    parser.add_argument("--actions", default=DEFAULT_ACTIONS_FILE, help="File JSON chứa danh sách thao tác")
    parser.add_argument("--repeat", type=int, help="Số vòng lặp (0 = vô hạn). Mặc định lấy trong file")
    parser.add_argument("--pick", action="store_true", help="Chọn lại tọa độ ngay (không hỏi)")
    parser.add_argument("--yes", action="store_true", help="Dùng tọa độ đã lưu, chạy luôn không hỏi")
    parser.add_argument("--start-delay", type=float, default=3, help="Số giây chờ trước khi bắt đầu")
    args = parser.parse_args()

    set_dpi_aware()
    config = load_config(args.actions)

    if args.pick or config is None:
        if config is None:
            print("Chưa có tọa độ đã lưu — chọn tọa độ trước.")
        config = setup_positions(args.actions, config)
    elif not args.yes:
        print_actions(config)
        if ask("\nChọn tọa độ mới? (y = chọn lại, Enter = dùng tọa độ trên): ").lower() == "y":
            config = setup_positions(args.actions, config)

    if not config or not config["actions"]:
        logger.error("Không có vị trí nào để click.")
        sys.exit(1)
    if not args.yes:
        print_actions(config)
        if ask("\nBắt đầu chạy? (Enter = chạy, n = thoát): ").lower() == "n":
            return

    if not evony_pids():
        logger.error(f"Không tìm thấy {PROCESS_NAME} đang chạy. Hãy mở game trước.")
        sys.exit(1)
    repeat = config.get("repeat", 100) if args.repeat is None else args.repeat
    logger.info(f"Bắt đầu sau {args.start_delay:g}s...")
    time.sleep(args.start_delay)
    run(config, repeat)


if __name__ == "__main__":
    main()

"""
window_locator.py
=================
Tìm cửa sổ game Evony theo TÊN TIẾN TRÌNH (config.GAME_PROCESS_NAME), lấy vùng
client (nội dung game, không gồm thanh tiêu đề) theo tọa độ màn hình ảo.

Tọa độ màn hình ảo: màn hình chính bắt đầu ở (0, 0); màn hình nằm bên trái
màn hình chính có tọa độ X ÂM. Vì vậy game đặt ở màn hình laptop hay màn hình
rời đều dùng được (bot chụp & click theo đúng tọa độ này).
"""

import logging
import time

import psutil
import win32api
import win32con
import win32gui
import win32process

import config

logger = logging.getLogger(__name__)


class GameWindow:
    """Cửa sổ game: left/top/width/height là VÙNG CLIENT theo tọa độ màn hình."""

    def __init__(self, hwnd, title, left, top, width, height, monitor):
        self.hwnd = hwnd
        self.title = title
        self.left = left
        self.top = top
        self.width = width
        self.height = height
        self.monitor = monitor

    @property
    def region(self):
        return (self.left, self.top, self.width, self.height)

    def __repr__(self):
        return (f"GameWindow({self.title!r}, client=({self.left},{self.top}) "
                f"{self.width}x{self.height}, monitor={self.monitor})")


def _game_pids():
    name = config.GAME_PROCESS_NAME.lower()
    return {p.pid for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() == name}


def find_game_window():
    """Trả về GameWindow của game (cửa sổ lớn nhất của tiến trình), hoặc None."""
    pids = _game_pids()
    if not pids:
        logger.error(f"Không thấy tiến trình {config.GAME_PROCESS_NAME} - game chưa mở?")
        return None

    found = []

    def _cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
            return
        if win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
            _, _, w, h = win32gui.GetClientRect(hwnd)
            if w > 0 and h > 0:
                found.append((w * h, hwnd))

    win32gui.EnumWindows(_cb, None)
    if not found:
        logger.error("Không thấy cửa sổ game (đang thu nhỏ?).")
        return None

    hwnd = max(found)[1]
    left, top = win32gui.ClientToScreen(hwnd, (0, 0))
    _, _, w, h = win32gui.GetClientRect(hwnd)
    monitor = win32api.GetMonitorInfo(
        win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST))["Device"]
    return GameWindow(hwnd, win32gui.GetWindowText(hwnd), left, top, w, h, monitor)


def activate_window(gw):
    """
    Đưa cửa sổ game lên foreground để nhận click/gõ phím.
    Windows chặn SetForegroundWindow từ process nền -> nhấn Alt giả để mở khóa.
    """
    if gw is None:
        return False
    hwnd = gw.hwnd
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32gui.SetForegroundWindow(hwnd)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        win32gui.BringWindowToTop(hwnd)
        return True
    except Exception as e:
        logger.warning(f"Không thể đưa cửa sổ game lên foreground: {e}")
        return False


def ensure_foreground(gw):
    """Game chưa ở trên cùng (bị Chrome/terminal che) -> đưa lên trước khi chụp."""
    if gw is not None and win32gui.GetForegroundWindow() != gw.hwnd:
        activate_window(gw)
        time.sleep(0.3)


def click_window(gw, x, y):
    """
    Click vào game bằng window message (WM_LBUTTONDOWN/UP) tại tọa độ MÀN HÌNH
    (x, y). Ăn click kể cả khi Windows chặn foreground.
    """
    hwnd = gw.hwnd
    try:
        cx, cy = win32gui.ScreenToClient(hwnd, (int(x), int(y)))
        _, _, cw, ch = win32gui.GetClientRect(hwnd)
        if not (0 <= cx <= cw and 0 <= cy <= ch):
            logger.warning(f"Điểm click ({x}, {y}) nằm ngoài cửa sổ game -> bỏ qua.")
            return False
        lparam = (cy & 0xFFFF) << 16 | (cx & 0xFFFF)
        win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, lparam)
        time.sleep(0.05)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lparam)
        time.sleep(0.05)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, lparam)
        return True
    except Exception as e:
        logger.warning(f"Không gửi được click qua message cho game: {e}")
        return False

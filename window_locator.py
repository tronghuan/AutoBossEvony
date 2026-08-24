"""
window_locator.py
=================
Xác định vị trí cửa sổ game dựa trên PID (Process ID).

Công dụng:
- Với PID của tiến trình game, tìm cửa sổ (window) tương ứng.
- Lấy bounding box (vị trí + kích thước) của cửa sổ trên màn hình.
- Cung cấp offset để bot giới hạn & căn chỉnh mọi thao tác
  (template matching, click) vào đúng vùng cửa sổ game.

Chỉ hoạt động đúng trên Windows (dùng pywin32/win32gui).
"""

import logging
import time

import config

logger = logging.getLogger(__name__)

# =======================================================
# DỰA VÀO pywin32 (win32gui) - API chuẩn Windows
# =======================================================
HAS_WINDOW_TOOLS = False
try:
    import win32gui
    import win32process
    import win32con
    import psutil
    HAS_WINDOW_TOOLS = True
except ImportError:
    logger.warning(
        "Thiếu thư viện 'pywin32' hoặc 'psutil'. "
        "Chạy: uv pip install pywin32 psutil"
    )


class GameWindow:
    """Thông tin cửa sổ game đã định vị."""

    def __init__(self, title, left, top, width, height, pid, hwnd=None):
        self.title = title
        self.left = left     # Tọa độ X góc trái-trên (so với màn hình)
        self.top = top       # Tọa độ Y góc trên-trái (so với màn hình)
        self.width = width
        self.height = height
        self.pid = pid
        self.hwnd = hwnd     # Window handle (win32gui) - dùng để active window

    @property
    def right(self):
        return self.left + self.width

    @property
    def bottom(self):
        return self.top + self.height

    @property
    def client_region(self):
        """Vùng nội dung (client area) ước tính, bỏ thanh tiêu đề ~30px."""
        return (self.left, self.top + 30, self.width, self.height - 30)

    def __repr__(self):
        return (f"GameWindow(title={self.title!r}, pos=({self.left},{self.top}), "
                f"size=({self.width}x{self.height}), pid={self.pid})")


def _get_process_name(pid):
    """Lấy tên tiến trình theo PID."""
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return "Unknown"


def find_window_by_pid(pid):
    """
    Tìm cửa sổ (top-level, visible) tương ứng với PID của tiến trình.
    Dùng win32gui.EnumWindows để quét toàn bộ cửa sổ desktop.

    Args:
        pid: Process ID của game.

    Returns:
        GameWindow nếu tìm thấy, ngược lại None.
    """
    if not HAS_WINDOW_TOOLS:
        logger.error("Không có thư viện window để tìm cửa sổ.")
        return None

    result = []

    def _enum_callback(hwnd, _):
        # Chỉ xét cửa sổ đang hiển thị
        if not win32gui.IsWindowVisible(hwnd):
            return
        # Bỏ qua cửa sổ không có tiêu đề
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return

        # Lấy PID của cửa sổ
        try:
            _, win_pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            return

        # So khớp PID mong muốn
        if win_pid == pid:
            rect = win32gui.GetWindowRect(hwnd)
            left, top, right, bottom = rect
            width = right - left
            height = bottom - top
            if width > 0 and height > 0:
                proc_name = _get_process_name(pid)
                gw_obj = GameWindow(
                    title=f"{title} [{proc_name}]",
                    left=left, top=top, width=width, height=height,
                    pid=pid, hwnd=hwnd,
                )
                result.append(gw_obj)

    try:
        win32gui.EnumWindows(_enum_callback, None)
    except Exception as e:
        logger.error(f"Lỗi khi quét cửa sổ: {e}")
        return None

    if not result:
        logger.warning(f"Không tìm thấy cửa sổ nào khớp PID {pid}. "
                       f"Kiểm tra PID có đúng không.")
        return None

    # Ưu tiên cửa sổ to nhất (game thường là cửa sổ chính lớn nhất)
    best = max(result, key=lambda w: w.width * w.height)
    logger.info(f"Đã tìm thấy cửa sổ game: {best}")
    return best


def bring_window_to_front(hwnd):
    """
    Đưa cửa sổ game lên foreground khi nó bị che / mất focus.

    Windows có "foreground lock" — chỉ process đang foreground mới được phép
    gọi SetForegroundWindow thành công. Vì bot chạy từ terminal/console, chuỗi
    SetForegroundWindow thường bị chặn yên lặng -> cửa sổ game KHÔNG active ->
    pyautogui di chuyển chuột tới điểm nhưng game không nhận click ("click
    không ăn").

    Các kỹ thuật ép foreground, kết hợp để tăng xác suất thành công:
      - Mô phỏng nhấn phím Alt (Windows coi process hiện tại như foreground).
      - KHÔNG còn thu nhỏ (minimize) rồi khôi phục window nữa — thao tác
        này gây giật/mỏi mắt và thường vô tác dụng với game Evony.
      - SetForegroundWindow + BringWindowToTop + SetActiveWindow + SetFocus.

    Args:
        hwnd: Window handle (win32gui) của cửa sổ game.

    Returns:
        True nếu đã active thành công, ngược lại False.
    """
    if hwnd is None:
        return False

    try:
        import win32api

        # Nếu window đang bị thu nhỏ thì khôi phục lại
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

        # Trick 1: nhấn phím Alt -> Windows cho phép SetForegroundWindow
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)      # Alt xuống
        win32gui.SetForegroundWindow(hwnd)
        win32api.keybd_event(win32con.VK_MENU, 0,
                             win32con.KEYEVENTF_KEYUP, 0)     # Alt lên

        # Trick 2: ép lại bằng đủ API foreground (KHÔNG thu nhỏ màn hình)
        win32gui.SetForegroundWindow(hwnd)
        win32gui.BringWindowToTop(hwnd)
        win32gui.SetActiveWindow(hwnd)
        try:
            win32gui.SetFocus(hwnd)
        except Exception:
            pass
        return True
    except Exception as e:
        logger.warning(f"Không thể đưa cửa sổ game lên foreground: {e}")
        return False


def activate_window(gw_obj):
    """
    Đưa cửa sổ game (GameWindow) lên foreground để chắc chắn nhận sự kiện chuột.
    An toàn khi gw_obj hoặc hwnd không có.
    """
    if gw_obj is not None and getattr(gw_obj, "hwnd", None):
        return bring_window_to_front(gw_obj.hwnd)
    return False


def click_window(gw_obj, x, y):
    """
    Click trực tiếp vào cửa sổ game bằng cách gửi message chuột (WM_MOUSEMOVE,
    WM_LBUTTONDOWN, WM_LBUTTONUP) tới window handle.

    Ưu điểm: KHÔNG cần cửa sổ game là foreground, không di chuyển chuột thật
    nên không bị "click không ăn" do mất focus/foreground lock. Phù hợp cho
    game window mode nhận chuột theo Windows message.

    Args:
        gw_obj: Đối tượng GameWindow.
        x, y:   Tọa độ PIXEL MÀN HÌNH (screen coords) muốn click.

    Returns:
        True nếu đã gửi click, ngược lại False.
    """
    if gw_obj is None or not getattr(gw_obj, "hwnd", None):
        return False

    hwnd = gw_obj.hwnd

    # Đổi tọa độ MÀN HÌNH -> tọa độ CLIENT (so với client area trong window).
    # Dùng ScreenToClient để Windows tự tính đúng offset (title bar, border...).
    try:
        client_rect = win32gui.GetClientRect(hwnd)
        cw = client_rect[2]
        ch = client_rect[3]

        cx, cy = win32gui.ScreenToClient(hwnd, (int(x), int(y)))

        # Bỏ qua nếu điểm ngoài phạm vi client area (không nên click)
        if not (0 <= cx <= cw and 0 <= cy <= ch):
            logger.warning(f"Điểm click ({x}, {y}) nằm ngoài client area "
                           f"({cw}x{ch}) của game -> bỏ qua.")
            return False
    except Exception as e:
        logger.warning(f"Không tính được tọa độ client cho click: {e}")
        return False

    # Gửi chuỗi message chuột vào window
    lparam = (cy & 0xFFFF) << 16 | (cx & 0xFFFF)

    try:
        win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, lparam)
        time.sleep(0.05)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN,
                             win32con.MK_LBUTTON, lparam)
        time.sleep(0.05)
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP,
                             0, lparam)
        return True
    except Exception as e:
        logger.warning(f"Không gửi được click qua message cho game: {e}")
        return False


def get_active_window_rect():
    """
    Xác định vùng hoạt động cho bot:
    - Nếu config.GAME_PID được cấu hình (>0): tìm cửa sổ theo PID.
    - Ngược lại (GAME_PID=0): trả về None -> bot quét toàn màn hình.

    Returns:
        GameWindow nếu giới hạn theo PID, None nếu quét toàn màn hình.
    """
    pid = getattr(config, "GAME_PID", 0)

    if pid:
        gw_obj = find_window_by_pid(pid)
        if gw_obj:
            logger.info(
                f"Xác định cửa sổ game theo PID={pid} tại "
                f"({gw_obj.left},{gw_obj.top}), kích thước {gw_obj.width}x{gw_obj.height}"
            )
            return gw_obj
        logger.warning(f"Không tìm thấy cửa sổ PID={pid}. Bot quét toàn màn hình.")
        return None

    logger.info("GAME_PID = 0 -> Bot quét TOÀN MÀN HÌNH.")
    return None

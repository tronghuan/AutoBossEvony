"""
chao_my_nhan.py
===============
Tự CHÀO MỸ NHÂN cho mọi cửa sổ Evony đang mở (mỗi evony.exe = 1 tài khoản).

Trước khi chạy: mở sẵn các game, vào màn hình Mỹ Nhân ở từng game.

Mỗi lượt:
  1. Lần lượt từng game: kiểm tra tiêu đề "Mỹ Nhân" (my-nhan-title.png) -> đúng màn hình.
     Icon Chào sẵn sàng (greet.png) -> nhấn cho tới khi nó chuyển sang đếm ngược.
  2. Chào xong hết các game -> quay lại game đầu tiên (rồi các game kế tiếp đã chào
     ở lượt này): nhấn click-location.png cho tới khi icon đếm ngược hiện trở lại.
  3. Cứ 10 giây (config.CHECK_INTERVAL) kiểm tra lại: đếm ngược đã thành icon Chào -> làm lại.
Game nào thấy "Chào 10/10" (hoan-thanh.png) thì xong; xong hết các game thì tool dừng.
Bất kỳ lúc nào thấy popup lên cấp (Screenshot_4..7) -> nhấn "Xác nhận" (Screenshot_2) rồi làm tiếp.

Chạy (trong thư mục chao_my_nhan):
    uv run python chao_my_nhan.py              # chạy
    uv run python chao_my_nhan.py --interval 15
    uv run python chao_my_nhan.py --check      # xem độ khớp ảnh mẫu ở các game đang mở (không click)
Đang chạy: nhấn F4 (config.HOTKEY_NAME) để dừng.
"""

import ctypes

# Phải đặt TRƯỚC khi import pyautogui: dùng tọa độ pixel thật trên mọi màn hình
# (laptop scale 125% + màn hình rời 100% vẫn khớp tọa độ chụp/click).
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

import argparse
import datetime as dt
import logging
import os
import sys
import threading
import time
import winsound

import cv2
import pyautogui
import win32api
import win32con
import win32gui

import config
import image_processor as img_proc
import window_locator

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

os.makedirs(config.LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(game)s%(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(),
              logging.FileHandler(os.path.join(config.LOG_DIR,
                                               f"chao_my_nhan_{dt.date.today():%Y%m%d}.log"),
                                  encoding="utf-8")],
)
logger = logging.getLogger(__name__)


class _GameTag(logging.Filter):
    """Thêm "[Game 1 | PID 1234] " của cửa sổ đang xử lý vào đầu mỗi dòng log."""
    tag = ""

    def filter(self, record):
        record.game = _GameTag.tag
        return True


for _h in logging.getLogger().handlers:
    _h.addFilter(_GameTag())

pyautogui.FAILSAFE = config.ENABLE_FAILSAFE

READY, COUNTDOWN, DONE = "sẵn sàng", "đếm ngược", "hoàn thành"
GREET_STATES = [(READY, config.GREET_READY), (COUNTDOWN, config.GREET_COUNTDOWN),
                (DONE, config.GREET_DONE)]


class WindowGone(Exception):
    """Cửa sổ game đã đóng / không hiện được."""


# ======================================================
# PHÍM DỪNG / TRẠNG THÁI MÁY
# ======================================================
def start_hotkey_watcher():
    """Luồng nền: nhấn config.HOTKEY_NAME ở bất kỳ cửa sổ nào -> dừng tool."""
    vk = getattr(win32con, f"VK_{config.HOTKEY_NAME}")

    def _watch():
        was_down = True   # bỏ qua nếu phím đang được giữ lúc khởi động
        while True:
            down = bool(win32api.GetAsyncKeyState(vk) & 0x8000)
            if down and not was_down:
                winsound.Beep(500, 400)
                logger.warning(f"Đã nhấn {config.HOTKEY_NAME} -> DỪNG.")
                logging.shutdown()
                os._exit(2)
            was_down = down
            time.sleep(0.05)

    threading.Thread(target=_watch, daemon=True).start()


def keep_awake(on=True):
    """Không cho máy ngủ / tắt màn hình trong lúc tool chạy."""
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if on else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(flags)


# ======================================================
# 1 CỬA SỔ GAME
# ======================================================
class GreetSession:
    """Thao tác chào Mỹ Nhân trong 1 cửa sổ game (1 tài khoản)."""

    def __init__(self, index, hwnd, pid):
        self.index, self.hwnd, self.pid = index, hwnd, pid
        self.tag = f"[Game {index} | PID {pid}] "
        self.gw = None
        self.scale = None          # tỉ lệ ảnh mẫu khớp với cửa sổ này (tìm qua tiêu đề "Mỹ Nhân")
        self.positions = {}        # slot / tên ảnh mẫu -> tâm lần khớp gần nhất (tọa độ trong ảnh)
        self.size = None
        self.done = False          # đã thấy "Chào 10/10"
        self.gone = False          # cửa sổ đã đóng
        self.greets = 0            # số lần chào thành công trong lần chạy này
        self.last_status = None    # để không ghi log lặp lại mỗi 10 giây

    @property
    def active(self):
        return not (self.done or self.gone)

    def focus(self):
        _GameTag.tag = self.tag

    def refresh(self):
        """Đưa game lên trước và cập nhật vị trí cửa sổ."""
        if win32gui.GetForegroundWindow() != self.hwnd or self.gw is None:
            window_locator.activate_window(self.hwnd)
            time.sleep(config.SWITCH_DELAY)
        self.gw = window_locator.window_info(self.hwnd, self.pid)
        if self.gw is None:
            raise WindowGone()
        if (self.gw.width, self.gw.height) != self.size:
            # cửa sổ đổi kích thước -> tìm lại tỉ lệ + vị trí từ đầu
            self.size, self.scale, self.positions = (self.gw.width, self.gw.height), None, {}

    def screenshot(self):
        self.refresh()
        return img_proc.take_screenshot(self.gw.region)

    def save_debug(self, name):
        try:
            path = os.path.join(config.LOG_DIR,
                                f"{dt.datetime.now():%Y%m%d_%H%M%S}_pid{self.pid}_{name}.png")
            # imencode + tofile: cv2.imwrite không ghi được đường dẫn có tiếng Việt
            cv2.imencode(".png", self.screenshot())[1].tofile(path)
            logger.info(f"  Đã lưu ảnh chụp: {path}")
        except Exception as e:
            logger.warning(f"  Không lưu được ảnh chụp: {e}")

    def status(self, text, level=logging.INFO):
        """Ghi log trạng thái chỉ khi trạng thái thay đổi."""
        if text != self.last_status:
            logger.log(level, text)
            self.last_status = text

    # ---------------- tìm ảnh ----------------
    @staticmethod
    def _match(screen, item, path, scale, region=None):
        """So 1 ảnh mẫu trong vùng region (x0, y0, x1, y1) của ảnh. Trả về (độ khớp, tâm trong ảnh)."""
        x0, y0 = 0, 0
        if region is not None:
            x0, y0, x1, y1 = region
            screen = screen[y0:y1, x0:x1]
        f = item.get("downscale", 1.0)
        if f != 1.0:
            screen = cv2.resize(screen, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        score, pos = img_proc.match_template(screen, path, scale * f, item.get("rows"))
        if pos is None:
            return score, None
        return score, (x0 + round(pos[0] / f), y0 + round(pos[1] / f))

    def _around(self, screen, path, item, scale, center):
        """Vùng quanh vị trí đã biết của ảnh mẫu (rộng thêm NEAR_MARGIN mỗi phía)."""
        tpl = img_proc.load_template(path, scale, item.get("rows"))
        h, w = tpl.shape[:2]
        m = round(config.NEAR_MARGIN * scale)
        (cx, cy), (H, W) = center, screen.shape[:2]
        return (max(0, cx - w // 2 - m), max(0, cy - h // 2 - m),
                min(W, cx + w // 2 + m + 1), min(H, cy + h // 2 + m + 1))

    def _panel(self, screen):
        """Vùng khung Mỹ Nhân (theo vị trí tiêu đề), None nếu chưa thấy tiêu đề."""
        title = self.positions.get(config.TITLE["name"])
        if title is None:
            return None
        half = round(config.PANEL_HALF_WIDTH * (self.scale or 1.0))
        return (max(0, title[0] - half), 0, min(screen.shape[1], title[0] + half), screen.shape[0])

    def score(self, screen, item, learn=False, fallback=True):
        """
        Độ khớp tốt nhất của 1 ảnh mẫu (dict trong config). Đã biết vị trí -> tìm quanh đó
        trước; không khớp (và fallback=True) -> tìm trong khung Mỹ Nhân / cả màn hình.
        learn=True và chưa biết tỉ lệ -> thử mọi tỉ lệ, khớp thì ghi nhớ tỉ lệ cho cửa sổ này.
        Trả về (độ khớp, tâm trong ảnh).
        """
        paths = [os.path.join(config.TEMPLATES_DIR, n) for n in item["templates"]]
        paths = [p for p in paths if os.path.exists(p)]
        if not paths:
            return 0.0, None
        path, key = paths[0], item.get("slot", item["name"])
        scale = self.scale or config.TEMPLATE_SCALE
        known = self.positions.get(key)
        if known is not None:
            score, pos = self._match(screen, item, path, scale,
                                     self._around(screen, path, item, scale, known))
            if score >= item["confidence"] or not fallback:
                return score, pos
        if learn and self.scale is None:
            # thử tỉ lệ 1.0 trước (nhanh), không khớp mới thử mọi tỉ lệ (~1 phút với cửa sổ 2560px)
            for scales in ([1.0], config.SCALES):
                score, pos, scale = img_proc.match_any_scale(screen, path, scales, item.get("rows"))
                if score >= item["confidence"]:
                    self.scale = scale
                    logger.info(f"  Cửa sổ {self.gw.width}x{self.gw.height}: "
                                f"dùng tỉ lệ ảnh mẫu {scale}.")
                    break
        else:
            region = None if item is config.TITLE else self._panel(screen)
            score, pos = self._match(screen, item, path, scale, region)
        if score >= item["confidence"]:
            self.positions[key] = pos
        return score, pos

    def find(self, screen, item, learn=False):
        """Tâm của ảnh mẫu trong ảnh nếu khớp >= confidence, ngược lại None."""
        score, pos = self.score(screen, item, learn)
        return pos if score >= item["confidence"] else None

    def greet_state(self, screen, near_only=False):
        """
        (trạng thái icon Chào READY / COUNTDOWN / DONE hoặc None, tâm icon, độ khớp).
        near_only=True: chỉ tìm quanh vị trí icon đã biết (dùng khi đang hội thoại - icon bị ẩn).
        """
        # Lần 1 chỉ tìm quanh vị trí icon đã biết (nhanh), không ra mới tìm cả khung Mỹ Nhân.
        for fallback in (False,) if near_only else (False, True):
            best = (None, None, 0.0)
            for state, item in GREET_STATES:
                score, pos = self.score(screen, item, fallback=fallback)
                if score >= item["confidence"] and score > best[2]:
                    best = (state, pos, score)
            if best[0] is not None or "greet_icon" not in self.positions:
                return best
        return best

    # ---------------- thao tác ----------------
    def click(self, pos, description):
        """Rê chuột thật tới điểm (game cần hover) rồi gửi click qua window message."""
        x, y = pos[0] + self.gw.left, pos[1] + self.gw.top
        try:
            pyautogui.moveTo(x, y, duration=0.2)
            time.sleep(0.2)
        except pyautogui.FailSafeException:
            raise
        except Exception as e:
            logger.warning(f"  Không di chuyển được chuột tới ({x},{y}): {e}")
        logger.info(f"  click -> {description} ({x}, {y})")
        window_locator.click_window(self.gw, x, y)
        time.sleep(config.UI_CLICK_DELAY)

    def clear_popups(self, screen):
        """Thấy popup (Screenshot_4..7) -> nhấn "Xác nhận" cho tới khi hết. Trả về ảnh chụp mới nhất."""
        for _ in range(config.MAX_POPUP_CLICKS):
            popup = next((p for p in config.POPUPS if self.find(screen, p)), None)
            if popup is None:
                return screen
            confirm = self.find(screen, config.CONFIRM_BUTTON)
            if confirm is None:
                logger.warning(f"  Thấy popup {popup['name']} nhưng không thấy "
                               f"{config.CONFIRM_BUTTON['name']}.")
                self.save_debug("popup_khong_thay_xac_nhan")
                return screen
            self.click(confirm, f"{config.CONFIRM_BUTTON['name']} (popup {popup['name']})")
            screen = self.screenshot()
        return screen

    def visit(self):
        """
        Bước 1 của mỗi lượt: đúng màn hình Mỹ Nhân + icon Chào sẵn sàng -> chào.
        Trả về True nếu game đang hội thoại (vừa chào, hoặc đang dở từ trước) -> cần bước 2.
        """
        screen = self.clear_popups(self.screenshot())
        if not self.find(screen, config.TITLE, learn=True):
            self.status("Không thấy tiêu đề \"Mỹ Nhân\" -> game không ở màn hình Mỹ Nhân, "
                        "bỏ qua (vào màn hình Mỹ Nhân để tool làm tiếp).", logging.WARNING)
            return False
        state, pos, score = self.greet_state(screen)
        if state == DONE:
            self.done = True
            logger.info(f"Thấy \"Chào 10/10\" ({score:.2f}) -> HOÀN THÀNH game này.")
            return False
        if state == COUNTDOWN:
            self.status("Icon Chào đang đếm ngược -> chờ.")
            return False
        if state is None:
            if self.find(screen, config.CLICK_LOCATION):
                self.last_status = None
                logger.info(f"Không thấy icon Chào nhưng thấy {config.CLICK_LOCATION['name']} "
                            "-> đang hội thoại dở, làm tiếp ở bước nhấn click-location.")
                return True
            self.status("Không nhận ra icon Chào (sẵn sàng / đếm ngược / 10/10) -> bỏ qua lượt này.",
                        logging.WARNING)
            return False
        self.last_status = None
        logger.info(f"Icon Chào sẵn sàng ({score:.2f}) -> chào.")
        return self.greet()

    def greet(self):
        """
        Nhấn icon Chào cho tới khi icon đổi (game mở hội thoại Mỹ Nhân - Đế Vương, icon bị ẩn;
        hoặc sang đếm ngược). Trả về True nếu đã chào.
        """
        start, clicks = time.time(), 0
        while time.time() - start < config.STEP_TIMEOUT:
            screen = self.clear_popups(self.screenshot())
            state, pos, score = self.greet_state(screen, near_only=True)
            if state == DONE:
                self.done = True
                logger.info(f"  Thấy \"Chào 10/10\" ({score:.2f}) -> HOÀN THÀNH game này.")
                return False
            if state != READY:
                self.greets += 1
                logger.info(f"  Đã chào sau {clicks} lần nhấn (icon Chào: {state or 'ẩn - đang hội thoại'}).")
                return True
            if clicks >= config.MAX_GREET_CLICKS:
                break
            clicks += 1
            self.click(pos, f"{config.GREET_READY['name']} (lần {clicks})")
            time.sleep(config.GREET_SETTLE)   # chờ hội thoại mở hẳn, tránh nhấn icon 2 lần
        logger.warning(f"  Nhấn icon Chào {clicks} lần / {time.time() - start:.0f}s mà icon "
                       "vẫn sẵn sàng -> bỏ qua, lượt sau thử lại.")
        self.save_debug("chao_khong_duoc")
        return False

    def talk(self):
        """
        Bước 2: nhấn click-location (cho hội thoại chạy tiếp) cho tới khi hội thoại xong -
        icon Chào hiện trở lại (thường là đếm ngược). Thấy "Chào 10/10" thì xong game này.
        Trả về True nếu hội thoại đã xong.
        """
        item = config.CLICK_LOCATION
        start, clicks = time.time(), 0
        while time.time() - start < config.TALK_TIMEOUT:
            screen = self.clear_popups(self.screenshot())
            state, _, score = self.greet_state(screen, near_only="greet_icon" in self.positions)
            if state is not None:
                if state == DONE:
                    self.done = True
                    logger.info(f"  Hội thoại xong, thấy \"Chào 10/10\" ({score:.2f}) "
                                "-> HOÀN THÀNH game này.")
                else:
                    logger.info(f"  Hội thoại xong sau {clicks} lần nhấn {item['name']}, "
                                f"icon Chào: {state} ({score:.2f}).")
                return True
            pos = self.find(screen, item)
            if pos is None:
                time.sleep(0.5)
                continue
            if clicks >= config.MAX_LOCATION_CLICKS:
                break
            clicks += 1
            self.click(pos, f"{item['name']} (lần {clicks})")
        logger.warning(f"  Nhấn {item['name']} {clicks} lần / {time.time() - start:.0f}s mà "
                       "hội thoại chưa xong (chưa thấy icon Chào) -> lượt sau làm tiếp.")
        self.save_debug("hoi_thoai_chua_xong")
        return False


# ======================================================
# CHẠY
# ======================================================
def find_sessions():
    windows = window_locator.find_game_windows()
    return [GreetSession(i, hwnd, pid) for i, (hwnd, pid) in enumerate(windows, 1)]


def run(interval):
    sessions = find_sessions()
    if not sessions:
        return 1
    logger.info(f"Có {len(sessions)} game đang mở: PID {', '.join(str(s.pid) for s in sessions)}. "
                f"Nhấn {config.HOTKEY_NAME} để dừng.")
    start_hotkey_watcher()
    keep_awake(True)
    try:
        round_no = 0
        while any(s.active for s in sessions):
            round_no += 1
            # Bước 1: chào lần lượt từng game
            greeted = []
            for s in (s for s in sessions if s.active):
                s.focus()
                try:
                    if s.visit():
                        greeted.append(s)
                except WindowGone:
                    s.gone = True
                    logger.warning("Cửa sổ game đã đóng -> bỏ game này.")
            # Bước 2: quay lại game đầu tiên, nhấn click-location cho hội thoại chạy hết,
            # tới khi icon Chào (đếm ngược) hiện lại
            for s in greeted:
                if not s.active:
                    continue
                s.focus()
                logger.info(f"Nhấn {config.CLICK_LOCATION['name']} tới khi hội thoại xong.")
                try:
                    s.talk()
                except WindowGone:
                    s.gone = True
                    logger.warning("Cửa sổ game đã đóng -> bỏ game này.")
            _GameTag.tag = ""
            if greeted:
                logger.info(f"Lượt {round_no}: đã chào {len(greeted)} game. "
                            f"Còn {sum(s.active for s in sessions)} game chưa xong.")
            if any(s.active for s in sessions):
                time.sleep(interval)
    finally:
        keep_awake(False)
        _GameTag.tag = ""

    logger.info("===== KẾT QUẢ =====")
    for s in sessions:
        result = "HOÀN THÀNH" if s.done else "CỬA SỔ ĐÃ ĐÓNG"
        logger.info(f"  Game {s.index} (PID {s.pid}): {result}, chào {s.greets} lần.")
    return 0


def check():
    """In độ khớp mọi ảnh mẫu ở từng game đang mở (không click)."""
    items = [config.TITLE, config.GREET_READY, config.GREET_COUNTDOWN, config.GREET_DONE,
             config.CLICK_LOCATION, *config.POPUPS, config.CONFIRM_BUTTON]
    for s in find_sessions():
        try:
            screen = s.screenshot()
        except WindowGone:
            continue
        s.find(screen, config.TITLE, learn=True)
        print(f"\nGame {s.index} | PID {s.pid} | {s.gw.width}x{s.gw.height} | "
              f"tỉ lệ ảnh mẫu {s.scale}")
        for item in items:
            score, pos = s.score(screen, item)
            mark = "KHỚP" if score >= item["confidence"] else "    "
            print(f"  {mark} {score:.3f} (cần {item['confidence']:.2f})  {item['name']}  {pos}")
        state, _, score = s.greet_state(screen)
        print(f"  => Icon Chào: {state or 'không nhận ra'} ({score:.2f})")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Tự chào Mỹ Nhân cho mọi game Evony đang mở")
    ap.add_argument("--interval", type=float, default=config.CHECK_INTERVAL,
                    help=f"Số giây giữa 2 lượt kiểm tra (mặc định {config.CHECK_INTERVAL})")
    ap.add_argument("--check", action="store_true",
                    help="Xem độ khớp ảnh mẫu ở các game đang mở (không click)")
    args = ap.parse_args()
    try:
        sys.exit(check() if args.check else run(args.interval))
    except pyautogui.FailSafeException:
        logger.warning("Chuột ở góc màn hình -> DỪNG (failsafe).")
        sys.exit(2)


if __name__ == "__main__":
    main()

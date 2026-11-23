"""
join_rallies.py
===============
Bot tự THAM GIA CHIẾN TRANH QUÁI VẬT (rally boss do người trong liên minh tổ chức).

Chạy được NHIỀU cửa sổ game cùng lúc (mỗi tiến trình evony.exe = 1 tài khoản):
bot lần lượt kích hoạt từng cửa sổ, tham gia hết rally có thể rồi chuyển sang
cửa sổ kế tiếp. Mỗi cửa sổ phải đang mở sẵn màn "Chiến Tranh Quái Vật".

Ở mỗi cửa sổ, bot xem danh sách:
  - thấy nút xanh "Tham gia" -> nhấn -> nhấn "Hành quân" -> game tự về danh sách
  - mặc định tham gia MỌI rally. Chạy kèm --svs (dùng lúc SvS) -> chỉ nhấn
    "Tham gia" của rally do người có ảnh trong ralliers/ tổ chức
  - nhấn "Tham gia" mà game không mở màn chọn quân -> full đường hành quân
    -> sang cửa sổ khác, FULL_WAIT giây sau mới quay lại cửa sổ này
  - phần đang thấy hết nút "Tham gia" -> cuộn xuống tìm tiếp; tới cuối danh
    sách -> cuộn về đầu, sang cửa sổ khác, POLL_INTERVAL giây sau quay lại

Chạy (trong thư mục join_rallies):
    uv run python join_rallies.py                # chạy bot
    uv run python join_rallies.py --check        # kiểm tra (không click): cửa sổ game,
                                                 # độ khớp ảnh mẫu, số rally thấy được
    uv run python join_rallies.py --test-scroll  # thử cuộn danh sách xuống rồi lên
    uv run python join_rallies.py --svs          # SvS: chỉ vào rally của người trong ralliers/
    uv run python join_rallies.py --check --svs  # kiểm tra cả việc nhận diện người tổ chức
Các lệnh đều CHỜ: mở game ở màn "Chiến Tranh Quái Vật", nhấn F4 (config.HOTKEY_NAME)
-> bíp -> bắt đầu. Nhấn F4 lần nữa -> bíp -> dừng.
"""

import ctypes

# Phải đặt TRƯỚC khi import pyautogui: dùng tọa độ pixel thật trên mọi màn hình
# (laptop scale 125% + màn hình rời 100% vẫn khớp tọa độ chụp/click).
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

import argparse
import logging
import os
import sys
import threading
import time
import winsound

import pyautogui
import win32api
import win32con

import config
import image_processor as img_proc
import window_locator
from position_memory import PositionMemory

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(win)s%(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


class _WindowTag(logging.Filter):
    """Thêm "[PID xxx] " của cửa sổ game đang xử lý vào đầu mỗi dòng log."""
    tag = ""

    def filter(self, record):
        record.win = _WindowTag.tag
        return True


for _h in logging.getLogger().handlers:
    _h.addFilter(_WindowTag())

# Kết quả của 1 lần tham gia
JOINED, FULL, ERROR = "joined", "full", "error"


def start_hotkey_watcher():
    """
    Luồng nền theo dõi phím config.HOTKEY_NAME (mặc định F4) ở bất kỳ cửa sổ nào:
      - nhấn lần 1: kêu bíp -> bắt đầu chạy bot
      - nhấn lần 2: kêu bíp -> dừng bot ngay
    Trả về threading.Event được set khi nhấn lần 1.
    """
    name = config.HOTKEY_NAME
    vk = getattr(win32con, f"VK_{name}")
    started = threading.Event()

    def _watch():
        was_down = True   # bỏ qua nếu phím đang được giữ lúc khởi động
        while True:
            down = bool(win32api.GetAsyncKeyState(vk) & 0x8000)
            if down and not was_down:          # chỉ tính lúc vừa nhấn xuống
                if not started.is_set():
                    winsound.Beep(1000, 200)
                    logger.info(f"Đã nhấn {name} -> BẮT ĐẦU.")
                    started.set()
                else:
                    winsound.Beep(500, 400)
                    logger.warning(f"Đã nhấn {name} -> DỪNG BOT.")
                    logging.shutdown()
                    os._exit(0)
            was_down = down
            time.sleep(0.05)

    threading.Thread(target=_watch, daemon=True).start()
    return started


def wait_hotkey(action):
    """Chờ người dùng chuyển sang game rồi nhấn phím tắt. False nếu Ctrl+C."""
    started = start_hotkey_watcher()
    key = config.HOTKEY_NAME
    logger.info(f'Sẵn sàng. Mở màn "Chiến Tranh Quái Vật" ở MỌI cửa sổ game rồi nhấn {key} để {action} '
                f"(nhấn {key} lần nữa để DỪNG).")
    try:
        started.wait()
        return True
    except KeyboardInterrupt:
        return False


def scan_list(screen):
    """
    Đọc danh sách rally trên ảnh chụp game.
    Trả về (list tâm các nút xanh "Tham gia" theo thứ tự đọc, số nút "Đã tham gia").
    """
    joins = [pos for _, pos, size in img_proc.find_all(screen, config.JOIN_BUTTON,
                                                       config.JOIN_CONFIDENCE)
             if img_proc.mean_saturation(screen, pos, size) >= config.JOIN_MIN_SATURATION]
    joined = len(img_proc.find_all(screen, config.JOINED_BUTTON, config.JOINED_CONFIDENCE))
    return joins, joined


def load_ralliers():
    """{tên: đường dẫn ảnh} các người tổ chức trong ralliers/. Rỗng = không lọc."""
    if not os.path.isdir(config.RALLIERS_DIR):
        return {}
    return {os.path.splitext(f)[0]: os.path.join(config.RALLIERS_DIR, f)
            for f in sorted(os.listdir(config.RALLIERS_DIR))
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".bmp"))}


def player_crop(screen, button):
    """Cắt vùng player (avatar + tên người tổ chức) của thẻ có nút "Tham gia" tại button."""
    bx, by = button
    left, top, right, bottom = (int(v * config.TEMPLATE_SCALE) for v in config.RALLIER_REGION)
    h, w = screen.shape[:2]
    return screen[max(0, by + top):min(h, by + bottom), max(0, bx + left):min(w, bx + right)]


def identify_rallier(screen, button, ralliers):
    """
    So vùng player của thẻ với từng ảnh trong ralliers/.
    Trả về (tên khớp | None, tên giống nhất, độ khớp cao nhất).
    """
    crop = player_crop(screen, button)
    best_name, best = None, 0.0
    for name, path in ralliers.items():
        score, _ = img_proc.match_template(crop, path)
        if score > best:
            best_name, best = name, score
    return (best_name if best >= config.RALLIER_CONFIDENCE else None), best_name, best


class Account:
    """Trạng thái riêng của 1 cửa sổ game (1 tài khoản / 1 PID)."""

    def __init__(self, pid):
        self.pid = pid
        self.joined_total = 0           # số rally đã tham gia trong lần chạy này
        self.failed_until = {}          # (trang cuộn, ô lưới) của thẻ lỗi -> bỏ qua tới lúc này
        self.page = 0                   # đã cuộn xuống bao nhiêu lần tính từ đầu danh sách
        self.next_check = 0.0           # thời điểm được quay lại xử lý cửa sổ này
        self.next_rallies_check = 0.0   # thời điểm xem lại icon chiến tranh (Rallies.png)
        self.last_status = None


class RallyJoiner:
    """Bot tự tham gia rally boss của liên minh, lần lượt trên mọi cửa sổ game."""

    def __init__(self):
        pyautogui.FAILSAFE = config.ENABLE_FAILSAFE
        self.accounts = {}              # pid -> Account
        self.acc = None                 # tài khoản (cửa sổ) đang xử lý
        self.game_window = None         # cửa sổ đang xử lý
        self.last_scroll_ratio = 0.0    # tỉ lệ điểm ảnh thay đổi ở lần cuộn gần nhất
        self.positions = PositionMemory(config.LEARN_CONFIRM_COUNT, config.LEARN_RECHECK_EVERY)
        self.ralliers = load_ralliers() if config.CHECK_RALLIER else {}
        if not config.CHECK_RALLIER:
            logger.info("Kiểm tra người tổ chức: TẮT -> tham gia MỌI rally (bật cho SvS bằng --svs).")
        elif self.ralliers:
            logger.info(f"Kiểm tra người tổ chức: BẬT -> chỉ tham gia rally của: "
                        f"{', '.join(self.ralliers)}")
        else:
            logger.warning("Kiểm tra người tổ chức: BẬT nhưng thư mục ralliers/ trống "
                           "-> tham gia MỌI rally.")

        windows = window_locator.find_game_windows()
        if not windows:
            raise SystemExit("Không tìm thấy cửa sổ game. Mở game rồi chạy lại.")
        logger.info(f"Thấy {len(windows)} cửa sổ game: PID " + ", ".join(str(p) for _, p in windows))

    def select(self, hwnd, pid):
        """Kích hoạt cửa sổ game (hwnd, pid) làm cửa sổ đang xử lý. False nếu không được."""
        window_locator.activate_window(hwnd)
        time.sleep(config.SWITCH_DELAY)
        gw = window_locator.window_info(hwnd, pid)
        if gw is None:
            logger.warning(f"Không kích hoạt được cửa sổ game PID {pid} (đã đóng / đang thu nhỏ?).")
            return False
        self.game_window = gw
        self.acc = self.accounts.setdefault(pid, Account(pid))
        _WindowTag.tag = f"[PID {pid}] "
        return True

    # ======================================================
    # CỬA SỔ GAME & CLICK
    # ======================================================
    def _screenshot(self):
        window_locator.ensure_foreground(self.game_window)
        return img_proc.take_screenshot(self.game_window.region)

    def _to_screen(self, pos):
        return pos[0] + self.game_window.left, pos[1] + self.game_window.top

    def _click_screen(self, x, y, description):
        """
        Đưa chuột thật tới (x, y) tọa độ MÀN HÌNH (game đọc vị trí chuột để hover)
        rồi gửi click qua window message cho chắc "ăn".
        """
        try:
            pyautogui.moveTo(x, y, duration=0.2)
            time.sleep(0.2)
        except pyautogui.FailSafeException:
            raise
        except Exception as e:
            logger.warning(f"  Không di chuyển được chuột tới ({x},{y}): {e}")
        logger.info(f"  click -> {description} ({x}, {y})")
        ok = window_locator.click_window(self.game_window, x, y)
        time.sleep(config.UI_CLICK_DELAY)
        return ok

    def _click_at(self, pos, description):
        """pos: tọa độ trong ảnh chụp game."""
        return self._click_screen(*self._to_screen(pos), description)

    def _learn_back(self, screen):
        """Đang ở màn chọn quân: tìm nút Back trong ảnh để học vị trí."""
        score, pos = img_proc.match_template(screen, config.BACK_BUTTON)
        if pos is not None and score >= config.BACK_CONFIDENCE:
            self.positions.record("Back", self.game_window, self._to_screen(pos))

    def _go_back(self):
        """Thoát màn chọn quân về danh sách: nút Back (vị trí đã học / tìm ảnh), không thì Esc."""
        learned = self.positions.learned("Back", self.game_window)
        if learned:
            self._click_screen(*learned, "nút Back (vị trí đã học)")
            if self._back_on_list(2):
                return
            logger.warning("  Click Back theo vị trí đã học không ăn -> học lại.")
            self.positions.forget("Back", self.game_window)

        screen = self._screenshot()
        score, pos = img_proc.match_template(screen, config.BACK_BUTTON)
        if pos is not None and score >= config.BACK_CONFIDENCE:
            self.positions.record("Back", self.game_window, self._to_screen(pos))
            self._click_at(pos, "nút Back")
            return
        logger.info("  Không thấy nút Back -> nhấn Esc để quay lại danh sách")
        window_locator.activate_window(self.game_window)
        time.sleep(0.2)
        pyautogui.press("esc")
        time.sleep(config.UI_CLICK_DELAY)

    def _back_on_list(self, timeout):
        """Chờ danh sách rally hiện lại (thấy nút Tham gia hoặc Đã tham gia)."""
        end = time.time() + timeout
        while True:
            joins, joined = scan_list(self._screenshot())
            if joins or joined:
                return True
            if time.time() >= end:
                return False
            time.sleep(0.4)

    # ======================================================
    # CUỘN DANH SÁCH
    # ======================================================
    def _point(self, frac):
        """Tọa độ MÀN HÌNH từ tỉ lệ (0..1) vùng client cửa sổ game."""
        gw = self.game_window
        return int(gw.left + frac[0] * gw.width), int(gw.top + frac[1] * gw.height)

    def scroll(self, down=True):
        """Cuộn danh sách 1 nấc. Trả về True nếu danh sách thật sự di chuyển."""
        before = self._screenshot()
        start, end = self._point(config.SCROLL_FROM), self._point(config.SCROLL_TO)
        if config.SCROLL_METHOD == "wheel":
            clicks = config.SCROLL_WHEEL_CLICKS
            pyautogui.scroll(-clicks if down else clicks, x=start[0], y=start[1])
        else:
            if not down:
                start, end = end, start
            pyautogui.moveTo(*start, duration=0.1)
            pyautogui.mouseDown()
            pyautogui.moveTo(*end, duration=0.5)
            time.sleep(0.3)          # giữ chuột lại cho danh sách không trôi theo quán tính
            pyautogui.mouseUp()
        time.sleep(config.SCROLL_SETTLE)
        self.last_scroll_ratio = img_proc.changed_ratio(before, self._screenshot())
        logger.debug(f"  cuộn {'xuống' if down else 'lên'}: thay đổi {self.last_scroll_ratio:.1%}")
        return self.last_scroll_ratio >= config.SCROLL_MOVED_RATIO

    def scroll_to_top(self):
        if self.acc.page == 0:
            return
        logger.info("  Cuộn về đầu danh sách.")
        for _ in range(config.SCROLL_MAX_PAGES):
            if not self.scroll(down=False):
                break
        self.acc.page = 0

    # ======================================================
    # THAM GIA 1 RALLY
    # ======================================================
    def _card_key(self, pos):
        """Thẻ rally theo (trang cuộn, ô lưới 100px) - nhớ thẻ lỗi dù lệch vài pixel."""
        return self.acc.page, pos[0] // 100, pos[1] // 100

    def _wait_march_screen(self):
        """Chờ màn chọn quân; trả về tâm nút "Hành quân" hoặc None."""
        end = time.time() + config.MARCH_SCREEN_TIMEOUT
        while True:
            screen = self._screenshot()
            score, pos = img_proc.match_template(screen, config.MARCH_BUTTON)
            if pos is not None and score >= config.MARCH_CONFIDENCE:
                self._learn_back(screen)
                return pos
            if time.time() >= end:
                return None
            time.sleep(0.4)

    def join(self, pos):
        """Nhấn "Tham gia" tại pos rồi "Hành quân". Trả về JOINED / FULL / ERROR."""
        self._click_at(pos, '"Tham gia"')
        march = self._wait_march_screen()
        if march is None:
            if self._back_on_list(1):
                # Game không mở màn chọn quân -> full đường hành quân
                return FULL
            logger.warning('  Không thấy nút "Hành quân" -> quay lại danh sách.')
            self._go_back()
            return ERROR

        self._click_at(march, '"Hành quân"')
        if self._back_on_list(config.LIST_RETURN_TIMEOUT):
            return JOINED
        # Vẫn kẹt ở màn chọn quân (vd. popup báo lỗi) -> coi như không tham gia được
        logger.warning("  Hành quân xong nhưng chưa quay lại danh sách -> quay lại.")
        self._go_back()
        return ERROR

    # ======================================================
    # MỞ LẠI MÀN CHIẾN TRANH KHI BỊ MẤT
    # ======================================================
    def reopen_war_screen(self):
        """
        Mỗi RALLIES_CHECK_INTERVAL giây: thấy icon chiến tranh (Rallies.png) ở màn
        hình chính -> màn chiến tranh đã bị đóng -> nhấn icon để mở lại.
        Trả về True nếu đã nhấn mở lại.
        """
        acc = self.acc
        if not os.path.exists(config.RALLIES_ICON) or acc.next_rallies_check > time.time():
            return False
        acc.next_rallies_check = time.time() + config.RALLIES_CHECK_INTERVAL

        score, pos = img_proc.match_template(self._screenshot(), config.RALLIES_ICON)
        if pos is None or score < config.RALLIES_CONFIDENCE:
            return False
        logger.warning(f"Màn chiến tranh đã bị đóng (thấy icon chiến tranh, khớp {score:.2f}) "
                       f"-> mở lại.")
        self._click_at(pos, "icon chiến tranh")
        time.sleep(config.RALLIES_OPEN_DELAY)
        if os.path.exists(config.MONSTER_TAB):
            score, tab = img_proc.match_template(self._screenshot(), config.MONSTER_TAB)
            if tab is not None and score >= config.MONSTER_TAB_CONFIDENCE:
                self._click_at(tab, 'tab "Chiến Tranh Quái Vật"')
        acc.page = 0                    # màn mới mở luôn ở đầu danh sách
        acc.last_status = None
        return True

    # ======================================================
    # VÒNG LẶP CHÍNH
    # ======================================================
    def _status(self, text, level=logging.INFO):
        """Chỉ in trạng thái chờ khi nó thay đổi (tránh spam log)."""
        if text != self.acc.last_status:
            logger.log(level, text)
            self.acc.last_status = text

    def _done(self, text, wait):
        """Xong cửa sổ hiện tại: về đầu danh sách, wait giây sau mới quay lại."""
        self._status(text)
        self.scroll_to_top()
        self.acc.next_check = time.time() + wait

    def process_current(self):
        """Tham gia hết rally có thể trên cửa sổ đang xử lý rồi trả về."""
        acc = self.acc
        skipped = False     # đã thấy rally của người ngoài ralliers/ trong lượt này
        while True:
            screen = self._screenshot()
            joins, joined = scan_list(screen)

            if not joins and not joined and acc.page == 0:
                self._done('Không thấy rally nào (danh sách trống, hoặc game không ở màn '
                           '"Chiến Tranh Quái Vật").', config.POLL_INTERVAL)
                return
            if joined >= config.MAX_MARCHES:
                self._done(f"Full đường hành quân ({config.MAX_MARCHES}) -> thử lại sau "
                           f"{config.FULL_WAIT}s.", config.FULL_WAIT)
                return

            if self.ralliers:
                cards = []
                for p in joins:
                    name, closest, score = identify_rallier(screen, p, self.ralliers)
                    if name:
                        cards.append((p, name))
                    else:
                        skipped = True
                        logger.debug(f"  Bỏ qua rally {p}: giống {closest} nhất ({score:.2f})")
            else:
                cards = [(p, None) for p in joins]

            now = time.time()
            todo = [(p, name) for p, name in cards
                    if acc.failed_until.get(self._card_key(p), 0) <= now]
            if not todo:
                # Phần đang thấy không còn rally để vào -> cuộn xuống tìm tiếp
                if acc.page < config.SCROLL_MAX_PAGES and self.scroll(down=True):
                    acc.page += 1
                    continue
                self._done("Chưa có rally mới để tham gia"
                           + (" (bỏ qua rally của người ngoài ralliers/)." if skipped else "."),
                           config.POLL_INTERVAL)
                return

            acc.last_status = None
            pos, name = todo[0]
            logger.info(f"--- Thấy {len(todo)} rally chưa tham gia -> tham gia rally đầu tiên"
                        + (f" (của {name})." if name else "."))
            result = self.join(pos)
            if result == JOINED:
                acc.joined_total += 1
                logger.info(f"✅ Đã tham gia rally (tổng lần chạy này: {acc.joined_total}).")
            elif result == FULL:
                self._done(f"Full đường hành quân -> thử lại sau {config.FULL_WAIT}s.",
                           config.FULL_WAIT)
                return
            else:
                acc.failed_until[self._card_key(pos)] = time.time() + config.FAILED_SKIP_SECONDS

    def run(self):
        logger.info(f"Bắt đầu tự tham gia rally (mỗi tài khoản tối đa {config.MAX_MARCHES} đạo quân).")
        while True:
            windows = window_locator.find_game_windows()
            if not windows:
                time.sleep(config.POLL_INTERVAL)
                continue
            now = time.time()

            def wake_at(pid):
                """Lúc cửa sổ cần được xem lại: tham gia rally hoặc kiểm tra icon chiến tranh."""
                a = self.accounts.get(pid)
                if a is None:
                    return 0.0
                if not os.path.exists(config.RALLIES_ICON):
                    return a.next_check
                return min(a.next_check, a.next_rallies_check)

            due = [(h, p) for h, p in windows if wake_at(p) <= now]
            if not due:
                # Mọi cửa sổ đều đang chờ -> ngủ tới lúc cửa sổ sớm nhất cần xem lại
                wake = min(wake_at(p) for _, p in windows)
                time.sleep(min(max(wake - now, 0.2), config.POLL_INTERVAL))
                continue
            for hwnd, pid in due:
                if self.select(hwnd, pid):
                    # Màn chiến tranh bị đóng -> mở lại rồi xử lý luôn; còn không thì
                    # chỉ xử lý khi tới lượt (đang chờ full / chờ rally mới thì thôi)
                    if self.reopen_war_screen() or self.acc.next_check <= time.time():
                        self.process_current()
                else:
                    self.accounts.setdefault(pid, Account(pid)).next_check = \
                        time.time() + config.POLL_INTERVAL
                _WindowTag.tag = ""


# ======================================================
# KIỂM TRA TRƯỚC KHI CHẠY (KHÔNG CLICK)
# ======================================================
def check_window(gw):
    """Kiểm tra 1 cửa sổ game (đã được kích hoạt): chụp ảnh, độ khớp ảnh mẫu."""
    print(f"\n========== {gw} ==========")
    screen = img_proc.take_screenshot(gw.region)
    shot = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        f"check_screenshot_{gw.pid}.png")
    import cv2
    cv2.imwrite(shot, screen)
    print(f"     Ảnh chụp game: {shot}")

    templates = [('"Tham gia" (xanh)', config.JOIN_BUTTON, config.JOIN_CONFIDENCE),
                 ('"Đã tham gia" (xám)', config.JOINED_BUTTON, config.JOINED_CONFIDENCE),
                 ('"Hành quân"', config.MARCH_BUTTON, config.MARCH_CONFIDENCE),
                 ("Back", config.BACK_BUTTON, config.BACK_CONFIDENCE),
                 ("Icon chiến tranh (Rallies)", config.RALLIES_ICON, config.RALLIES_CONFIDENCE),
                 ('Tab "Chiến Tranh Quái Vật"', config.MONSTER_TAB, config.MONSTER_TAB_CONFIDENCE)]
    print(f"Độ khớp ảnh mẫu (TEMPLATE_SCALE = {config.TEMPLATE_SCALE}). "
          f'Ở màn "Chiến Tranh Quái Vật" chỉ cần nút Tham gia / Đã tham gia khớp;'
          f" Hành quân / Back chỉ khớp ở màn chọn quân:")
    for name, path, need in templates:
        if not os.path.exists(path):
            print(f"  [THIẾU] {name:22s} chưa có ảnh {os.path.basename(path)}")
            continue
        score, _ = img_proc.match_template(screen, path)
        best = max((img_proc.match_template(screen, path, s / 100)[0], s / 100)
                   for s in range(60, 155, 5))
        status = "OK " if score >= need else "-- "
        print(f"  [{status}] {name:22s} khớp {score:.2f} (cần {need})  "
              f"| tốt nhất {best[0]:.2f} ở scale {best[1]}")

    joins, joined = scan_list(screen)
    print(f"Danh sách rally: {len(joins)} nút xanh \"Tham gia\" {joins}, "
          f"{joined} nút \"Đã tham gia\" (tối đa {config.MAX_MARCHES}).")

    ralliers = load_ralliers() if config.CHECK_RALLIER else {}
    if not config.CHECK_RALLIER:
        print("Người tổ chức: kiểm tra TẮT -> tham gia MỌI rally "
              "(chạy --check --svs để kiểm tra ảnh trong ralliers/).")
    elif not ralliers:
        print("Người tổ chức: kiểm tra BẬT nhưng ralliers/ trống -> tham gia MỌI rally.")
    else:
        print(f"Người tổ chức (ralliers/, cần khớp {config.RALLIER_CONFIDENCE}):")
        for name, path in ralliers.items():
            score, pos = img_proc.match_template(screen, path)
            best = max((img_proc.match_template(screen, path, s / 100)[0], s / 100)
                       for s in range(60, 155, 5))
            print(f"  {name:20s} khớp {score:.2f} tại {pos} | tốt nhất {best[0]:.2f} ở scale {best[1]}")
        for i, pos in enumerate(joins, 1):
            name, closest, score = identify_rallier(screen, pos, ralliers)
            crop_file = os.path.join(os.path.dirname(shot), f"check_player_{gw.pid}_{i}.png")
            cv2.imwrite(crop_file, player_crop(screen, pos))
            print(f"  Nút Tham gia {pos}: giống {closest} nhất ({score:.2f}) -> "
                  + (f"của {name} -> THAM GIA" if name else "BỎ QUA")
                  + f"  | vùng player đã cắt: {crop_file}")
    a, b = (config.SCROLL_FROM, config.SCROLL_TO)
    print(f"Cuộn ({config.SCROLL_METHOD}): từ {(int(a[0] * gw.width), int(a[1] * gw.height))} "
          f"tới {(int(b[0] * gw.width), int(b[1] * gw.height))} (tọa độ trong ảnh chụp)."
          f" Điểm này phải nằm trong vùng danh sách, không trúng nút nào.")


def check():
    windows = window_locator.find_game_windows()
    if not windows:
        return 1
    print(f"\n[OK] Thấy {len(windows)} cửa sổ game: PID " + ", ".join(str(p) for _, p in windows))
    for m in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(m[0])
        tag = " (màn hình CHÍNH)" if info["Flags"] & 1 else ""
        print(f"     {info['Device']}: {info['Monitor']}{tag}")

    for hwnd, pid in windows:
        window_locator.activate_window(hwnd)
        time.sleep(1.5)
        gw = window_locator.window_info(hwnd, pid)
        if gw is None:
            print(f"\n[LỖI] Không kích hoạt được cửa sổ PID {pid}.")
            continue
        check_window(gw)
    return 0


def test_scroll():
    """Ở từng cửa sổ game: cuộn xuống 1 nấc rồi cuộn lên, báo danh sách có di chuyển không."""
    bot = RallyJoiner()
    for hwnd, pid in window_locator.find_game_windows():
        if not bot.select(hwnd, pid):
            continue
        joins, joined = scan_list(bot._screenshot())
        logger.info(f"Trước khi cuộn: {len(joins)} Tham gia, {joined} Đã tham gia.")
        moved = bot.scroll(down=True)
        joins, joined = scan_list(bot._screenshot())
        logger.info(f"Cuộn xuống ({config.SCROLL_METHOD}): "
                    f"{'ĐÃ di chuyển' if moved else 'KHÔNG di chuyển'} "
                    f"(thay đổi {bot.last_scroll_ratio:.1%}, ngưỡng {config.SCROLL_MOVED_RATIO:.0%}). "
                    f"Sau khi cuộn: {len(joins)} Tham gia, {joined} Đã tham gia.")
        time.sleep(1)
        moved_up = bot.scroll(down=False)
        logger.info(f"Cuộn lên: {'ĐÃ di chuyển' if moved_up else 'KHÔNG di chuyển'} "
                    f"(thay đổi {bot.last_scroll_ratio:.1%}).")
        if not moved:
            logger.info("Nếu danh sách đủ dài mà không cuộn được: đổi SCROLL_METHOD "
                        "(drag <-> wheel) hoặc chỉnh SCROLL_FROM / SCROLL_TO trong config.py.")
        _WindowTag.tag = ""
    return 0


def main():
    ap = argparse.ArgumentParser(description="Bot tự tham gia Chiến Tranh Quái Vật cho Evony")
    ap.add_argument("--check", action="store_true",
                    help="Chỉ kiểm tra các cửa sổ game, ảnh mẫu, danh sách rally (không click)")
    ap.add_argument("--test-scroll", action="store_true",
                    help="Thử cuộn danh sách rally xuống rồi lên ở từng cửa sổ game")
    ap.add_argument("--svs", action=argparse.BooleanOptionalAction, default=None,
                    help="Bật (--svs) / tắt (--no-svs) kiểm tra người tổ chức theo ảnh trong "
                         f"ralliers/ - dùng lúc SvS. Không ghi -> theo config.CHECK_RALLIER "
                         f"(hiện: {'bật' if config.CHECK_RALLIER else 'tắt'})")
    args = ap.parse_args()
    if args.svs is not None:
        config.CHECK_RALLIER = args.svs

    if args.check:
        return check() if wait_hotkey("KIỂM TRA") else 0

    missing = [p for p in (config.JOIN_BUTTON, config.JOINED_BUTTON, config.MARCH_BUTTON)
               if not os.path.exists(p)]
    if missing:
        raise SystemExit("Thiếu ảnh mẫu: " + ", ".join(missing))
    if not os.path.exists(config.BACK_BUTTON):
        logger.warning("Chưa có ảnh Back.png -> khi cần quay lại sẽ nhấn phím Esc.")

    if args.test_scroll:
        return test_scroll() if wait_hotkey("THỬ CUỘN") else 0

    bot = RallyJoiner()   # tìm cửa sổ game ngay để báo lỗi sớm nếu chưa mở game
    if not wait_hotkey("BẮT ĐẦU"):
        return 0
    try:
        bot.run()
    except (KeyboardInterrupt, pyautogui.FailSafeException):
        logger.warning("Đã dừng bot.")
    except Exception as e:
        logger.exception(f"Xảy ra lỗi không mong muốn: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

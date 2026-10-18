"""
daily_vip.py
============
Tự NHẬN THƯỞNG VIP HẰNG NGÀY cho nhiều tài khoản Evony (mỗi tài khoản = 1 user Windows).

Lần lượt từng tài khoản trong config.ACCOUNTS (user chính, kenvin.no1 -> kenvin.no8):
  1. Mở evony.exe bằng user đó (user khác = "Run as different user"). Game của
     user đó đang mở sẵn thì dùng luôn cửa sổ đó.
  2. Chờ rương "Phần thưởng" hiện ở màn hình chính (chỉ hiện khi có phần thưởng,
     thường ~20s sau khi vào game). Popup quảng cáo -> nhấn nút Close / Back.
  3. Nhấn rương "Phần thưởng" -> nhấn "Nhận Tất cả". Nhấn rương mà không thấy
     "Nhận Tất cả" (popup quảng cáo che) -> nhấn Close / Back rồi thử lại.
     Mỗi giờ game cho 1 phần thưởng; trong khung 0h-1h có phần thưởng VIP.
  4. Đóng game của user đó (kể cả game mở sẵn từ trước) rồi mới sang user kế tiếp.
Tài khoản lỗi được thử lại sau (tối đa config.MAX_ATTEMPTS lần), miễn còn trong
khung giờ WINDOW_START -> WINDOW_END. Mỗi lần thử được ghi vào history/YYYY-MM-DD.csv
(user, thành công / thất bại, lý do); user đã thành công trong ngày sẽ được bỏ qua.

Chạy (trong thư mục daily_vip):
    uv run python daily_vip.py --install       # tạo lịch chạy 00:05 hằng ngày (Task Scheduler)
    uv run python daily_vip.py --uninstall     # xóa lịch
    uv run python daily_vip.py                 # chạy ngay (chỉ chạy trong khung 00:00 - 01:00)
    uv run python daily_vip.py --now --users main,1    # THỬ ngoài khung giờ, chỉ user chính + kenvin.no1
    uv run python daily_vip.py --now --force   # chạy lại cả tài khoản đã nhận hôm nay
    uv run python daily_vip.py --check         # mở sẵn game, nhấn F4 -> xem độ khớp ảnh mẫu (không click)
Đang chạy: nhấn F4 (config.HOTKEY_NAME) để dừng.

Lưu ý: lúc 00:05 máy phải đang bật, đã đăng nhập Windows và KHÔNG khóa màn hình
(màn hình khóa thì không chụp / click được game).
"""

import ctypes

# Phải đặt TRƯỚC khi import pyautogui: dùng tọa độ pixel thật trên mọi màn hình
# (laptop scale 125% + màn hình rời 100% vẫn khớp tọa độ chụp/click).
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

import argparse
import base64
import csv
import datetime as dt
import logging
import os
import re
import subprocess
import sys
import threading
import time
import winsound

import cv2
import psutil
import pyautogui
import win32api
import win32con
import win32gui
import win32process
from dotenv import load_dotenv

import config
import image_processor as img_proc
import launcher
import window_locator

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

os.makedirs(config.LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(acct)s%(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(),
              logging.FileHandler(os.path.join(config.LOG_DIR,
                                               f"daily_vip_{dt.date.today():%Y%m%d}.log"),
                                  encoding="utf-8")],
)
logger = logging.getLogger(__name__)


class _AccountTag(logging.Filter):
    """Thêm "[kenvin.no1] " của tài khoản đang xử lý vào đầu mỗi dòng log."""
    tag = ""

    def filter(self, record):
        record.acct = _AccountTag.tag
        return True


for _h in logging.getLogger().handlers:
    _h.addFilter(_AccountTag())

pyautogui.FAILSAFE = config.ENABLE_FAILSAFE
ALL_TASKS = list({id(t): t for ts in [config.DEFAULT_TASKS, *config.ACCOUNT_TASKS.values()]
                  for t in ts}.values())
ALL_BUTTONS = [b for t in ALL_TASKS for b in (t["icon"], t["claim"])] + config.POPUP_BUTTONS


# ======================================================
# PHÍM DỪNG / TRẠNG THÁI MÁY
# ======================================================
def start_hotkey_watcher(wait_for_start):
    """
    Luồng nền theo dõi phím config.HOTKEY_NAME ở bất kỳ cửa sổ nào.
    wait_for_start=True: nhấn lần 1 -> bắt đầu, lần 2 -> dừng. Ngược lại nhấn là dừng.
    Trả về threading.Event được set khi bắt đầu.
    """
    vk = getattr(win32con, f"VK_{config.HOTKEY_NAME}")
    started = threading.Event()
    if not wait_for_start:
        started.set()

    def _watch():
        was_down = True   # bỏ qua nếu phím đang được giữ lúc khởi động
        while True:
            down = bool(win32api.GetAsyncKeyState(vk) & 0x8000)
            if down and not was_down:
                if not started.is_set():
                    winsound.Beep(1000, 200)
                    started.set()
                else:
                    winsound.Beep(500, 400)
                    logger.warning(f"Đã nhấn {config.HOTKEY_NAME} -> DỪNG.")
                    logging.shutdown()
                    os._exit(2)
            was_down = down
            time.sleep(0.05)

    threading.Thread(target=_watch, daemon=True).start()
    return started


def screen_locked():
    """True nếu Windows đang khóa màn hình (không mở được input desktop)."""
    user32 = ctypes.windll.user32
    hdesk = user32.OpenInputDesktop(0, False, 0x0100)   # DESKTOP_SWITCHDESKTOP
    if not hdesk:
        return True
    user32.CloseDesktop(hdesk)
    return False


def keep_awake(on=True):
    """Không cho máy ngủ / tắt màn hình trong lúc tool chạy."""
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if on else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(flags)


# ======================================================
# KHUNG GIỜ & LỊCH SỬ
# ======================================================
def _today_at(hhmm):
    h, m = (int(x) for x in hhmm.split(":"))
    return dt.datetime.combine(dt.date.today(), dt.time(h, m))


SUCCESS, FAILURE, SKIPPED = "THÀNH CÔNG", "THẤT BẠI", "BỎ QUA"
HISTORY_HEADER = ["Ngày", "Giờ", "User", "Kết quả", "Lần thử", "Ghi chú"]


def history_file(day=None):
    return os.path.join(config.HISTORY_DIR, f"{day or dt.date.today()}.csv")


def record(account, result, attempt, note):
    """Ghi 1 dòng vào file lịch sử của hôm nay (utf-8-sig để Excel đọc đúng tiếng Việt)."""
    os.makedirs(config.HISTORY_DIR, exist_ok=True)
    path = history_file()
    new = not os.path.exists(path)
    now = dt.datetime.now()
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(HISTORY_HEADER)
        w.writerow([now.date().isoformat(), now.strftime("%H:%M:%S"), account,
                    result, attempt, note])


def done_today():
    """User đã nhận THÀNH CÔNG hôm nay (theo file lịch sử)."""
    try:
        with open(history_file(), newline="", encoding="utf-8-sig") as f:
            return {r["User"] for r in csv.DictReader(f) if r["Kết quả"] == SUCCESS}
    except OSError:
        return set()


# ======================================================
# TÀI KHOẢN
# ======================================================
def parse_accounts(text):
    """'main,1-3,6' -> ['main', 'kenvin.no1', 'kenvin.no2', 'kenvin.no3', 'kenvin.no6']."""
    if text.strip().lower() == "all":
        return list(config.ACCOUNTS)
    accounts = []
    for part in (p.strip() for p in text.split(",")):
        if not part:
            continue
        if part.lower() == config.MAIN_ACCOUNT:
            accounts.append(config.MAIN_ACCOUNT)
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m or (m.group(2) and int(m.group(2)) < int(m.group(1))):
            raise argparse.ArgumentTypeError(f"'{part}' không hợp lệ - dùng dạng main, 5, 1-3")
        start, end = int(m.group(1)), int(m.group(2) or m.group(1))
        accounts += [config.USER_TEMPLATE.format(n) for n in range(start, end + 1)]
    if not accounts:
        raise argparse.ArgumentTypeError("Danh sách tài khoản rỗng")
    return list(dict.fromkeys(accounts))   # bỏ trùng, giữ thứ tự


def get_password(account):
    """Mật khẩu riêng EVONY_RUNAS_PASSWORD_<N> nếu có, ngược lại mật khẩu chung."""
    m = re.search(r"(\d+)$", account)
    return ((m and os.getenv(f"EVONY_RUNAS_PASSWORD_{m.group(1)}"))
            or os.getenv("EVONY_RUNAS_PASSWORD"))


# ======================================================
# CỬA SỔ GAME
# ======================================================
def largest_window(pids):
    """(hwnd, pid) của cửa sổ hiện, có tiêu đề, lớn nhất thuộc các pid, hoặc None."""
    best = (0, None)

    def _cb(hwnd, _):
        nonlocal best
        if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
            return
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        if pid not in pids:
            return
        l, t, r, b = win32gui.GetWindowPlacement(hwnd)[4]
        area = (r - l) * (b - t)
        if area > best[0]:
            best = (area, (hwnd, pid))

    win32gui.EnumWindows(_cb, None)
    return best[1]


def wait_for_window(game, pids_before, timeout):
    """
    Chờ cửa sổ của game vừa mở xuất hiện và giữ nguyên kích thước WINDOW_SETTLE
    giây (load xong splash). Trả về (hwnd, pid) hoặc None.
    """
    deadline = time.time() + timeout
    last_size, stable_since = None, None
    while time.time() < deadline:
        pids = {game.pid} | (set(launcher.game_pids()) - pids_before)
        try:
            pids |= {c.pid for c in psutil.Process(game.pid).children(recursive=True)}
        except psutil.Error:
            pass
        found = largest_window(pids)
        if found:
            _, _, r, b = win32gui.GetClientRect(found[0])
            if (r, b) != last_size:
                last_size, stable_since = (r, b), time.time()
            elif r > 0 and time.time() - stable_since >= config.WINDOW_SETTLE:
                return found
        elif not game.alive():
            return None
        time.sleep(1)
    return None


class GameSession:
    """Thao tác trong 1 cửa sổ game (1 tài khoản)."""

    def __init__(self, hwnd, pid):
        self.hwnd, self.pid = hwnd, pid
        self.gw = None
        # Bản chụp thứ mấy (1 = laptop, 2 = màn hình rời) + tỉ lệ khớp với cửa sổ
        # này - tìm được khi thấy icon màn hình chính, các bước sau thử nó trước.
        self.variant, self.scale = None, None

    def refresh(self):
        """Đưa game lên trước và cập nhật vị trí cửa sổ. False nếu cửa sổ đã mất."""
        if win32gui.GetForegroundWindow() != self.hwnd or self.gw is None:
            window_locator.activate_window(self.hwnd)
            time.sleep(config.SWITCH_DELAY)
        self.gw = window_locator.window_info(self.hwnd, self.pid)
        return self.gw is not None

    def screenshot(self):
        if not self.refresh():
            raise RuntimeError("Cửa sổ game đã đóng / không hiện được.")
        return img_proc.take_screenshot(self.gw.region)

    def save_debug(self, name):
        try:
            path = os.path.join(config.LOG_DIR, f"{dt.datetime.now():%Y%m%d_%H%M%S}_{name}.png")
            # imencode + tofile: cv2.imwrite không ghi được đường dẫn có tiếng Việt
            cv2.imencode(".png", self.screenshot())[1].tofile(path)
            logger.info(f"  Đã lưu ảnh chụp: {path}")
        except Exception as e:
            logger.warning(f"  Không lưu được ảnh chụp: {e}")

    def find(self, screen, names, confidence, learn=False):
        """
        Tìm nút có các bản chụp names (file trong templates/). Thử lần lượt:
        bản chụp + tỉ lệ đã biết -> mọi bản chụp ở tỉ lệ 1.0 -> (chỉ khi
        learn=True và chưa biết tỉ lệ) mọi tỉ lệ.
        learn=True: ghi nhớ bản chụp + tỉ lệ khớp cho cửa sổ này.
        Trả về (độ khớp, tâm trong ảnh, tên file khớp nhất).
        """
        paths = [os.path.join(config.TEMPLATES_DIR, n) for n in names]
        paths = [p for p in paths if os.path.exists(p)]
        if not paths:
            return 0.0, None, None
        if self.variant is not None and self.variant < len(paths):
            score, pos = img_proc.match_template(screen, paths[self.variant], self.scale)
            if score >= confidence:
                return score, pos, os.path.basename(paths[self.variant])
        best = (0.0, None, None, None)   # độ khớp, tâm, bản chụp, tỉ lệ
        for scales in ([1.0], config.SCALES) if learn and self.scale is None else ([1.0],):
            for i, path in enumerate(paths):
                score, pos, scale = img_proc.match_any_scale(screen, path, scales)
                if score > best[0]:
                    best = (score, pos, i, scale)
            if best[0] >= confidence:
                break
        score, pos, i, scale = best
        if score >= confidence and learn and (i, scale) != (self.variant, self.scale):
            self.variant, self.scale = i, scale
            logger.info(f"  Cửa sổ này dùng ảnh {os.path.basename(paths[i])}, tỉ lệ {scale}.")
        return score, pos, (os.path.basename(paths[i]) if i is not None else None)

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

    def find_button(self, screen, button, learn=False):
        """Tìm 1 nút trong config (dict name/templates/confidence). Trả về tâm hoặc None."""
        score, pos, name = self.find(screen, button["templates"], button["confidence"], learn)
        if score >= button["confidence"]:
            logger.debug(f"  thấy {button['name']} ({score:.2f}, {name})")
            return pos, f"{button['name']} ({score:.2f}, {name})"
        return None

    def close_popup(self, screen):
        """Thấy nút Close / Back -> nhấn, trả về True."""
        for button in config.POPUP_BUTTONS:
            found = self.find_button(screen, button)
            if found:
                self.click(found[0], found[1])
                return True
        return False

    def wait_claim_button(self, button, timeout):
        """Sau khi nhấn rương: chờ nút nhận hiện ra. Trả về (tâm, mô tả) hoặc None."""
        end = time.time() + timeout
        while True:
            found = self.find_button(self.screenshot(), button)
            if found or time.time() >= end:
                return found
            time.sleep(0.5)

    def claim(self, task, timeout, deadline):
        """
        Làm 1 việc nhận thưởng (config.PHAN_THUONG / VIEN_CHINH, xem cách nhận ở
        config.py): nhấn rương -> nút nhận, nhấn rương mà nút nhận không hiện
        (quảng cáo che) -> nhấn lại rương / Close / Back. Rương mất sau khi nhận
        = thành công. Trả về (SUCCESS / SKIPPED / FAILURE, ghi chú).
        """
        name, icon_btn, claim_btn = task["name"], task["icon"], task["claim"]
        other = task.get("skip_if_seen")
        start = time.time()
        end = min(start + timeout, deadline.timestamp())
        clicks, claimed, seen, other_since = 0, False, False, None
        next_report = start + config.WAIT_REPORT_EVERY
        logger.info(f"  [{name}] Chờ {icon_btn['name']} (tối đa {timeout}s)...")
        while time.time() < end:
            if not seen and time.time() >= next_report:
                logger.info(f"  [{name}] ...chưa thấy {icon_btn['name']}, "
                            f"đã chờ {time.time() - start:.0f}s/{timeout}s.")
                next_report += config.WAIT_REPORT_EVERY
            screen = self.screenshot()

            found = self.find_button(screen, claim_btn)
            if found:
                self.click(*found)
                claimed = True
                logger.info(f"  [{name}] Đã nhấn {claim_btn['name']} -> đóng màn nhận thưởng, "
                            "xem rương còn không.")
                self.tidy_up()
                continue

            icon = self.find_button(screen, icon_btn, learn=True)
            if not icon and claimed:
                return SUCCESS, f"{name}: đã nhận, {icon_btn['name']} đã mất"
            if icon:
                if not seen:
                    seen = True
                    logger.info(f"  [{name}] Thấy {icon_btn['name']} sau {time.time() - start:.0f}s.")
                if clicks >= config.MAX_CHEST_CLICKS:
                    break
                clicks += 1
                self.click(*icon)
                if self.wait_claim_button(claim_btn, config.CLAIM_WAIT):
                    continue
                logger.info(f"  [{name}] Nhấn rương mà không thấy {claim_btn['name']} "
                            "-> có thể quảng cáo che, tìm nút Close / Back rồi nhấn lại rương.")
                screen = self.screenshot()
            elif other and not seen and self.find_button(screen, other, learn=True):
                # game đã vào màn hình chính mà chưa thấy rương của việc này
                other_since = other_since or time.time()
                if time.time() - other_since >= task.get("skip_grace", 10):
                    return SKIPPED, (f"{name}: không có (đã thấy {other['name']} "
                                     f"{task.get('skip_grace', 10)}s mà không thấy {icon_btn['name']})")

            if not self.close_popup(screen):
                time.sleep(1)

        if claimed:
            return SUCCESS, f"{name}: đã nhấn {claim_btn['name']} nhưng {icon_btn['name']} vẫn còn"
        if not seen:
            return SKIPPED, (f"{name}: không thấy {icon_btn['name']} sau {time.time() - start:.0f}s "
                             "(chưa có phần thưởng / đã nhận rồi / game chưa vào)")
        return FAILURE, f"{name}: nhấn {icon_btn['name']} {clicks} lần mà không thấy {claim_btn['name']}"

    def tidy_up(self):
        """Sau khi nhận: đóng màn phần thưởng / popup còn lại bằng Close / Back."""
        time.sleep(config.UI_CLICK_DELAY)
        for _ in range(3):
            if not self.close_popup(self.screenshot()):
                break


# ======================================================
# XỬ LÝ 1 TÀI KHOẢN
# ======================================================
def process_account(account, deadline, keep_open):
    """
    Mở game -> nhận phần thưởng -> đóng game.
    Trả về (kết quả SUCCESS / FAILURE / SKIPPED, ghi chú). SKIPPED = không thấy rương.
    """
    game = None
    existing = launcher.running_pid_of(account)
    if existing:
        game = launcher.attach(existing, account)
        found = largest_window({existing})
        logger.info(f"Game của user này đang mở sẵn (PID {existing}) -> dùng luôn.")
    else:
        password = None
        if account != config.MAIN_ACCOUNT:
            password = get_password(account)
            if not password:
                logger.error("Không có mật khẩu trong .env (EVONY_RUNAS_PASSWORD) -> bỏ qua.")
                return FAILURE, "Không có mật khẩu trong .env"
        pids_before = set(launcher.game_pids())
        try:
            game = launcher.launch(account, password)
        except OSError as e:
            logger.error(f"Không mở được game: {e}")
            return FAILURE, f"Không mở được game: {e}"
        logger.info(f"Đã mở evony.exe, PID={game.pid}. Chờ cửa sổ game "
                    f"(tối đa {config.WINDOW_TIMEOUT}s)...")
        t0 = time.time()
        found = wait_for_window(game, pids_before, config.WINDOW_TIMEOUT)
        if found:
            logger.info(f"Cửa sổ game đã sẵn sàng sau {time.time() - t0:.0f}s.")

    if not found:
        logger.error("Không thấy cửa sổ game.")
        if game:
            game.close()
        return FAILURE, "Không thấy cửa sổ game"

    session = GameSession(*found)
    result, notes = FAILURE, []
    try:
        session.refresh()
        logger.info(f"  {session.gw}")
        tasks = config.ACCOUNT_TASKS.get(account, config.DEFAULT_TASKS)
        logger.info(f"  Việc cần làm: {' -> '.join(t['name'] for t in tasks)}")
        for task in tasks:
            result, note = session.claim(task, config.LOAD_TIMEOUT, deadline)
            notes.append(note)
            if result == SUCCESS:
                logger.info(f"  [{task['name']}] ĐÃ NHẬN. {note}.")
            elif result == SKIPPED:
                logger.warning(f"  [{task['name']}] BỎ QUA: {note}.")
                session.save_debug(f"{account}_{task['name']}_khong_thay_ruong")
            else:
                logger.error(f"  [{task['name']}] {note}")
                session.save_debug(f"{account}_{task['name']}_khong_nhan_duoc")
        # result = kết quả việc cuối (Phần thưởng)
    except RuntimeError as e:
        logger.error(str(e))
        result = FAILURE
        notes.append(str(e))
    finally:
        if game and not keep_open and config.CLOSE_GAME_AFTER:
            logger.info(f"Đóng game PID {game.pid}...")
            game.close(session.hwnd)
    return result, " | ".join(notes)


def run(accounts, deadline, force, keep_open):
    skip = set() if force else done_today()
    pending = [a for a in accounts if a not in skip]
    if skip & set(accounts):
        logger.info("Đã nhận hôm nay, bỏ qua: " + ", ".join(a for a in accounts if a in skip))
    attempts = {a: 0 for a in pending}
    final = {}    # account -> (kết quả, ghi chú, thời gian)
    run_start = time.time()
    logger.info(f"Thứ tự: {', '.join(pending) or '-'}")

    while pending:
        account = pending.pop(0)
        left = (deadline - dt.datetime.now()).total_seconds() / 60
        if left < config.MIN_MINUTES_LEFT:
            logger.warning(f"Còn {left:.1f} phút tới hết khung giờ -> dừng.")
            for a in [account] + pending:
                record(a, FAILURE, attempts[a], "Hết khung giờ, chưa chạy")
                final[a] = (FAILURE, "Hết khung giờ, chưa chạy", 0)
            break
        attempts[account] += 1
        _AccountTag.tag = f"[{account}] "
        logger.info(f"===== BẮT ĐẦU (lần thử {attempts[account]}/{config.MAX_ATTEMPTS}) =====")
        t0 = time.time()
        try:
            result, note = process_account(account, deadline, keep_open)
        except Exception as e:
            if isinstance(e, pyautogui.FailSafeException):
                record(account, FAILURE, attempts[account], "Dừng giữa chừng (failsafe)")
                raise
            logger.exception(f"Lỗi không mong muốn: {e}")
            result, note = FAILURE, f"Lỗi: {e!r}"
        took = time.time() - t0
        logger.info(f"===== KẾT THÚC: {result} sau {took:.0f}s - {note} =====")
        _AccountTag.tag = ""
        record(account, result, attempts[account], note)
        final[account] = (result, note, took)
        # Lỗi (không phải do không có rương) -> thử lại sau khi chạy hết lượt
        if result == FAILURE and attempts[account] < config.MAX_ATTEMPTS:
            logger.info(f"[{account}] sẽ thử lại sau khi chạy hết các user khác.")
            pending.append(account)
        time.sleep(config.LAUNCH_GAP)

    logger.info(f"========== TỔNG KẾT ({(time.time() - run_start) / 60:.1f} phút) ==========")
    for account in accounts:
        if account in final:
            result, note, took = final[account]
            logger.info(f"  {account:12s} {result:11s} {took:5.0f}s  {note}")
        elif account in skip:
            logger.info(f"  {account:12s} {'ĐÃ NHẬN':11s}        (đã nhận trước đó hôm nay)")
    counts = {r: sum(1 for v in final.values() if v[0] == r) for r in (SUCCESS, SKIPPED, FAILURE)}
    logger.info(f"Thành công: {counts[SUCCESS]}, bỏ qua (không có rương): {counts[SKIPPED]}, "
                f"thất bại: {counts[FAILURE]}. Lịch sử: {history_file()}")
    return 0 if not counts[FAILURE] else 1


# ======================================================
# KIỂM TRA ẢNH MẪU (KHÔNG CLICK)
# ======================================================
def check():
    windows = window_locator.find_game_windows()
    owners = launcher.game_pids()
    templates = [(b["name"], n, b["confidence"]) for b in ALL_BUTTONS for n in b["templates"]]
    for hwnd, pid in windows:
        window_locator.activate_window(hwnd)
        time.sleep(1.5)
        gw = window_locator.window_info(hwnd, pid)
        if gw is None:
            print(f"\n[LỖI] Không kích hoạt được cửa sổ PID {pid}.")
            continue
        print(f"\n========== {gw} (user: {owners.get(pid) or 'không đọc được'}) ==========")
        screen = img_proc.take_screenshot(gw.region)
        shot = os.path.join(config.LOG_DIR, f"check_{pid}.png")
        cv2.imwrite(shot, screen)
        print(f"     Ảnh chụp game: {shot}")
        for name, file, need in templates:
            path = os.path.join(config.TEMPLATES_DIR, file)
            name = f"{name} [{file}]"
            if not os.path.exists(path):
                print(f"  [THIẾU] {name:45s} chưa có ảnh")
                continue
            score, _ = img_proc.match_template(screen, path, 1.0)
            best, _, scale = img_proc.match_any_scale(screen, path, config.SCALES)
            status = "OK " if best >= need else "-- "
            print(f"  [{status}] {name:45s} khớp {score:.2f} ở scale 1.0 | tốt nhất "
                  f"{best:.2f} ở scale {scale} (cần {need})")
    print("\nChỉ cần 1 trong 2 bản chụp khớp (laptop ...1.png, màn hình rời ...2.png). Rương chỉ hiện\n"
          'khi có phần thưởng; "Nhận Tất cả" chỉ khớp khi đang mở màn phần thưởng; Close / Back khi có popup.')
    return 0


# ======================================================
# TASK SCHEDULER
# ======================================================
def _powershell(script):
    script = "$ProgressPreference = 'SilentlyContinue'\n" + script   # bỏ rác CLIXML
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                           "-EncodedCommand", encoded]).returncode


def install_task():
    script_path = os.path.abspath(__file__)
    ps = f"""
$ErrorActionPreference = 'Stop'
$action = New-ScheduledTaskAction -Execute '{sys.executable}' -Argument '"{script_path}"' -WorkingDirectory '{config.BASE_DIR}'
$trigger = New-ScheduledTaskTrigger -Daily -At '{config.SCHEDULE_TIME}'
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 70) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName '{config.TASK_NAME}' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Get-ScheduledTaskInfo -TaskName '{config.TASK_NAME}' | Select-Object TaskName, NextRunTime | Format-List
"""
    code = _powershell(ps)
    if code == 0:
        print(f"Đã tạo lịch '{config.TASK_NAME}': chạy {config.SCHEDULE_TIME} hằng ngày.\n"
              "Lúc đó máy phải bật, đã đăng nhập Windows và không khóa màn hình.")
    return code


def uninstall_task():
    return _powershell(f"Unregister-ScheduledTask -TaskName '{config.TASK_NAME}' -Confirm:$false")


# ======================================================
def main():
    ap = argparse.ArgumentParser(description="Tự nhận thưởng VIP hằng ngày cho nhiều tài khoản Evony")
    ap.add_argument("--users", type=parse_accounts, default=list(config.ACCOUNTS),
                    help="Tài khoản cần chạy, vd: all | main,1-8 | 1,3,5 (mặc định: tất cả)")
    ap.add_argument("--now", action="store_true",
                    help=f"Chạy cả khi ngoài khung giờ {config.WINDOW_START}-{config.WINDOW_END} (để thử)")
    ap.add_argument("--force", action="store_true", help="Chạy lại cả tài khoản đã nhận hôm nay")
    ap.add_argument("--keep-open", action="store_true", help="Không đóng game sau khi nhận (để chạy thử)")
    ap.add_argument("--check", action="store_true", help="Xem độ khớp ảnh mẫu ở các game đang mở (không click)")
    ap.add_argument("--install", action="store_true", help=f"Tạo lịch chạy {config.SCHEDULE_TIME} hằng ngày")
    ap.add_argument("--uninstall", action="store_true", help="Xóa lịch chạy hằng ngày")
    args = ap.parse_args()

    if args.install:
        return install_task()
    if args.uninstall:
        return uninstall_task()
    if args.check:
        started = start_hotkey_watcher(wait_for_start=True)
        print(f"Mở game ở màn hình chính rồi nhấn {config.HOTKEY_NAME} để kiểm tra...")
        started.wait()
        return check()

    now = dt.datetime.now()
    start, end = _today_at(config.WINDOW_START), _today_at(config.WINDOW_END)
    if start <= now < end:
        deadline = end
    elif args.now:
        deadline = now + (end - start)
        logger.info(f"--now: chạy ngoài khung giờ, tối đa tới {deadline:%H:%M}.")
    else:
        logger.info(f"Ngoài khung giờ {config.WINDOW_START}-{config.WINDOW_END} -> không chạy "
                    "(thêm --now để chạy thử).")
        return 0

    if not os.path.isfile(config.EVONY_EXE):
        logger.error(f"Không tìm thấy {config.EVONY_EXE}")
        return 1
    missing = [b["name"] for t in ALL_TASKS for b in (t["icon"], t["claim"]) if not any(
        os.path.exists(os.path.join(config.TEMPLATES_DIR, n)) for n in b["templates"])]
    if missing:
        logger.error(f"Thiếu ảnh mẫu trong {config.TEMPLATES_DIR} cho: {', '.join(missing)}")
        return 1
    if screen_locked():
        logger.error("Màn hình Windows đang KHÓA -> không chụp / click được game. Dừng.")
        return 1

    load_dotenv(config.ENV_FILE)
    start_hotkey_watcher(wait_for_start=False)
    logger.info(f"Bắt đầu nhận thưởng VIP cho {len(args.users)} tài khoản "
                f"(nhấn {config.HOTKEY_NAME} để dừng).")
    keep_awake(True)
    try:
        return run(args.users, deadline, args.force, args.keep_open)
    except (KeyboardInterrupt, pyautogui.FailSafeException):
        logger.warning("Đã dừng.")
        return 2
    finally:
        keep_awake(False)


if __name__ == "__main__":
    sys.exit(main())

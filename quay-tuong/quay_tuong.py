"""
quay_tuong.py
=============
Quay tướng tự động: bấm Refresh (F5.png) liên tục cho tới khi gặp tướng cần tuyển.

Mỗi đợt:
  1. Bấm Refresh (F5.png) BURST lần liên tiếp, không kiểm tra giữa chừng. Bảng đang có tướng
     Historic/Epic thì game hiện cảnh báo "high quality General" + Confirm và CHẶN Refresh, nên
     các lần bấm còn lại không làm gì (không tốn gem).
  2. Kiểm tra: có icon His.png -> đọc tên bên cạnh (RapidOCR).
       * Tên nằm trong TARGETS (chưa tuyển đủ số lượng) -> tự tuyển: Cancel -> bấm vào ảnh tướng
         (vị trí học từ Queen.png, lưu trong state.json) -> Buy General Token, rồi quay tiếp.
         Tuyển đủ số lượng mọi tướng -> DỪNG.
       * Tên khác -> có Confirm thì bấm; chưa có thì bấm Refresh 1 lần cho Confirm hiện ra rồi bấm.
     Không có icon His mà có Confirm (tướng Epic) -> bấm Confirm.

An toàn:
  - Không thấy nút Refresh / không đọc được tên tướng Historic -> dừng.
  - Dừng bất kỳ lúc nào: nhấn F4 hoặc F8, hoặc Ctrl+C, hoặc đưa chuột vào góc màn hình.

Số đã tuyển được lưu trong quay-tuong/state.json (sửa tay được, xoá file để đếm lại từ 0).

Chạy (ở thư mục gốc repo):
    .venv\\Scripts\\python.exe quay-tuong\\quay_tuong.py
    .venv\\Scripts\\python.exe quay-tuong\\quay_tuong.py --name "Queen Boudica=2" --name "Himiko=1"
    .venv\\Scripts\\python.exe quay-tuong\\quay_tuong.py --check   # chỉ xem bot nhìn thấy gì, không click
"""

import ctypes

# Đặt TRƯỚC khi import pyautogui: tọa độ pixel thật trên mọi màn hình (laptop 125% + màn rời).
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

import argparse
import datetime as dt
import difflib
import json
import logging
import os
import re
import sys
import threading
import time
import winsound

import cv2
import numpy as np
import psutil
import pyautogui
import win32api
import win32con
import win32gui
import win32process
from PIL import ImageGrab

# ----------------------------------------------------------------------------- cấu hình
# Tên tướng cần tuyển (gặp là dừng). Thêm tên khác vào đây hoặc dùng --name.
# Tướng cần tuyển: tên -> số lượng cần. Tuyển đủ thì coi như tướng thường (bỏ qua).
TARGETS = {"Queen Boudica": 6}

# Vị trí bấm vào ảnh tướng, tính từ góc trên-trái nút Refresh. Mặc định đo từ Queen.png;
# mỗi lần thấy Queen.png bot cập nhật lại và lưu vào state.json.
PORTRAIT_OFFSET = (300, -772)

BURST = 10                   # số lần bấm Refresh liên tiếp trước mỗi lần kiểm tra
CLICK_GAP = 0.5              # giây giữa 2 lần bấm Refresh (thử thật: game nhận ~0.7s/lần)
AFTER_BURST = 0.5            # chờ sau đợt bấm cho cảnh báo/tên tướng hiện ra
AFTER_CONFIRM = 0.8          # chờ sau khi bấm Confirm
CONFIRM_WAIT = 2.0           # giây tối đa chờ Confirm hiện ra sau khi bấm Refresh để bỏ qua tướng Historic
NAME_WIDTH = 330             # bề ngang ô tên (bên phải icon His) đem đi OCR
NAME_SIMILARITY = 0.8        # độ giống tối thiểu giữa chữ OCR và tên cần tuyển

THRESH_F5 = 0.80
THRESH_HIS = 0.70
THRESH_CONFIRM = 0.80
THRESH_RECRUIT = 0.80       # Cancel / ảnh tướng / Buy General Token

PROCESS_NAME = "evony.exe"
HERE = os.path.dirname(os.path.abspath(__file__))
TPL_DIR = os.path.join(HERE, "templates")
LOG_DIR = os.path.join(HERE, "logs")
TPL_F5 = os.path.join(TPL_DIR, "F5.png")
TPL_HIS = os.path.join(TPL_DIR, "His.png")
TPL_HISGEN = os.path.join(TPL_DIR, "HisGen.png")
TPL_CONFIRM = os.path.join(TPL_DIR, "Confirm.png")
TPL_CANCEL = os.path.join(TPL_DIR, "Cancel.png")
TPL_BUY = os.path.join(TPL_DIR, "BuyGenToken.png")
TPL_PORTRAIT = os.path.join(TPL_DIR, "Queen.png")
STATE_FILE = os.path.join(HERE, "state.json")

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(),
              logging.FileHandler(os.path.join(LOG_DIR, "quay_tuong.log"), encoding="utf-8")],
)
log = logging.getLogger("quay_tuong")

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05


class Stop(Exception):
    pass


# ----------------------------------------------------------------------------- ảnh
def load_tpl(path):
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"Không đọc được ảnh mẫu: {path}")
    return img


TPL = {}


def tpl(path):
    if path not in TPL:
        TPL[path] = load_tpl(path)
    return TPL[path]


def grab(region):
    x, y, w, h = region
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def best_match(screen, path):
    """(độ khớp, (x, y) góc trên-trái) của chỗ khớp nhất."""
    t = tpl(path)
    if t.shape[0] > screen.shape[0] or t.shape[1] > screen.shape[1]:
        return 0.0, None
    res = cv2.matchTemplate(screen, t, cv2.TM_CCOEFF_NORMED)
    _, val, _, loc = cv2.minMaxLoc(res)
    return val, loc


def all_matches(screen, path, thresh):
    """Mọi chỗ khớp >= thresh (đã gộp các điểm trùng nhau): list (độ khớp, (x, y) góc trên-trái)."""
    t = tpl(path)
    if t.shape[0] > screen.shape[0] or t.shape[1] > screen.shape[1]:
        return []
    res = cv2.matchTemplate(screen, t, cv2.TM_CCOEFF_NORMED)
    h, w = t.shape[:2]
    out = []
    while True:
        _, val, _, loc = cv2.minMaxLoc(res)
        if val < thresh:
            break
        out.append((val, loc))
        x, y = loc
        res[max(0, y - h // 2):y + h // 2 + 1, max(0, x - w // 2):x + w // 2 + 1] = -1
    return out


# ----------------------------------------------------------------------------- OCR
_ocr = None


def ocr_text(img_bgr):
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    big = cv2.resize(img_bgr, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    result, _ = _ocr(big)
    if not result:
        return ""
    result.sort(key=lambda r: r[0][0][0])   # trái -> phải
    return " ".join(r[1] for r in result).strip()


def norm(s):
    return re.sub(r"[^a-z]", "", s.lower())


def name_matches(text, targets):
    """Tên cần tuyển khớp với chữ OCR (None nếu không khớp)."""
    t = norm(text)
    if not t:
        return None
    for name in targets:
        n = norm(name)
        if n in t or difflib.SequenceMatcher(None, t, n).ratio() >= NAME_SIMILARITY:
            return name
    return None


# ----------------------------------------------------------------------------- cửa sổ game
def find_game():
    """(hwnd, vùng client (x, y, w, h)) của cửa sổ evony.exe lớn nhất, hoặc None."""
    pids = {p.pid for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() == PROCESS_NAME}
    best = (0, None)

    def _cb(hwnd, _):
        nonlocal best
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            return
        if win32process.GetWindowThreadProcessId(hwnd)[1] not in pids:
            return
        _, _, w, h = win32gui.GetClientRect(hwnd)
        if w * h > best[0]:
            best = (w * h, hwnd)

    win32gui.EnumWindows(_cb, None)
    hwnd = best[1]
    if hwnd is None:
        return None
    _, _, w, h = win32gui.GetClientRect(hwnd)
    x, y = win32gui.ClientToScreen(hwnd, (0, 0))
    return hwnd, (x, y, w, h)


def focus(hwnd):
    if win32gui.GetForegroundWindow() == hwnd:
        return
    try:
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32gui.SetForegroundWindow(hwnd)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(0.3)
    except Exception as e:
        log.warning(f"Không đưa được game lên trước: {e}")


# ----------------------------------------------------------------------------- bot
STOP_KEYS = {"F4": win32con.VK_F4, "F8": win32con.VK_F8}
_stop_key = None


def _watch_stop_keys():
    """Luồng nền: nhấn F4/F8 (dù chỉ thoáng qua) là ghi nhận để bot dừng ở bước kế tiếp."""
    global _stop_key
    while _stop_key is None:
        for name, vk in STOP_KEYS.items():
            if win32api.GetAsyncKeyState(vk) & 0x8000:
                _stop_key = name
        time.sleep(0.03)


def stop_pressed():
    return _stop_key


def beep():
    for _ in range(3):
        winsound.Beep(1200, 300)
        time.sleep(0.1)


def save_debug(screen, name):
    path = os.path.join(LOG_DIR, f"{dt.datetime.now():%Y%m%d_%H%M%S}_{name}.png")
    cv2.imencode(".png", screen)[1].tofile(path)
    return path


def sub(img, roi, box):
    """Cắt ảnh `img` (chụp vùng roi) theo box (x0, y0, x1, y1) tọa độ client; trả về (ảnh con, (x0, y0) thật)."""
    rx, ry = roi[0], roi[1]
    x0, y0 = max(box[0], rx), max(box[1], ry)
    x1, y1 = min(box[2], rx + img.shape[1]), min(box[3], ry + img.shape[0])
    return img[y0 - ry:y1 - ry, x0 - rx:x1 - rx], (x0, y0)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


class Bot:
    def __init__(self, targets):
        self.targets = targets                       # tên -> số lượng cần
        self.state = load_state()
        self.state.setdefault("recruited", {})
        self.state.setdefault("portrait_offset", list(PORTRAIT_OFFSET))
        self.refreshes = 0
        self.skipped = 0
        self.hwnd, self.region = None, None
        self.f5 = None               # góc trên-trái nút Refresh (tọa độ client), nhớ sau lần tìm đầu

    # --- cửa sổ & vùng chụp (tọa độ client của game)
    def refresh_window(self):
        g = find_game()
        if g is None:
            raise Stop("Không thấy cửa sổ evony.exe.")
        if self.region is not None and g[1] != self.region:
            self.f5 = None           # cửa sổ đổi vị trí/kích thước -> tìm lại nút
        self.hwnd, self.region = g
        focus(self.hwnd)   # game bị cửa sổ khác che thì ảnh chụp sai -> đưa lên trước

    def grab_client(self, box):
        """Chụp box (x0, y0, x1, y1) theo tọa độ client (đã kẹp trong cửa sổ). Trả về (ảnh, box thật)."""
        _, _, w, h = self.region
        x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
        img = grab((self.region[0] + x0, self.region[1] + y0, x1 - x0, y1 - y0))
        return img, (x0, y0, x1, y1)

    def boxes(self):
        fx, fy = self.f5
        fh, fw = tpl(TPL_F5).shape[:2]
        return {
            # cả bảng Recruit General (+ rộng ra 2 bên cho popup Confirm)
            "dialog": (fx - 400, 0, fx + 1000, fy + fh + 80),
            # hàng ô tên tướng (icon His + tên)
            "names": (fx - 100, fy - 450, fx + 700, fy - 150),
            "f5": (fx - 10, fy - 10, fx + fw + 10, fy + fh + 10),
        }

    def locate_f5(self):
        screen, _ = self.grab_client((0, 0, self.region[2], self.region[3]))
        val, loc = best_match(screen, TPL_F5)
        if val < THRESH_F5:
            path = save_debug(screen, "no_refresh_button")
            raise Stop(f"Không thấy nút Refresh (khớp {val:.2f}) - bảng Recruit General chưa mở? Ảnh: {path}")
        self.f5 = loc
        log.info(f"Nút Refresh ở {self.f5} (khớp {val:.2f})")

    def f5_center(self):
        fh, fw = tpl(TPL_F5).shape[:2]
        return self.region[0] + self.f5[0] + fw // 2, self.region[1] + self.f5[1] + fh // 2

    def click(self, x, y, what):
        focus(self.hwnd)
        pyautogui.click(x, y)
        log.debug(f"Bấm {what} tại ({x}, {y})")

    # --- tìm trên ảnh đã chụp
    def confirm_pos(self, img, roi):
        return self.find_button(img, roi, TPL_CONFIRM, THRESH_CONFIRM)

    def find_button(self, img, roi, path, thresh):
        """Tâm ảnh mẫu (tọa độ màn hình) hoặc None. Tìm thô ở 1/2 kích thước, xám rồi so kỹ quanh đó."""
        t = tpl(path)
        h, w = t.shape[:2]
        small = cv2.cvtColor(cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        tsmall = cv2.cvtColor(cv2.resize(t, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        if tsmall.shape[0] > small.shape[0] or tsmall.shape[1] > small.shape[1]:
            return None
        _, coarse, _, cloc = cv2.minMaxLoc(cv2.matchTemplate(small, tsmall, cv2.TM_CCOEFF_NORMED))
        if coarse < thresh - 0.15:
            return None
        cx, cy = cloc[0] * 2, cloc[1] * 2
        near = img[max(0, cy - 8):cy + h + 8, max(0, cx - 8):cx + w + 8]
        val, loc = best_match(near, path)
        if val >= thresh:
            x, y = max(0, cx - 8) + loc[0], max(0, cy - 8) + loc[1]
            return self.region[0] + roi[0] + x + w // 2, self.region[1] + roi[1] + y + h // 2
        return None

    def historic_names(self, img, roi):
        """Đọc tên mọi tướng Historic đang hiện: list chữ OCR."""
        area, _ = sub(img, roi, self.boxes()["names"])
        his_h, his_w = tpl(TPL_HIS).shape[:2]
        box_h = tpl(TPL_HISGEN).shape[0]
        out = []
        for val, (x, y) in all_matches(area, TPL_HIS, THRESH_HIS):
            # Ô tên nằm ngay bên phải icon; lấy rộng để tên dài không bị cắt
            cy = y + his_h // 2
            y0, y1 = max(0, cy - box_h // 2), min(area.shape[0], cy + box_h // 2)
            crop = area[y0:y1, x + his_w:min(area.shape[1], x + his_w + NAME_WIDTH)]
            text = ocr_text(crop) if crop.size else ""
            log.info(f"Thấy tướng Historic (icon khớp {val:.2f}) -> tên đọc được: {text!r}")
            out.append(text)
        return out

    # --- một vòng: kiểm tra màn hình, rồi bấm Refresh BURST lần liên tiếp
    def step(self):
        self.refresh_window()
        if self.f5 is None:
            self.locate_f5()
        img, roi = self.grab_client(self.boxes()["dialog"])

        # 1. Có icon His.png -> đọc tên: tướng cần tuyển thì dừng
        names = self.historic_names(img, roi)
        if self.check_names(names, img, roi):
            return
        cpos = self.confirm_pos(img, roi)

        if names:
            # 2. Tướng Historic không cần: chưa có Confirm thì bấm Refresh 1 lần cho cảnh báo hiện ra
            if cpos is None:
                self.click(*self.f5_center(), "Refresh (gọi Confirm)")
                cpos = self.wait_confirm()
                if cpos is None:
                    self.refreshes += 1
                    log.warning(f"Bấm Refresh để bỏ qua {', '.join(names)} nhưng không hiện Confirm "
                                f"- game đã refresh thẳng.")
                    time.sleep(AFTER_BURST)
                    return
            self.skipped += 1
            log.info(f"Bỏ qua tướng Historic: {', '.join(names)} (tổng bỏ qua {self.skipped}, "
                     f"đã bấm Refresh {self.refreshes} lần)")
            self.click(*cpos, "Confirm")
            self.refreshes += 1
            time.sleep(AFTER_CONFIRM)
            return

        if cpos:
            # Cảnh báo nhưng không có icon His (tướng Epic) -> bỏ qua
            path = save_debug(img, "confirm_no_historic")
            log.info(f"Cảnh báo nhưng không phải tướng Historic (có thể là Epic) -> bấm Confirm. Ảnh: {path}")
            self.click(*cpos, "Confirm")
            self.refreshes += 1
            time.sleep(AFTER_CONFIRM)
            return

        # 3. Không có gì -> bấm Refresh BURST lần liên tiếp
        f5img, _ = sub(img, roi, self.boxes()["f5"])
        if best_match(f5img, TPL_F5)[0] < THRESH_F5:
            log.warning("Nút Refresh không còn ở chỗ cũ -> tìm lại.")
            self.f5 = None
            time.sleep(0.5)
            return
        x, y = self.f5_center()
        for _ in range(BURST):
            if stop_pressed():
                raise Stop(f"Nhấn {stop_pressed()}.")
            self.click(x, y, "Refresh")
            self.refreshes += 1
            time.sleep(CLICK_GAP)
        time.sleep(AFTER_BURST)

    def wait_for(self, path, what, timeout, full=False):
        """Chờ ảnh mẫu hiện ra (trong bảng, hoặc cả cửa sổ nếu full). Trả về tâm (tọa độ màn hình) hoặc None."""
        end = time.time() + timeout
        while True:
            box = (0, 0, self.region[2], self.region[3]) if full else self.boxes()["dialog"]
            img, roi = self.grab_client(box)
            pos = self.find_button(img, roi, path, THRESH_RECRUIT)
            if pos or time.time() > end:
                if pos is None:
                    shot = save_debug(img, "no_" + os.path.splitext(os.path.basename(path))[0])
                    log.warning(f"Không thấy {what}. Ảnh: {shot}")
                return pos
            time.sleep(0.2)

    def remaining(self):
        """Tên -> số còn phải tuyển (chỉ những tướng chưa đủ)."""
        got = self.state["recruited"]
        return {n: need - got.get(n, 0) for n, need in self.targets.items() if got.get(n, 0) < need}

    def portrait_pos(self, img, roi):
        """Tâm ảnh tướng: thấy Queen.png thì dùng (và lưu lại vị trí), không thì dùng vị trí đã lưu."""
        pos = self.find_button(img, roi, TPL_PORTRAIT, THRESH_RECRUIT)
        if pos:
            off = [pos[0] - self.region[0] - self.f5[0], pos[1] - self.region[1] - self.f5[1]]
            if off != self.state["portrait_offset"]:
                self.state["portrait_offset"] = off
                save_state(self.state)
                log.info(f"Lưu vị trí ảnh tướng: {off} (tính từ nút Refresh)")
            return pos
        ox, oy = self.state["portrait_offset"]
        return self.region[0] + self.f5[0] + ox, self.region[1] + self.f5[1] + oy

    def recruit(self, name):
        """Tự tuyển: Cancel cảnh báo -> bấm ảnh tướng -> Buy General Token -> cộng số đã tuyển."""
        img, roi = self.grab_client(self.boxes()["dialog"])
        cancel = self.find_button(img, roi, TPL_CANCEL, THRESH_RECRUIT)
        if cancel:
            self.click(*cancel, "Cancel")
            log.info("Bấm Cancel.")
            time.sleep(0.8)
            img, roi = self.grab_client(self.boxes()["dialog"])

        self.click(*self.portrait_pos(img, roi), "ảnh tướng")
        log.info(f"Bấm ảnh tướng {name}.")
        time.sleep(1.0)

        pos = self.wait_for(TPL_BUY, "nút Buy General Token", 5, full=True)
        if pos is None:
            raise Stop("Không thấy nút Buy General Token -> dừng để bạn tuyển tay.")
        self.click(*pos, "Buy General Token")
        log.info("Bấm Buy General Token.")
        time.sleep(1.5)
        full, froi = self.grab_client((0, 0, self.region[2], self.region[3]))
        shot = save_debug(full, "bought")
        if self.find_button(full, froi, TPL_BUY, THRESH_RECRUIT):
            raise Stop(f"Đã bấm Buy General Token nhưng nút vẫn còn (thiếu vàng?) -> dừng. Ảnh: {shot}")

        got = self.state["recruited"]
        got[name] = got.get(name, 0) + 1
        save_state(self.state)
        log.info(f"ĐÃ TUYỂN {name}: {got[name]}/{self.targets[name]}. Ảnh: {shot}")
        if not self.remaining():
            raise Stop(f"Đã tuyển đủ mọi tướng: {got}")
        log.info(f"Còn cần: {self.remaining()}")
        self.f5 = None     # tìm lại nút Refresh (không thấy -> dừng, chụp ảnh)

    def wait_confirm(self):
        end = time.time() + CONFIRM_WAIT
        while time.time() < end:
            time.sleep(0.15)
            img, roi = self.grab_client(self.boxes()["dialog"])
            pos = self.confirm_pos(img, roi)
            if pos:
                return pos
        return None

    def check_names(self, names, img, roi):
        for text in names:
            hit = name_matches(text, self.remaining())
            if hit:
                path = save_debug(img, "found")
                log.info(f"GẶP TƯỚNG CẦN TUYỂN: {hit} (OCR: {text!r}). Ảnh: {path}")
                self.recruit(hit)
                return True
        if any(not t for t in names):
            path = save_debug(img, "ocr_empty")
            raise Stop(f"Thấy tướng Historic nhưng không đọc được tên -> dừng cho chắc. Ảnh: {path}")

    def run(self):
        log.info(f"Bắt đầu quay tướng. Cần tuyển: {self.targets}, đã tuyển: {self.state['recruited']}. "
                 f"Nhấn F4 hoặc F8 để dừng.")
        t0 = time.time()
        threading.Thread(target=_watch_stop_keys, daemon=True).start()
        try:
            if not self.remaining():
                raise Stop("Đã tuyển đủ mọi tướng (xem state.json).")
            while True:
                if stop_pressed():
                    raise Stop(f"Nhấn {stop_pressed()}.")
                self.step()
        except Stop as e:
            log.info(f"DỪNG: {e}")
            beep()
        except pyautogui.FailSafeException:
            log.info("DỪNG: chuột ở góc màn hình (failsafe).")
        except KeyboardInterrupt:
            log.info("DỪNG: Ctrl+C.")
        dt_ = time.time() - t0
        per = dt_ / self.refreshes if self.refreshes else 0
        log.info(f"Tổng: Refresh {self.refreshes} lần ({per:.2f}s/lần), bỏ qua {self.skipped} tướng Historic.")


def check():
    """Chỉ chụp & in những gì bot thấy, không click."""
    bot = Bot(TARGETS)
    bot.refresh_window()
    print(f"Cửa sổ game: client={bot.region}")
    t = time.time()
    bot.locate_f5()
    print(f"  Tìm nút Refresh: {time.time() - t:.2f}s, bấm tại {bot.f5_center()}")
    t = time.time()
    img, roi = bot.grab_client(bot.boxes()["dialog"])
    print(f"  Chụp bảng: {time.time() - t:.2f}s, vùng {roi}")
    t = time.time()
    print(f"  Confirm: {bot.confirm_pos(img, roi)}  ({time.time() - t:.2f}s)")
    t = time.time()
    print(f"  Tướng Historic: {bot.historic_names(img, roi)}  ({time.time() - t:.2f}s)")
    print(f"  Bấm ảnh tướng tại: {bot.portrait_pos(img, roi)}")
    print(f"  Cần tuyển: {bot.targets}, đã tuyển: {bot.state['recruited']}, còn: {bot.remaining()}")
    print(f"  Ảnh bảng: {save_debug(img, 'check')}")
    print(f"  Ảnh hàng tên: {save_debug(sub(img, roi, bot.boxes()['names'])[0], 'check_names')}")


def main():
    ap = argparse.ArgumentParser(description="Quay tướng: Refresh tới khi gặp tướng cần tuyển.")
    ap.add_argument("--name", action="append",
                    help='tướng cần tuyển, dạng "Tên=số lượng" (thiếu số = 1); lặp lại để thêm nhiều tướng')
    ap.add_argument("--check", action="store_true", help="chỉ xem bot nhìn thấy gì, không click")
    args = ap.parse_args()
    if args.check:
        check()
        return
    targets = TARGETS
    if args.name:
        targets = {}
        for item in args.name:
            n, _, c = item.partition("=")
            targets[n.strip()] = int(c) if c.strip() else 1
    Bot(targets).run()


if __name__ == "__main__":
    main()

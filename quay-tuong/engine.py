"""
engine.py
=========
Lõi Quay Tướng (không có giao diện). Dùng chung cho app.py (UI) và quay_tuong.py (dòng lệnh).

Mỗi vòng:
  1. Chụp bảng Tuyển mộ, tìm icon tướng Historic, đọc tên bên cạnh (RapidOCR).
       * Tướng cần tuyển (chưa đủ số lượng) -> tự mua: Cancel -> bấm ảnh tướng -> Buy General Token
         (tắt tự mua -> dừng để tuyển tay).
       * Tướng khác -> có Confirm thì bấm; chưa có thì bấm Làm mới 1 lần cho Confirm hiện rồi bấm.
     Không có icon Historic mà có Confirm (tướng Epic) -> bấm Confirm.
  2. Không có gì -> bấm Làm mới `burst` lần liên tiếp. Bảng có tướng Historic/Epic thì game hiện
     cảnh báo và chặn Làm mới, nên các lần bấm thừa không tốn gem.

Engine báo cho UI qua emit(kind, data):
  status   {key, args}                       trạng thái hiện tại
  stats    {refreshes, gems, skipped, elapsed, per}
  log      {level, text}
  historic {t, name, action, shot}           một tướng Historic đã gặp (lưu cả vào state.json)
  recruited{name, count, need, shot, time}
  found    {name, shot, time}                gặp tướng cần tuyển khi tắt tự mua
  stopped  {reason_key, reason, kind, refreshes, gems, skipped, shot}
"""

import ctypes

try:   # TRƯỚC khi import pyautogui/tkinter: tọa độ pixel thật trên mọi màn hình
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
except Exception:
    pass

import datetime as dt
import difflib
import logging
import os
import re
import threading
import time
import unicodedata

import cv2
import numpy as np
import psutil
import pyautogui
import win32api
import win32con
import win32gui
import win32process
from PIL import ImageGrab

import config_store as cs
from i18n import tr

log = logging.getLogger("quay_tuong")
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05

VK = {f"F{i}": getattr(win32con, f"VK_F{i}") for i in range(1, 13)}
SCALE_MIN, SCALE_MAX = 0.35, 2.0     # khoảng tỉ lệ giao diện game được dò
OCR_HEIGHT = 96                      # chiều cao (px) ô tên trước khi OCR


class Stop(Exception):
    def __init__(self, reason_key, kind="error", shot="", **args):
        super().__init__(reason_key)
        self.reason_key, self.kind, self.shot, self.params = reason_key, kind, shot, args


# ----------------------------------------------------------------------------- ảnh
_img_cache = {}


def read_image(path):
    """Ảnh BGR (cache theo thời điểm sửa file), None nếu đọc lỗi."""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    hit = _img_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    _img_cache[path] = (mtime, img)
    return img


def grab(region):
    x, y, w, h = region
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def match(screen, tpl):
    """(độ khớp, (x, y) góc trên-trái) của chỗ khớp nhất."""
    if tpl is None or tpl.shape[0] > screen.shape[0] or tpl.shape[1] > screen.shape[1]:
        return 0.0, None
    _, val, _, loc = cv2.minMaxLoc(cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED))
    return val, loc


def save_shot(img, name):
    path = os.path.join(cs.LOG_DIR, f"{dt.datetime.now():%Y%m%d_%H%M%S}_{name}.png")
    cv2.imencode(".png", img)[1].tofile(path)
    return path


def scale_image(img, s):
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    return cv2.resize(img, (max(1, round(img.shape[1] * s)), max(1, round(img.shape[0] * s))), interpolation=interp)


def detect_scale(screen, bases, thresh, prefer=None, fixed=0.0):
    """
    Tìm nút (ảnh mẫu gốc `bases`) trên `screen` ở nhiều tỉ lệ.
    Trả về (độ khớp, (x, y) góc trên-trái, (h, w), tỉ lệ). Thử `prefer` trước cho nhanh.
    """
    def at(s):
        best = (0.0, None, (0, 0), s)
        for b in bases:
            t = scale_image(b, s)
            val, loc = match(screen, t)
            if val > best[0]:
                best = (val, loc, t.shape[:2], s)
        return best

    if fixed:
        return at(fixed)
    if prefer:
        hit = at(prefer)
        if hit[0] >= thresh:
            return hit
    # dò thô ở 1/2 kích thước, ảnh xám, bước 5%
    gray = cv2.cvtColor(cv2.resize(screen, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    coarse = (0.0, 1.0, (0, 0))
    for b in bases:
        bg = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)
        for i in range(34):
            s = round(SCALE_MIN + i * 0.05, 2)
            if s > SCALE_MAX:
                break
            t = scale_image(bg, s * 0.5)
            if min(t.shape) < 6:
                continue
            val, loc = match(gray, t)
            if val > coarse[0]:
                coarse = (val, s, loc)
    # tinh chỉnh ở kích thước thật, bước 1%, chỉ trong vùng quanh chỗ dò thô
    _, s0, (lx, ly) = coarse
    bh = max(b.shape[0] for b in bases) * (s0 + 0.06)
    bw = max(b.shape[1] for b in bases) * (s0 + 0.06)
    x0, y0 = max(0, int(lx * 2 - 0.3 * bw - 12)), max(0, int(ly * 2 - 0.3 * bh - 12))
    area = screen[y0:int(ly * 2 + 1.3 * bh + 12), x0:int(lx * 2 + 1.3 * bw + 12)]
    best = (0.0, None, (0, 0), s0)
    for i in range(-5, 6):
        sc = round(s0 + i * 0.01, 2)
        if not SCALE_MIN - 0.05 <= sc <= SCALE_MAX + 0.05:
            continue
        for b in bases:
            t = scale_image(b, sc)
            val, loc = match(area, t)
            if val > best[0]:
                best = (val, (x0 + loc[0], y0 + loc[1]), t.shape[:2], sc)
    if best[0] < thresh:          # phòng khi vùng cắt trượt: thử cả màn hình ở tỉ lệ tốt nhất
        full = at(best[3])
        if full[0] > best[0]:
            best = full
    return best


def sub(img, roi, box):
    """Cắt ảnh `img` (chụp vùng roi) theo box (x0, y0, x1, y1) tọa độ client; trả về (ảnh con, (x0, y0) thật)."""
    rx, ry = roi[0], roi[1]
    x0, y0 = max(box[0], rx), max(box[1], ry)
    x1, y1 = min(box[2], rx + img.shape[1]), min(box[3], ry + img.shape[0])
    return img[y0 - ry:y1 - ry, x0 - rx:x1 - rx], (x0, y0)


class Templates:
    """Mỗi mục ảnh mẫu có thể có nhiều ảnh (mặc định + ảnh người dùng thêm); dùng ảnh khớp nhất."""

    def __init__(self, settings):
        self.settings = settings
        self.scale = 1.0          # tỉ lệ giao diện game so với lúc chụp ảnh mẫu
        self._scaled = {}

    def base_images(self, key):
        """Ảnh mẫu gốc (chưa phóng/thu)."""
        out = []
        for p in cs.template_paths(self.settings, key):
            img = read_image(p)
            if img is not None:
                out.append(img)
        return out

    def images(self, key):
        """Ảnh mẫu đã phóng/thu theo self.scale."""
        if abs(self.scale - 1.0) < 1e-3:
            return self.base_images(key)
        out = []
        for img in self.base_images(key):
            k = (id(img), round(self.scale, 3))
            if k not in self._scaled:
                self._scaled[k] = scale_image(img, self.scale)
            out.append(self._scaled[k])
        return out

    def first(self, key):
        imgs = self.images(key)
        return imgs[0] if imgs else None

    def best(self, screen, key):
        """(độ khớp, (x, y) góc trên-trái, (h, w)) tốt nhất trong mọi ảnh của mục."""
        best = (0.0, None, (0, 0))
        for t in self.images(key):
            val, loc = match(screen, t)
            if val > best[0]:
                best = (val, loc, t.shape[:2])
        return best

    def all(self, screen, key, thresh):
        """Mọi chỗ khớp >= thresh (gộp điểm trùng, mọi ảnh): list (độ khớp, (x, y), (h, w))."""
        found = []
        for t in self.images(key):
            if t.shape[0] > screen.shape[0] or t.shape[1] > screen.shape[1]:
                continue
            res = cv2.matchTemplate(screen, t, cv2.TM_CCOEFF_NORMED)
            h, w = t.shape[:2]
            while True:
                _, val, _, loc = cv2.minMaxLoc(res)
                if val < thresh:
                    break
                x, y = loc
                if all(abs(x - fx) > w // 2 or abs(y - fy) > h // 2 for _, (fx, fy), _ in found):
                    found.append((val, loc, (h, w)))
                res[max(0, y - h // 2):y + h // 2 + 1, max(0, x - w // 2):x + w // 2 + 1] = -1
        return sorted(found, key=lambda f: f[1][0])

    def find_fast(self, img, key, thresh):
        """
        Tìm nhanh (thô ở 1/2 kích thước, ảnh xám rồi so kỹ quanh đó).
        Trả về (x, y) tâm trong ảnh `img` hoặc None.
        """
        small = cv2.cvtColor(cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA),
                             cv2.COLOR_BGR2GRAY)
        best = None
        for t in self.images(key):
            h, w = t.shape[:2]
            ts = cv2.cvtColor(cv2.resize(t, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            if ts.shape[0] > small.shape[0] or ts.shape[1] > small.shape[1]:
                continue
            _, coarse, _, cloc = cv2.minMaxLoc(cv2.matchTemplate(small, ts, cv2.TM_CCOEFF_NORMED))
            if coarse < thresh - 0.15:
                continue
            cx, cy = cloc[0] * 2, cloc[1] * 2
            x0, y0 = max(0, cx - 8), max(0, cy - 8)
            val, loc = match(img[y0:cy + h + 8, x0:cx + w + 8], t)
            if val >= thresh and (best is None or val > best[0]):
                best = (val, (x0 + loc[0] + w // 2, y0 + loc[1] + h // 2))
        return best[1] if best else None


# ----------------------------------------------------------------------------- OCR + tên
_ocr = None
_ocr_lock = threading.Lock()


def ocr_text(img_bgr):
    global _ocr
    with _ocr_lock:
        if _ocr is None:
            from rapidocr_onnxruntime import RapidOCR
            _ocr = RapidOCR()
        f = OCR_HEIGHT / max(1, img_bgr.shape[0])
        big = cv2.resize(img_bgr, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC if f > 1 else cv2.INTER_AREA)
        result, _ = _ocr(big)
    if not result:
        return ""
    result.sort(key=lambda r: r[0][0][0])   # trái -> phải
    return " ".join(r[1] for r in result).strip()


def norm(s):
    """Chữ thường, bỏ dấu tiếng Việt, chỉ giữ a-z0-9."""
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


def name_matches(text, names, similarity):
    """Tên (trong `names`) khớp với chữ OCR, hoặc None."""
    t = norm(text)
    if not t:
        return None
    for name in names:
        n = norm(name)
        if n and (n in t or difflib.SequenceMatcher(None, t, n).ratio() >= similarity):
            return name
    return None


# ----------------------------------------------------------------------------- cửa sổ game
def find_game(process_name):
    """(hwnd, vùng client (x, y, w, h)) của cửa sổ game lớn nhất, hoặc None."""
    name = process_name.lower()
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == name}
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
        log.debug(f"focus: {e}")


# ----------------------------------------------------------------------------- engine
class Engine:
    def __init__(self, settings, state, emit=None):
        self.settings = settings     # dict dùng chung với UI (UI sửa tại chỗ)
        self.state = state
        self._emit = emit or (lambda kind, data: None)
        self.tpl = Templates(settings)
        self._stop = threading.Event()
        self._stop_reason = None
        self.running = False
        self.hwnd = self.region = self.f5 = None
        self.refreshes = self.skipped = 0
        self.t0 = time.time()

    # --- tiện ích
    def emit(self, event, **data):
        try:
            self._emit(event, data)
        except Exception:
            log.exception("emit")

    def log(self, key, level=logging.INFO, **kw):
        text = tr(key, **kw)
        log.log(level, text)
        self.emit("log", level=level, key=key, text=text)

    def status(self, key, **kw):
        self.emit("status", key=key, args=kw)

    def gems(self):
        return self.refreshes * int(self.settings["gem_per_refresh"])

    def emit_stats(self):
        elapsed = time.time() - self.t0
        self.emit("stats", refreshes=self.refreshes, gems=self.gems(), skipped=self.skipped,
                  elapsed=elapsed, per=elapsed / self.refreshes if self.refreshes else 0.0)

    def th(self, key):
        return float(self.settings["thresholds"][key])

    def request_stop(self, reason_key="stop_user", **args):
        if not self._stop.is_set():
            self._stop_reason = (reason_key, args)
            self._stop.set()

    def check_stop(self):
        if self._stop.is_set():
            key, args = self._stop_reason or ("stop_user", {})
            raise Stop(key, kind="user", **args)

    def sleep(self, seconds):
        if self._stop.wait(seconds):
            self.check_stop()

    def _watch_keys(self):
        keys = [k for k in self.settings.get("stop_keys", []) if k in VK]
        for k in keys:
            win32api.GetAsyncKeyState(VK[k])      # xoá trạng thái "đã nhấn" cũ
        while self.running and not self._stop.is_set():
            for k in keys:
                if win32api.GetAsyncKeyState(VK[k]) & 0x8000:
                    self.request_stop("stop_key", key=k)
            time.sleep(0.03)

    # --- mục tiêu
    def targets(self):
        """Tên -> số cần (bỏ dòng trống)."""
        out = {}
        for t in self.settings.get("targets", []):
            name = str(t.get("name", "")).strip()
            if name:
                out[name] = int(t.get("need", 1))
        return out

    def remaining(self):
        got = self.state["recruited"]
        return {n: need - got.get(n, 0) for n, need in self.targets().items() if got.get(n, 0) < need}

    def add_history(self, name, action, shot=""):
        item = {"t": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "name": name, "action": action, "shot": shot}
        self.state["history"].append(item)
        cs.save_state(self.state)
        self.emit("historic", **item)

    # --- cửa sổ & vùng chụp (tọa độ client của game)
    def refresh_window(self):
        g = find_game(self.settings["process_name"])
        if g is None:
            raise Stop("stop_no_game", proc=self.settings["process_name"])
        if self.region is not None and g[1] != self.region:
            self.f5 = None
        self.hwnd, self.region = g
        focus(self.hwnd)

    def grab_client(self, box):
        _, _, w, h = self.region
        x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])
        return grab((self.region[0] + x0, self.region[1] + y0, x1 - x0, y1 - y0)), (x0, y0, x1, y1)

    def grab_full(self):
        return self.grab_client((0, 0, self.region[2], self.region[3]))

    @property
    def scale(self):
        return self.tpl.scale

    def px(self, v):
        """Số pixel đo ở tỉ lệ 100% -> pixel ở tỉ lệ hiện tại."""
        return int(round(v * self.scale))

    def boxes(self):
        fx, fy = self.f5
        fh, fw = self.f5_size
        p = self.px
        return {
            "dialog": (fx - p(400), 0, fx + p(1000), fy + fh + p(80)),      # bảng Tuyển mộ (+ popup)
            "names": (fx - p(100), fy - p(450), fx + p(700), fy - p(150)),  # hàng ô tên tướng
            "f5": (fx - p(10), fy - p(10), fx + fw + p(10), fy + fh + p(10)),
        }

    def locate_f5(self, timeout=0.0):
        end = time.time() + timeout
        while True:
            screen, _ = self.grab_full()
            val, loc, size, sc = detect_scale(screen, self.tpl.base_images("refresh"), self.th("refresh"),
                                              prefer=self.scale, fixed=float(self.settings.get("scale") or 0))
            if val >= self.th("refresh"):
                self.f5, self.f5_size, self.tpl.scale = loc, size, sc
                self.log("log_refresh_found", pos=loc, score=val, scale=sc)
                return
            if time.time() >= end:
                shot = save_shot(screen, "no_refresh_button")
                raise Stop("stop_no_refresh", shot=shot, score=val)
            self.sleep(0.5)
            self.refresh_window()

    def f5_center(self):
        fh, fw = self.f5_size
        return self.region[0] + self.f5[0] + fw // 2, self.region[1] + self.f5[1] + fh // 2

    def to_screen(self, roi, pos):
        return self.region[0] + roi[0] + pos[0], self.region[1] + roi[1] + pos[1]

    def find(self, img, roi, key, thresh):
        pos = self.tpl.find_fast(img, key, thresh)
        return self.to_screen(roi, pos) if pos else None

    def click(self, x, y):
        self.check_stop()
        focus(self.hwnd)
        pyautogui.click(x, y)

    # --- đọc tướng
    def historic_names(self, img, roi):
        """[(chữ OCR, độ khớp icon)] của mọi tướng Historic đang hiện."""
        area, _ = sub(img, roi, self.boxes()["names"])
        plate = self.tpl.first("his_plate")
        box_h = plate.shape[0] if plate is not None else self.px(48)
        width = self.px(int(self.settings["name_width"]))
        out = []
        for val, (x, y), (his_h, his_w) in self.tpl.all(area, "his_icon", self.th("his_icon")):
            cy = y + his_h // 2
            y0, y1 = max(0, cy - box_h // 2), min(area.shape[0], cy + box_h // 2)
            crop = area[y0:y1, x + his_w:min(area.shape[1], x + his_w + width)]
            text = ocr_text(crop) if crop.size else ""
            self.log("log_historic", score=val, name=repr(text))
            out.append((text, val))
        return out

    def wait_for(self, key, timeout, full=False):
        end = time.time() + timeout
        while True:
            img, roi = self.grab_full() if full else self.grab_client(self.boxes()["dialog"])
            pos = self.find(img, roi, key, self.th("recruit"))
            if pos:
                return pos
            if time.time() > end:
                shot = save_shot(img, f"no_{key}")
                self.log("log_not_found", logging.WARNING, what=tr(f"tpl_{key}"), shot=shot)
                return None
            self.sleep(0.2)

    # --- tuyển
    def portrait_pos(self, img, roi):
        pos = self.find(img, roi, "portrait", self.th("recruit"))
        if pos:
            # lưu theo tỉ lệ 100% để dùng được ở mọi kích thước cửa sổ
            off = [round((pos[0] - self.region[0] - self.f5[0]) / self.scale),
                   round((pos[1] - self.region[1] - self.f5[1]) / self.scale)]
            if off != self.state["portrait_offset"]:
                self.state["portrait_offset"] = off
                cs.save_state(self.state)
                self.log("log_portrait_learned", off=off)
            return pos
        ox, oy = self.state["portrait_offset"]
        return self.region[0] + self.f5[0] + self.px(ox), self.region[1] + self.f5[1] + self.px(oy)

    def recruit(self, name, found_shot):
        need = self.targets()[name]
        now = dt.datetime.now().strftime("%H:%M:%S")
        if not self.settings.get("auto_buy", True):
            self.add_history(name, "found", found_shot)
            self.emit("found", name=name, shot=found_shot, time=now)
            raise Stop("stop_found_manual", kind="found", shot=found_shot, name=name)

        self.status("status_recruiting", name=name)
        img, roi = self.grab_client(self.boxes()["dialog"])
        cancel = self.find(img, roi, "cancel", self.th("recruit"))
        if cancel:
            self.click(*cancel)
            self.log("log_cancel")
            self.sleep(0.8)
            img, roi = self.grab_client(self.boxes()["dialog"])

        self.click(*self.portrait_pos(img, roi))
        self.log("log_portrait", name=name)
        self.sleep(1.0)

        pos = self.wait_for("buy", 5, full=True)
        if pos is None:
            self.add_history(name, "found", found_shot)
            raise Stop("stop_no_buy", kind="found", shot=found_shot)
        self.click(*pos)
        self.log("log_buy")
        self.sleep(1.5)
        full, froi = self.grab_full()
        shot = save_shot(full, "bought")
        if self.find(full, froi, "buy", self.th("recruit")):
            self.add_history(name, "found", shot)
            raise Stop("stop_buy_still", shot=shot)

        got = self.state["recruited"]
        got[name] = got.get(name, 0) + 1
        cs.save_state(self.state)
        self.add_history(name, "recruit", shot)
        self.log("log_recruited", name=name, count=got[name], need=need)
        self.emit("recruited", name=name, count=got[name], need=need, shot=shot,
                  time=dt.datetime.now().strftime("%H:%M:%S"))
        if not self.remaining():
            raise Stop("stop_all_done", kind="done", shot=shot)
        self.log("log_remaining", rest=self.remaining())
        self.f5 = None
        self.refresh_window()
        self.locate_f5(timeout=5)

    # --- một vòng
    def step(self):
        self.refresh_window()
        if self.f5 is None:
            self.locate_f5(timeout=2)
        self.status("status_checking")
        img, roi = self.grab_client(self.boxes()["dialog"])

        names = self.historic_names(img, roi)
        if any(not t for t, _ in names):
            raise Stop("stop_ocr_empty", shot=save_shot(img, "ocr_empty"))
        remaining = self.remaining()
        sim = self.th("name")
        for text, _ in names:
            hit = name_matches(text, remaining, sim)
            if hit:
                shot = save_shot(img, "found")
                self.log("log_target", name=hit, text=repr(text))
                self.recruit(hit, shot)
                return

        cpos = self.find(img, roi, "confirm", self.th("confirm"))
        if names:
            label = ", ".join(t for t, _ in names)
            done = name_matches(label, self.targets(), sim)
            if done:
                self.log("log_done_skip", name=done)
            self.status("status_skip", name=label)
            action = "done_skip" if done else "skip"
            if cpos is None:
                self.click(*self.f5_center())
                cpos = self.wait_confirm()
                if cpos is None:
                    self.refreshes += 1
                    self.skipped += 1
                    self.log("log_skip_noconfirm", logging.WARNING, name=label)
                    self.add_history(label, "skip_noconfirm")
                    self.sleep(float(self.settings["after_burst"]))
                    return
            self.skipped += 1
            self.refreshes += 1
            self.log("log_skip", name=label, skipped=self.skipped, refreshes=self.refreshes)
            self.add_history(label, action)
            self.click(*cpos)
            self.sleep(float(self.settings["after_confirm"]))
            return

        if cpos:
            self.log("log_epic")
            self.click(*cpos)
            self.refreshes += 1
            self.sleep(float(self.settings["after_confirm"]))
            return

        f5img, _ = sub(img, roi, self.boxes()["f5"])
        if self.tpl.best(f5img, "refresh")[0] < self.th("refresh"):
            self.log("log_refresh_moved", logging.WARNING)
            self.f5 = None
            self.sleep(0.5)
            return

        limit = int(self.settings["gem_limit"])
        if limit and self.gems() >= limit:
            raise Stop("stop_gem_limit", kind="done", gems=self.gems(), limit=limit)

        self.status("status_burst")
        x, y = self.f5_center()
        gap = float(self.settings["click_gap"])
        for _ in range(max(1, int(self.settings["burst"]))):
            self.click(x, y)
            self.refreshes += 1
            self.sleep(gap)
            if limit and self.gems() >= limit:
                break
        self.sleep(float(self.settings["after_burst"]))

    def wait_confirm(self):
        end = time.time() + float(self.settings["confirm_wait"])
        while time.time() < end:
            self.sleep(0.15)
            img, roi = self.grab_client(self.boxes()["dialog"])
            pos = self.find(img, roi, "confirm", self.th("confirm"))
            if pos:
                return pos
        return None

    # --- chạy
    def run(self):
        """Chạy tới khi dừng (gọi ở luồng riêng). Luôn kết thúc bằng sự kiện 'stopped'."""
        cs.ensure_dirs()
        self.running = True
        self._stop.clear()
        self._stop_reason = None
        self.t0 = time.time()
        self.refreshes = self.skipped = 0
        self.f5 = None
        threading.Thread(target=self._watch_keys, daemon=True).start()
        reason, kind, shot, args = "stop_user", "user", "", {}
        try:
            self.status("status_starting")
            self.log("log_start", targets=self.remaining())
            if not self.remaining():
                raise Stop("stop_no_targets", kind="done")
            last_stats = 0
            while True:
                self.check_stop()
                self.step()
                if time.time() - last_stats > 0.5:
                    self.emit_stats()
                    last_stats = time.time()
        except Stop as e:
            reason, kind, shot, args = e.reason_key, e.kind, e.shot, e.params
        except pyautogui.FailSafeException:
            reason, kind = "stop_failsafe", "user"
        except Exception as e:
            log.exception("engine")
            reason, kind, args = "stop_error", "error", {"err": f"{type(e).__name__}: {e}"}
        finally:
            self.running = False
            tot = self.state["totals"]
            tot["refreshes"] = tot.get("refreshes", 0) + self.refreshes
            tot["skipped"] = tot.get("skipped", 0) + self.skipped
            cs.save_state(self.state)
        try:
            text = tr(reason, **args)
        except Exception:
            text = reason
        try:
            self.emit_stats()
            self.log("log_stopped", logging.WARNING if kind == "error" else logging.INFO, reason=text)
            elapsed = time.time() - self.t0
            self.log("log_total", refreshes=self.refreshes, gems=self.gems(), skipped=self.skipped,
                     per=elapsed / self.refreshes if self.refreshes else 0.0)
            self.status("status_stopped", reason=text)
        except Exception:
            log.exception("engine stop report")
        # luôn báo cho UI biết bot đã dừng
        self.emit("stopped", reason_key=reason, reason=text, kind=kind, refreshes=self.refreshes,
                  gems=self.gems(), skipped=self.skipped, shot=shot, scale=round(self.scale, 2),
                  window=list(self.region[2:]) if self.region else None)

    # --- kiểm tra màn hình (không click)
    def check(self):
        """Chụp game, đánh dấu những gì bot thấy. Trả về (ảnh BGR đã vẽ, [dòng kết quả])."""
        lines = []
        self.refresh_window()
        lines.append(tr("chk_window", region=self.region))
        screen, _ = self.grab_full()
        val, loc, size, sc = detect_scale(screen, self.tpl.base_images("refresh"), self.th("refresh"),
                                          fixed=float(self.settings.get("scale") or 0))
        if val < self.th("refresh"):
            shot = save_shot(screen, "check")
            raise Stop("stop_no_refresh", shot=shot, score=val)
        self.f5, self.f5_size, self.tpl.scale = loc, size, sc
        lines.append(tr("chk_refresh", score=val, pos=self.f5_center()))
        lines.append(tr("chk_scale", scale=sc * 100))
        img, roi = self.grab_client(self.boxes()["dialog"])
        out = img.copy()

        def rect(box, color, th=3):
            x0, y0, x1, y1 = box
            cv2.rectangle(out, (x0 - roi[0], y0 - roi[1]), (x1 - roi[0], y1 - roi[1]), color, th)

        fx, fy = self.f5
        rect((fx, fy, fx + size[1], fy + size[0]), (0, 200, 0))
        rect(self.boxes()["names"], (0, 220, 255), 2)
        area, (ax, ay) = sub(img, roi, self.boxes()["names"])
        for v, (x, y), (h, w) in self.tpl.all(area, "his_icon", self.th("his_icon")):
            rect((ax + x, ay + y, ax + x + w, ay + y + h), (255, 0, 255))
        cpos = self.find(img, roi, "confirm", self.th("confirm"))
        if cpos:
            cx, cy = cpos[0] - self.region[0] - roi[0], cpos[1] - self.region[1] - roi[1]
            cv2.rectangle(out, (cx - self.px(100), cy - self.px(32)), (cx + self.px(100), cy + self.px(32)), (0, 0, 255), 3)
        lines.append(tr("chk_confirm", value=cpos if cpos else tr("chk_none")))
        names = [t for t, _ in self.historic_names(img, roi)]
        lines.append(tr("chk_historic", value=", ".join(names) if names else tr("chk_none")))
        px, py = self.portrait_pos(img, roi)
        lx, ly = px - self.region[0] - roi[0], py - self.region[1] - roi[1]
        cv2.drawMarker(out, (lx, ly), (255, 120, 0), cv2.MARKER_CROSS, max(20, self.px(60)), 4)
        lines.append(tr("chk_portrait", pos=(px, py)))
        lines.append(tr("chk_ok"))
        return out, lines

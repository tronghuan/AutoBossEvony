"""
click_maker.py
==============
Công cụ tạo "tool auto click" bằng giao diện, không cần sửa code. Chỉ dùng thư viện chuẩn của Python
(tkinter, ctypes, winsound...) nên copy cả thư mục auto_clicker/ sang máy/thư mục khác là chạy được.

Chọn vị trí (dùng được cả khi đang ở trong game, tool không bắt click chuột):
    F6  = chọn vị trí tiếp theo: đếm ngược 3s để rê chuột tới chỗ cần click -> tự lấy vị trí, kêu bíp
    F10 = kết thúc chọn             F9 = hủy lượt đếm ngược đang chạy
Chạy:
    F8  = chạy / tạm dừng / tiếp tục    F9 = dừng hẳn
    Kéo chuột vào góc trên-trái của màn hình = dừng khẩn

Mỗi profile (profiles/*.json) là một tool auto click: danh sách vị trí, mỗi vị trí có số lần click,
khoảng cách giữa các click, delay trước khi click. Có thể khóa vào một process (vd. evony.exe):
trước mỗi click tool kiểm tra điểm click nằm trên cửa sổ của process đó, bị che thì tự đưa lên trước.

Cách dùng:
    python click_maker.py                          # mở giao diện
    python click_maker.py --run profiles/x.json    # chạy profile luôn, không mở giao diện
    python click_maker.py --run profiles/x.json --repeat 0   # ghi đè số vòng (0 = vô hạn)

Lưu ý: nếu ứng dụng đích chạy bằng quyền Administrator thì tool cũng phải chạy bằng Administrator,
nếu không Windows sẽ chặn click (UIPI).
"""

import argparse
import copy
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import queue
import re
import sys
import threading
import time
import winsound

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILES_DIR = os.path.join(HERE, "profiles")
STATE_FILE = os.path.join(HERE, ".click_maker_state.json")

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# ================================================================ Win32 (ctypes)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def _sig(fn, argtypes, restype=wt.BOOL):
    fn.argtypes = argtypes
    fn.restype = restype


_sig(user32.GetAsyncKeyState, [ctypes.c_int], ctypes.c_short)
_sig(user32.GetCursorPos, [ctypes.POINTER(wt.POINT)])
_sig(user32.SetCursorPos, [ctypes.c_int, ctypes.c_int])
_sig(user32.mouse_event, [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t], None)
_sig(user32.keybd_event, [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t], None)
_sig(user32.WindowFromPoint, [wt.POINT], wt.HWND)
_sig(user32.GetAncestor, [wt.HWND, wt.UINT], wt.HWND)
_sig(user32.GetWindowThreadProcessId, [wt.HWND, ctypes.POINTER(wt.DWORD)], wt.DWORD)
_sig(user32.EnumWindows, [WNDENUMPROC, wt.LPARAM])
_sig(user32.IsWindowVisible, [wt.HWND])
_sig(user32.IsIconic, [wt.HWND])
_sig(user32.ShowWindow, [wt.HWND, ctypes.c_int])
_sig(user32.SetForegroundWindow, [wt.HWND])
_sig(user32.GetWindowTextLengthW, [wt.HWND], ctypes.c_int)
_sig(user32.GetWindowTextW, [wt.HWND, wt.LPWSTR, ctypes.c_int], ctypes.c_int)
_sig(user32.GetWindowRect, [wt.HWND, ctypes.POINTER(wt.RECT)])
_sig(user32.MonitorFromPoint, [wt.POINT, wt.DWORD], wt.HMONITOR)
_sig(user32.GetMonitorInfoW, [wt.HMONITOR, ctypes.POINTER(MONITORINFO)])
_sig(kernel32.OpenProcess, [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE)
_sig(kernel32.QueryFullProcessImageNameW, [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)])
_sig(kernel32.CloseHandle, [wt.HANDLE])

VK_F6, VK_F8, VK_F9, VK_F10, VK_MENU = 0x75, 0x77, 0x78, 0x79, 0x12
KEYEVENTF_KEYUP = 0x0002
MOUSE_BUTTONS = {
    "left": (0x0002, 0x0004),
    "right": (0x0008, 0x0010),
    "middle": (0x0020, 0x0040),
}
BUTTON_LABELS = {"left": "Trái", "right": "Phải", "middle": "Giữa", "double": "Đúp (trái)"}
GA_ROOT = 2
SW_RESTORE = 9
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

PRESS_HOLD_SEC = 0.06    # giữ chuột khi nhấn (game hay bỏ qua click quá nhanh)
SETTLE_SEC = 0.08        # chờ sau khi di chuột, trước khi nhấn
DOUBLE_GAP_SEC = 0.08    # khoảng cách 2 lần nhấn của click đúp
FAILSAFE_PX = 2          # bán kính góc trên-trái để dừng khẩn


def set_dpi_aware():
    """Tọa độ chuột/cửa sổ là pixel thật, không bị Windows scale (125%, 150%...) làm lệch."""
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        user32.SetProcessDPIAware()


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def cursor_pos():
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def key_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


class HotKeys:
    """Phát hiện phím vừa được nhấn (cạnh xuống), dùng được khi cửa sổ khác đang focus."""

    def __init__(self, keys):
        self.state = {vk: key_down(vk) for vk in keys}

    def poll(self):
        pressed = []
        for vk, was in self.state.items():
            now = key_down(vk)
            if now and not was:
                pressed.append(vk)
            self.state[vk] = now
        return pressed


def beep(freq=1000, ms=120):
    """Kêu bíp ở luồng riêng để không làm đứng giao diện."""
    def _run():
        try:
            winsound.Beep(freq, ms)
        except Exception:
            pass
    threading.Thread(target=_run, daemon=True).start()


def beep_tick():
    beep(700, 60)


def beep_ok():
    beep(1500, 160)


def beep_done():
    def _run():
        try:
            winsound.Beep(1200, 120)
            winsound.Beep(1800, 180)
        except Exception:
            pass
    threading.Thread(target=_run, daemon=True).start()


def beep_cancel():
    beep(400, 300)


# ---------------------------------------------------------------- cửa sổ / process

_proc_names = {}


def process_name(pid):
    if not pid:
        return ""
    if pid in _proc_names:
        return _proc_names[pid]
    name = ""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(len(buf))
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value)
        finally:
            kernel32.CloseHandle(h)
    if len(_proc_names) > 500:
        _proc_names.clear()
    _proc_names[pid] = name
    return name


def window_pid(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def root_window_at(x, y):
    hwnd = user32.WindowFromPoint(wt.POINT(x, y))
    return user32.GetAncestor(hwnd, GA_ROOT) if hwnd else None


def process_at(x, y):
    root = root_window_at(x, y)
    return process_name(window_pid(root)) if root else ""


def visible_windows():
    """[(hwnd, tên process, tiêu đề)] của các cửa sổ top-level đang hiển thị và có tiêu đề."""
    result = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            title = window_title(hwnd)
            if title:
                result.append((hwnd, process_name(window_pid(hwnd)), title))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return result


def window_rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def bring_to_front(hwnd):
    """Đưa cửa sổ lên foreground; nhấn-nhả ALT để vượt foreground-lock của Windows."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    user32.SetForegroundWindow(hwnd)


def at_failsafe_corner():
    """True nếu con trỏ nằm ở góc trên-trái của màn hình đang chứa nó."""
    x, y = cursor_pos()
    hmon = user32.MonitorFromPoint(wt.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
    if not hmon:
        return False
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
        return False
    return x - info.rcMonitor.left <= FAILSAFE_PX and y - info.rcMonitor.top <= FAILSAFE_PX


# ---------------------------------------------------------------- click

def move_cursor(x, y, retries=5):
    for _ in range(retries):
        user32.SetCursorPos(x, y)
        time.sleep(0.02)
        if cursor_pos() == (x, y):
            return True
    return False


def press(button):
    down, up = MOUSE_BUTTONS[button]
    user32.mouse_event(down, 0, 0, 0, 0)
    time.sleep(PRESS_HOLD_SEC)
    user32.mouse_event(up, 0, 0, 0, 0)


def click(x, y, button="left"):
    """Click "giống người": di chuột -> kiểm tra -> chờ -> nhấn giữ -> nhả."""
    if not move_cursor(x, y):
        return False
    time.sleep(SETTLE_SEC)
    if button == "double":
        press("left")
        time.sleep(DOUBLE_GAP_SEC)
        press("left")
    else:
        press(button)
    return True


# ================================================================ profile

DEFAULT_ACTION = {
    "x": 0, "y": 0, "button": "left", "clicks": 1, "click_interval_ms": 100, "delay_ms": 1000, "comment": "",
}
DEFAULT_PROFILE = {
    "name": "",
    "repeat": 1,
    "delay_between_rounds_ms": 0,
    "start_delay_s": 3,
    "pick_countdown_s": 3,
    "target_process": "",
    "minimize_on_run": True,
    "failsafe": True,
    "defaults": {"button": "left", "clicks": 1, "click_interval_ms": 100, "delay_ms": 1000},
    "actions": [],
}


def _num(value, default, cast=int, minimum=0):
    try:
        return max(minimum, cast(value))
    except (TypeError, ValueError):
        return default


def normalize_action(a):
    out = dict(DEFAULT_ACTION)
    out["x"] = _num(a.get("x"), 0, minimum=-100000)
    out["y"] = _num(a.get("y"), 0, minimum=-100000)
    out["button"] = a.get("button") if a.get("button") in BUTTON_LABELS else "left"
    out["clicks"] = _num(a.get("clicks", a.get("repeat")), 1, minimum=1)  # "repeat" = tên cũ trong auto_clicker.py
    out["click_interval_ms"] = _num(a.get("click_interval_ms"), DEFAULT_ACTION["click_interval_ms"])
    out["delay_ms"] = _num(a.get("delay_ms"), DEFAULT_ACTION["delay_ms"])
    out["comment"] = str(a.get("comment", ""))
    return out


def normalize_profile(p):
    out = copy.deepcopy(DEFAULT_PROFILE)
    p = p or {}
    out["name"] = str(p.get("name", ""))
    out["repeat"] = _num(p.get("repeat"), out["repeat"])
    out["delay_between_rounds_ms"] = _num(p.get("delay_between_rounds_ms"), 0)
    out["start_delay_s"] = _num(p.get("start_delay_s"), out["start_delay_s"], float)
    out["pick_countdown_s"] = _num(p.get("pick_countdown_s"), out["pick_countdown_s"], float, 0.5)
    out["target_process"] = str(p.get("target_process", "") or "")
    out["minimize_on_run"] = bool(p.get("minimize_on_run", True))
    out["failsafe"] = bool(p.get("failsafe", True))
    d = p.get("defaults") or {}
    out["defaults"] = {k: normalize_action({**DEFAULT_ACTION, **d})[k] for k in out["defaults"]}
    out["actions"] = [normalize_action(a) for a in p.get("actions", [])]
    return out


def load_profile(path):
    with open(path, encoding="utf-8") as f:
        p = normalize_profile(json.load(f))
    if not p["name"]:
        p["name"] = os.path.splitext(os.path.basename(path))[0]
    return p


def save_profile(path, profile):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ---------------------------------------------------------------- file .bat

_BAT_FIND_PYTHON = r"""@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
rem Tìm Python: uv -> py launcher -> python trong PATH
set "PY="
for /f "delims=" %%i in ('uv python find --no-project 2^>nul') do set "PY=%%i"
if not defined PY for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"
if not defined PY set "PY=python.exe"
"""


def make_run_bat(profile_path):
    """Tạo run_<tên>.bat bên cạnh click_maker.py để chạy nhanh một profile không cần giao diện."""
    name = os.path.splitext(os.path.basename(profile_path))[0]
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_") or "profile"
    bat_path = os.path.join(HERE, f"run_{safe}.bat")
    try:
        rel = os.path.relpath(profile_path, HERE)
    except ValueError:  # khác ổ đĩa
        rel = os.path.abspath(profile_path)
    body = _BAT_FIND_PYTHON + f'"%PY%" click_maker.py --run "{rel}"\npause\n'
    with open(bat_path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(body)
    return bat_path


# ================================================================ engine chạy

class StopRun(Exception):
    pass


class Engine:
    """Chạy danh sách click ở luồng riêng. Báo trạng thái qua on_event(kind, *data)."""

    def __init__(self, profile, on_event=None, repeat=None):
        self.profile = normalize_profile(profile)
        if repeat is not None:
            self.profile["repeat"] = max(0, int(repeat))
        self.on_event = on_event or (lambda *a: None)
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._stop_reason = ""
        self.thread = None

    # --- điều khiển (gọi từ luồng khác)
    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self, reason="Nhấn F9"):
        self._stop_reason = reason
        self._stop.set()
        self._paused.clear()

    def toggle_pause(self):
        if self._paused.is_set():
            self._paused.clear()
            self.on_event("paused", False)
        else:
            self._paused.set()
            self.on_event("paused", True)

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive())

    @property
    def paused(self):
        return self._paused.is_set()

    # --- nội bộ
    def log(self, msg):
        self.on_event("log", msg)

    def _wait(self, seconds):
        """Ngủ nhưng vẫn dừng được (F9/failsafe); thời gian tạm dừng không bị tính."""
        remaining = seconds
        last = time.monotonic()
        while True:
            if self._stop.is_set():
                raise StopRun(self._stop_reason)
            if self.profile["failsafe"] and at_failsafe_corner():
                raise StopRun("chuột ở góc trên-trái màn hình (dừng khẩn)")
            now = time.monotonic()
            if not self._paused.is_set():
                remaining -= now - last
                if remaining <= 0:
                    return
            last = now
            time.sleep(0.02 if remaining > 0.02 or self._paused.is_set() else max(remaining, 0.001))

    def _ensure_target(self, x, y, attempts=5):
        """Điểm (x,y) phải nằm trên cửa sổ của process đích; bị che thì đưa cửa sổ đích lên trước."""
        target = self.profile["target_process"].lower()
        if not target:
            return True
        for i in range(attempts):
            if process_at(x, y).lower() == target:
                return True
            wins = [w for w in visible_windows() if w[1].lower() == target]
            if not wins:
                self.log(f"Không thấy cửa sổ nào của {target} — chờ 2s...")
                self._wait(2)
                continue
            hwnd = next((w[0] for w in wins if _inside(x, y, window_rect(w[0]))), wins[0][0])
            root = root_window_at(x, y)
            cover = window_title(root) if root else "?"
            self.log(f"({x},{y}) đang bị '{cover}' che -> đưa {target} lên trước (lần {i + 1})")
            bring_to_front(hwnd)
            self._wait(0.3)
        return False

    def _run(self):
        p = self.profile
        actions, repeat = p["actions"], p["repeat"]
        rnd = 0
        self.on_event("started")
        try:
            if not actions:
                raise StopRun("không có vị trí nào")
            self.log(f"Bắt đầu sau {p['start_delay_s']:g}s: {len(actions)} vị trí, "
                     f"lặp {'vô hạn' if repeat == 0 else repeat} vòng"
                     + (f", khóa vào {p['target_process']}" if p["target_process"] else ""))
            self._wait(p["start_delay_s"])
            while repeat == 0 or rnd < repeat:
                rnd += 1
                for i, a in enumerate(actions):
                    self.on_event("step", rnd, i)
                    self._wait(a["delay_ms"] / 1000)
                    x, y = a["x"], a["y"]
                    if not self._ensure_target(x, y):
                        self.log(f"[vòng {rnd}] #{i + 1} ({x},{y}) không nằm trên {p['target_process']} -> bỏ qua")
                        continue
                    done = 0
                    for c in range(a["clicks"]):
                        if c:
                            self._wait(a["click_interval_ms"] / 1000)
                        else:
                            self._wait(0)  # chờ nếu đang tạm dừng
                        if click(x, y, a["button"]):
                            done += 1
                        else:
                            self.log(f"Không di được chuột tới ({x},{y}) — con trỏ đang ở {cursor_pos()}")
                    self.log(f"[vòng {rnd}] #{i + 1} ({x},{y}) {BUTTON_LABELS[a['button']]} x{done}"
                             + (f"  {a['comment']}" if a["comment"] else ""))
                if p["delay_between_rounds_ms"] and (repeat == 0 or rnd < repeat):
                    self._wait(p["delay_between_rounds_ms"] / 1000)
            self.log(f"Hoàn tất {rnd} vòng.")
            self.on_event("finished", True, f"Hoàn tất {rnd} vòng")
        except StopRun as e:
            self.log(f"Đã dừng ({e}) ở vòng {rnd}.")
            self.on_event("finished", False, f"Đã dừng ({e}) ở vòng {rnd}")
        except Exception as e:
            self.log(f"Lỗi: {e!r}")
            self.on_event("finished", False, f"Lỗi: {e!r}")


def _inside(x, y, rect):
    left, top, right, bottom = rect
    return left <= x < right and top <= y < bottom


# ================================================================ chạy không giao diện

def run_headless(path, repeat=None):
    profile = load_profile(path)

    def on_event(kind, *data):
        if kind == "log":
            print(time.strftime("%H:%M:%S"), data[0], flush=True)
        elif kind == "paused":
            print(time.strftime("%H:%M:%S"), "⏸  TẠM DỪNG (F8 để tiếp tục)" if data[0] else "▶  TIẾP TỤC", flush=True)

    print(f"Profile: {profile['name']}  ({path})")
    for i, a in enumerate(profile["actions"], 1):
        print(f"  {i}. ({a['x']}, {a['y']}) {BUTTON_LABELS[a['button']]} x{a['clicks']}"
              f"  cách {a['click_interval_ms']}ms  delay {a['delay_ms']}ms  {a['comment']}")
    print("F8 = tạm dừng/tiếp tục, F9 = dừng, chuột vào góc trên-trái màn hình = dừng khẩn.")
    if not is_admin():
        print("(Tool không chạy bằng Admin — nếu click không có tác dụng, chạy lại bằng 'Run as administrator'.)")

    engine = Engine(profile, on_event, repeat)
    keys = HotKeys([VK_F8, VK_F9])
    engine.start()
    try:
        while engine.running:
            for vk in keys.poll():
                if vk == VK_F8:
                    engine.toggle_pause()
                elif vk == VK_F9:
                    engine.stop("Nhấn F9")
            time.sleep(0.02)
    except KeyboardInterrupt:
        engine.stop("Ctrl+C")
        engine.thread.join(2)
    beep_done()
    time.sleep(0.4)


# ================================================================ giao diện

def run_gui(initial_path=None):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    NO_TARGET = "(Không khóa — click ở bất kỳ đâu)"

    class EditDialog(tk.Toplevel):
        """Hộp thoại sửa một vị trí."""

        def __init__(self, master, action, title):
            super().__init__(master)
            self.title(title)
            self.transient(master)
            self.resizable(False, False)
            self.result = None
            self.vars = {}
            frm = ttk.Frame(self, padding=12)
            frm.pack(fill="both", expand=True)
            rows = [
                ("X", "x"), ("Y", "y"), ("Nút chuột", "button"), ("Số lần click", "clicks"),
                ("Cách nhau giữa các click (ms)", "click_interval_ms"), ("Delay trước khi click (ms)", "delay_ms"),
                ("Ghi chú", "comment"),
            ]
            for r, (label, key) in enumerate(rows):
                ttk.Label(frm, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
                if key == "button":
                    var = tk.StringVar(value=BUTTON_LABELS[action[key]])
                    w = ttk.Combobox(frm, textvariable=var, values=list(BUTTON_LABELS.values()), state="readonly", width=24)
                else:
                    var = tk.StringVar(value=str(action[key]))
                    w = ttk.Entry(frm, textvariable=var, width=27)
                w.grid(row=r, column=1, sticky="we", pady=3)
                self.vars[key] = var
                if r == 0:
                    w.focus_set()
            btns = ttk.Frame(frm)
            btns.grid(row=len(rows), column=0, columnspan=2, pady=(10, 0), sticky="e")
            ttk.Button(btns, text="Lưu", command=self.ok).pack(side="left", padx=4)
            ttk.Button(btns, text="Hủy", command=self.destroy).pack(side="left")
            self.bind("<Return>", lambda e: self.ok())
            self.bind("<Escape>", lambda e: self.destroy())
            self.grab_set()
            self.update_idletasks()
            self.geometry(f"+{master.winfo_rootx() + 80}+{master.winfo_rooty() + 80}")
            self.wait_window()

        def ok(self):
            out = {}
            try:
                for key in ("x", "y", "clicks", "click_interval_ms", "delay_ms"):
                    out[key] = int(self.vars[key].get().strip())
            except ValueError:
                messagebox.showerror("Sai dữ liệu", "X, Y, số lần click, cách nhau, delay phải là số nguyên.", parent=self)
                return
            if out["clicks"] < 1 or out["click_interval_ms"] < 0 or out["delay_ms"] < 0:
                messagebox.showerror("Sai dữ liệu", "Số lần click ≥ 1; cách nhau và delay ≥ 0.", parent=self)
                return
            label = self.vars["button"].get()
            out["button"] = next(k for k, v in BUTTON_LABELS.items() if v == label)
            out["comment"] = self.vars["comment"].get()
            self.result = out
            self.destroy()

    class App:
        COLUMNS = [
            ("idx", "#", 40), ("x", "X", 70), ("y", "Y", 70), ("button", "Nút", 90), ("clicks", "Số click", 70),
            ("click_interval_ms", "Cách nhau (ms)", 105), ("delay_ms", "Delay trước (ms)", 115), ("comment", "Ghi chú", 200),
        ]

        def __init__(self, root):
            self.root = root
            self.path = None
            self.actions = []
            self.dirty = False
            self.engine = None
            self.engine_test = False
            self.events = queue.Queue()
            self.minimized_by_run = False
            # chọn vị trí
            self.pick_mode = False
            self.countdown_end = None
            self.countdown_tick = None
            self.pick_replace_index = None
            self.overlay = None
            self.markers = []

            self.hotkeys = HotKeys([VK_F6, VK_F8, VK_F9, VK_F10])
            self._build_ui()
            self._load_initial(initial_path)
            root.protocol("WM_DELETE_WINDOW", self.on_close)
            self.root.after(20, self.tick)
            self.root.after(150, self.update_cursor_info)

        # ------------------------------------------------------------ UI
        def _build_ui(self):
            root = self.root
            root.title("Click Maker")
            root.minsize(820, 560)
            style = ttk.Style()
            try:
                style.theme_use("vista")
            except tk.TclError:
                pass
            style.configure("TButton", padding=(8, 3))  # chừa chỗ cho chữ có dấu tiếng Việt
            style.configure("Big.TButton", padding=(10, 6))
            style.configure("Status.TLabel", padding=(8, 4))

            menubar = tk.Menu(root)
            m = tk.Menu(menubar, tearoff=False)
            m.add_command(label="Mới", accelerator="Ctrl+N", command=self.new_profile)
            m.add_command(label="Mở...", accelerator="Ctrl+O", command=self.open_profile)
            m.add_command(label="Lưu", accelerator="Ctrl+S", command=self.save)
            m.add_command(label="Lưu thành...", command=self.save_as)
            m.add_separator()
            m.add_command(label="Tạo file .bat chạy nhanh", command=self.create_bat)
            m.add_command(label="Mở thư mục profiles", command=lambda: os.startfile(PROFILES_DIR))
            m.add_separator()
            m.add_command(label="Thoát", command=self.on_close)
            menubar.add_cascade(label="File", menu=m)
            h = tk.Menu(menubar, tearoff=False)
            h.add_command(label="Hướng dẫn", command=self.show_help)
            menubar.add_cascade(label="Trợ giúp", menu=h)
            root.config(menu=menubar)
            root.bind_all("<Control-n>", lambda e: self.new_profile())
            root.bind_all("<Control-o>", lambda e: self.open_profile())
            root.bind_all("<Control-s>", lambda e: self.save())
            root.bind_all("<F10>", lambda e: "break")  # không cho F10 mở menu của Tk

            main = ttk.Frame(root, padding=10)
            main.pack(fill="both", expand=True)

            # --- hướng dẫn nhanh
            hint = ("F6 = chọn vị trí (đếm ngược rồi tự lấy chỗ con trỏ)   F10 = xong chọn   "
                    "F8 = chạy / tạm dừng   F9 = dừng / hủy")
            ttk.Label(main, text=hint, foreground="#555").pack(anchor="w", pady=(0, 6))

            # --- bảng vị trí
            table = ttk.Frame(main)
            table.pack(fill="both", expand=True)
            self.tree = ttk.Treeview(table, columns=[c[0] for c in self.COLUMNS], show="headings", selectmode="extended")
            for key, label, width in self.COLUMNS:
                self.tree.heading(key, text=label)
                self.tree.column(key, width=width, anchor="w" if key == "comment" else "center",
                                 stretch=key == "comment")
            self.tree.tag_configure("current", background="#ffe58a")
            sb = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
            self.tree.configure(yscrollcommand=sb.set)
            self.tree.pack(side="left", fill="both", expand=True)
            sb.pack(side="left", fill="y")
            self.tree.bind("<Double-1>", lambda e: self.edit_selected())
            self.tree.bind("<Delete>", lambda e: self.delete_selected())

            # --- nút thao tác bảng
            bar = ttk.Frame(main)
            bar.pack(fill="x", pady=(6, 0))
            self.edit_buttons = []
            for text, cmd in [
                ("➕ Chọn vị trí (F6)", self.start_countdown), ("✎ Sửa", self.edit_selected),
                ("⌖ Chọn lại vị trí", self.repick_selected), ("⧉ Nhân bản", self.duplicate_selected),
                ("✖ Xóa", self.delete_selected), ("▲", lambda: self.move_selected(-1)), ("▼", lambda: self.move_selected(1)),
                ("Click thử", self.test_selected), ("Hiện vị trí", self.show_markers),
            ]:
                b = ttk.Button(bar, text=text, command=cmd, width=3 if len(text) == 1 else None)
                b.pack(side="left", padx=(0, 4))
                self.edit_buttons.append(b)

            # --- mặc định cho vị trí mới
            dfl = ttk.LabelFrame(main, text="Mặc định cho vị trí mới", padding=8)
            dfl.pack(fill="x", pady=(10, 0))
            self.d_button = tk.StringVar(value=BUTTON_LABELS["left"])
            self.d_clicks = tk.StringVar(value="1")
            self.d_interval = tk.StringVar(value="100")
            self.d_delay = tk.StringVar(value="1000")
            ttk.Label(dfl, text="Nút").pack(side="left")
            ttk.Combobox(dfl, textvariable=self.d_button, values=list(BUTTON_LABELS.values()), state="readonly",
                         width=10).pack(side="left", padx=(4, 12))
            for label, var in [("Số click", self.d_clicks), ("Cách nhau (ms)", self.d_interval),
                               ("Delay trước (ms)", self.d_delay)]:
                ttk.Label(dfl, text=label).pack(side="left")
                ttk.Spinbox(dfl, textvariable=var, from_=0, to=10_000_000, increment=1 if var is self.d_clicks else 100,
                            width=8).pack(side="left", padx=(4, 12))
            b = ttk.Button(dfl, text="Áp dụng cho dòng đang chọn / tất cả", command=self.apply_defaults)
            b.pack(side="right")
            self.edit_buttons.append(b)

            # --- cài đặt chạy
            cfg = ttk.LabelFrame(main, text="Cài đặt chạy", padding=8)
            cfg.pack(fill="x", pady=(10, 0))
            self.v_repeat = tk.StringVar(value="1")
            self.v_round_delay = tk.StringVar(value="0")
            self.v_start_delay = tk.StringVar(value="3")
            self.v_countdown = tk.StringVar(value="3")
            self.v_target = tk.StringVar(value=NO_TARGET)
            self.v_minimize = tk.BooleanVar(value=True)
            self.v_failsafe = tk.BooleanVar(value=True)
            r1 = ttk.Frame(cfg)
            r1.pack(fill="x")
            for label, var, inc in [("Số vòng lặp (0 = vô hạn)", self.v_repeat, 1),
                                    ("Delay giữa các vòng (ms)", self.v_round_delay, 500),
                                    ("Chờ trước khi chạy (s)", self.v_start_delay, 1),
                                    ("Đếm ngược khi chọn (s)", self.v_countdown, 1)]:
                ttk.Label(r1, text=label).pack(side="left")
                ttk.Spinbox(r1, textvariable=var, from_=0, to=10_000_000, increment=inc, width=7).pack(side="left", padx=(4, 14))
            r2 = ttk.Frame(cfg)
            r2.pack(fill="x", pady=(8, 0))
            ttk.Label(r2, text="Khóa vào process").pack(side="left")
            self.target_box = ttk.Combobox(r2, textvariable=self.v_target, width=34, postcommand=self.refresh_targets)
            self.target_box.pack(side="left", padx=(4, 4))
            ttk.Label(r2, text="(trước mỗi click kiểm tra điểm click nằm trên cửa sổ này)", foreground="#777").pack(side="left")
            r3 = ttk.Frame(cfg)
            r3.pack(fill="x", pady=(8, 0))
            ttk.Checkbutton(r3, text="Thu nhỏ Click Maker khi chạy", variable=self.v_minimize).pack(side="left")
            ttk.Checkbutton(r3, text="Dừng khẩn khi chuột vào góc trên-trái màn hình",
                            variable=self.v_failsafe).pack(side="left", padx=(16, 0))
            for var in (self.v_repeat, self.v_round_delay, self.v_start_delay, self.v_countdown, self.v_target,
                        self.v_minimize, self.v_failsafe, self.d_button, self.d_clicks, self.d_interval, self.d_delay):
                var.trace_add("write", lambda *a: self.mark_dirty())

            # --- chạy
            run = ttk.Frame(main)
            run.pack(fill="x", pady=(10, 0))
            self.btn_run = ttk.Button(run, text="▶ Chạy (F8)", style="Big.TButton", command=self.run_or_pause)
            self.btn_run.pack(side="left")
            self.btn_stop = ttk.Button(run, text="■ Dừng (F9)", style="Big.TButton", command=self.stop_run, state="disabled")
            self.btn_stop.pack(side="left", padx=(6, 0))
            self.lbl_progress = ttk.Label(run, text="", font=("Segoe UI", 10, "bold"))
            self.lbl_progress.pack(side="left", padx=(14, 0))

            # --- log
            logf = ttk.LabelFrame(main, text="Nhật ký", padding=4)
            logf.pack(fill="both", pady=(10, 0))
            self.log_text = tk.Text(logf, height=6, wrap="none", state="disabled", font=("Consolas", 9))
            self.log_text.pack(fill="both", expand=True)

            # --- thanh trạng thái
            status = ttk.Frame(root)
            status.pack(fill="x", side="bottom")
            ttk.Separator(root).pack(fill="x", side="bottom")
            self.lbl_status = ttk.Label(status, text="Sẵn sàng", style="Status.TLabel")
            self.lbl_status.pack(side="left")
            self.lbl_cursor = ttk.Label(status, text="", style="Status.TLabel", foreground="#555")
            self.lbl_cursor.pack(side="right")

        # ------------------------------------------------------------ dữ liệu <-> UI
        def _int(self, var, default, minimum=0):
            return _num(var.get().strip(), default, minimum=minimum)

        def _float(self, var, default, minimum=0.0):
            return _num(var.get().strip(), default, float, minimum)

        def _button_key(self, label):
            return next((k for k, v in BUTTON_LABELS.items() if v == label), "left")

        def defaults(self):
            return {
                "button": self._button_key(self.d_button.get()),
                "clicks": self._int(self.d_clicks, 1, 1),
                "click_interval_ms": self._int(self.d_interval, 100),
                "delay_ms": self._int(self.d_delay, 1000),
            }

        def target_process(self):
            t = self.v_target.get().strip()
            if not t or t == NO_TARGET:
                return ""
            return t.split("  —")[0].strip()

        def profile(self):
            return normalize_profile({
                "name": os.path.splitext(os.path.basename(self.path))[0] if self.path else "",
                "repeat": self._int(self.v_repeat, 1),
                "delay_between_rounds_ms": self._int(self.v_round_delay, 0),
                "start_delay_s": self._float(self.v_start_delay, 3),
                "pick_countdown_s": self._float(self.v_countdown, 3, 0.5),
                "target_process": self.target_process(),
                "minimize_on_run": self.v_minimize.get(),
                "failsafe": self.v_failsafe.get(),
                "defaults": self.defaults(),
                "actions": self.actions,
            })

        def apply_profile(self, p):
            self.actions = [dict(a) for a in p["actions"]]
            self.v_repeat.set(str(p["repeat"]))
            self.v_round_delay.set(str(p["delay_between_rounds_ms"]))
            self.v_start_delay.set(f"{p['start_delay_s']:g}")
            self.v_countdown.set(f"{p['pick_countdown_s']:g}")
            self.v_target.set(p["target_process"] or NO_TARGET)
            self.v_minimize.set(p["minimize_on_run"])
            self.v_failsafe.set(p["failsafe"])
            d = p["defaults"]
            self.d_button.set(BUTTON_LABELS[d["button"]])
            self.d_clicks.set(str(d["clicks"]))
            self.d_interval.set(str(d["click_interval_ms"]))
            self.d_delay.set(str(d["delay_ms"]))
            self.refresh_tree()

        def refresh_tree(self, select=None):
            self.tree.delete(*self.tree.get_children())
            for i, a in enumerate(self.actions):
                self.tree.insert("", "end", iid=str(i), values=(
                    i + 1, a["x"], a["y"], BUTTON_LABELS[a["button"]], a["clicks"], a["click_interval_ms"],
                    a["delay_ms"], a["comment"]))
            if select:
                ids = [str(i) for i in select if 0 <= i < len(self.actions)]
                if ids:
                    self.tree.selection_set(ids)
                    self.tree.see(ids[-1])

        def selected(self):
            return sorted(int(i) for i in self.tree.selection())

        def mark_dirty(self, dirty=True):
            self.dirty = dirty
            name = os.path.basename(self.path) if self.path else "chưa lưu"
            self.root.title(f"Click Maker — {name}{' *' if dirty else ''}")

        def set_status(self, text):
            self.lbl_status.config(text=text)

        def log(self, msg):
            self.log_text.config(state="normal")
            self.log_text.insert("end", f"{time.strftime('%H:%M:%S')}  {msg}\n")
            lines = int(self.log_text.index("end-1c").split(".")[0])
            if lines > 500:
                self.log_text.delete("1.0", f"{lines - 500}.0")
            self.log_text.see("end")
            self.log_text.config(state="disabled")

        def refresh_targets(self):
            seen = {}
            for _, proc, title in visible_windows():
                if proc and proc.lower() not in ("python.exe", "pythonw.exe") and proc not in seen:
                    seen[proc] = title
            items = [NO_TARGET] + [f"{p}  — {t[:50]}" for p, t in sorted(seen.items(), key=lambda kv: kv[0].lower())]
            self.target_box["values"] = items

        # ------------------------------------------------------------ file
        def _load_initial(self, initial_path):
            path = initial_path or load_state().get("last_profile")
            if path and os.path.isfile(path):
                try:
                    self._open(path)
                    return
                except Exception as e:
                    self.log(f"Không mở được {path}: {e}")
            self.apply_profile(normalize_profile({}))
            self.mark_dirty(False)

        def _open(self, path):
            p = load_profile(path)
            self.path = os.path.abspath(path)
            self.apply_profile(p)
            self.mark_dirty(False)
            save_state({**load_state(), "last_profile": self.path})
            self.log(f"Đã mở {self.path} ({len(self.actions)} vị trí)")

        def confirm_discard(self):
            if not self.dirty:
                return True
            ans = messagebox.askyesnocancel("Chưa lưu", "Profile hiện tại có thay đổi chưa lưu. Lưu lại?")
            if ans is None:
                return False
            return self.save() if ans else True

        def new_profile(self):
            if self.busy() or not self.confirm_discard():
                return
            self.path = None
            self.apply_profile(normalize_profile({}))
            self.mark_dirty(False)
            self.log("Profile mới.")

        def open_profile(self):
            if self.busy() or not self.confirm_discard():
                return
            os.makedirs(PROFILES_DIR, exist_ok=True)
            path = filedialog.askopenfilename(initialdir=PROFILES_DIR, filetypes=[("Profile JSON", "*.json"), ("Tất cả", "*.*")])
            if path:
                try:
                    self._open(path)
                except Exception as e:
                    messagebox.showerror("Lỗi", f"Không mở được file:\n{e}")

        def save(self):
            if not self.path:
                return self.save_as()
            p = self.profile()
            save_profile(self.path, p)
            self.mark_dirty(False)
            save_state({**load_state(), "last_profile": self.path})
            self.log(f"Đã lưu {self.path}")
            return True

        def save_as(self):
            os.makedirs(PROFILES_DIR, exist_ok=True)
            path = filedialog.asksaveasfilename(initialdir=PROFILES_DIR, defaultextension=".json",
                                                filetypes=[("Profile JSON", "*.json")], initialfile="profile_moi.json")
            if not path:
                return False
            self.path = os.path.abspath(path)
            return self.save()

        def create_bat(self):
            if not self.actions:
                messagebox.showinfo("Chưa có vị trí", "Hãy chọn ít nhất một vị trí trước.")
                return
            if (self.dirty or not self.path) and not self.save():
                return
            bat = make_run_bat(self.path)
            self.log(f"Đã tạo {bat}")
            messagebox.showinfo("Đã tạo file .bat",
                                f"Nhấp đúp file này để chạy profile luôn, không cần mở Click Maker:\n\n{bat}\n\n"
                                "Nếu game chạy bằng Admin: chuột phải file .bat -> Run as administrator.")

        def on_close(self):
            if self.engine and self.engine.running:
                self.engine.stop("đóng cửa sổ")
            if not self.confirm_discard():
                return
            self.root.destroy()

        def show_help(self):
            messagebox.showinfo("Hướng dẫn", (
                "CHỌN VỊ TRÍ\n"
                "  F6: bắt đầu đếm ngược (mặc định 3s). Trong lúc đếm, rê chuột tới chỗ cần click "
                "(vẫn click trong game bình thường để mở menu...). Hết giờ tool lấy vị trí con trỏ và kêu bíp.\n"
                "  F6 lần nữa: chọn vị trí tiếp theo.   F10: xong.   F9: hủy lượt đang đếm.\n\n"
                "SỬA\n"
                "  Nhấp đúp một dòng để sửa X, Y, nút chuột, số lần click, cách nhau, delay, ghi chú.\n"
                "  'Chọn lại vị trí' = lấy lại tọa độ cho dòng đang chọn (F6-style đếm ngược).\n\n"
                "CHẠY\n"
                "  F8: chạy / tạm dừng / tiếp tục.   F9: dừng hẳn.\n"
                "  Kéo chuột vào góc trên-trái màn hình: dừng khẩn.\n\n"
                "MỖI VỊ TRÍ\n"
                "  chờ 'Delay trước' -> click 'Số click' lần, giữa các lần chờ 'Cách nhau'.\n\n"
                "LƯU / CHẠY NHANH\n"
                "  Mỗi profile (thư mục profiles/) là một tool. File > 'Tạo file .bat chạy nhanh' "
                "tạo run_<tên>.bat để chạy profile không cần mở giao diện."))

        # ------------------------------------------------------------ sửa bảng
        def busy(self):
            return bool(self.engine and self.engine.running)

        def edit_selected(self):
            sel = self.selected()
            if self.busy() or not sel:
                return
            i = sel[0]
            dlg = EditDialog(self.root, self.actions[i], f"Sửa vị trí {i + 1}")
            if dlg.result:
                self.actions[i] = normalize_action(dlg.result)
                self.refresh_tree([i])
                self.mark_dirty()

        def delete_selected(self):
            sel = self.selected()
            if self.busy() or not sel:
                return
            for i in reversed(sel):
                del self.actions[i]
            self.refresh_tree([min(sel[0], len(self.actions) - 1)])
            self.mark_dirty()

        def duplicate_selected(self):
            sel = self.selected()
            if self.busy() or not sel:
                return
            insert_at = sel[-1] + 1
            for k, i in enumerate(sel):
                self.actions.insert(insert_at + k, dict(self.actions[i]))
            self.refresh_tree(range(insert_at, insert_at + len(sel)))
            self.mark_dirty()

        def move_selected(self, step):
            sel = self.selected()
            if self.busy() or not sel:
                return
            if (step < 0 and sel[0] == 0) or (step > 0 and sel[-1] == len(self.actions) - 1):
                return
            for i in (sel if step < 0 else reversed(sel)):
                self.actions[i], self.actions[i + step] = self.actions[i + step], self.actions[i]
            self.refresh_tree([i + step for i in sel])
            self.mark_dirty()

        def apply_defaults(self):
            if self.busy() or not self.actions:
                return
            sel = self.selected() or list(range(len(self.actions)))
            what = f"{len(sel)} dòng đang chọn" if self.tree.selection() else f"TẤT CẢ {len(sel)} dòng"
            d = self.defaults()
            if not messagebox.askyesno("Áp dụng mặc định",
                                       f"Đặt cho {what}:\n  nút {BUTTON_LABELS[d['button']]}, {d['clicks']} click, "
                                       f"cách nhau {d['click_interval_ms']}ms, delay {d['delay_ms']}ms?"):
                return
            for i in sel:
                self.actions[i].update(d)
            self.refresh_tree(sel)
            self.mark_dirty()

        def repick_selected(self):
            sel = self.selected()
            if self.busy() or not sel:
                return
            self.start_countdown(replace_index=sel[0])

        def test_selected(self):
            sel = self.selected()
            if self.busy() or not sel:
                return
            p = self.profile()
            p.update(repeat=1, start_delay_s=0.3, delay_between_rounds_ms=0, minimize_on_run=False)
            p["actions"] = [dict(self.actions[i], delay_ms=0) for i in sel]
            self.start_engine(p, test=True)

        def show_markers(self):
            self.clear_markers()
            for i, a in enumerate(self.actions):
                w = tk.Toplevel(self.root)
                w.overrideredirect(True)
                w.attributes("-topmost", True)
                w.attributes("-alpha", 0.85)
                tk.Label(w, text=str(i + 1), bg="#e53935", fg="white", font=("Segoe UI", 10, "bold"),
                         padx=4).pack()
                w.update_idletasks()
                w.geometry(f"+{a['x'] - w.winfo_width() // 2}+{a['y'] - w.winfo_height() // 2}")
                self.markers.append(w)
            if self.markers:
                self.set_status("Đang hiện các vị trí trên màn hình (4 giây)")
                self.root.after(4000, self.clear_markers)

        def clear_markers(self):
            for w in self.markers:
                try:
                    w.destroy()
                except tk.TclError:
                    pass
            self.markers = []

        # ------------------------------------------------------------ chọn vị trí
        def start_countdown(self, replace_index=None):
            if self.busy() or self.countdown_end is not None:
                return
            self.pick_mode = True
            self.pick_replace_index = replace_index
            secs = self._float(self.v_countdown, 3, 0.5)
            self.countdown_end = time.monotonic() + secs
            self.countdown_tick = math.ceil(secs)
            beep_tick()
            self._show_overlay()

        def finish_pick_mode(self):
            if not self.pick_mode:
                return
            self.cancel_countdown(silent=True)
            self.pick_mode = False
            beep_done()
            self.set_status(f"Đã chọn xong — {len(self.actions)} vị trí. F8 để chạy.")
            self.root.deiconify()
            self.root.lift()

        def cancel_countdown(self, silent=False):
            if self.countdown_end is None:
                return
            self.countdown_end = None
            self.pick_replace_index = None
            self._hide_overlay()
            if not silent:
                beep_cancel()
                self.set_status("Đã hủy lượt chọn. F6 = chọn lại, F10 = xong.")

        def _update_countdown(self):
            remaining = self.countdown_end - time.monotonic()
            x, y = cursor_pos()
            if remaining <= 0:
                self.countdown_end = None
                self._capture(x, y)
                return
            sec = math.ceil(remaining)
            if sec != self.countdown_tick:
                self.countdown_tick = sec
                beep_tick()
            which = (f"vị trí {self.pick_replace_index + 1} (chọn lại)" if self.pick_replace_index is not None
                     else f"vị trí {len(self.actions) + 1}")
            self.set_status(f"Lấy {which} sau {remaining:.1f}s — rê chuột tới chỗ cần click...   F9 = hủy")
            self._move_overlay(x, y, f"{remaining:.1f}s", "#1e88e5")

        def _capture(self, x, y):
            proc = process_at(x, y)
            if self.pick_replace_index is not None and self.pick_replace_index < len(self.actions):
                i = self.pick_replace_index
                self.actions[i].update(x=x, y=y)
            else:
                i = len(self.actions)
                self.actions.append(normalize_action({**self.defaults(), "x": x, "y": y, "comment": f"Vị trí {i + 1}"}))
            self.pick_replace_index = None
            self.refresh_tree([i])
            self.mark_dirty()
            beep_ok()
            self.set_status(f"✔ Đã lưu vị trí {i + 1}: ({x}, {y}) trên {proc or '?'}.   "
                            "F6 = vị trí tiếp theo, F10 = xong")
            self.log(f"Vị trí {i + 1}: ({x}, {y})  [{proc or '?'}]")
            self._move_overlay(x, y, f"✔ {i + 1}", "#43a047")
            self.root.after(700, lambda: self._hide_overlay() if self.countdown_end is None else None)
            target = self.target_process()
            if target and proc.lower() != target.lower():
                self.log(f"  ⚠ vị trí {i + 1} không nằm trên {target} (đang là {proc or '?'})")

        def _show_overlay(self):
            if self.overlay is None:
                self.overlay = tk.Toplevel(self.root)
                self.overlay.overrideredirect(True)
                self.overlay.attributes("-topmost", True)
                self.overlay_label = tk.Label(self.overlay, font=("Segoe UI", 14, "bold"), fg="white", padx=8, pady=2)
                self.overlay_label.pack()
            self.overlay.deiconify()

        def _move_overlay(self, x, y, text, color):
            if self.overlay is None:
                self._show_overlay()
            self.overlay_label.config(text=text, bg=color)
            self.overlay.geometry(f"+{x + 24}+{y + 24}")
            self.overlay.lift()

        def _hide_overlay(self):
            if self.overlay is not None:
                self.overlay.withdraw()

        # ------------------------------------------------------------ chạy
        def run_or_pause(self):
            if self.busy():
                self.engine.toggle_pause()
            else:
                self.start_engine(self.profile())

        def start_engine(self, p, test=False):
            if not p["actions"]:
                messagebox.showinfo("Chưa có vị trí", "Hãy bấm F6 để chọn ít nhất một vị trí.")
                return
            self.cancel_countdown(silent=True)
            self.pick_mode = False
            self.clear_markers()
            if p["target_process"] and not any(w[1].lower() == p["target_process"].lower() for w in visible_windows()):
                if not messagebox.askyesno("Không thấy cửa sổ đích",
                                           f"Không thấy cửa sổ nào của {p['target_process']}. Vẫn chạy?"):
                    return
            if not test and not is_admin():
                self.log("(Không chạy bằng Admin — nếu click vào game không có tác dụng, chạy Click Maker bằng Admin.)")
            self.engine = Engine(p, lambda *e: self.events.put(e))
            self.engine_test = test
            self.engine.start()
            self.btn_run.config(text="⏸ Tạm dừng (F8)")
            self.btn_stop.config(state="normal")
            for b in self.edit_buttons:
                b.config(state="disabled")
            self.set_status("Đang chạy thử..." if test else "Đang chạy...   F8 = tạm dừng, F9 = dừng")
            if p["minimize_on_run"]:
                self.root.iconify()
                self.minimized_by_run = True

        def stop_run(self):
            if self.busy():
                self.engine.stop("Nhấn F9")

        def handle_event(self, kind, *data):
            if kind == "log":
                self.log(data[0])
            elif kind == "step":
                rnd, i = data
                total = self.engine.profile["repeat"] if self.engine else 0
                self.lbl_progress.config(text=f"Vòng {rnd}/{'∞' if total == 0 else total} — vị trí {i + 1}")
                if not self.engine_test:  # click thử chạy danh sách con, không tô sáng bảng
                    for iid in self.tree.tag_has("current"):
                        self.tree.item(iid, tags=())
                    if str(i) in self.tree.get_children():
                        self.tree.item(str(i), tags=("current",))
                        self.tree.see(str(i))
            elif kind == "paused":
                self.btn_run.config(text="▶ Tiếp tục (F8)" if data[0] else "⏸ Tạm dừng (F8)")
                self.set_status("⏸ TẠM DỪNG — F8 để tiếp tục, F9 để dừng" if data[0] else "Đang chạy...")
                beep(600 if data[0] else 1000, 120)
            elif kind == "finished":
                ok, msg = data
                self.btn_run.config(text="▶ Chạy (F8)")
                self.btn_stop.config(state="disabled")
                for b in self.edit_buttons:
                    b.config(state="normal")
                for iid in self.tree.tag_has("current"):
                    self.tree.item(iid, tags=())
                self.lbl_progress.config(text="")
                self.set_status(msg)
                if ok:
                    beep_done()
                else:
                    beep_cancel()
                if self.minimized_by_run:
                    self.minimized_by_run = False
                    self.root.deiconify()
                    self.root.lift()

        # ------------------------------------------------------------ vòng lặp chính
        def tick(self):
            try:
                for vk in self.hotkeys.poll():
                    self.on_hotkey(vk)
                if self.countdown_end is not None:
                    self._update_countdown()
                while True:
                    try:
                        self.handle_event(*self.events.get_nowait())
                    except queue.Empty:
                        break
            finally:
                self.root.after(20, self.tick)

        def on_hotkey(self, vk):
            running = self.busy()
            if vk == VK_F6 and not running:
                self.start_countdown()
            elif vk == VK_F10 and not running:
                self.finish_pick_mode()
            elif vk == VK_F8 and self.countdown_end is None:
                self.run_or_pause()
            elif vk == VK_F9:
                if self.countdown_end is not None:
                    self.cancel_countdown()
                elif running:
                    self.stop_run()

        def update_cursor_info(self):
            try:
                x, y = cursor_pos()
                self.lbl_cursor.config(text=f"Chuột: ({x}, {y})  ·  {process_at(x, y) or '?'}")
            finally:
                self.root.after(150, self.update_cursor_info)

    root = tk.Tk()
    App(root)
    root.mainloop()


# ================================================================ main

def main():
    parser = argparse.ArgumentParser(description="Click Maker — tạo và chạy tool auto click")
    parser.add_argument("profile", nargs="?", help="Profile JSON để mở trong giao diện")
    parser.add_argument("--run", metavar="PROFILE", help="Chạy profile luôn, không mở giao diện")
    parser.add_argument("--repeat", type=int, help="Ghi đè số vòng lặp khi --run (0 = vô hạn)")
    args = parser.parse_args()

    set_dpi_aware()
    if args.run:
        run_headless(args.run, args.repeat)
    else:
        run_gui(args.profile)


if __name__ == "__main__":
    main()

"""
maximize_evony.py
=================
Phóng to (maximize) mọi cửa sổ game Evony đang mở - của mọi user (user chính
lẫn kenvin.no<N> mở bằng "Run as different user").

Cách dùng:
    uv run python maximize_evony.py          # phóng to mọi cửa sổ Evony
    uv run python maximize_evony.py --list   # chỉ liệt kê cửa sổ tìm được, không phóng to
"""

import argparse
import sys

import psutil
import win32con
import win32gui
import win32process

GAME_PROCESS_NAME = "evony.exe"
STATE_NAMES = {win32con.SW_SHOWMAXIMIZED: "phóng to", win32con.SW_SHOWMINIMIZED: "thu nhỏ"}

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def find_game_windows():
    """[(hwnd, pid, tiêu đề)]: mỗi tiến trình evony.exe lấy cửa sổ lớn nhất."""
    pids = {p.pid for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() == GAME_PROCESS_NAME}
    best = {}   # pid -> (diện tích, hwnd)

    def _cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
            return
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        if pid not in pids:
            return
        # Cửa sổ thu nhỏ có kích thước 0 -> lấy kích thước lúc bình thường
        l, t, r, b = win32gui.GetWindowPlacement(hwnd)[4]
        area = (r - l) * (b - t)
        if area > 0 and area > best.get(pid, (0, None))[0]:
            best[pid] = (area, hwnd)

    win32gui.EnumWindows(_cb, None)
    return [(hwnd, pid, win32gui.GetWindowText(hwnd)) for pid, (_, hwnd) in sorted(best.items())]


def main():
    ap = argparse.ArgumentParser(description="Phóng to mọi cửa sổ game Evony đang mở")
    ap.add_argument("--list", action="store_true", help="Chỉ liệt kê, không phóng to")
    args = ap.parse_args()

    windows = find_game_windows()
    if not windows:
        print(f"Không thấy cửa sổ {GAME_PROCESS_NAME} nào đang mở.")
        return 1

    done = 0
    for hwnd, pid, title in windows:
        if args.list:
            state = STATE_NAMES.get(win32gui.GetWindowPlacement(hwnd)[1], "bình thường")
            print(f"PID {pid}: {title!r} (đang {state})")
            continue
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
            print(f"PID {pid}: đã phóng to {title!r}")
            done += 1
        except win32gui.error as e:
            print(f"PID {pid}: không phóng to được {title!r}: {e}")

    if not args.list:
        print(f"Xong: phóng to {done}/{len(windows)} cửa sổ.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

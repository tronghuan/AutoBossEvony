"""
launcher.py
===========
Mở / đóng evony.exe theo từng user Windows.

  - User chính: chạy evony.exe như double-click.
  - User khác: gọi thẳng CreateProcessWithLogonW - chính là API mà hộp thoại
    "Run as different user" dùng bên dưới.

Giữ lại handle tiến trình để sau này đóng được game (tiến trình của user khác
bình thường không mở được handle để tắt).
"""

import ctypes
import getpass
import logging
import os
import subprocess
import time
from ctypes import wintypes

import psutil
import win32con
import win32gui

import config

logger = logging.getLogger(__name__)

LOGON_WITH_PROFILE = 0x00000001
CREATE_NEW_CONSOLE = 0x00000010
CREATE_UNICODE_ENVIRONMENT = 0x00000400
SYNCHRONIZE = 0x00100000
PROCESS_TERMINATE = 0x0001
WAIT_TIMEOUT = 0x00000102

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32.OpenProcess.restype = wintypes.HANDLE


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
    ]


class GameProcess:
    """1 tiến trình evony.exe của 1 user (pid + handle để chờ / tắt)."""

    def __init__(self, pid, handle, account):
        self.pid = pid
        self.handle = handle
        self.account = account

    def alive(self):
        if not self.handle:
            return psutil.pid_exists(self.pid)
        return kernel32.WaitForSingleObject(self.handle, 0) == WAIT_TIMEOUT

    def close(self, hwnd=None, timeout=config.CLOSE_TIMEOUT):
        """Gửi WM_CLOSE cho cửa sổ game, quá timeout giây vẫn chạy thì buộc tắt."""
        if hwnd and self.alive():
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
            deadline = time.time() + timeout
            while self.alive() and time.time() < deadline:
                time.sleep(0.5)
        if self.alive():
            if self.handle and kernel32.TerminateProcess(self.handle, 0):
                logger.info(f"  Đã buộc tắt game PID {self.pid}.")
            else:
                logger.warning(f"  Không tắt được game PID {self.pid} "
                               f"(lỗi {ctypes.get_last_error()}).")
        else:
            logger.info(f"  Đã đóng game PID {self.pid}.")
        if self.handle:
            kernel32.CloseHandle(self.handle)
            self.handle = None


def run_as_user(exe_path, username, password, domain="."):
    """Chạy exe_path dưới user Windows khác (domain "." = user local). Trả về (pid, handle)."""
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(si)
    pi = PROCESS_INFORMATION()
    # Command line phải là buffer ghi được, exe có dấu cách nên bọc ngoặc kép
    cmdline = ctypes.create_unicode_buffer(f'"{exe_path}"')
    ok = advapi32.CreateProcessWithLogonW(
        username, domain, password, LOGON_WITH_PROFILE, None, cmdline,
        CREATE_NEW_CONSOLE | CREATE_UNICODE_ENVIRONMENT, None,
        os.path.dirname(exe_path), ctypes.byref(si), ctypes.byref(pi))
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(err, f"CreateProcessWithLogonW thất bại: {ctypes.FormatError(err)}")
    kernel32.CloseHandle(pi.hThread)
    return pi.dwProcessId, pi.hProcess


def launch(account, password=None):
    """Mở evony.exe cho tài khoản account ("main" hoặc "kenvin.no<N>"). Trả về GameProcess."""
    if account == config.MAIN_ACCOUNT:
        proc = subprocess.Popen([config.EVONY_EXE], cwd=config.EVONY_DIR)
        handle = kernel32.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE, False, proc.pid)
        return GameProcess(proc.pid, handle, account)
    pid, handle = run_as_user(config.EVONY_EXE, account, password)
    return GameProcess(pid, handle, account)


def attach(pid, account):
    """GameProcess cho game đang mở sẵn (mở handle để đóng được, kể cả game của user khác)."""
    handle = kernel32.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE, False, pid)
    if not handle:
        logger.warning(f"  Không mở được handle game PID {pid} (lỗi {ctypes.get_last_error()}) "
                       "-> chỉ đóng được bằng WM_CLOSE.")
    return GameProcess(pid, handle, account)


def windows_user(account):
    """Tên user Windows của tài khoản."""
    return getpass.getuser() if account == config.MAIN_ACCOUNT else account


def game_pids():
    """{pid: tên user sở hữu (None nếu không đọc được - tiến trình của user khác)}."""
    name = config.GAME_PROCESS_NAME.lower()
    result = {}
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() != name:
            continue
        try:
            result[p.pid] = p.username().split("\\")[-1].lower()
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            result[p.pid] = None
    return result


def running_pid_of(account):
    """PID game đang mở sẵn của user này (chỉ nhận ra khi đọc được user sở hữu), hoặc None."""
    user = windows_user(account).lower()
    for pid, owner in game_pids().items():
        if owner == user:
            return pid
    return None

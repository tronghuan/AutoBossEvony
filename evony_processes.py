"""
evony_processes.py
==================
Tiện ích kiểm tra trạng thái các process evony.exe đang chạy theo user.

Dùng chung cho quick_launch_ui.py để:
  - biết user nào đang mở game (để chặn bật lại / tô màu trạng thái)
  - tái sử dụng logic tìm process trong quick_launch.py
"""

import getpass
import os

import win32security
import win32ts

from launch_evony_as_user import EVONY_EXE

MAIN_USER = 0
USER_TEMPLATE = "kenvin.no{}"


def user_label(n):
    return "user chính (0)" if n == MAIN_USER else USER_TEMPLATE.format(n)


def user_to_username(n):
    """Số user -> tên tài khoản Windows (0 = user hiện tại)."""
    return getpass.getuser() if n == MAIN_USER else USER_TEMPLATE.format(n)


def find_evony_processes():
    """[(pid, username)] của mọi evony.exe đang chạy, của bất kỳ user nào.
    Dùng WTS API vì psutil không đọc được chủ sở hữu process của user khác."""
    exe_name = os.path.basename(EVONY_EXE).lower()
    result = []
    for _session, pid, name, sid in win32ts.WTSEnumerateProcesses(
            win32ts.WTS_CURRENT_SERVER_HANDLE, 1, 0):
        if (name or "").lower() != exe_name:
            continue
        try:
            username = win32security.LookupAccountSid(None, sid)[0] if sid else ""
        except win32security.error:
            username = ""
        result.append((pid, username))
    return result


def running_usernames():
    """Tập hợp username (viết thường) đang có evony.exe chạy."""
    return {(username or "").lower() for _pid, username in find_evony_processes()}


def is_user_running(n, running=None):
    """True nếu user số n đang có game Evony chạy."""
    if running is None:
        running = running_usernames()
    return user_to_username(n).lower() in running

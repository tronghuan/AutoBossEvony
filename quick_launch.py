"""
quick_launch.py
===============
Khởi động nhanh nhiều game Evony cùng lúc, lần lượt theo danh sách số user (--users):
    0       = user Windows hiện tại (user chính) - chạy evony.exe như double-click.
    N >= 1  = "Run as different user" với user kenvin.no<N>.
User nào lỗi (sai mật khẩu, không tồn tại...) thì bỏ qua, chạy user kế tiếp.

Chỉ khởi động, không chờ game load và không thao tác gì trong game.

Cách dùng:
    uv run python quick_launch.py                  # mặc định: user chính + kenvin.no5 -> no7
    uv run python quick_launch.py --delay 5        # cách nhau 5s giữa các lần mở game
    uv run python quick_launch.py --users 1        # CHỈ kenvin.no1 (không mở user chính)
    uv run python quick_launch.py --users 0-3      # user chính, kenvin.no1 -> kenvin.no3
    uv run python quick_launch.py --users 1,3,5    # kenvin.no1, no3, no5
    uv run python quick_launch.py --users 0,1-3,6  # user chính, kenvin.no1, no2, no3, no6
    uv run python quick_launch.py --users 4-8 --off 1-3   # tắt game của no1 -> no3 rồi mở no4 -> no8
    uv run python quick_launch.py --off all        # CHỈ tắt mọi game Evony đang chạy, không mở gì
    uv run python quick_launch.py --off all --users 0,5    # tắt hết rồi mở user chính + no5

--off nhận cùng dạng số như --users (0 = user chính), hoặc "all" = mọi user.
Có --off mà không có --users thì chỉ tắt, không mở game nào.

Cấu hình mật khẩu (.env):
    EVONY_RUNAS_PASSWORD=...      # mật khẩu chung cho mọi user
    EVONY_RUNAS_PASSWORD_3=...    # (tùy chọn) mật khẩu riêng cho kenvin.no3
"""

import argparse
import getpass
import os
import subprocess
import sys
import time

import win32security
import win32ts
from dotenv import load_dotenv

from launch_evony_as_user import EVONY_DIR, EVONY_EXE, logger, run_as_user

MAIN_USER = 0               # số 0 = user Windows hiện tại (user chính)
USER_TEMPLATE = "kenvin.no{}"
USER_NUMBERS = [MAIN_USER, 5, 6, 7]   # mặc định, tùy chỉnh bằng --users
DELAY_SECONDS = 3           # chờ giữa các lần mở game, tùy chỉnh bằng --delay
AFTER_KILL_WAIT = 2         # chờ sau khi tắt game rồi mới mở game mới


def parse_user_numbers(text):
    """'0,1-3,6' -> [0, 1, 2, 3, 6]. Dùng cho tham số --users."""
    numbers = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                start, end = (int(x) for x in part.split("-", 1))
                if start > end or start < 0:
                    raise ValueError
                numbers.extend(range(start, end + 1))
            else:
                n = int(part)
                if n < 0:
                    raise ValueError
                numbers.append(n)
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"'{part}' không hợp lệ - dùng dạng 0, 5, 1-3 hoặc 0,1-3,6")
    if not numbers:
        raise argparse.ArgumentTypeError("Danh sách user rỗng")
    return list(dict.fromkeys(numbers))   # bỏ số trùng, giữ thứ tự


def parse_off(text):
    """Tham số --off: 'all' -> None (mọi user), còn lại giống --users."""
    if text.strip().lower() == "all":
        return None
    return parse_user_numbers(text)


def user_label(n):
    return "(user chính)" if n == MAIN_USER else USER_TEMPLATE.format(n)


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


def close_games(off):
    """Tắt evony.exe của các user trong off (None = tất cả). Trả về số game đã tắt."""
    if off is None:
        targets = None
    else:
        targets = {(getpass.getuser() if n == MAIN_USER else USER_TEMPLATE.format(n)).lower()
                   for n in off}

    closed = 0
    for pid, username in find_evony_processes():
        if targets is not None and username.lower() not in targets:
            continue
        r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           capture_output=True, text=True)
        if r.returncode == 0:
            logger.info(f"[{username or '?'}] Đã tắt evony.exe, PID={pid}")
            closed += 1
        else:
            msg = (r.stderr or r.stdout).strip()
            logger.warning(f"[{username or '?'}] Không tắt được PID={pid}: {msg} "
                           "(thử chạy terminal bằng quyền Administrator)")

    if off is not None:
        logger.info(f"Đã tắt {closed} game (yêu cầu: {', '.join(map(user_label, off))})")
    else:
        logger.info(f"Đã tắt {closed} game Evony")
    return closed


def get_password(n):
    """Mật khẩu riêng EVONY_RUNAS_PASSWORD_<n> nếu có, ngược lại dùng mật khẩu chung."""
    return os.getenv(f"EVONY_RUNAS_PASSWORD_{n}") or os.getenv("EVONY_RUNAS_PASSWORD")


def main():
    parser = argparse.ArgumentParser(description="Khởi động nhanh nhiều game Evony")
    parser.add_argument("--delay", type=float, default=DELAY_SECONDS,
                        help="Số giây chờ giữa các lần mở game")
    parser.add_argument("--users", type=parse_user_numbers, default=None,
                        help="Số user cần mở: 0 = user chính, N = kenvin.no<N>. "
                             "Vd: 1 | 0-3 | 1,3,5 | 0,1-3,6 "
                             f"(mặc định {','.join(map(str, USER_NUMBERS))})")
    parser.add_argument("--off", type=parse_off, default=False,
                        help="Tắt game của các user này trước khi mở: cùng dạng --users, "
                             "hoặc 'all' = mọi game Evony đang chạy")
    args = parser.parse_args()

    if args.off is not False:
        closed = close_games(args.off)
        if args.users is None:
            return
        if closed:
            time.sleep(AFTER_KILL_WAIT)
    if args.users is None:
        args.users = list(USER_NUMBERS)

    load_dotenv()
    if not os.path.isfile(EVONY_EXE):
        logger.error(f"Không tìm thấy {EVONY_EXE}")
        sys.exit(1)

    started, skipped = [], []
    for i, n in enumerate(args.users):
        if i:
            time.sleep(args.delay)

        if n == MAIN_USER:
            proc = subprocess.Popen([EVONY_EXE], cwd=EVONY_DIR)
            logger.info(f"[user chính] Đã mở evony.exe bằng user hiện tại, PID={proc.pid}")
            started.append(user_label(n))
            continue

        username = USER_TEMPLATE.format(n)
        password = get_password(n)
        if not password:
            logger.warning(f"[{username}] Không có mật khẩu trong .env, bỏ qua.")
            skipped.append(username)
            continue
        try:
            pid = run_as_user(EVONY_EXE, username, password)
        except OSError as e:
            logger.warning(f"[{username}] Lỗi, bỏ qua: {e}")
            skipped.append(username)
            continue
        logger.info(f"[{username}] Đã mở evony.exe, PID={pid}")
        started.append(username)

    logger.info(f"Xong. Đã mở {len(started)} game: {', '.join(started) or '-'}")
    if skipped:
        logger.info(f"Bỏ qua {len(skipped)} user: {', '.join(skipped)}")


if __name__ == "__main__":
    main()

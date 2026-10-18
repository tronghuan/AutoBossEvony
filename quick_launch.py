"""
quick_launch.py
===============
Khởi động nhanh nhiều game Evony cùng lúc:
    1. Game đầu tiên: chạy evony.exe bằng user Windows hiện tại (như double-click).
    2. Các game tiếp theo: "Run as different user" lần lượt với các user kenvin.no<N>
       trong USER_NUMBERS (đổi bằng --users).
       User nào lỗi (sai mật khẩu, không tồn tại...) thì bỏ qua, chạy user kế tiếp.

Chỉ khởi động, không chờ game load và không thao tác gì trong game.

Cách dùng:
    uv run python quick_launch.py
    uv run python quick_launch.py --delay 5        # cách nhau 5s giữa các lần mở game
    uv run python quick_launch.py --users 1-3      # kenvin.no1 -> kenvin.no3
    uv run python quick_launch.py --users 1,3,5    # kenvin.no1, no3, no5
    uv run python quick_launch.py --users 1-3,6    # kenvin.no1, no2, no3, no6

Cấu hình mật khẩu (.env):
    EVONY_RUNAS_PASSWORD=...      # mật khẩu chung cho mọi user
    EVONY_RUNAS_PASSWORD_3=...    # (tùy chọn) mật khẩu riêng cho kenvin.no3
"""

import argparse
import os
import subprocess
import sys
import time

from dotenv import load_dotenv

from launch_evony_as_user import EVONY_DIR, EVONY_EXE, logger, run_as_user

USER_TEMPLATE = "kenvin.no{}"
USER_NUMBERS = range(5, 8)  # mặc định kenvin.no5 -> kenvin.no7, tùy chỉnh bằng --users
DELAY_SECONDS = 3           # chờ giữa các lần mở game, tùy chỉnh bằng --delay


def parse_user_numbers(text):
    """'1-3,6' -> [1, 2, 3, 6]. Dùng cho tham số --users."""
    numbers = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                start, end = (int(x) for x in part.split("-", 1))
                if start > end:
                    raise ValueError
                numbers.extend(range(start, end + 1))
            else:
                numbers.append(int(part))
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"'{part}' không hợp lệ - dùng dạng 5, 1-3 hoặc 1-3,6")
    if not numbers:
        raise argparse.ArgumentTypeError("Danh sách user rỗng")
    return list(dict.fromkeys(numbers))   # bỏ số trùng, giữ thứ tự


def get_password(n):
    """Mật khẩu riêng EVONY_RUNAS_PASSWORD_<n> nếu có, ngược lại dùng mật khẩu chung."""
    return os.getenv(f"EVONY_RUNAS_PASSWORD_{n}") or os.getenv("EVONY_RUNAS_PASSWORD")


def main():
    parser = argparse.ArgumentParser(description="Khởi động nhanh nhiều game Evony")
    parser.add_argument("--delay", type=float, default=DELAY_SECONDS,
                        help="Số giây chờ giữa các lần mở game")
    parser.add_argument("--users", type=parse_user_numbers, default=list(USER_NUMBERS),
                        help="Số thứ tự user kenvin.no<N> cần mở, vd: 5-7 | 1,3,5 | 1-3,6 "
                             f"(mặc định {USER_NUMBERS.start}-{USER_NUMBERS.stop - 1})")
    args = parser.parse_args()

    load_dotenv()
    if not os.path.isfile(EVONY_EXE):
        logger.error(f"Không tìm thấy {EVONY_EXE}")
        sys.exit(1)

    started, skipped = [], []

    # 1. Game đầu tiên: user hiện tại
    proc = subprocess.Popen([EVONY_EXE], cwd=EVONY_DIR)
    logger.info(f"[Game 1] Đã mở evony.exe bằng user hiện tại, PID={proc.pid}")
    started.append("(user hiện tại)")

    # 2. Các game tiếp theo: Run as different user
    for n in args.users:
        username = USER_TEMPLATE.format(n)
        password = get_password(n)
        if not password:
            logger.warning(f"[{username}] Không có mật khẩu trong .env, bỏ qua.")
            skipped.append(username)
            continue

        time.sleep(args.delay)
        try:
            pid = run_as_user(EVONY_EXE, username, password)
        except OSError as e:
            logger.warning(f"[{username}] Lỗi, bỏ qua: {e}")
            skipped.append(username)
            continue
        logger.info(f"[{username}] Đã mở evony.exe, PID={pid}")
        started.append(username)

    logger.info(f"Xong. Đã mở {len(started)} game: {', '.join(started)}")
    if skipped:
        logger.info(f"Bỏ qua {len(skipped)} user: {', '.join(skipped)}")


if __name__ == "__main__":
    main()

"""
quay_tuong.py
=============
Chạy Quay Tướng bằng dòng lệnh (không giao diện). Dùng chung engine + settings.json/state.json
với giao diện app.py.

    .venv\\Scripts\\python.exe quay-tuong\\quay_tuong.py
    .venv\\Scripts\\python.exe quay-tuong\\quay_tuong.py --name "Queen Boudica=6" --name "Himiko=1"
    .venv\\Scripts\\python.exe quay-tuong\\quay_tuong.py --check   # chỉ xem bot nhìn thấy gì, không click

Dừng: phím trong settings (mặc định F4/F8), Ctrl+C, hoặc đưa chuột vào góc màn hình.
"""

import engine  # đặt DPI awareness trước

import argparse
import logging
import os
import sys

import config_store as cs
import notifier
from i18n import set_language, tr

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def main():
    ap = argparse.ArgumentParser(description="Quay tướng: Refresh tới khi tuyển đủ tướng cần tuyển.")
    ap.add_argument("--name", action="append",
                    help='tướng cần tuyển, dạng "Tên=số lượng" (thiếu số = 1); lặp lại để thêm nhiều tướng')
    ap.add_argument("--check", action="store_true", help="chỉ xem bot nhìn thấy gì, không click")
    args = ap.parse_args()

    cs.ensure_dirs()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(os.path.join(cs.LOG_DIR, "quay_tuong.log"), encoding="utf-8")])
    settings, state = cs.load_settings(), cs.load_state()
    set_language(settings["language"])
    if args.name:
        settings["targets"] = []
        for item in args.name:
            n, _, c = item.partition("=")
            settings["targets"].append({"name": n.strip(), "need": int(c) if c.strip() else 1})

    if args.check:
        try:
            img, lines = engine.Engine(settings, state).check()
            print("\n".join(lines))
            print(engine.save_shot(img, "check"))
        except engine.Stop as e:
            print(tr(e.reason_key, shot=e.shot, **e.params))
        return

    note = notifier.Notifier(settings)
    eng = engine.Engine(settings, state, emit=note.on_event)
    try:
        eng.run()
    except KeyboardInterrupt:
        eng.request_stop("stop_user")


if __name__ == "__main__":
    main()

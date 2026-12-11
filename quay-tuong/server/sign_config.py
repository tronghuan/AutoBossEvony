"""
sign_config.py
==============
Ký file cấu hình từ xa cho Quay Tướng.

    sign_config.bat --init      tạo cặp khoá (CHỈ 1 LẦN), ghi khoá công khai vào endpoints.py
    sign_config.bat             ký remote_config.json -> remote_config.signed.json (đem file này đăng lên)

Khoá BÍ MẬT lưu ở %USERPROFILE%\\.quaytuong\\config_signing_key.pem - KHÔNG chia sẻ, KHÔNG đưa lên git.
Mất khoá bí mật = phải tạo khoá mới và phát hành bản app mới (bản cũ sẽ không nhận cấu hình mới).
"""

import base64
import json
import os
import re
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
KEY_DIR = os.path.join(os.path.expanduser("~"), ".quaytuong")
KEY_FILE = os.path.join(KEY_DIR, "config_signing_key.pem")
SRC = os.path.join(HERE, "remote_config.json")
OUT = os.path.join(HERE, "remote_config.signed.json")
ENDPOINTS = os.path.join(APP_DIR, "endpoints.py")

sys.path.insert(0, APP_DIR)
from remote import canonical, verify  # noqa: E402  (cùng cách tính chữ ký với app)


def public_b64(private_key):
    raw = private_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def load_key():
    if not os.path.exists(KEY_FILE):
        sys.exit(f"Chưa có khoá bí mật ({KEY_FILE}). Chạy trước: sign_config.bat --init")
    with open(KEY_FILE, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def init():
    if os.path.exists(KEY_FILE):
        sys.exit(f"Đã có khoá ở {KEY_FILE} - không tạo lại (tạo lại sẽ làm mọi bản app cũ không nhận cấu hình).")
    os.makedirs(KEY_DIR, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    with open(KEY_FILE, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    pub = public_b64(key)
    with open(ENDPOINTS, encoding="utf-8") as f:
        src = f.read()
    src = re.sub(r'^CONFIG_PUBLIC_KEY = ".*"$', f'CONFIG_PUBLIC_KEY = "{pub}"', src, flags=re.M)
    with open(ENDPOINTS, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"Đã tạo khoá bí mật: {KEY_FILE}  (hãy sao lưu file này ở nơi an toàn)")
    print(f"Khoá công khai (đã ghi vào endpoints.py): {pub}")


def sign():
    if not os.path.exists(SRC):
        sys.exit(f"Không thấy {SRC}. Hãy copy remote_config.example.json thành remote_config.json rồi sửa.")
    with open(SRC, encoding="utf-8") as f:
        try:
            payload = json.load(f)
        except ValueError as e:
            sys.exit(f"remote_config.json sai cú pháp JSON: {e}")
    payload.pop("_huong_dan", None)
    key = load_key()
    doc = {"payload": payload, "sig": base64.b64encode(key.sign(canonical(payload))).decode()}
    assert verify(doc, public_b64(key)) is not None
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"Đã ký: {OUT}")
    print("Bước tiếp: đăng file này lên GitHub (repo công khai chứa cấu hình) - xem HUONG_DAN.md")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    init() if "--init" in sys.argv else sign()

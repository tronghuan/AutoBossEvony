"""
image_recognizer.py
===================
Nhận diện nội dung ảnh (UI game Evony) bằng Google Gemini Vision.

Dùng mô hình:
    gemini-3.6-flash

Cách dùng:
    # Làm việc ngay với 1 file ảnh:
    uv run python image_recognizer.py templates/Step1.png

    # Chỉ định model khác:
    uv run python image_recognizer.py templates/Step1.png --model gemini-3.6-flash

    # Mô tả toàn bộ các ảnh trong thư mục:
    uv run python image_recognizer.py templates --all

Cấu hình:
    Đặt Google API key trong file `.env`:
        GEMINI_API_KEY=AIza...
"""

import argparse
import base64
import mimetypes
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

# Đọc key từ file .env (đặt key vào đây)
load_dotenv()

DEFAULT_MODEL = "gemini-3.6-flash"
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def get_api_key():
    """Lấy Gemini API key từ môi trường / .env."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        print("❌ Chưa tìm thấy GEMINI_API_KEY.")
        print("   Hãy mở file .env và điền key của bạn (dạng AIza...).")
        print("   Lấy key tại: https://aistudio.google.com/apikey")
        sys.exit(1)
    return key


def encode_image(image_path: str) -> str:
    """Đọc ảnh và mã hóa base64 + lấy MIME type."""
    image_path = Path(image_path)
    mime_type = mimetypes.guess_type(image_path.name)[0] or "image/png"
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    return mime_type, b64


def build_prompt(image_path: Path) -> str:
    """Tạo prompt yêu cầu mô tả UI game Evony."""
    return (
        "Bạn là chuyên gia nhận diện giao diện game Evony: The King's Return. "
        "Hãy phân tích ảnh này và mô tả CHÍNH XÁC nội dung.\n"
        f"(Ảnh: {image_path.name})\n\n"
        "Hãy trả lời theo cấu trúc:\n"
        "1) LOẠI ẢNH: cửa sổ (dialog/modal) hay toàn màn hình game?\n"
        "2) MÔ TẢ CHI TIẾT: liệt kê các thành phần UI bạn thấy "
        "(nút, ô nhập, bảng, danh sách...).\n"
        "3) CHỮ/CHÚ THÍCH HIỂN THỊ: đọc các chữ/nhãn trên ảnh nếu đọc được.\n"
        "4) BƯỚC TRONG LUỒNG SĂN BOSS Evony: ảnh này ứng với bước nào?\n"
        "   (vd: nhập tọa độ, chọn boss, chọn đội hình, xác nhận xuất quân...)\n"
        "5) NÚT QUAN TRỌNG: vị trí tương đối + tên của nút chính "
        "(góc tọa độ, nếu có).\n"
    )


def analyze_image(image_path: str, model: str, api_key: str) -> str:
    """Gửi 1 ảnh lên Gemini và trả về mô tả."""
    mime_type, b64 = encode_image(image_path)

    url = f"{API_BASE}/{model}:generateContent"
    headers = {"Content-Type": "application/json"}
    params = {"key": api_key}

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": build_prompt(Path(image_path))},
                    {"inline_data": {"mime_type": mime_type, "data": b64}},
                ]
            }
        ]
    }

    response = requests.post(url, json=payload, headers=headers, params=params, timeout=120)
    if response.status_code != 200:
        return f"❌ HTTP {response.status_code}: {response.text}"

    data = response.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return text.strip()
    except (KeyError, IndexError):
        return f"⚠️ Không phân tích được phản hồi: {data}"


def main():
    parser = argparse.ArgumentParser(description="Nhận diện ảnh bằng Gemini Vision")
    parser.add_argument("target", help="Đường dẫn ảnh hoặc thư mục")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Tên mô hình Gemini")
    parser.add_argument("--all", action="store_true",
                        help="Nếu target là thư mục, quét toàn bộ ảnh")
    args = parser.parse_args()

    api_key = get_api_key()
    target = Path(args.target)

    # Xác định danh sách ảnh cần xử lý
    images = []
    if target.is_dir():
        if args.all:
            images = sorted(
                [p for p in target.glob("*.png")] +
                [p for p in target.glob("*.jpg")] +
                [p for p in target.glob("*.jpeg")]
            )
        else:
            png = list(target.glob("*.png"))
            jpg = list(target.glob("*.jpg")) + list(target.glob("*.jpeg"))
            images = png + jpg
            if not images:
                print("❌ Không có ảnh trong thư mục.")
                return
    else:
        images = [target]

    print(f"🖼️  Model: {args.model} — {len(images)} ảnh sẽ xử lý\n")

    for img in images:
        print("=" * 65)
        print(f"📸 {img.name}")
        print("=" * 65)
        result = analyze_image(str(img), args.model, api_key)
        print(result)
        print()
        time.sleep(1)  # tránh quá tải quota


if __name__ == "__main__":
    main()

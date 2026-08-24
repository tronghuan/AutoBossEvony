"""
locate_boss.py
==============
Công cụ [HỖ TRỢ] Xác định vị trí (tọa độ pixel) của boss trên màn hình game
bằng Gemini AI.

Khi nào dùng:
  Khi bot bay tới tọa độ có boss nhưng click không trúng boss (menu Tấn công
  không hiện). Dùng script này để xác định chính xác boss nằm ở đâu trên màn
  hình, rồi điền vào config.BOSS_OFFSET.

Cách dùng:
  1. Đưa màn hình game về trạng thái NHÌN THẤY boss đứng trên bản đồ
     (sau khi bay tới tọa độ, boss hiện ra ở trung tâm bản đồ).
  2. Chạy:
       uv run python locate_boss.py
  3. Script chụp màn hình hiện tại, gửi cho Gemini để tìm tọa độ boss,
     rồi in ra tọa độ X, Y (pixel) của boss.
  4. Lấy tọa độ đó, tính offset so với TRUNG TÂM màn hình game rồi điền
     vào config.py:
         BOSS_OFFSET = (dx, dy)   # dx = X_boss - X_tam, dy = Y_boss - Y_tam
"""

import base64
import io
import os
import sys
import json

import pyautogui
from dotenv import load_dotenv
import requests

import config


def main():
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("❌ Thiếu GEMINI_API_KEY trong file .env")
        sys.exit(1)

    # Chụp màn hình hiện tại (toàn màn hình)
    print("📸 Đang chụp màn hình...")
    screenshot = pyautogui.screenshot()

    # Chuyển sang PNG base64
    buf = io.BytesIO()
    screenshot.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()

    # Xác định tâm màn hình game (giống bot)
    region = None
    if hasattr(config, "GAME_PID") and config.GAME_PID:
        import window_locator
        gw = window_locator.get_active_window_rect()
        if gw is not None:
            region = (gw.left, gw.top + 30, gw.width, gw.height)
    if region:
        cx = region[0] + region[2] // 2
        cy = region[1] + region[3] // 2
        center = (cx, cy)
    else:
        sc = screenshot.size
        center = (sc[0] // 2, sc[1] // 2)

    print(f"🎯 Tâm màn hình game: {center}")

    prompt = (
        "Đây là screenshot màn hình game Evony đang ở World Map. "
        "Trên màn hình có một con quái vật/boss (Cerberus — chó 3 đầu đen/tím phát sáng) "
        "đang đứng trên bản đồ. "
        f"Kích thước ảnh là {screenshot.width}x{screenshot.height} pixel (góc trên-trái = (0,0)). "
        "Hãy xác định TỌA ĐỘ PIXEL (x, y) của TRUNG TÂM con boss đó (vị trí thân boss). "
        "Nếu thấy nhiều quái, lấy con ở trung tâm/nổi bật nhất. "
        "Trả về chính xác dạng: BOSS=(X,Y). Nếu không thấy boss, trả về BOSS=NONE. "
        "KHÔNG trả lời gì khác."
    )

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.6-flash:generateContent"
    )
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/png", "data": b64}},
            ]
        }]
    }
    try:
        r = requests.post(url, json=payload,
                          headers={"Content-Type": "application/json"},
                          params={"key": api_key}, timeout=120)
        r.raise_for_status()
    except Exception as e:
        print(f"❌ Lỗi gọi Gemini: {e}")
        sys.exit(1)

    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    print(f"🧠 Gemini trả về: {text.strip()}")

    # Parse tọa độ boss dạng BOSS=(X,Y)
    import re
    m = re.search(r"BOSS\s*=\s*\((\d+)\s*,\s*(\d+)\)", text)
    if not m:
        print("❌ Không tìm thấy boss trong ảnh (hoặc định dạng lạ).")
        sys.exit(1)

    bx, by = int(m.group(1)), int(m.group(2))
    dx = bx - center[0]
    dy = by - center[1]
    print(f"\n✅ BOSS tại pixel: ({bx}, {by})")
    print(f"🎯 Tâm màn hình game: {center}")
    print(f"🔧 Điền vào config.py:")
    print(f"    BOSS_OFFSET = ({dx}, {dy})")
    print(f"   (dx = X_boss - X_tâm = {dx}, dy = Y_boss - Y_tâm = {dy})")


if __name__ == "__main__":
    main()

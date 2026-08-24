# Evony Auto Bot - Săn Boss

Auto Bot săn boss tự động cho game **Evony: The King's Return** trên Windows.

> 📘 **HƯỚNG DẪN CHI TIẾT ĐẦY ĐỦ**: Đọc file [`docs/HUONG_DAN_SU_DUNG.md`](docs/HUONG_DAN_SU_DUNG.md) để
> biết **ảnh nào dùng cho bước nào**, **cách chụp ảnh template**, và **cách chỉnh tọa độ** từng bước một.

## Cài đặt với uv

```bash
# Cài uv nếu chưa có (Windows PowerShell):
# irm https://astral.sh/uv/install.ps1 | iex

# Trong thư mục dự án:
uv sync
# hoặc tạo venv và cài dependencies:
uv venv
uv pip install -e .
```

## Yêu cầu hệ thống

- Python 3.9+
- Tesseract OCR (cài riêng, đảm bảo `tesseract` trong PATH)
  - Windows: tải từ [UB-Mannheim/tesseract](https://github.com/UB-Mannheim/tesseract/wiki)

## Cấu trúc dự án

```
.
├── config.py            # Cấu hình (ảnh template Step1-11, tọa độ, region, GAME_PID)
├── image_processor.py   # Xử lý ảnh + OCR + Template Matching
├── evony_bot.py         # Main bot logic (workflow săn boss 11 bước)
├── window_locator.py    # Định vị cửa sổ game theo PID (GAME_PID)
├── capture_helper.py    # [TÙY CHỌN] Chụp ảnh, tìm region, lấy PID game
├── image_recognizer.py  # [AI] Nhận diện ảnh bằng Gemini Flash (mô tả UI game)
├── .env                 # [BÍ MẬT] Chứa GEMINI_API_KEY (đừng commit!)
├── pyproject.toml       # uv / dependency management
├── templates/           # Ảnh template Step1.png ... Step11.png
└── docs/
    ├── Evony_AutoBot_Spec.md    # Spec gốc
    └── HUONG_DAN_SU_DUNG.md     # 📘 Hướng dẫn chi tiết cách sử dụng
```

## Công cụ hỗ trợ capture_helper.py

Chạy lệnh sau để chụp ảnh template, tìm tọa độ vùng (region), và lấy PID game:
```bash
uv run python capture_helper.py
```

## Nhận diện ảnh UI game bằng AI (image_recognizer.py)

Dùng **Gemini Flash** để mô tả chính xác nội dung ảnh game (hỗ trợ tạo/tinh
chỉnh template theo luồng săn boss). Cần Google API key trong file `.env`:
```bash
# Điền GEMINI_API_KEY=AIza... vào file .env trước khi chạy
uv run python image_recognizer.py templates --all
# Hoặc 1 ảnh:
uv run python image_recognizer.py templates/Step1.png
```
> 🔑 Lấy API key tại: https://aistudio.google.com/apikey

## Chạy bot

```bash
uv run python evony_bot.py
```

> ⚠️ **AN TOÀN**: Bot bật FAILSAFE - **di chuột ra góc trên-trái màn hình** để dừng bot khẩn cấp.

## Xác định cửa sổ game bằng PID

Nếu game chạy ở chế độ **cửa sổ (window mode)**, hãy đặt `GAME_PID` trong `config.py`
để bot tự tìm cửa sổ và căn chỉnh region cho chính xác (xem mục 9 trong hướng dẫn).
Nếu game chạy **fullscreen**, để `GAME_PID = 0`.

## Quy trình hoạt động (săn boss 11 bước)

Với mỗi tọa độ trong danh sách:
1. **Bước 1**: Nhấn vùng tọa độ X/Y trên map → mở popup nhập tọa độ
2. **Bước 2**: Chờ popup nhập tọa độ hiện ra
3. **Bước 3**: Click ô X (select-all) → gõ X
4. **Bước 4**: Click ô Y (select-all) → gõ Y
5. **Bước 5**: Bấm nút "Tiến hành" → chờ bản đồ bay tới
6. **Bước 6**: Kiểm tra quái vật (boss) có tồn tại
7. **Bước 7**: Click boss → menu hiện ra → bấm nút "Tấn công"
8. **Bước 8**: Chọn "Tấn công" (Solo, không phải Rally)
9. **Bước 9**: Chờ màn hình "Hành quân"
10. **Bước 10**: Chọn Preset I
11. **Bước 11**: Bấm nút "Hành quân" → xuất quân

Sau đó **Dynamic delay**: OCR đọc thời gian hành quân → chờ `(1 chiều*2) + battle + buffer` → lặp tọa độ tiếp theo.

# 📘 HƯỚNG DẪN SỬ DỤNG CHI TIẾT - EVONY AUTO BOT SĂN BOSS

> File này giải thích **cách hoạt động của bot**, **ảnh nào dùng cho bước nào**, **cách chụp ảnh**, và **cách chỉnh TỌA ĐỘ**.
> Đọc từ đầu đến cuối trước khi chạy bot.

---

## MỤC LỤC
1. [Tổng quan cách bot hoạt động](#1-tổng-quan)
2. [Luồng 11 bước săn boss](#2-luồng-11-bước)
3. [Ảnh template - dùng ảnh nào cho bước nào](#3-bảng-ảnh-template)
4. [Cách chụp & cắt ảnh template chuyên nghiệp](#4-cách-chụp-ảnh)
5. [Cách chỉnh DANH SÁCH TỌA ĐỘ](#5-chỉnh-tọa-độ)
6. [Cách chỉnh VÙNG (region) trên màn hình](#6-chỉnh-vùng)
7. [Cách chỉnh THỜI GIAN & độ tin cậy](#7-chỉnh-thời-gian)
8. [Chạy thử & xử lý lỗi](#8-chạy-thử)
9. [🔎 Xác định cửa sổ game bằng PID (GAME_PID)](#9-pid)

---

## 1. TỔNG QUAN <a name="1-tổng-quan"></a>

Bot của bạn là một "người chơi ảo" mô phỏng **chuột và bàn phím** trên game Evony.
Nó làm 2 loại việc chính:

| Loại việc | Công cụ | Giải thích |
|-----------|---------|-----------|
| **Tìm & click nút** | `image_processor.find_image_on_screen()` | Chụp ảnh màn hình, so sánh với ảnh mẫu (template) để biết nút ở đâu rồi click |
| **Đọc thời gian** | `image_processor.ocr_read_text()` + `extract_march_time()` | Chụp vùng thời gian, chuyển grayscale + threshold → đọc chữ số → tính giây |

**Nguyên tắc quan trọng nhất:**
> Bot KHÔNG dùng tọa độ cứng để click nút. Nó **nhìn ảnh** để tìm nút.
> Vì vậy, **hình ảnh template bạn cung cấp là "con mắt" của bot.**

---

## 2. LUỒNG 11 BƯỚC <a name="2-luồng-11-bước"></a>

Với **mỗi tọa độ** trong danh sách, bot chạy tuần tự **11 bước** (theo đúng thao tác thực tế trên game):

```
┌──────────────────────────────────────────────────────────┐
│ BƯỚC 1: MỞ POPUP NHẬP TỌA ĐỘ                            │
│   → Nhấn vào VÙNG TỌA ĐỘ (X/Y) trên World Map (Step1)    │
│   (KHÔNG dùng nút kính lúp - đó là chức năng tìm boss khác)│
├──────────────────────────────────────────────────────────┤
│ BƯỚC 2: CHỜ POPUP TỌA ĐỘ HIỆN RA                        │
│   → Popup "Tìm kiếm" (Server / X / Y) xuất hiện (Step2)  │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 3: NHẬP TỌA ĐỘ X                                   │
│   → Click vào ô giá trị X để select-all (Step3)          │
│   → Gõ giá trị X mới                                      │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 4: NHẬP TỌA ĐỘ Y                                   │
│   → Click vào ô giá trị Y để select-all (Step4)          │
│   → Gõ giá trị Y mới                                      │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 5: BẤM NÚT "TIẾN HÀNH"                             │
│   → Xác nhận tọa độ (Step5) → chờ bản đồ bay tới          │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 6: KIỂM TRA QUÁI VẬT (BOSS)                        │
│   → Tìm hình quái vật trên map (Step6)                    │
│   → Không thấy → bỏ qua tọa độ này                        │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 7: CLICK BOSS → MỞ MENU HÀNH ĐỘNG                  │
│   → Click quái vật → menu radial hiện ra (Step7)         │
│   → Click nút "Tấn công" trong menu                       │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 8: CHỌN HÌNH THỨC "TẤN CÔNG" (SOLO)                │
│   → Cửa sổ chi tiết boss (Step8) có 2 lựa chọn            │
│   → Chọn "Tấn công" (Solo, KHÔNG chọn "Chiến Tranh")      │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 9: CHỜ MÀN HÌNH "HÀNH QUÂN"                        │
│   → Màn hình chọn tướng & quân hiện ra (Step9)            │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 10: CHỌN PRESET I                                  │
│   → Bấm thẻ Preset I (đội hình đã lưu) (Step10)          │
├──────────────────────────────────────────────────────────┤
│ BƯỚC 11: BẤM NÚT "HÀNH QUÂN" (XUẤT QUÂN)                │
│   → Bấm nút "Hành quân" cuối cùng (Step11)               │
└──────────────────────────────────────────────────────────┘
```

Sau đó bot **đọc thời gian hành quân** (OCR), **chờ** cho quân về rồi chuyển tọa độ tiếp theo.

---

## 3. BẢNG ẢNH TEMPLATE - DÙNG ẢNH NÀO CHO BƯỚC NÀO <a name="3-bảng-ảnh-template"></a>

Tạo thư mục `templates\` (đã tự tạo khi chạy bot). Bỏ ảnh của bạn vào đó.
Mỗi ảnh là 1 **screenshot trạng thái** tương ứng trong game Evony.

| Tên biến trong `config.py` | Tên file | Bước dùng | Mô tả ảnh cần chụp |
|---|---|---|---|
| `COORD_BAR` | `Step1.png` | **Bước 1** | Vùng hiển thị tọa độ X/Y trên World Map (để bấm mở popup) |
| `COORD_POPUP` | `Step2.png` | **Bước 2** | Popup nhập tọa độ (Server / X / Y) hiện ra |
| `COORD_FIELD_X` | `Step3.png` | **Bước 3** | Ô giá trị X đang được chọn (select-all) |
| `COORD_FIELD_Y` | `Step4.png` | **Bước 4** | Ô giá trị Y đang được chọn (select-all) |
| `SEARCH_CONFIRM` | `Step5.png` | **Bước 5** | Nút "Tiến hành" xác nhận tọa độ |
| `BOSS_TEMPLATE` | `Step6.png` | **Bước 6** | Hình quái vật/boss trên bản đồ |
| `BOSS_ACTION_MENU` | `Step7.png` | **Bước 7** | Menu hành động quanh boss có nút "Tấn công" |
| `SOLO_ATTACK_BUTTON` | `Step8.png` | **Bước 8** | Cửa sổ chi tiết boss, nút "Tấn công" (Solo) |
| `MARCH_SCREEN` | `Step9.png` | **Bước 9** | Màn hình "Hành quân" (chọn tướng & quân) |
| `PRESET_SELECT` | `Step10.png` | **Bước 10** | Thẻ Preset I (đội hình đã lưu) |
| `MARCH_BUTTON` | `Step11.png` | **Bước 11** | Nút "Hành quân" (xuất quân cuối cùng) |

### 🔑 Thứ tự ưu tiên
Các ảnh bắt buộc để bot chạy: `Step1` (mở popup), `Step2` (popup),
`Step5` (Tiến hành), `Step11` (Hành quân). Các ảnh còn lại nên chụp đủ để
bot hoạt động chính xác nhất.

---

## 4. CÁCH CHỤP & CẮT ẢNH TEMPLATE CHUYÊN NGHIỆP <a name="4-cách-chụp-ảnh"></a>

### 4.1. Dùng công cụ có sẵn của Windows - "Snipping Tool"

1. Chạy game Evony, đưa màn hình về đúng trạng thái có nút bạn cần.
2. Mở **Snipping Tool** (bấm phím `Windows` → gõ "snip" → chọn).
3. Chọn **New** → kéo khung bao quanh đúng nút.
4. Lưu với tên đúng bảng ở mục 3, định dạng **.png**, vào thư mục `templates\`.

### 4.2. Quy tắc vàng khi cắt ảnh

| MẸO | GIẢI THÍCH |
|-----|-----------|
| 🖼️ **Cắt sát nút** | Không lấy quá nhiều nền xung quanh, dễ bị lệch khớp |
| 🔍 **Chọn nút cố định** | Chọn nút không đổi trạng thái button (không bị hover/đổi màu) |
| 🐉 **BOSS: cắt phần TĨNH** | Evony boss có **animation** (thở, nhúc nhích). Đừng cắt nửa người boss đang động. Cắt **tên boss**, **cấp độ**, hoặc **đế chân** (phần không nhúc nhích) |
| 🟥 **Thanh máu: cắt mid-bar** | Cắt đoạn giữa thanh máu (màu đỏ đồng nhất), không cắt phần đầu/cuối bị cong |
| ⚖️ **Giữ nguyên tỷ lệ** | Không resize ảnh. Bot so sánh pixel-to-pixel + tỷ lệ |

### 4.3. Công cụ hỗ trợ tự chụp ảnh (nếu muốn)

Bot có hàm `image_processor.take_screenshot()` sẵn. Bạn có thể tạo script nhỏ để chụp cả vùng dễ dàng. Nhưng **Snipping Tool** là đơn giản nhất.

---

## 5. CÁCH CHỈNH DANH SÁCH TỌA ĐỘ <a name="5-chỉnh-tọa-độ"></a>

Mở `config.py`, tìm phần:

```python
COORDINATES_LIST = [
    (120, 450),   # ← (tọa độ X, tọa độ Y)
    (150, 480),
    (200, 250),
    (300, 350),
    # Thêm tọa độ khác...
]
```

### Cách chỉnh:

```python
# Mỗi dòng là 1 cặp tọa độ (X, Y) của 1 boss trong game
COORDINATES_LIST = [
    (123, 456),
    (987, 654),
]
```

**QUY TẮC:**
- ✅ **Mỗi phần tử** là một `tuple` với đúng 2 số nguyên: `(X, Y)`
- ✅ Số phải là **int** (không dùng `(120.5, ...)`).
- ✅ Bot chạy **tuần tự** từ trên xuống. Thứ tự chính là thứ tự đi săn.
- ✅ Có bao nhiêu tọa độ tùy bạn, thêm dòng là thêm boss.

> 📌 **Tọa độ này là tọa độ X,Y trong game Evony** (mở menu tìm kiếm nhập số đó). Không phải tọa độ pixel màn hình!

---

## 6. CÁCH CHỈNH VÙNG (REGION) <a name="6-chỉnh-vùng"></a>

Region giúp bot **chỉ quét 1 phần màn hình** để nhanh hơn. Format: `(x, y, width, height)` tính từ **góc trái trên** màn hình.

### 6.1. `CENTER_REGION` (vùng tâm màn hình nơi boss xuất hiện)
```python
CENTER_REGION = (250, 100, 800, 500)
```
- Dùng để **tìm boss** (bước 6) & **click boss** (bước 7).
- Nên trỏ vào **vùng giữa bản đồ** nơi boss thường xuất hiện.

**Cách xác định:** chụp fullscreen trong game, xem boss xuất hiện quanh đâu → lấy khung đó.

### 6.2. `MARCH_TIME_REGION` (vùng hiển thị thời gian hành quân)
```python
MARCH_TIME_REGION = (500, 300, 200, 60)
```
- Dùng để **OCR đọc thời gian**. CẦN chỉnh chuẩn nhất để đọc đúng 100%.
- Phải phủ kín chữ thời gian (`02:30` hoặc `00:05:45`).

**MẸO quan trọng về MARCH_TIME_REGION:**
> Region quá hẹp → cắt mất số. Region quá rộng → OCR đọc lẫn chữ khác.
> Test: sau khi xuất quân, chụp fullscreen, khoanh đúng chữ thời gian, đo pixel chính xác rồi gán vào.

---

## 7. CÁCH CHỈNH THỜI GIAN & ĐỘ TIN CẬY <a name="7-chỉnh-thời-gian"></a>

```python
# Thời gian an toàn cộng thêm (giây) - đảm bảo quân về đủ
BUFFER_SECONDS = 5

# Thời gian đánh boss ước tính (giây) - theo spec 5-10s
BATTLE_DURATION = 8

# Chờ UI load sau mỗi click
UI_CLICK_DELAY = 0.8

# Chờ bản đồ load sau khi tìm tọa độ
MAP_LOAD_DELAY = 3

# Độ tin cậy template matching (0.0 - 1.0)
IMAGE_CONFIDENCE = 0.85
```

### Cách chỉnh `IMAGE_CONFIDENCE`:
| Giá trị | Ý nghĩa | Khi nào dùng |
|--------|---------|-------------|
| `0.85` | Mặc định, cân bằng | ✓ Nên bắt đầu từ đây |
| `0.90 - 0.95` | Khắt khe hơn, ít click nhầm | Khi bot click nhầm nơi khác |
| `0.70 - 0.80` | Dễ dãi hơn, tìm được nhiều | Khi bot không tìm thấy nút dù nút hiện rõ |

> ⚖️ **Nguyên tắc:** `confidence` quá cao → không tìm thấy nút. Quá thấp → click nhầm. Chỉnh từ từ ±0.05.

---

## 8. CHẠY THỬ & XỬ LÝ LỖI <a name="8-chạy-thử"></a>

### 8.1. Chạy thử
```bash
# Trong thư mục dự án:
uv run python evony_bot.py
```

> ⚠️ **FAILSAFE:** Bot bật chế độ an toàn. **Di chuột ra góc trên-trái màn hình** để dừng bot khẩn cấp bất cứ lúc nào.

### 8.2. Đọc log để biết bot làm gì

Ví dụ log chuẩn bot in ra:

```
2025-... [INFO] Evony Auto Bot khởi tạo thành công.
2025-... [INFO] --- [1/4] Xử lý tọa độ (304, 619) ---
2025-... [INFO] Đang tới tọa độ 304, 619
2025-... [INFO] Đã nhấn vùng tọa độ -> chờ popup mở.
2025-... [INFO] Popup nhập tọa độ đã hiện.
2025-... [INFO] Nhập tọa độ X = 304
2025-... [INFO] Nhập tọa độ Y = 619
2025-... [INFO] Bấm nút Tiến hành để xác nhận tọa độ...
2025-... [INFO] Đã xác nhận tọa độ. Chờ bản đồ load (3s)...
2025-... [INFO] Đang kiểm tra quái vật (boss)...
2025-... [INFO] Xác nhận boss vẫn tồn tại.
2025-... [INFO] Click vào boss để mở menu hành động...
2025-... [INFO] Đã click nút Tấn công trên menu.
2025-... [INFO] Chọn hình thức tấn công SOLO...
2025-... [INFO] Đã chọn tấn công solo.
2025-... [INFO] Chờ màn hình Hành quân...
2025-... [INFO] Màn hình Hành quân đã hiện.
2025-... [INFO] Chọn Preset I...
2025-... [INFO] Đã chọn Preset I.
2025-... [INFO] Bấm nút Hành quân để xuất quân...
2025-... [INFO] Đã xuất quân thành công.
2025-... [INFO] Đang đọc thời gian hành quân...
2025-... [INFO] Đọc được thời gian: 05:08 -> Chờ ... giây
2025-... [INFO] Thời gian 1 chiều: 308s. Tổng thời gian chờ: (308*2)+8+5 = 629 giây
2025-... [INFO] Hoàn thành tọa độ (304, 619).
```

### 8.3. Bảng xử lý lỗi thường gặp

| Lỗi trong log | Nguyên nhân | Cách sửa |
|---------------|-------------|----------|
| `Không tìm thấy vùng tọa độ (Step1)` | Ảnh `COORD_BAR` sai hoặc vùng hiển thị tọa độ không nổi bật | Chụp lại ảnh vùng tọa độ thật, tăng `IMAGE_CONFIDENCE` |
| `Popup nhập tọa độ không hiện ra (Step2)` | Không bấm trúng vùng tọa độ, hoặc ảnh `COORD_POPUP` sai | Kiểm tra bước 1; chụp lại popup tọa độ |
| `Không tìm thấy ô X (Step3) / ô Y (Step4)` | Ảnh `COORD_FIELD_X/Y` sai hoặc popup chưa ở trạng thái chọn | Chụp lại ảnh ô X/Y đang chọn |
| `Không tìm thấy nút Tiến hành (Step5)` | Ảnh `SEARCH_CONFIRM` sai | Chụp lại nút "Tiến hành" |
| `Không thấy quái vật/boss` (skip tọa độ) | Boss đã bị giết hoặc `CENTER_REGION` sai | Chỉnh `CENTER_REGION` đúng vị trí boss; kiểm tra `BOSS_TEMPLATE` |
| `Không tìm thấy menu/nút Tấn công (Step7)` | Ảnh `BOSS_ACTION_MENU` sai | Chụp lại menu quanh boss |
| `Không tìm thấy nút Tấn công solo (Step8)` | Ảnh `SOLO_ATTACK_BUTTON` sai | Chụp lại cửa sổ chi tiết boss |
| `Màn hình Hành quân không hiện ra (Step9)` | Ảnh `MARCH_SCREEN` sai hoặc chưa qua bước 8 | Kiểm tra thứ tự; chụp lại màn hình hành quân |
| `Không tìm thấy Preset I (Step10)` | Ảnh `PRESET_SELECT` sai | Chụp lại thẻ Preset I |
| `Không tìm thấy nút Hành quân (Step11)` | Ảnh `MARCH_BUTTON` sai | Chụp lại nút Hành quân cuối |
| `Không đọc được thời gian hành quân` | `MARCH_TIME_REGION` sai | Chỉnh lại vùng chứa đúng chữ thời gian |
| Bot không click đúng nút | `confidence` quá thấp | Tăng `IMAGE_CONFIDENCE` lên 0.90+ |

---

## 9. 🔎 XÁC ĐỊNH CỬA SỔ GAME BẰNG PID (GAME_PID) <a name="9-pid"></a>

### Vì sao cần PID?

Bot dùng `pyautogui` chụp ảnh và click theo tọa độ **tuyệt đối của màn hình**.
Nếu game chạy ở **chế độ cửa sổ (window mode)**, cửa sổ game không nhất thiết
nằm ở góc trên-trái màn hình, nên các region chuẩn trong config có thể lệch
→ bot tìm nhầm hoặc click sai vị trí.

### Giải pháp

Cung cấp **PID (Process ID)** của game → bot **tự tìm đúng cửa sổ** của tiến
trình đó, lấy vị trí/kích thước, rồi **tự động dịch chuyển mọi region cho khớp**.
Không cần biết tên app, chỉ cần số PID.

### Chế độ hoạt động

| Giá trị `GAME_PID` | Ý nghĩa |
|--------------------|---------|
| `0` (mặc định) | Bot quét **TOÀN MÀN HÌNH** (phù hợp khi game chạy fullscreen) |
| `12345` (PID thật) | Bot tìm cửa sổ có đúng PID này và hoạt động trong đó |

### Tại sao PID lại chính xác hơn?

- **PID là duy nhất** cho từng tiến trình đang chạy → không nhầm lẫn khi có
  nhiều cửa sổ giống nhau.
- Bot dùng `win32gui` (pywin32) + `psutil` quét tất cả cửa sổ desktop, tìm
  cửa sổ có đúng PID → lấy tọa độ window → cộng offset cho các region.
- Kết quả: bot hoạt động chính xác **dù di chuyển cửa sổ game đến đâu** trên màn hình.

### 9.1. Cách lấy PID (2 cách)

**Cách A - Dùng công cụ hỗ trợ (khuyến nghị):**
```bash
uv run python capture_helper.py
# chọn chế độ 3: 🔎 Liệt kê PID của tiến trình game
```
Bot sẽ quét các tiến trình có tên chứa `evony` hoặc `game` và in ra PID.

**Cách B - Task Manager:**
1. Bấm `Ctrl + Shift + Esc` để mở Task Manager.
2. Mở tab **Details** (Chi tiết).
3. Tìm tiến trình game (vd `Evony.exe`, `Game.exe`, ...).
4. Đọc cột **PID** → ghi lại số đó.

### 9.2. Điền PID vào config

Mở `config.py`, chỉnh biến `GAME_PID`:

```python
#   GAME_PID = 0    : Bot quét TOÀN MÀN HÌNH (dùng khi game chạy fullscreen)
#   GAME_PID = 1234 : Bot tự tìm cửa sổ có PID 1234 và căn chỉnh region theo cửa sổ đó
GAME_PID = 0   # ← thay 0 bằng PID thật của game (vd GAME_PID = 8675)
```

### 9.3. Khi GAME_PID được đặt, điều gì xảy ra?

Khi bot khởi động, nó in log:
```
2025-... [INFO] Đã tìm thấy cửa sổ game: GameWindow(title='Evony [Evony.exe]', ...)
2025-... [INFO] Hoạt động trong cửa sổ game -> offset=(x, y). Mọi region sẽ dịch theo offset.
```

- Tất cả region (`CENTER_REGION`, `MARCH_TIME_REGION`) được **tự động cộng offset** → khớp vị trí cửa sổ.
- Các nút (Search, Attack, Preset, March) được tìm **giới hạn trong vùng cửa sổ game**.

> 💡 Nếu `GAME_PID` sai hoặc game chưa mở, bot thông báo `Không tìm thấy cửa sổ PID=...`
> rồi **tự động quay lại quét toàn màn hình** (fullscreen) để không bị treo.

### 9.4. Khi nào KHÔNG cần dùng PID

- Game chạy **fullscreen** → cửa sổ che kín màn hình, để `GAME_PID = 0`.
- Bạn chỉ có **1 cửa sổ game** duy nhất ở đúng vị trí cố định → không cần PID.

---

## 🏁 TÓM TẮT NHANH ĐỂ CHẠY ĐƯỢC

Làm đúng thứ tự này:

1. **Cài uv + dependencies** (xem README.md)
2. **Tạo thư mục `templates\`** (bot tự tạo, hoặc tự tạo)
3. **Chụp 11 ảnh Step1-Step11** theo luồng săn boss bằng Snipping Tool (xem bảng mục 3)
4. **Dán tọa độ boss** vào `COORDINATES_LIST` trong `config.py`
5. **Chỉnh `MARCH_TIME_REGION`** cho đúng vùng thời gian
6. **(Tùy chọn)** Đặt `GAME_PID` nếu game chạy window mode
7. **Chạy**: `uv run python evony_bot.py`
8. **Đọc log** để tinh chỉnh ảnh/confidence cho chính xác

Chúc bạn săn boss thành công! 🎮🐉

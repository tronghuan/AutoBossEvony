"""
config.py
=========
Cấu hình cho tool CHÀO MỸ NHÂN (chao_my_nhan.py) - chạy cho MỌI cửa sổ evony.exe đang mở.

Mỗi lượt:
  1. Lần lượt từng game: thấy tiêu đề "Mỹ Nhân" (đúng màn hình) -> icon Chào đang
     sẵn sàng thì nhấn cho tới khi nó chuyển sang đếm ngược.
  2. Chào xong hết các game -> quay lại game đầu tiên (rồi các game kế tiếp đã chào
     ở lượt này): nhấn vào click-location cho tới khi icon đếm ngược hiện trở lại.
  3. Cứ CHECK_INTERVAL giây kiểm tra lại: icon đếm ngược đã thành icon Chào -> làm lại.
Game nào thấy "Chào 10/10" (hoan-thanh.png) thì xong, hết game thì tool dừng.
Bất kỳ lúc nào thấy popup (Screenshot_4..7) -> nhấn "Xác nhận" (Screenshot_2) rồi làm tiếp.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(BASE_DIR)

GAME_PROCESS_NAME = "evony.exe"

# =======================================================
# ẢNH MẪU (TEMPLATE) - bạn tự chụp, đặt trong thư mục greet/ của project
# =======================================================
TEMPLATES_DIR = os.path.join(PROJECT_DIR, "greet")

# Mỗi ảnh mẫu: name (tên trong log), templates (thử lần lượt, file nào có thì dùng),
# confidence (độ khớp tối thiểu 0..1). So khớp theo ẢNH MÀU.
# rows (tùy chọn): chỉ dùng bấy nhiêu hàng pixel phía trên của ảnh mẫu.
# downscale (tùy chọn): thu nhỏ ảnh chụp + ảnh mẫu theo tỉ lệ này khi so (nhanh hơn ~4 lần ở 0.5).
# slot (tùy chọn): các ảnh mẫu cùng slot nằm cùng 1 chỗ trên màn hình (3 trạng thái icon Chào).
#
# So khớp ảnh màu trên cả cửa sổ 2560px mất ~1.5-2s/ảnh -> tìm thấy ảnh nào thì nhớ vị trí,
# lần sau chỉ tìm quanh đó; chưa biết vị trí thì chỉ tìm trong khung Mỹ Nhân
# (rộng PANEL_HALF_WIDTH mỗi bên tiêu đề "Mỹ Nhân").
PANEL_HALF_WIDTH = 560
NEAR_MARGIN = 60

# Tiêu đề "Mỹ Nhân": thấy = game đang ở đúng màn hình. Lần đầu thấy ở mỗi cửa sổ thì
# thử nhiều tỉ lệ (SCALES) - cửa sổ to nhỏ khác nhau - các ảnh sau dùng luôn tỉ lệ đó.
TITLE = {"name": 'Tiêu đề "Mỹ Nhân"', "templates": ["my-nhan-title.png"], "confidence": 0.85}

# Icon Chào có 3 trạng thái, chọn trạng thái có ảnh mẫu khớp nhất:
#   sẵn sàng (cốc vàng)  /  đếm ngược (cốc xám + ổ khóa)  /  hoàn thành "Chào10/10" (cốc bạc).
# Đo trên game thật: greet.png khớp 0.98 với icon hoàn thành, hoan-thanh.png khớp
# 0.80 với icon đang sẵn sàng -> không dùng 1 ảnh riêng lẻ được, phải so cả 3.
GREET_READY = {"name": "Icon Chào (sẵn sàng)", "templates": ["greet.png"], "confidence": 0.85,
               "slot": "greet_icon"}
# Ảnh đếm ngược có chữ "Greet7/10" + giờ đếm ngược (thay đổi liên tục, và game đang để
# tiếng Việt "Chào") -> chỉ so phần icon phía trên (cốc + ổ khóa).
# Chụp lại ảnh mới thì đặt tên greet-countdown.png, tool tự dùng ảnh đó trước.
GREET_COUNTDOWN = {"name": "Icon Chào (đếm ngược)",
                   "templates": ["greet-countdown.png", "greet7-coutdown.png"],
                   "confidence": 0.85, "rows": 80,    # icon sẵn sàng khớp ~0.78 với ảnh này
                   "slot": "greet_icon"}
GREET_DONE = {"name": "Chào 10/10 (hoàn thành)", "templates": ["hoan-thanh.png"],
              "confidence": 0.90, "slot": "greet_icon"}

# Chỗ nhấn sau khi chào xong hết các game.
CLICK_LOCATION = {"name": "click-location", "templates": ["click-location.png"],
                  "confidence": 0.85}

# Popup (lên cấp Độ Dễ Mến...): thấy 1 trong các ảnh này -> nhấn CONFIRM_BUTTON.
# Đo ở downscale 0.5: có popup (Screenshot_3) khớp 0.87-1.00, không có popup <= 0.36.
POPUPS = [
    {"name": '"Độ Dễ Mến đã được nâng cấp!"', "templates": ["Screenshot_4.png"],
     "confidence": 0.75, "downscale": 0.5},
    {"name": '"Ngài có thể nhận"', "templates": ["Screenshot_5.png"],
     "confidence": 0.75, "downscale": 0.5},
    {"name": '"-> Cấp"', "templates": ["Screenshot_6.png"], "confidence": 0.75, "downscale": 0.5},
    {"name": "Ảnh Mỹ Nhân trong popup", "templates": ["Screenshot_7.png"],
     "confidence": 0.75, "downscale": 0.5},
]
# Screenshot_2 chụp từ hộp thoại "Ngài có chắc...tương tác" (Screenshot_1); nút "Xác nhận"
# của popup lên cấp (Screenshot_3) có viền khác -> chỉ khớp 0.77. Chỉ tìm nút này khi đã
# thấy popup nên để 0.70 (không có popup thì chỉ khớp ~0.29).
CONFIRM_BUTTON = {"name": 'Nút "Xác nhận"', "templates": ["Screenshot_2.png"], "confidence": 0.70}

TEMPLATE_SCALE = 1.0
SCALES = [1.0] + [s / 100 for s in range(60, 155, 5) if s != 100]

# =======================================================
# THỜI GIAN / GIỚI HẠN
# =======================================================
CHECK_INTERVAL = 10           # giây giữa 2 lượt kiểm tra (đổi bằng --interval)
STEP_TIMEOUT = 60             # bước chào tối đa bấy nhiêu giây
MAX_GREET_CLICKS = 5          # nhấn icon Chào tối đa bấy nhiêu lần mà icon vẫn sẵn sàng
# Nhấn icon Chào -> game mở hội thoại Mỹ Nhân - Đế Vương (icon Chào bị ẩn), phải nhấn
# click-location vài lần cho hội thoại chạy hết thì màn hình Mỹ Nhân (icon đếm ngược) mới hiện lại.
GREET_SETTLE = 1.5            # chờ thêm sau khi nhấn icon Chào (hội thoại mở hẳn) rồi mới xem lại
TALK_TIMEOUT = 120            # bước nhấn click-location tối đa bấy nhiêu giây
MAX_LOCATION_CLICKS = 30      # nhấn click-location tối đa bấy nhiêu lần mỗi hội thoại
MAX_POPUP_CLICKS = 5          # nhấn "Xác nhận" liên tiếp tối đa bấy nhiêu lần mỗi lần dọn popup
SWITCH_DELAY = 0.8            # chờ sau khi đưa cửa sổ game lên trước
UI_CLICK_DELAY = 1.5          # chờ UI sau mỗi click

# =======================================================
# DỪNG / LOG
# =======================================================
HOTKEY_NAME = "F4"            # nhấn bất kỳ lúc nào để dừng tool
ENABLE_FAILSAFE = True        # kéo chuột vào góc màn hình CHÍNH cũng dừng tool
LOG_DIR = os.path.join(BASE_DIR, "logs")          # log + ảnh chụp khi lỗi

"""
config.py
=========
Cấu hình cho bot SOLO GOBLIN (Evony).

Luồng săn 1 boss:
  Step1 (vùng tọa độ) -> Step2 (popup) -> Step3/4 (nhập X/Y) -> Step5 (Tiến hành)
  -> Goblin.png (tìm boss) -> Step7 (Tấn công trên menu) -> Step8 (Tấn công solo)
  -> Step11 (Hành quân) -> Step12 (xác nhận, nếu có) -> Step13 (về bản đồ)
"""

import os

# =======================================================
# CỬA SỔ GAME
# =======================================================
# Bot tự tìm cửa sổ game theo tên tiến trình (không cần PID).
# Game đặt ở màn hình nào cũng được (laptop / màn hình rời), nhưng KHÔNG được
# thu nhỏ hay để cửa sổ khác che lên trong lúc bot chạy.
GAME_PROCESS_NAME = "evony.exe"

# =======================================================
# ẢNH MẪU (TEMPLATE)
# =======================================================
TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")

# Tỉ lệ phóng ảnh mẫu khi so khớp. 1.0 = dùng đúng kích thước đã chụp.
# Nếu chụp ảnh mẫu ở màn hình khác (khác độ phân giải / scale) thì chạy
# `uv run python evony_bot.py --check` để xem tỉ lệ gợi ý rồi sửa ở đây.
TEMPLATE_SCALE = 1.0

COORD_BAR = os.path.join(TEMPLATES_DIR, "Step1.png")             # Kính lúp + "X:" cạnh thanh tọa độ
COORD_POPUP = os.path.join(TEMPLATES_DIR, "Step2.png")           # Popup nhập tọa độ
# Ô X / Y: số trong ô đổi liên tục nên bot KHÔNG tìm Step3/4 trên màn hình, mà
# tìm vị trí của chúng BÊN TRONG ảnh Step2 rồi click theo vị trí đó trong popup.
# -> Step3/Step4 phải được cắt từ cùng ảnh chụp với Step2.
COORD_FIELD_X = os.path.join(TEMPLATES_DIR, "Step3.png")         # Ô X
COORD_FIELD_Y = os.path.join(TEMPLATES_DIR, "Step4.png")         # Ô Y
SEARCH_CONFIRM = os.path.join(TEMPLATES_DIR, "Step5.png")        # Nút "Tiến hành"
BOSS_TEMPLATES = [                                               # Ảnh boss cần đánh
    os.path.join(TEMPLATES_DIR, "Goblin.png"),
]
BOSS_ACTION_MENU = os.path.join(TEMPLATES_DIR, "Step7.png")      # Nút Tấn công trên menu boss
SOLO_ATTACK_BUTTON = os.path.join(TEMPLATES_DIR, "Step8.png")    # Nút Tấn công (solo)
MARCH_BUTTON = os.path.join(TEMPLATES_DIR, "Step11.png")         # Nút "Hành quân"
MARCH_CONFIRM = os.path.join(TEMPLATES_DIR, "Step12.png")        # Popup xác nhận (chỉ khi boss mạnh)
AFTER_CONFIRM_BUTTON = os.path.join(TEMPLATES_DIR, "Step13.png") # Nút về bản đồ chính
CLOCK_ICON_TEMPLATE = os.path.join(TEMPLATES_DIR, "hq4.png")     # Icon đồng hồ trên nút Hành quân

# Ngưỡng độ khớp ảnh (0.0 - 1.0)
IMAGE_CONFIDENCE = 0.85
BOSS_CONFIDENCE = 0.55        # boss có animation nên để thấp hơn
AFTER_CONFIRM_CONFIDENCE = 0.75
# Step1 chứa số tọa độ (đổi liên tục khi bản đồ di chuyển) nên độ khớp thấp hơn
# bình thường: đo được ~0.68 khi số khác hẳn, chỗ sai giống nhất ~0.40.
COORD_BAR_CONFIDENCE = 0.55
COORD_BAR_CLICK_OFFSET = (0, 0)    # click lệch (dx, dy) so với tâm ảnh Step1

# Nếu không thấy boss: click vào tâm CENTER_REGION + BOSS_OFFSET
# (CENTER_REGION tính theo vùng client cửa sổ game: x, y, w, h)
CENTER_REGION = (250, 100, 800, 500)
BOSS_OFFSET = (0, -40)

# =======================================================
# HỌC VỊ TRÍ NÚT ĐỂ CLICK NHANH
# =======================================================
# Các nút cố định trong LEARN_STEPS: lần đầu tìm bằng ảnh và ghi lại vị trí
# (learned_positions.json). Đủ LEARN_CONFIRM_COUNT lần liên tiếp cùng vị trí ->
# từ lần sau click thẳng theo tọa độ (không chụp màn hình). Cứ LEARN_RECHECK_EVERY
# lần lại kiểm tra bằng ảnh 1 lần; lệch vị trí / không thấy -> học lại.
# Đổi kích thước cửa sổ game -> tự học lại. Xóa learned_positions.json để học lại từ đầu.
LEARN_POSITIONS = True
LEARN_STEPS = ["Step1", "Step2", "Step5", "Step8", "Step11", "Step13"]
LEARN_CONFIRM_COUNT = 5
LEARN_RECHECK_EVERY = 20
LEARNED_CLICK_DELAY = 0.3     # chờ UI trước khi click theo tọa độ đã học

# =======================================================
# THỜI GIAN (giây)
# =======================================================
UI_CLICK_DELAY = 0.8          # chờ UI sau mỗi click
MAP_LOAD_DELAY = 3            # chờ bản đồ bay tới tọa độ
AFTER_CONFIRM_DELAY = 3       # chờ trước khi nhấn Step13
BATTLE_DURATION = 8           # thời gian đánh boss ước tính
MARCH_WAIT_BUFFER = 5         # cộng thêm cho chắc khi tính giờ quân về

# =======================================================
# ĐI NHIỀU ĐẠO QUÂN CÙNG LÚC
# =======================================================
# Bot tính giờ về của từng đạo (2 x thời gian hành quân + đánh + buffer);
# còn đạo rảnh thì đi boss tiếp, hết thì chờ đạo về sớm nhất.
MAX_MARCHES = 6
# Không đọc được thời gian hành quân -> giả định 1 lượt đi + về mất bao lâu
MARCH_DEFAULT_ROUNDTRIP = 300
# Trước mỗi boss bot xem bảng "Hành quân" (góc trên-trái màn hình game):
#   - đọc bộ đếm "Hành quân x/6" bằng OCR
#   - đếm icon cuối mỗi dòng: ▶▶ (đang trở về) và « (đang huy động)
# Lấy số lớn hơn làm số đạo đang đi; dưới tối đa -> đi tiếp, đủ -> chờ.
# Không đọc được cả hai -> dùng ước lượng thời gian ở trên.
MARCH_ICON_TEMPLATES = [
    os.path.join(TEMPLATES_DIR, "march_return.png"),   # icon ▶▶
    os.path.join(TEMPLATES_DIR, "march_recall.png"),   # icon «
]
MARCH_ICON_CONFIDENCE = 0.85
MARCH_CHECK_INTERVAL = 5      # đủ đường -> chờ bao lâu rồi xem lại bảng

# =======================================================
# DANH SÁCH TỌA ĐỘ BOSS - TỰ ĐỘNG LẤY TỪ evonai.app
# =======================================================
# Hết danh sách -> bot đọc lại tab https://evonai.app/dashboard trong Chrome
# (Chrome mở với --remote-debugging-port=CHROME_DEBUG_PORT), bỏ các tọa độ vừa
# săn, ghi danh sách mới vào COORDINATES_LIST rồi săn tiếp.
# Danh sách rỗng lúc khởi động -> bot lấy danh sách ngay từ đầu.
COORDINATES_LIST = [
    (931, 782),
    (161, 452),
    (657, 1075),
    (99, 265),
    (1069, 159),
    (11, 886),
]

AUTO_REFRESH_BOSSES = True
# Tọa độ đã bay tới (đánh xong hoặc boss không còn) được lưu vào
# hunted_history.json và bỏ qua trong bấy nhiêu phút - kể cả khi dừng bot rồi
# chạy lại. Xóa file hunted_history.json để quên hết.
HUNTED_MEMORY_MINUTES = 60
CHROME_DEBUG_PORT = 9222
REFRESH_RETRY_SECONDS = 60    # không có boss mới -> chờ rồi thử lại

# =======================================================
# DỪNG BOT
# =======================================================
# Sau khi chạy lệnh, bot CHỜ: chuyển sang game rồi nhấn phím này -> bíp -> bắt đầu.
# Nhấn lần nữa (ở bất kỳ cửa sổ nào) -> bíp -> dừng bot ngay.
HOTKEY_NAME = "F4"
ENABLE_FAILSAFE = True        # kéo chuột vào góc màn hình CHÍNH cũng dừng bot

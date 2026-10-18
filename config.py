"""
config.py
=========
Cấu hình trung tâm cho Evony Auto Bot.

📌 QUAN TRỌNG:
1. Bạn PHẢI sửa các đường dẫn ảnh template trong TEMPLATES_DIR.
2. Bạn PHẢI chỉnh lại các vùng (region) cho khớp với độ phân giải màn hình.
3. Bạn nên dán danh sách tọa độ boss vào COORDINATES_LIST.
"""

import os

# =======================================================
# ĐƯỜNG DẪN THƯ MỤC TEMPLATE (ẢNH MẪU)
# =======================================================
# 📌 THAY ĐỔI TẠI ĐÂY: Trỏ tới thư mục chứa ảnh template của bạn
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

# Tạo thư mục templates nếu chưa tồn tại
os.makedirs(TEMPLATES_DIR, exist_ok=True)


# =======================================================
# ĐƯỜNG DẪN ẢNH TEMPLATE THEO LUỒNG SĂN BOSS 11 BƯỚC
# =======================================================
# 📌 THAY ĐỔI TẠI ĐÂY: Tên file ảnh template của bạn.
# Các ảnh trong thư mục templates được map theo đúng luồng săn boss đã xác nhận.

# BƯỚC 1: Vùng hiển thị tọa độ (X/Y) trên World Map - nhấn vào -> mở popup
COORD_BAR = os.path.join(TEMPLATES_DIR, "Step1.png")

# BƯỚC 2: Popup nhập tọa độ (xuất hiện sau khi nhấn vùng tọa độ)
COORD_POPUP = os.path.join(TEMPLATES_DIR, "Step2.png")

# BƯỚC 3: Ô giá trị X đang được chọn (select-all) - để biết vị trí ô X
COORD_FIELD_X = os.path.join(TEMPLATES_DIR, "Step3.png")

# BƯỚC 4: Ô giá trị Y đang được chọn (select-all) - để biết vị trí ô Y
COORD_FIELD_Y = os.path.join(TEMPLATES_DIR, "Step4.png")

# BƯỚC 5: Nút "Tiến hành" (xác nhận tìm kiếm tọa độ)
SEARCH_CONFIRM = os.path.join(TEMPLATES_DIR, "Step5.png")

# BƯỚC 6: Hình quái vật cần kiểm tra (xác nhận boss tồn tại)
BOSS_TEMPLATE = os.path.join(TEMPLATES_DIR, "JuniorCerberus.png")

# BƯỚC 6 (nhiều loại boss): Danh sách ảnh CÁC LOẠI yêu quái/boss cần nhận diện.
# Bot sẽ TẤN CÔNG nếu BẤT KỲ 1 trong các ảnh dưới đây KHỚP trên màn hình.
# Mục đích: săn nhiều loại yêu quái cùng lúc (mỗi loại 1 ảnh template).
# 📌 THAY ĐỔI TẠI ĐÂY: Thêm/đổi đường dẫn ảnh của từng loại boss.
# Ví dụ thêm:
#   os.path.join(TEMPLATES_DIR, "boss_cerberus.png"),
#   os.path.join(TEMPLATES_DIR, "boss_dragon.png"),
# Đường dẫn đầu tiên GHI ĐÈ lên BOSS_TEMPLATE ở trên nếu trùng.
BOSS_TEMPLATES = [
    os.path.join(TEMPLATES_DIR, "JuniorCerberus.png"),
    os.path.join(TEMPLATES_DIR, "JuniorKnightBayard.png"),
]
# Ngưỡng tin cậy riêng cho việc tìm boss (như BOSS_CONFIDENCE). Giữ None để
# dùng chung BOSS_CONFIDENCE bên dưới cho mọi ảnh trong BOSS_TEMPLATES.
BOSS_TEMPLATES_CONFIDENCE = None

# BƯỚC 7: Menu hành động quanh boss (click boss -> menu radial -> nút Tấn công)
BOSS_ACTION_MENU = os.path.join(TEMPLATES_DIR, "Step7.png")

# BƯỚC 8: Cửa sổ chi tiết boss - chọn "Tấn công" (Solo, không phải Rally)
SOLO_ATTACK_BUTTON = os.path.join(TEMPLATES_DIR, "Step8.png")

# BƯỚC 9: Màn hình "Hành quân" (màn hình chỉ định tướng & quân)
MARCH_SCREEN = os.path.join(TEMPLATES_DIR, "Step9.png")

# BƯỚC 10: Thẻ Preset I (chọn đội hình đã lưu)
PRESET_SELECT = os.path.join(TEMPLATES_DIR, "Step10.png")

# =======================================================
# ĐI NHIỀU ĐẠO QUÂN CÙNG LÚC (MULTI-MARCH)
# =======================================================
# Số đạo quân tối đa đi cùng lúc (theo số slot hành quân trong game).
MAX_MARCHES = 6
# Ảnh thẻ preset dùng cho TỪNG đạo quân - mỗi preset PHẢI có tướng KHÁC NHAU
# (tướng đang đi đánh thì không xuất quân lại được).
# 📌 Chụp icon thẻ Preset II..VI trong màn hình Hành quân (giống Step10.png
# là thẻ "I") và lưu đúng tên bên dưới. File nào chưa có sẽ được bỏ qua.
# Số đạo đi cùng lúc thực tế = min(MAX_MARCHES, số ảnh preset tồn tại).
# Chỉ có 1 preset -> bot chạy kiểu cũ (chờ quân về rồi mới đánh boss tiếp).
PRESET_TEMPLATES = [
    PRESET_SELECT,                                  # Preset I
    os.path.join(TEMPLATES_DIR, "Preset2.png"),     # Preset II
    os.path.join(TEMPLATES_DIR, "Preset3.png"),     # Preset III
    os.path.join(TEMPLATES_DIR, "Preset4.png"),     # Preset IV
    os.path.join(TEMPLATES_DIR, "Preset5.png"),     # Preset V
    os.path.join(TEMPLATES_DIR, "Preset6.png"),     # Preset VI
]
# Không đọc được thời gian hành quân -> giả định 1 lượt đi + về mất bao lâu (giây)
MARCH_DEFAULT_ROUNDTRIP = 300
# Không chọn được preset (vd tướng còn bận) -> tạm bỏ qua preset đó bao lâu (giây)
PRESET_FAIL_COOLDOWN = 60

# BƯỚC 11: Nút "Hành quân" (xuất quân cuối cùng)
MARCH_BUTTON = os.path.join(TEMPLATES_DIR, "Step11.png")

# BƯỚC 12: Nút xác nhận cuối sau khi xuất quân (vd nút "OK" trên popup)
# Sau khi bấm Hành quân (Step11), game hiện popup xác nhận -> cần nhấn nút này
MARCH_CONFIRM = os.path.join(TEMPLATES_DIR, "Step12.png")

# BƯỚC 13: (mới) Nút/ảnh xử lý TIẾP THEO sau khi hoàn tất bước 12.
# Sau khi xong bước 12, chờ AFTER_CONFIRM_DELAY (3s) rồi tìm ảnh Step13.png
# và CLICK vào nó.
AFTER_CONFIRM_BUTTON = os.path.join(TEMPLATES_DIR, "Step13.png")
# Thời gian chờ (giây) sau bước 12 trước khi tìm & click ảnh Step13
AFTER_CONFIRM_DELAY = 3

# =======================================================
# ICON ĐỒNG HỒ (đọc thời gian hành quân bằng RapidOCR)
# =======================================================
# Template icon đồng hồ nhỏ (27x21) nằm ngay bên trái con số thời gian trên
# nút "Hành quân". Dùng để template-matching tìm vị trí nút, rồi đọc con số
# thời gian bên phải bằng RapidOCR (offline, onnxruntime).
CLOCK_ICON_TEMPLATE = os.path.join(TEMPLATES_DIR, "hq4.png")

# BƯỚC 14: Ảnh "thanh trạng thái hành quân" - dùng để CHỜ QUÂN VỀ thay cho OCR.
# Logic: trong khi quân đang hành quân/đánh boss, màn hình còn hiện thanh trạng
# thái hành quân. Bot mỗi MARCH_CHECK_INTERVAL giây chụp màn hình và check xem
# ảnh Step14 có còn khớp hay không:
#   - CÒN khớp  -> quân vẫn đang hành quân -> chờ tiếp.
#   - KHÔNG khớp -> thanh đã mất -> quân đã về -> chuyển boss mới.
MARCH_LINE_TEMPLATE = os.path.join(TEMPLATES_DIR, "Step14.png")
# Tần suất check lại (giây) khi chờ quân về - đổi 60s -> 5s cho phản hồi nhanh.
MARCH_CHECK_INTERVAL = 5
# Buffer cộng thêm khi chờ đủ 2 chiều đi + về (giây), cho chắc chắn
MARCH_WAIT_BUFFER = 5
# Ngưỡng độ tin cậy khi check ảnh đường hành quân (template matching)
MARCH_LINE_CONFIDENCE = 0.75
# Thời gian chờ TỐI ĐA (giây) cho tới khi coi quân đã về, phòng hờ template
# Step13 không bao giờ khớp (tránh kẹt vô hạn). Mặc định 15 phút.
MARCH_MAX_WAIT = 900


# =======================================================
# VỊ TRÍ CLICK TƯƠNG ĐỐI TRONG POPUP TỌA ĐỘ
# =======================================================
# 📌 THAY ĐỔI TẠI ĐÂY nếu click vào ô X/Y không đúng.
# Tọa độ tính TƯƠNG ĐỐI so với góc trên-trái của popup tọa độ (COORD_POPUP).
# Sau khi tìm thấy popup tại (px, py), bot sẽ:
#   - click ô X   tại (px + REL_COORD_OFFSET_X, py + REL_COORD_ROW)
#   - click ô Y   tại (px + REL_COORD_OFFSET_Y, py + REL_COORD_ROW)
REL_COORD_OFFSET_X = 70      # Lệch ngang để tới ô nhập X (từ mép trái popup)
REL_COORD_OFFSET_Y = 150     # Lệch ngang để tới ô nhập Y (từ mép trái popup)
REL_COORD_ROW = 130          # Lệch dọc từ đỉnh popup để tới hàng X/Y


# =======================================================
# DANH SÁCH TỌA ĐỘ BOSS (X, Y) - LẶP LẠI
# =======================================================
# 📌 THAY ĐỔI TẠI ĐÂY: Dán danh sách tọa độ boss của bạn vào đây.
# Bot chạy tuần tự từ trên xuống. Mỗi tuple = (tọa độ X, tọa độ Y).
# Có thể dùng parse_coords.py để tự chuyển text bảng boss -> danh sách này.
COORDINATES_LIST = [
    (612, 666),
    (562, 701),
    (643, 557),
    (743, 529),
    (803, 541),
    (521, 785),
    (529, 550),
    (487, 607),
    (635, 469),
    (468, 640),
    (542, 511),
    (895, 631),
    (886, 599),
    (818, 503),
    (568, 486),
    (624, 457),
    (665, 446),
    (515, 877),
    (839, 478),
    (878, 487),
    (807, 411),
    (877, 452),
    (985, 650),
    (653, 365),
    (395, 829),
    (689, 353),
    (991, 785),
    (418, 895),
    (930, 448),
    (338, 731),
    (925, 434),
    (633, 328),
    (431, 935),
    (695, 311),
    (781, 325),
    (457, 982),
    (358, 481),
    (838, 335),
    (314, 805),
]

# Tự động lấy danh sách boss MỚI khi săn hết COORDINATES_LIST:
#   bot đọc lại tab https://evonai.app/dashboard trong Chrome (qua cổng
#   remote debugging), bỏ các tọa độ vừa săn, ghi danh sách mới vào
#   COORDINATES_LIST ở trên rồi săn tiếp - chạy liên tục không cần tắt bot.
# Chrome phải mở với --remote-debugging-port=CHROME_DEBUG_PORT (xem fetch_bosses_chrome.py)
AUTO_REFRESH_BOSSES = True
CHROME_DEBUG_PORT = 9222
# Tải lại (F5) trang dashboard trước khi đọc để có dữ liệu mới nhất
REFRESH_RELOAD_PAGE = True
# Nếu không có boss mới / không đọc được Chrome -> chờ bao nhiêu giây rồi thử lại
REFRESH_RETRY_SECONDS = 60


# =======================================================
# CÀI ĐẶT OCR & THỜI GIAN
# =======================================================
# 📌 THAY ĐỔI TẠI ĐÂY: Vùng hiển thị thời gian hành quân trên màn hình
# Format: (x, y, width, height) - tính từ góc trái trên màn hình
MARCH_TIME_REGION = (500, 300, 200, 60)

# Thời gian an toàn (buffer) cộng thêm khi tính thời gian chờ (giây)
BUFFER_SECONDS = 5
# Thời gian đánh boss ước tính (giây), theo spec ~5-10s
BATTLE_DURATION = 8
# Thời gian chờ để UI load sau mỗi thao tác (giây)
UI_CLICK_DELAY = 0.8
# Thời gian chờ bản đồ load sau khi tìm kiếm tọa độ (giây)
MAP_LOAD_DELAY = 3

# Ngưỡng độ tin cậy cho template matching (0.0 - 1.0)
IMAGE_CONFIDENCE = 0.85
# Confidence riêng cho việc tìm BOSS (Step6). Boss có animation đổi vị trí/nhấp
# nháy nên thường khó match 100%. Đặt thấp hơn IMAGE_CONFIDENCE để dễ tìm thấy.
BOSS_CONFIDENCE = 0.55
# Độ lệch vị trí boss so với TRUNG TÂM màn hình game (pixel).
# Sau khi bay tới tọa độ, boss thường nằm HƠI TRÊN trung tâm bản đồ.
# dx > 0 -> boss lệch phải, dx < 0 -> lệch trái.
# dy > 0 -> boss lệch xuống dưới, dy < 0 -> lệch lên trên.
# 📌 CHỈNH TẠI ĐÂY cho vừa với màn hình của bạn (giá trị này cần tinh chỉnh thực tế)
BOSS_OFFSET = (0, -40)
# Ngưỡng độ tin cậy cho OCR (độ chính xác từ tesseract)
OCR_CONFIDENCE_THRESHOLD = 60

# Cấu hình Tesseract (nếu không ở đúng PATH hệ thống)
# 📌 THAY ĐỔI TẠI ĐÂY nếu tesseract không nằm trong PATH
# TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


# =======================================================
# CÀI ĐẶT AN TOÀN
# =======================================================
# Bật chế độ FAILSAFE của pyautogui:
# Di chuột ra góc trên-trái màn hình để ngắt bot khẩn cấp
ENABLE_FAILSAFE = True


# =======================================================
# XÁC ĐỊNH CỬA SỔ GAME BẰNG PID (Process ID)
# =======================================================
# 📌 THAY ĐỔI TẠI ĐÂY: Nhập PID của tiến trình game Evony.
#
#   GAME_PID = 0   -> Bot quét TOÀN MÀN HÌNH (dùng khi game chạy fullscreen)
#   GAME_PID = xxx -> Bot tự tìm cửa sổ có đúng PID này, giới hạn & căn chỉnh
#                     mọi thao tác theo đúng vị trí cửa sổ đó (chính xác window
#                     mode, dù cửa sổ game nằm ở đâu trên màn hình).
#
# Cách lấy PID:
#   1. Mở Task Manager (Ctrl+Shift+Esc) -> tab "Details"/"Chi tiết"
#   2. Tìm tiến trình game (vd "Evony", "Game.exe", ...)
#   3. Đọc cột "PID"
GAME_PID = 2832


# =======================================================
# VÙNG TÂM MÀN HÌNH (để xác nhận boss hiển thị)
# =======================================================
# 📌 THAY ĐỔI TẠI ĐÂY: Vùng trung tâm màn hình nơi boss xuất hiện.
# (tọa độ này tính theo CỬA SỔ GAME nếu bật GAME_PID, hoặc theo TOÀN MÀN HÌNH
# nếu GAME_PID = 0)
CENTER_REGION = (250, 100, 800, 500)

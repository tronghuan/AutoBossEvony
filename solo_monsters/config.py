"""
config.py
=========
Cấu hình cho bot SOLO MONSTERS (Evony): nhiều tài khoản, mỗi đạo quân đánh 1
tập boss riêng (chọn trong UI bot_ui.py), gợi ý tọa độ nhảy thành cho từng tài khoản.

Luồng săn 1 boss:
  Step1 (vùng tọa độ) -> Step2 (popup) -> Step3/4 (nhập X/Y) -> Step5 (Tiến hành)
  -> ảnh boss (tìm boss) -> Step7 (Tấn công trên menu) -> Step8 (Tấn công solo)
  -> MarchN (chọn đạo quân) -> Step11 (Hành quân) -> Step12 (xác nhận, nếu có)
  -> Step13 (về bản đồ)
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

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
BOSS_ACTION_MENU = os.path.join(TEMPLATES_DIR, "Step7.png")      # Nút Tấn công trên menu boss
SOLO_ATTACK_BUTTON = os.path.join(TEMPLATES_DIR, "Step8.png")    # Nút Tấn công (solo)
MARCH_BUTTON = os.path.join(TEMPLATES_DIR, "Step11.png")         # Nút "Hành quân"
MARCH_CONFIRM = os.path.join(TEMPLATES_DIR, "Step12.png")        # Popup xác nhận (chỉ khi boss mạnh)
AFTER_CONFIRM_BUTTON = os.path.join(TEMPLATES_DIR, "Step13.png") # Nút về bản đồ chính
# (Tùy chọn) nút Quay lại / Đóng của màn hình Hành quân. 1 bước lỗi giữa chừng ->
# bot bấm nút này (nếu có file), rồi Esc, rồi M, rồi Step13 để về bản đồ trước khi làm lại.
BACK_BUTTON = os.path.join(TEMPLATES_DIR, "Back.png")

# ĐƯA ZOOM BẢN ĐỒ VỀ MẶC ĐỊNH (lỡ lăn chuột làm mỗi cửa sổ zoom 1 kiểu):
# vào thành rồi ra lại bản đồ bằng phím M. Trong thành có popup thì phím M không
# ăn -> bot nhấn Esc đóng popup rồi nhấn M lại.
CITY_TOGGLE_KEY = "m"
ZOOM_RESET_ON_START = True     # mỗi tài khoản đưa zoom về mặc định 1 lần khi bắt đầu chạy
CITY_TOGGLE_DELAY = 3.0        # chờ vào thành / ra bản đồ sau khi nhấn M
CLOCK_ICON_TEMPLATE = os.path.join(TEMPLATES_DIR, "hq4.png")     # Icon đồng hồ trên nút Hành quân

# Ngưỡng độ khớp ảnh (0.0 - 1.0)
IMAGE_CONFIDENCE = 0.85
BOSS_CONFIDENCE = 0.55        # boss có animation nên để thấp hơn
AFTER_CONFIRM_CONFIDENCE = 0.75
# Step1 chứa số tọa độ (đổi liên tục khi bản đồ di chuyển) nên độ khớp thấp hơn
# bình thường: đo được ~0.68 khi số khác hẳn, chỗ sai giống nhất ~0.40.
COORD_BAR_CONFIDENCE = 0.55
COORD_BAR_CLICK_OFFSET = (0, 0)    # click lệch (dx, dy) so với tâm ảnh Step1

# Bay tới tọa độ boss xong thì boss nằm giữa màn hình game -> bot click vào giữa
# cửa sổ game + BOSS_OFFSET (dx, dy) pixel. dy âm = cao hơn giữa màn hình.
BOSS_OFFSET = (0, -30)

# =======================================================
# HỌC VỊ TRÍ NÚT ĐỂ CLICK NHANH
# =======================================================
# Các nút cố định trong LEARN_STEPS: lần đầu tìm bằng ảnh và ghi lại vị trí
# (learned_positions.json). Đủ LEARN_CONFIRM_COUNT lần liên tiếp cùng vị trí ->
# từ lần sau click thẳng theo tọa độ (không chụp màn hình). Cứ LEARN_RECHECK_EVERY
# lần lại kiểm tra bằng ảnh 1 lần; lệch vị trí / không thấy -> học lại.
# Đổi kích thước cửa sổ game -> tự học lại. Xóa learned_positions.json để học lại từ đầu.
LEARN_POSITIONS = True
# Step8 (Tấn công solo) KHÔNG học: vị trí nút đổi theo loại boss (bảng thông tin boss
# mỗi loại 1 kiểu) -> luôn tìm bằng ảnh.
LEARN_STEPS = ["Step1", "Step2", "Step5", "Step11", "Step13"]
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
# Mỗi đạo quân (March1-4) được tính giờ về riêng: 2 x thời gian hành quân
# (đọc trên nút Hành quân) + đánh + buffer. Đạo của boss đang bận -> bot đánh
# boss khác có đạo rảnh, không có thì chờ.
MAX_MARCHES = 6
# Trước mỗi boss bot xem bảng "Hành quân" (góc trên-trái màn hình game):
#   - đọc bộ đếm "Hành quân x/6" bằng OCR
#   - đếm icon cuối mỗi dòng: ▶▶ (đang trở về) và « (đang huy động)
# Lấy số lớn hơn làm số đạo đang đi; dưới tối đa -> đi tiếp, đủ -> chờ.
# Bảng báo 0 đạo đang đi -> coi mọi đạo quân đã về (xóa giờ về ước lượng).
MARCH_ICON_TEMPLATES = [
    os.path.join(TEMPLATES_DIR, "march_return.png"),   # icon ▶▶
    os.path.join(TEMPLATES_DIR, "march_recall.png"),   # icon «
]
MARCH_ICON_CONFIDENCE = 0.85
MARCH_CHECK_INTERVAL = 5      # đủ đường -> chờ bao lâu rồi xem lại bảng

# =======================================================
# DANH SÁCH BOSS - TỰ ĐỘNG LẤY TỪ evonai.app
# =======================================================
# Bot đọc tab https://evonai.app/dashboard trong Chrome (Chrome mở với
# --remote-debugging-port=CHROME_DEBUG_PORT) rồi lưu vào boss_list.json kèm giờ lấy.
# Lúc khởi động: file cũ hơn BOSS_LIST_MAX_AGE_MINUTES (hoặc chưa có) -> lấy mới
# hoàn toàn. Đánh xong 1 cụm -> lấy danh sách mới rồi tính lại điểm nhảy.
BOSS_LIST_FILE = os.path.join(BASE_DIR, "boss_list.json")
BOSS_LIST_MAX_AGE_MINUTES = 120   # mặc định, chỉnh trong UI
# Đang chạy: cứ bấy nhiêu phút lấy danh sách mới 1 lần (boss mới xuất hiện được đánh
# ngay, không đợi hết cụm). Lúc bắt đầu chạy luôn lấy danh sách mới.
BOSS_LIST_REFRESH_MINUTES = 10
# Trang evonai.app chỉ liệt kê boss của các level đang BẬT trong bộ lọc. True -> bot
# tự bật đúng các loại/level mà đạo quân của các tài khoản đang chạy cần, tắt level khác.
DASHBOARD_FILTER_SYNC = True
# Tọa độ đã có tài khoản bay tới (đánh xong hoặc boss không còn) được lưu vào
# hunted_history.json, MỌI tài khoản bỏ qua trong bấy nhiêu phút - kể cả khi
# dừng bot rồi chạy lại. Xóa file hunted_history.json để quên hết.
HUNTED_MEMORY_MINUTES = 60        # mặc định, chỉnh trong UI
CHROME_DEBUG_PORT = 9222
REFRESH_RETRY_SECONDS = 60    # không có boss cần đánh / không đọc được Chrome -> chờ rồi thử lại

# =======================================================
# TÀI KHOẢN & BOSS CHO TỪNG ĐẠO QUÂN -> CẤU HÌNH TRONG UI
# =======================================================
# Chạy `uv run python bot_ui.py`: thêm tài khoản, chọn loại boss + level cho
# từng đạo quân (1-4). Lưu ở file dưới. Boss không đạo nào chọn -> KHÔNG đánh.
SETTINGS_FILE = os.path.join(BASE_DIR, "bot_settings.json")

# ẢNH NHÃN TÊN BOSS (vòng số level + tên tiếng Việt trên bản đồ, bạn tự chụp)
# để kiểm tra boss còn tồn tại. Khóa = (loại boss như trong UI, level).
# Loại "Boss": mỗi level là 1 boss riêng (Lv.14 Behemoth, Lv.15 Phoenix...).
# Bay tới tọa độ xong, bot tìm nhãn trong vùng BOSS_LABEL_AREA quanh giữa màn
# hình (khớp >= BOSS_LABEL_CONFIDENCE), rồi so riêng vòng số level (khớp >=
# BOSS_LEVEL_CONFIDENCE) để không nhầm nhãn cùng tên khác level.
# Không thấy -> boss không còn, bỏ qua. Thấy -> bấm vào boss (giữa màn hình): menu có
# nút Tấn công (Step7) -> đánh; bấm 4 lần không có -> boss không còn, bỏ qua.
BOSS_LABELS = {
    ("Bayard Knight", 1): "HiepSiCapThapBayar1.png",
    ("Bayard Knight", 2): "HiepSiCapCaoBayar2.png",
    ("Bayard Knight", 3): "HiepSiBayarHoanHao3.png",
    ("Bayard Knight", 4): "HiepSiBayarHuyenThoai4.png",
    ("Boss", 12): "Kamaitachi12.png",
    ("Boss", 13): "Fafnir3.png",          # vòng số trong ảnh là 13 (Fafnir = boss Lv.13)
    ("Boss", 14): "QuaiVatKhongLo14.png",
    ("Boss", 15): "PhuongHoang15.png",
    ("Cerberus", 1): "CerberusCapThap1.png",
    ("Cerberus", 2): "CerberusCapTrung2.png",
    ("Cerberus", 3): "CerberusCapCao3.png",
    ("Golem", 3): "NguoiDa3.png",
    ("Golem", 4): "NguoiDa4.png",
    ("Golem", 5): "NguoiDa5.png",
    ("Hydra", 1): "HydraCapThap1.png",
    ("Hydra", 2): "HydraCapTrung2.png",
    ("Hydra", 3): "HydraCapCao3.png",
    ("Golden Goblin", 7): "Goblin.png",
    # Nhãn trên bản đồ chỉ ghi "Pan" cho cả 3 loại -> dùng chung ảnh
    **{(cat, lv): f"Pan{lv}.png" for cat in ("Pan (Ground)", "Pan (Mounted)", "Pan (Ranged)")
       for lv in (2, 3, 4, 5)},
}
# Mỗi cửa sổ game có zoom bản đồ riêng -> nhãn to nhỏ khác nhau: bot dò tỉ lệ trong
# BOSS_LABEL_SCALES (làm mờ nhẹ khi so), nhớ tỉ lệ khớp của từng ảnh trên từng cửa sổ.
# 1 ảnh nhãn dùng được cho mọi tài khoản. Nên chụp ở cửa sổ zoom TO nhất (thu nhỏ
# ảnh chính xác hơn phóng to).
# KIỂM TRA BẰNG POPUP (boss_popup.py) - chính xác hơn nhãn trên bản đồ: bấm Tấn công
# (Step7) xong, popup hiện level + lực chiến + tọa độ của boss. Bot chỉ đánh khi:
#   tọa độ & level đúng boss trong danh sách, lực chiến khớp lần trước của loại+level
#   đó (boss_power.json - lực chiến mỗi loại boss không đổi) và <= lực chiến tối đa
#   của đạo (UI). Đạo đã chọn yếu hơn -> dùng đạo rảnh khác đủ mạnh. Không đọc được
#   lực chiến -> KHÔNG đánh (thử lại sau).
POPUP_CHECK = False               # TẠM TẮT (bạn chưa duyệt) - True để bật
POPUP_POWER_TOLERANCE = 0.03       # lực chiến lệch quá 3% so với lần trước -> boss khác
BOSS_POWER_FILE = os.path.join(BASE_DIR, "boss_power.json")
DEFAULT_MAX_POWER = "999M"         # lực chiến tối đa mặc định mỗi đạo (boss chữ B -> không đánh)
# Có popup rồi thì bỏ kiểm tra nhãn trên bản đồ (hay báo nhầm "không còn boss");
# True = vẫn kiểm tra nhãn trước khi bấm vào boss.
BOSS_LABEL_CHECK = True            # bật popup thì có thể đặt False

# Ngưỡng thấp (bạn chọn 0.6): thà bấm thử còn hơn bỏ sót boss - bước bấm vào boss
# mới là kiểm tra cuối: menu có nút Tấn công (Step7) thì đánh, không có thì bỏ qua.
# (Đo được: nhãn đúng 0.94-0.99 nhưng vòng số có lúc chỉ 0.73-0.76, vd HiepSiCapCaoBayar2.)
BOSS_LABEL_CONFIDENCE = 0.60
BOSS_LEVEL_CONFIDENCE = 0.60
# Ảnh level KHÁC cùng loại phải khớp vòng số hơn ít nhất bấy nhiêu mới coi boss là
# khác level (bỏ qua) - tránh bỏ nhầm khi 2 ảnh cắt to nhỏ khác nhau.
BOSS_LEVEL_RIVAL_MARGIN = 0.10
BOSS_LABEL_SCALES = (0.70, 1.30)   # zoom đo được giữa các cửa sổ: ~0.9-1.1
BOSS_LABEL_AREA = (700, 450)   # vùng tìm nhãn (rộng, cao) quanh giữa cửa sổ game

# Ảnh HÌNH boss (cách cũ, dùng khi không có ảnh nhãn): bot tìm "<tên boss>.png"
# rồi "<loại boss>.png" và click vào chỗ tìm thấy. Không có cả 2 loại ảnh ->
# bot không kiểm tra, click thẳng vào giữa màn hình.
BOSS_IMAGE_DIRS = [os.path.join(TEMPLATES_DIR, "bosses"), TEMPLATES_DIR]
BOSS_IMAGES = {                  # tên boss / loại boss -> tên file ảnh hình boss
    "Golden Goblin": "Goblin.png",
}

# Tên tiếng Việt -> tên trong game (chữ thường), dùng khi dán danh sách tiếng Việt
BOSS_ALIASES = {
    "yêu tinh vàng": "Golden Goblin",
}

# Nút chọn đạo quân trên màn hình Hành quân (cạnh nút Step11)
ARMY_TEMPLATES = {n: os.path.join(TEMPLATES_DIR, f"March{n}.png") for n in (1, 2, 3, 4)}
ARMY_CONFIDENCE = 0.85

# ĐẠO QUÂN ĐÃ VỀ CHƯA - ảnh riêng cho từng tài khoản (chọn thư mục trong UI):
#   templates/<thư mục tài khoản>/March<N>/Ready.png   ô tướng CÓ tướng (đạo đã về)
#   templates/<thư mục tài khoản>/March<N>/Waiting.png ô tướng trống "+" (tướng đang đi)
# Bấm MarchN xong: khớp Waiting mà KHÔNG khớp Ready -> đạo chưa về -> dừng, về bản
# đồ, ARMY_BUSY_RETRY_SECONDS sau mới dùng lại đạo đó (boss không bị ghi đã đánh).
# Còn lại (khớp Ready, hoặc không khớp ảnh nào) -> hành quân như thường.
ARMY_STATE_CONFIDENCE = 0.80
ARMY_STATE_DELAY = 1.0           # chờ ô tướng đổi hình sau khi bấm MarchN
ARMY_BUSY_RETRY_SECONDS = 60
# Không đọc được thời gian hành quân -> coi 1 lượt đi + đánh + về mất bao lâu
ARMY_DEFAULT_ROUNDTRIP = 300
ARMY_WAIT_CHECK = 15          # đạo quân cần dùng đang bận -> bao lâu xem lại 1 lần

# =======================================================
# PHÂN CỤM BOSS & GỢI Ý ĐIỂM NHẢY THÀNH
# =======================================================
# Boss mỗi tài khoản đánh được gom thành cụm (K-Means). Mỗi tài khoản chọn cụm
# có điểm cao nhất = số boss / (1 + số tài khoản khác đang ở cùng khu), nên các
# tài khoản tự tách ra nhiều cụm, chỉ dồn chung khi 1 cụm có rất nhiều boss.
# BẠN tự dịch chuyển thành: bot tạm dừng mọi tài khoản, đưa bản đồ tới tọa độ đó,
# kêu bíp, chờ bạn nhấn JUMP_DONE_HOTKEY (hoặc nút trong UI).
# 4 số dưới là giá trị MẶC ĐỊNH - chỉnh trong UI (tab Cài đặt).
PLAN_K = 4
JUMP_SKIP_DISTANCE = 50       # tâm cụm cách thành không quá bấy nhiêu ô -> không cần nhảy
MIN_JUMP_BOSSES = 3           # cụm ít boss hơn -> không hỏi nhảy, đánh từ chỗ thành đang ở
SHARE_RADIUS = 120            # tài khoản khác có tâm cụm trong bán kính này = cùng khu
JUMP_DONE_HOTKEY = "F5"
ACCOUNT_RETRY_SECONDS = 30    # không thấy cửa sổ game của tài khoản -> bao lâu tìm lại

# CHẾ ĐỘ KHÔNG NHẢY (tick trong tab Chạy bot): không phân cụm, không hỏi nhảy, đánh
# mọi boss hợp đạo quân từ chỗ thành đang ở. Có tọa độ thành -> boss gần trước;
# chưa nhập -> theo thứ tự danh sách.
# Thời gian hành quân 1 chiều (đọc ở nút Hành quân) > MAX_MARCH_SECONDS -> không
# xuất quân, về bản đồ, tài khoản đó bỏ qua boss (tài khoản khác vẫn đánh được).
# Áp dụng cả khi có nhảy. 0 = không giới hạn. Mặc định - chỉnh trong UI.
MAX_MARCH_SECONDS = 400
# Biết tọa độ thành: sau MARCH_RATE_MIN_SAMPLES lần đo, bot ước lượng giây/ô của từng
# đạo và bỏ luôn boss dự đoán > MAX_MARCH_SECONDS x MARCH_RATE_MARGIN mà không cần bấm vào.
MARCH_RATE_MIN_SAMPLES = 2
MARCH_RATE_MARGIN = 1.1

# =======================================================
# SOLO VIKING (viking.py, tab "Viking" trong UI)
# =======================================================
# Triệu hồi -> click Viking -> Tấn công -> Tấn công (thể lực) -> March1 -> Hành quân.
# Ảnh chụp theo từng màn hình: templates/Vikings/<thư mục màn hình>/ (vd DELL_DISPLAY), gồm
# các ảnh dưới + March1/Ready.png, Waiting.png. Chọn thư mục màn hình ở tab Viking.
VIKING_DIR = os.path.join(TEMPLATES_DIR, "Vikings")
VIKING_IMAGE_NAMES = ("TrieuHoi", "VikingMonster", "TanCong", "TanCongAction", "March1",
                      "HanhQuan", "Back")
VIKING_CONFIDENCE = 0.80
VIKING_MONSTER_CONFIDENCE = 0.70   # hình con Viking có thể động / lẫn nền bản đồ
VIKING_AFTER_SUMMON = 2.0          # bấm Triệu hồi xong chờ bấy nhiêu giây rồi tìm con Viking
VIKING_RECHECK = 10                # sau Hành quân / chưa thấy nút Triệu hồi: bao lâu tìm lại
# Đạo 1 chưa về (ô tướng trống - ảnh Ready/Waiting như bot boss): không hành quân, bấm Back.png,
# VIKING_RECHECK giây sau bấm lại con Viking. Chờ quá lâu -> dừng tài khoản.
VIKING_ARMY_WAIT_MAX = 600
VIKING_ARMY_RETRY = 5              # đạo chưa về: bấm Quay lại xong bao lâu thử lại từ bước 2

# =======================================================
# DỊCH CHUYỂN THÀNH TỚI CẠNH QUÁI (jump_to_boss.py)
# =======================================================
# (Hiện KHÔNG dùng trong luồng chính - bạn tự nhảy. Chỉ còn lệnh --test-jump.)
JUMP_DIR = os.path.join(BASE_DIR, "jump")
JUMP_TELEPORT_BUTTON = os.path.join(JUMP_DIR, "dich_chuyen.png")   # Nút "Dịch chuyển" trên menu ô đất
JUMP_CONFIRM_TEMPLATES = [                                          # Nút Xác nhận (xanh / xám)
    os.path.join(JUMP_DIR, "xac_nhan_xanh.png"),
    os.path.join(JUMP_DIR, "xac_nhan_xam.png"),
]
JUMP_TELEPORT_CONFIDENCE = 0.75   # ảnh có chữ đè lên nền bản đồ nên để thấp hơn
JUMP_BUTTON_CONFIDENCE = 0.75     # ảnh nút chụp khác tỉ lệ game nên phải thu nhỏ khi so
# Ảnh Xác nhận xanh/xám chụp lớn hơn game trên laptop (ước tính ~0.86 lần).
# Bot thử các tỉ lệ này ở lần gặp nút đầu tiên rồi nhớ tỉ lệ khớp nhất.
JUMP_CONFIRM_SCALES = [s / 100 for s in range(70, 112, 2)]
JUMP_BUTTON_HALF = (70, 28)       # nửa rộng / nửa cao vùng đo màu của nút (theo tỉ lệ ảnh chụp)
JUMP_GREEN_RATIO = 0.30           # đo được: nút xanh 0.64, nút xám 0.00

# Kích thước 1 ô bản đồ trên màn hình (px) ở mức zoom mặc định của game
JUMP_TILE_W = 194     # đo trên game thật: ô đang chọn rộng ~194, cao ~96 (cửa sổ 1920x991)
JUMP_TILE_H = 96

# Khoảng cách tối đa từ quái tới thành, tính bằng số ô (vòng quanh quái)
JUMP_MAX_RINGS = 4
JUMP_CLICK_RINGS = (2, 3)         # các vòng thử click để mở nút Dịch chuyển
JUMP_MAX_CLICK_TRIES = 8          # số ô tối đa thử click

# Lề (trái, trên, phải, dưới) tính từ mép cửa sổ game: thành không được kéo ra
# ngoài vùng này để nút Hủy/Xác nhận không bị các bảng UI của game che.
JUMP_SAFE_MARGIN = (250, 170, 250, 300)

# 3 thông số dưới tính theo tỉ lệ ảnh chụp, bot tự nhân với tỉ lệ dò được của nút
JUMP_CITY_FROM_CONFIRM = (-93, -135)    # tâm thành so với tâm nút Xác nhận
JUMP_CANCEL_FROM_CONFIRM = (-186, 0)    # tâm nút Hủy so với tâm nút Xác nhận
JUMP_CITY_TRACK_HALF = (70, 60)         # vùng giữa thành dùng để tìm lại thành sau khi kéo
JUMP_CITY_TRACK_CONFIDENCE = 0.60

JUMP_MENU_DELAY = 1.0             # chờ menu hiện sau khi click ô đất
JUMP_DRAG_HOLD = 0.3              # giữ chuột bao lâu trước khi bắt đầu kéo
JUMP_DRAG_SECONDS = 0.6           # thời gian kéo
JUMP_SETTLE = 0.6                 # chờ game cập nhật màu nút sau khi thả chuột
JUMP_AFTER_CONFIRM = 2.0          # chờ sau khi bấm Xác nhận

JUMP_TEST_RANGE = (20, 1180)      # khoảng tọa độ ngẫu nhiên khi chạy --test-jump

# =======================================================
# DỪNG BOT
# =======================================================
# Sau khi chạy lệnh, bot CHỜ: chuyển sang game rồi nhấn phím này -> bíp -> bắt đầu.
# Nhấn lần nữa (ở bất kỳ cửa sổ nào) -> bíp -> dừng bot ngay.
HOTKEY_NAME = "F4"
ENABLE_FAILSAFE = True        # kéo chuột vào góc màn hình CHÍNH cũng dừng bot

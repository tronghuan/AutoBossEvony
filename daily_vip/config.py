"""
config.py
=========
Cấu hình cho tool NHẬN THƯỞNG VIP HẰNG NGÀY.

Mỗi ngày lúc 00:05 (Task Scheduler của Windows), tool lần lượt với từng tài khoản:
  mở evony.exe (user chính, rồi "Run as different user" kenvin.no1 -> no8)
  -> chờ rương "Phần thưởng" hiện ở màn hình chính (đóng popup quảng cáo bằng
     Close / Back) -> nhấn rương -> nhấn "Nhận Tất cả" (khung 0h-1h có phần thưởng VIP)
  -> đóng game -> sang tài khoản kế tiếp.
Tài khoản nào lỗi thì thử lại sau khi chạy hết lượt, miễn là còn trong khung giờ.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(BASE_DIR)
# Mật khẩu các user Windows đọc từ file .env của project (dùng chung với quick_launch.py):
#   EVONY_RUNAS_PASSWORD=...      mật khẩu chung cho mọi user kenvin.no<N>
#   EVONY_RUNAS_PASSWORD_3=...    (tùy chọn) mật khẩu riêng cho kenvin.no3
ENV_FILE = os.path.join(PROJECT_DIR, ".env")

# =======================================================
# GAME & TÀI KHOẢN
# =======================================================
EVONY_DIR = r"D:\Program Files\TopGames\Evony\Game\398501"
EVONY_EXE = os.path.join(EVONY_DIR, "evony.exe")
GAME_PROCESS_NAME = "evony.exe"

# "main" = user Windows đang đăng nhập (mở game như double-click).
# Các số N = user Windows kenvin.no<N> (mở bằng "Run as different user").
# Đổi khi chạy tay bằng --users, vd: --users main,1-3
MAIN_ACCOUNT = "main"
USER_TEMPLATE = "kenvin.no{}"
ACCOUNTS = [MAIN_ACCOUNT] + [USER_TEMPLATE.format(n) for n in range(1, 9)]

# Xong user nào (thành công hay lỗi) thì đóng game của user đó rồi mới sang user
# kế tiếp - kể cả game đang mở sẵn từ trước. Chạy thử mà muốn giữ game: --keep-open.
CLOSE_GAME_AFTER = True
CLOSE_TIMEOUT = 10            # chờ game tự thoát sau WM_CLOSE rồi mới buộc tắt

# =======================================================
# KHUNG GIỜ
# =======================================================
# Chỉ chạy trong khung WINDOW_START -> WINDOW_END (giờ máy). Chạy ngoài khung
# giờ thì tool thoát, trừ khi thêm --now (để thử).
WINDOW_START = "00:00"
WINDOW_END = "01:00"
SCHEDULE_TIME = "00:05"       # giờ Task Scheduler chạy tool (đặt bằng --install)
TASK_NAME = "Evony Daily VIP"
# Còn ít hơn bấy nhiêu phút tới WINDOW_END thì không mở thêm tài khoản mới.
MIN_MINUTES_LEFT = 3
# Số lần thử tối đa cho mỗi tài khoản trong 1 lượt chạy. Không thấy rương (chưa có
# phần thưởng) thì BỎ QUA luôn, không thử lại; chỉ thử lại khi lỗi khác.
MAX_ATTEMPTS = 2

# =======================================================
# ẢNH MẪU (TEMPLATE) - bạn tự chụp, đặt trong daily_vip/templates/
# =======================================================
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

# Mỗi ảnh mẫu có thể có nhiều bản chụp, thử theo thứ tự:
#   ...1.png = game ở màn hình laptop (maximize), ...2.png = game ở màn hình rời.
# Bản chụp + tỉ lệ nào khớp với icon màn hình chính thì các bước sau thử nó trước.
#
# Phần thưởng: mỗi giờ game cho 1 phần thưởng ở icon rương "Phần thưởng"; phần
# thưởng VIP nằm trong đó trong khung 0h-1h -> nhấn rương -> "Nhận Tất cả".
# Chạy thử ngoài khung giờ (--now) thì nhận phần thưởng giờ khác, không có VIP.

# Cách nhận (mỗi vòng chụp màn hình 1 lần):
#   1. thấy "Nhận Tất cả" -> nhấn -> XONG
#   2. thấy rương "Phần thưởng" -> nhấn, chờ "Nhận Tất cả" hiện ra tối đa CLAIM_WAIT giây
#   3. nhấn rương mà không thấy "Nhận Tất cả" (popup quảng cáo che: nhấn rương chỉ
#      làm tắt popup) hoặc chưa thấy rương -> tìm nút Close / Back, thấy thì nhấn
#   rồi quay lại bước 1. Nhấn rương quá MAX_CHEST_CLICKS lần mà vẫn không nhận được -> lỗi.
#   Không nhấn Esc: ở màn hình chính Esc mở hộp thoại thoát game.
# Rương chỉ hiện khi có phần thưởng và mất sau khi nhận -> nhấn "Nhận Tất cả" xong
# mà rương mất = nhận thành công.

# Rương "Phần thưởng" ở màn hình chính. Thấy rương = game đã vào màn hình chính.
MAIN_SCREEN_ICON = {"name": 'Rương "Phần thưởng"',
                    "templates": ["PhanThuong1.png", "PhanThuong2.png"], "confidence": 0.75}
CLAIM_BUTTON = {"name": 'Nút "Nhận Tất cả"',
                "templates": ["NhanTatCa1.png", "NhanTatCa2.png"], "confidence": 0.80}

# Rương "Viễn Chinh" (chỉ user chính) + nút "Nhận" trong màn Viễn Chinh.
VIEN_CHINH_ICON = {"name": 'Rương "Viễn Chinh"',
                   "templates": ["VienChinh1.png", "VienChinh2.png"], "confidence": 0.75}
VIEN_CHINH_CLAIM = {"name": 'Nút "Nhận"', "templates": ["Nhan1.png", "Nhan2.png"],
                    "confidence": 0.80}

# Các việc cần nhận, làm theo thứ tự, mỗi việc cùng 1 cách nhận (xem trên):
#   icon / claim:  rương ở màn hình chính / nút nhận trong màn phần thưởng
#   skip_if_seen:  thấy icon này (game đã vào) mà sau skip_grace giây vẫn chưa
#                  thấy rương của việc này -> bỏ qua luôn, không chờ hết thời gian
PHAN_THUONG = {"name": "Phần thưởng", "icon": MAIN_SCREEN_ICON, "claim": CLAIM_BUTTON}
VIEN_CHINH = {"name": "Viễn Chinh", "icon": VIEN_CHINH_ICON, "claim": VIEN_CHINH_CLAIM,
              "skip_if_seen": MAIN_SCREEN_ICON, "skip_grace": 10}
# Kết quả ghi lịch sử (THÀNH CÔNG / BỎ QUA / THẤT BẠI) theo việc CUỐI (Phần thưởng - có VIP),
# kết quả các việc khác ghi ở cột Ghi chú.
ACCOUNT_TASKS = {MAIN_ACCOUNT: [VIEN_CHINH, PHAN_THUONG]}
DEFAULT_TASKS = [PHAN_THUONG]
# Nút đóng popup quảng cáo / màn khác, thử theo thứ tự.
POPUP_BUTTONS = [
    {"name": "Nút Close (X)", "templates": ["Close1.png", "Close2.png"], "confidence": 0.80},
    {"name": "Nút Back", "templates": ["Back1.png", "Back2.png"], "confidence": 0.80},
]

# Tỉ lệ ảnh mẫu được thử khi tìm icon màn hình chính lần đầu ở mỗi cửa sổ game (cửa sổ của
# mỗi user có thể to nhỏ khác nhau). Tìm được tỉ lệ nào thì cả phiên dùng tỉ lệ đó.
# (TEMPLATE_SCALE: tỉ lệ mặc định khi không chỉ định, giữ 1.0)
TEMPLATE_SCALE = 1.0
SCALES = [1.0] + [s / 100 for s in range(60, 155, 5) if s != 100]

# =======================================================
# THỜI GIAN (giây)
# =======================================================
WINDOW_TIMEOUT = 120          # chờ cửa sổ game xuất hiện sau khi mở evony.exe
WINDOW_SETTLE = 5             # cửa sổ giữ nguyên kích thước bấy nhiêu giây = load xong splash
# Rương chỉ hiện khi có phần thưởng, thường ~20s sau khi vào game. Mỗi việc chờ
# rương tối đa bấy nhiêu giây (tính cả thời gian game load), không thấy -> BỎ QUA.
LOAD_TIMEOUT = 60
WAIT_REPORT_EVERY = 30        # đang chờ rương: cứ bấy nhiêu giây ghi log 1 lần
CLAIM_WAIT = 5                # nhấn rương rồi chờ "Nhận Tất cả" hiện ra tối đa bấy nhiêu giây
MAX_CHEST_CLICKS = 4          # nhấn rương tối đa bấy nhiêu lần cho 1 tài khoản
SWITCH_DELAY = 0.8            # chờ sau khi đưa cửa sổ game lên trước
UI_CLICK_DELAY = 1.5          # chờ UI sau mỗi click
LAUNCH_GAP = 3                # nghỉ giữa 2 tài khoản

# =======================================================
# DỪNG / LOG
# =======================================================
HOTKEY_NAME = "F4"            # nhấn bất kỳ lúc nào để dừng tool
ENABLE_FAILSAFE = True        # kéo chuột vào góc màn hình CHÍNH cũng dừng tool
LOG_DIR = os.path.join(BASE_DIR, "logs")          # log + ảnh chụp khi lỗi
# Lịch sử nhận thưởng: mỗi ngày 1 file history/YYYY-MM-DD.csv (mở bằng Excel),
# mỗi lần thử 1 dòng: giờ, user, kết quả, lần thử, ghi chú. User đã THÀNH CÔNG
# trong ngày sẽ được bỏ qua khi chạy lại.
HISTORY_DIR = os.path.join(BASE_DIR, "history")

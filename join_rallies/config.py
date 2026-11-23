"""
config.py
=========
Cấu hình cho bot TỰ THAM GIA CHIẾN TRANH QUÁI VẬT (rally boss của liên minh).

Luồng tham gia 1 rally:
  Màn "Chiến Tranh > Chiến Tranh Quái Vật"
  -> nút xanh "Tham gia" trên thẻ rally (Thamgia.png)
  -> màn chọn tướng/quân -> nút "Hành quân" (Hanhquan.png)
  -> game quay về danh sách, nút của thẻ đó thành xám "Đã tham gia" (Dathamgia.png)
"""

import os

# =======================================================
# CỬA SỔ GAME
# =======================================================
# Bot tìm MỌI tiến trình có tên này (mỗi tiến trình = 1 tài khoản / 1 cửa sổ game)
# và lần lượt xử lý từng cửa sổ. Mọi cửa sổ phải đang mở màn "Chiến Tranh Quái Vật".
GAME_PROCESS_NAME = "evony.exe"
SWITCH_DELAY = 0.8            # chờ sau khi kích hoạt (đưa lên trước) 1 cửa sổ game

# =======================================================
# ẢNH MẪU (TEMPLATE) - bạn tự chụp, đặt trong join_rallies/templates/
# =======================================================
TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")

# Tỉ lệ phóng ảnh mẫu khi so khớp. 1.0 = dùng đúng kích thước đã chụp.
# Chụp ảnh mẫu ở màn hình khác (khác độ phân giải / scale) thì chạy
# `uv run python join_rallies.py --check` để xem tỉ lệ gợi ý rồi sửa ở đây.
TEMPLATE_SCALE = 1.0

JOIN_BUTTON = os.path.join(TEMPLATES_DIR, "Thamgia.png")      # Nút xanh "Tham gia" trên thẻ rally
JOINED_BUTTON = os.path.join(TEMPLATES_DIR, "Dathamgia.png")  # Nút xám "Đã tham gia"
MARCH_BUTTON = os.path.join(TEMPLATES_DIR, "Hanhquan.png")    # Nút "Hành quân" ở màn chọn quân
# Nút quay lại (mũi tên góc trên-trái màn chọn quân). Vị trí cố định nên bot
# học vị trí (xem LEARN_* bên dưới). Không có ảnh này -> bot nhấn phím Esc.
BACK_BUTTON = os.path.join(TEMPLATES_DIR, "Back.png")

# Ngưỡng độ khớp ảnh (0.0 - 1.0)
# Nút "Tham gia" có thời gian hành quân (00:00:12) đổi theo từng boss nên để thấp hơn.
JOIN_CONFIDENCE = 0.75
JOINED_CONFIDENCE = 0.80
MARCH_CONFIDENCE = 0.85
BACK_CONFIDENCE = 0.85
# Nút "Tham gia" phải có màu xanh: độ bão hòa màu trung bình (HSV, 0-255) tối thiểu.
# Đo được: nút xanh ~187, nút xám "Đã tham gia" ~9.
JOIN_MIN_SATURATION = 80

# =======================================================
# CHỈ THAM GIA RALLY CỦA NGƯỜI ĐƯỢC CHỌN
# =======================================================
# Bật/tắt kiểm tra người tổ chức. Chỉ dùng lúc SvS -> mặc định TẮT (tham gia mọi rally).
# Không cần sửa ở đây: chạy kèm --svs để bật, --no-svs để tắt cho lần chạy đó.
CHECK_RALLIER = False
# Khi bật: mỗi ảnh trong ralliers/ = avatar + tên 1 người tổ chức rally (chụp góc
# trên-trái thẻ rally, vd. Kenvin.png). Chỉ tham gia rally có người tổ chức khớp 1
# ảnh trong thư mục; rally của người khác (vd. rally giấu quân lúc SvS) bị bỏ qua.
# Thư mục trống / không có -> vẫn tham gia mọi rally.
RALLIERS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ralliers")
RALLIER_CONFIDENCE = 0.80
# Vùng player (avatar + tên người tổ chức) của 1 thẻ, tính từ tâm nút "Tham gia"
# của thẻ đó: (trái, trên, phải, dưới) pixel ở TEMPLATE_SCALE = 1.0. Bot cắt
# vùng này rồi so với từng ảnh trong ralliers/.
# Đo trên thẻ SvS: nút (333,198), player chiếm x 4..138, y 32..130 -> lệch
# x -329..-195, y -166..-68; nới rộng thêm ~15-20px mỗi phía.
RALLIER_REGION = (-350, -190, -170, -45)

# =======================================================
# MỞ LẠI MÀN CHIẾN TRANH KHI BỊ MẤT
# =======================================================
# Màn "Chiến Tranh Quái Vật" bị đóng (bấm nhầm...) thì game hiện icon chiến
# tranh (nắm đấm) ở màn hình chính. Cứ RALLIES_CHECK_INTERVAL giây, ở mỗi cửa
# sổ game bot xem có icon này không; có -> nhấn để mở lại màn chiến tranh.
RALLIES_ICON = os.path.join(TEMPLATES_DIR, "Rallies.png")
RALLIES_CHECK_INTERVAL = 60
# Icon có số rally + đồng hồ đếm ngược luôn thay đổi nên ngưỡng thấp hơn
# (đo được: số đổi ~0.67; lúc màn chiến tranh đang mở chỗ giống nhất chỉ ~0.41).
RALLIES_CONFIDENCE = 0.60
RALLIES_OPEN_DELAY = 2        # chờ màn chiến tranh mở sau khi nhấn icon
# KHÔNG BẮT BUỘC: tab "Chiến Tranh Quái Vật". Nhấn icon mà game mở sang tab
# khác thì chụp tab này lưu thành TabQuaiVat.png -> bot nhấn thêm vào tab.
MONSTER_TAB = os.path.join(TEMPLATES_DIR, "TabQuaiVat.png")
MONSTER_TAB_CONFIDENCE = 0.85

# Học vị trí nút Back: mỗi lần vào màn chọn quân bot tìm Back.png và ghi lại vị
# trí; đủ LEARN_CONFIRM_COUNT lần cùng vị trí -> lần sau click thẳng theo tọa độ.
# Cứ LEARN_RECHECK_EVERY lần lại kiểm tra bằng ảnh. Xóa learned_positions.json để học lại.
LEARN_CONFIRM_COUNT = 3
LEARN_RECHECK_EVERY = 20

# =======================================================
# SỐ ĐẠO QUÂN
# =======================================================
# Tài khoản đi được tối đa bấy nhiêu đạo -> tối đa bấy nhiêu rally cùng lúc.
# Cách chính để biết đã full: nhấn "Tham gia" mà game KHÔNG mở màn chọn quân.
# Thêm: trên màn hình thấy >= MAX_MARCHES nút "Đã tham gia" thì chờ luôn.
MAX_MARCHES = 5

# =======================================================
# CUỘN DANH SÁCH RALLY
# =======================================================
# Hết nút "Tham gia" ở phần đang thấy -> cuộn xuống tìm tiếp; tới cuối danh
# sách -> cuộn về đầu rồi chờ POLL_INTERVAL.
#   "drag":  giữ chuột kéo từ SCROLL_FROM tới SCROLL_TO (kéo lên = cuộn xuống)
#   "wheel": lăn chuột SCROLL_WHEEL_CLICKS nấc tại SCROLL_FROM
# Thử bằng: uv run python join_rallies.py --test-scroll
SCROLL_METHOD = "drag"
# Tọa độ theo TỈ LỆ vùng client cửa sổ game (0..1). Mặc định kéo dọc khe giữa
# cột thẻ 1 và cột thẻ 2 để không bấm trúng nút nào; kéo ~1 hàng thẻ.
SCROLL_FROM = (0.334, 0.79)
SCROLL_TO = (0.334, 0.49)
SCROLL_WHEEL_CLICKS = 3
SCROLL_SETTLE = 0.8           # chờ danh sách dừng trôi sau khi cuộn
# Tỉ lệ điểm ảnh thay đổi sau khi cuộn để coi là "đã cuộn được". Dưới mức này
# (chỉ đồng hồ đếm ngược nhảy số) -> đã tới cuối danh sách.
SCROLL_MOVED_RATIO = 0.05
SCROLL_MAX_PAGES = 20         # cuộn xuống / về đầu tối đa bấy nhiêu lần

# =======================================================
# THỜI GIAN (giây)
# =======================================================
UI_CLICK_DELAY = 0.8          # chờ UI sau mỗi click
MARCH_SCREEN_TIMEOUT = 3      # nhấn Tham gia rồi chờ màn chọn quân tối đa bao lâu (không mở = full)
LIST_RETURN_TIMEOUT = 5       # chờ quay lại danh sách sau khi Hành quân tối đa bao lâu
POLL_INTERVAL = 20             # không có rally mới -> bao lâu xem lại danh sách
FULL_WAIT = 20                # full đường hành quân -> chờ bao lâu rồi thử lại
# Thẻ rally vào được màn chọn quân nhưng không hành quân được -> bỏ qua thẻ đó
# trong bấy nhiêu giây để không bấm đi bấm lại mãi.
FAILED_SKIP_SECONDS = 60

# =======================================================
# DỪNG BOT
# =======================================================
# Sau khi chạy lệnh, bot CHỜ: mở game ở màn "Chiến Tranh Quái Vật" rồi nhấn phím
# này -> bíp -> bắt đầu. Nhấn lần nữa (ở bất kỳ cửa sổ nào) -> bíp -> dừng bot.
HOTKEY_NAME = "F4"
ENABLE_FAILSAFE = True        # kéo chuột vào góc màn hình CHÍNH cũng dừng bot

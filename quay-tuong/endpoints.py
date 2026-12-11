"""
endpoints.py
============
Phiên bản app + địa chỉ cấu hình từ xa / thống kê. SỬA FILE NÀY rồi build lại (build.bat).

Để trống = tắt tính năng tương ứng (app vẫn chạy bình thường, không gọi mạng).
Xem hướng dẫn: server/HUONG_DAN.md
"""

APP_VERSION = "1.0.0"

# File cấu hình đã ký (remote_config.signed.json). App thử lần lượt, lấy cái đầu tiên đọc được.
#   1. GitHub (repo CÔNG KHAI chứa file cấu hình), dạng:
#      https://raw.githubusercontent.com/<user>/<repo>/main/remote_config.signed.json
#   2. Cloudflare Worker (dự phòng), dạng: https://<ten-worker>.<ten-ban>.workers.dev/v1/config
CONFIG_URLS = [
    "https://raw.githubusercontent.com/tronghuan/quaytuong/main/remote_config.signed.json",
    "https://quaytuong.quaytuong-tool.workers.dev/v1/config",
]

# Nơi nhận thống kê ẩn danh (Cloudflare Worker), dạng: https://<ten-worker>.<ten-ban>.workers.dev/v1/events
TELEMETRY_URL = "https://quaytuong.quaytuong-tool.workers.dev/v1/events"

# Khoá CÔNG KHAI để kiểm tra chữ ký file cấu hình (in ra khi chạy: server\sign_config.bat --init).
# Để trống = app KHÔNG tin file cấu hình nào (bỏ qua mọi popup/quảng cáo/donate từ xa).
CONFIG_PUBLIC_KEY = "D80oSGyjNGEi4Jl+Ul75S0HbW0LAVgPfa7sEvL2+OPY="

# Chu kỳ (giây)
CONFIG_REFRESH = 30 * 60      # đọc lại cấu hình từ xa
TELEMETRY_FLUSH = 5 * 60      # gửi thống kê

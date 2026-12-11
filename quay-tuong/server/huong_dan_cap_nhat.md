# Hướng dẫn cập nhật Quay Tướng thủ công

Dùng khi nút **"Cập nhật tự động"** báo không thành công. Làm theo cách này, **cài đặt, danh sách tướng, lịch sử tuyển và token Telegram của bạn vẫn được giữ nguyên.**

## Các bước

1. **Tắt app Quay Tướng**: đóng cửa sổ, và dừng bot trước nếu bot đang chạy.
2. **Tải bản mới**: mở trang tải về (nút "Tải về thủ công" trong app), rồi tải file `QuayTuong-x.y.z.zip` ở mục *Assets*.
3. **Giải nén đè vào thư mục app cũ**:
   - Chuột phải vào file zip → *Extract All…* (Giải nén tất cả).
   - Chọn đúng thư mục đang chứa `QuayTuong.exe` cũ, ví dụ `D:\QuayTuong`.
   - Khi Windows hỏi thay thế file, chọn **Replace the files in the destination** (Thay thế tất cả).
4. **Mở lại** `QuayTuong.exe`. Số phiên bản mới hiện ở góc trên bên trái, cạnh tên app.

> Chỉ thay `QuayTuong.exe` và thư mục `_internal`. Đừng xoá `settings.json`, `state.json`, `my_templates`, `logs`: đó là dữ liệu của bạn.

## Gặp lỗi?

| Hiện tượng | Cách xử lý |
|---|---|
| Báo không có quyền ghi / không thay được file | App đang nằm trong `C:\Program Files` hoặc thư mục cần quyền Admin. Hãy chép cả thư mục app sang chỗ khác như `D:\QuayTuong` rồi làm lại. |
| Phần mềm diệt virus chặn hoặc xoá `QuayTuong.exe` | Thêm thư mục app vào danh sách ngoại lệ (Windows Security → Virus & threat protection → Manage settings → Exclusions), rồi giải nén lại. |
| Windows báo "Windows protected your PC" | Bấm **More info** → **Run anyway**. |
| Không giải nén được vì file đang dùng | App vẫn đang chạy ngầm. Mở Task Manager, tắt `QuayTuong.exe`, rồi giải nén lại. |
| Mở app bị lỗi ngay | Xoá thư mục `_internal` cũ rồi giải nén lại. Cài đặt của bạn nằm ngoài thư mục này nên không mất. |

Vẫn không được? Gửi file `logs\update.log` và `logs\quay_tuong.log` trong thư mục app cho tác giả.

# Tài liệu Yêu cầu và Giải pháp Kỹ thuật: Auto Bot Săn Boss - Game Evony

## 1. Giới thiệu dự án
- **Mục tiêu:** Xây dựng một script tự động hóa (Auto-bot) cho game chiến thuật **Evony: The King's Return** trên nền tảng Windows. 
- **Chức năng chính:** Bot tự động nhận một danh sách tọa độ (X, Y) có sẵn, di chuyển đến mục tiêu, kiểm tra xem boss còn tồn tại không, tiến hành tấn công, tự động đọc thời gian hành quân để chờ đợi chuẩn xác, sau đó lặp lại với tọa độ tiếp theo.

## 2. Luồng thao tác (Workflow)
Với mỗi cặp tọa độ (X, Y) trong danh sách, bot sẽ thực hiện chuỗi hành động sau:
1. **Tìm kiếm tọa độ:** Bấm nút mở menu tìm kiếm -> Nhập X -> Nhập Y -> Bấm Tìm kiếm. (Chờ vài giây để bản đồ load).
2. **Xác nhận mục tiêu:** Tìm ảnh (template) của boss hoặc thanh máu tại khu vực tâm màn hình để xác nhận boss chưa bị người khác giết.
3. **Tiến hành tấn công:** Bấm vào Boss -> Bấm Tấn công (Attack) -> Bấm chọn đội hình quân (Preset) -> Bấm Xuất quân (March).
4. **Tính toán thời gian chờ (Dynamic Delay):** 
   - Trước hoặc ngay sau khi bấm xuất quân, chụp ảnh khu vực hiển thị thời gian hành quân (ví dụ: `02:30` hoặc `00:05:45`).
   - Đọc chữ từ ảnh ra số giây (1 chiều).
   - Tính tổng thời gian chờ = `(Thời gian 1 chiều * 2) + Thời gian đánh boss (khoảng 5-10s) + Thời gian an toàn (Buffer)`.
5. **Chờ đợi và Lặp lại:** Sleep hệ thống theo tổng thời gian vừa tính, sau đó chuyển sang tọa độ tiếp theo.

## 3. Giải pháp Công nghệ
- **Ngôn ngữ:** Python.
- **Tương tác UI & Click:** Dùng `pyautogui` để mô phỏng chuột và phím. Sử dụng phương pháp **Nhận diện hình ảnh (Template Matching)** với thông số `confidence` (độ tin cậy) để click, thay vì tọa độ cứng, giúp bot chống chịu được việc resize cửa sổ.
- **Đọc chữ (OCR):** Dùng `pytesseract` (Tesseract OCR) để đọc thời gian hành quân.
- **Tiền xử lý ảnh (Image Preprocessing):** Dùng `opencv-python` (`cv2`) để chuyển vùng ảnh chứa text thời gian sang dạng Trắng Đen (Grayscale) và tăng độ tương phản (Thresholding) trước khi đưa vào Tesseract, đảm bảo tỷ lệ đọc đúng 100% dù nền game Evony có nhiều chi tiết lóa.
- **Quản lý rủi ro:** Bật tính năng `pyautogui.FAILSAFE` để ngắt bot khẩn cấp bằng cách di chuột ra góc màn hình.

## 4. Đặc thù của game Evony cần lưu ý
- Evony có giao diện UI cố định cho các nút: Kính lúp (Search), Attack, Preset, March.
- Thời gian March thường hiển thị ở góc trên giao diện March hoặc dưới thanh điều quân. Số thường có dạng `MM:SS` hoặc `HH:MM:SS`.
- Quái vật/Boss trong Evony thường có animation (thở, nhúc nhích), do đó template ảnh boss dùng để scan nên cắt ở các phần tĩnh (như tên boss, cấp độ, hoặc phần đế chân).
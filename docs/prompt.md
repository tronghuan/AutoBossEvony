Bạn là một kỹ sư tự động hóa Python chuyên viết bot cho game. Hãy đọc kỹ tài liệu spec dưới đây và viết cho tôi toàn bộ mã nguồn Python hoàn chỉnh để chạy bot săn boss cho game Evony.

Chú ý dùng uv để quản lý python

[DÁN TOÀN BỘ NỘI DUNG FILE MARKDOWN Ở TRÊN VÀO ĐÂY]

Yêu cầu mã nguồn:
1. Viết code chia thành các hàm rõ ràng hoặc Class (OOP) để dễ bảo trì.
2. Thêm thư viện `cv2` (OpenCV) và `numpy`. Viết một hàm riêng có tên `preprocess_image_for_ocr(image)` để xử lý ảnh chụp màn hình bằng OpenCV: chuyển sang grayscale, áp dụng binary thresholding (chữ đen nền trắng hoặc ngược lại) trước khi ném vào `pytesseract.image_to_string()`.
3. Hàm tìm hình ảnh phải có tham số `region` để tối ưu tốc độ và tham số `confidence`.
4. Cung cấp regex chuẩn để trích xuất được cả 2 định dạng thời gian của Evony: `MM:SS` hoặc `HH:MM:SS` từ chuỗi OCR trả về.
5. In ra console log chi tiết các bước (ví dụ: "Đang tới tọa độ 120, 450", "Đọc được thời gian: 05:30 -> Chờ 670 giây", v.v.).
6. Code phải có comment giải thích rõ vị trí nào tôi cần thay đổi đường dẫn ảnh hoặc tọa độ Region. Không cần làm giao diện UI (GUI), chỉ cần chạy qua Terminal là được.
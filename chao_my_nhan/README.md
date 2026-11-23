# chao_my_nhan — Tự chào Mỹ Nhân

Chạy cho **mọi** cửa sổ evony.exe đang mở. Trước khi chạy, mở sẵn các game và vào màn hình Mỹ Nhân ở từng game.

Mỗi lượt:

1. Lần lượt từng game: thấy tiêu đề "Mỹ Nhân" (`my-nhan-title.png`) thì game đang ở đúng màn hình.
   Nếu icon Chào đang sẵn sàng (`greet.png`) thì nhấn. Game mở hội thoại Mỹ Nhân – Đế Vương và icon Chào bị ẩn.
2. Chào xong hết các game thì quay lại game đầu tiên (rồi các game kế tiếp đã chào ở lượt này):
   nhấn `click-location.png` vài lần cho hội thoại chạy hết, tới khi icon Chào (đếm ngược) hiện trở lại.
   Game đang hội thoại dở (không thấy icon Chào nhưng thấy `click-location`) cũng được làm tiếp ở bước này.
3. Cứ 10 giây kiểm tra lại. Icon đếm ngược đã thành icon Chào thì làm lại từ bước 1.

Game nào thấy "Chào 10/10" (`hoan-thanh.png`) thì xong. Xong hết các game thì tool dừng và in kết quả.
Bất kỳ lúc nào thấy popup lên cấp (`Screenshot_4..7.png`) thì nhấn "Xác nhận" (`Screenshot_2.png`) rồi làm tiếp.
Game không ở màn hình Mỹ Nhân thì bị bỏ qua (ghi cảnh báo), vào lại màn hình Mỹ Nhân là tool làm tiếp.

## Chạy

```
cd chao_my_nhan
..\.venv\Scripts\python.exe chao_my_nhan.py              # chạy
..\.venv\Scripts\python.exe chao_my_nhan.py --interval 15
..\.venv\Scripts\python.exe chao_my_nhan.py --check      # xem độ khớp ảnh mẫu, KHÔNG click
```

Đang chạy: nhấn **F4** để dừng (hoặc kéo chuột vào góc màn hình chính).
Log và ảnh chụp khi lỗi nằm trong `logs/`.

## Ảnh mẫu

Đọc từ thư mục `greet/` của project, cấu hình trong `config.py`.
Icon Chào có 3 trạng thái (sẵn sàng / đếm ngược / 10/10). Tool so cả 3 ảnh và chọn ảnh khớp nhất,
vì `greet.png` khớp tới 0.98 với icon 10/10.

- Ảnh đếm ngược hiện là `greet7-coutdown.png` (chữ "Greet", tiếng Anh). Tool chỉ so phần icon phía trên (cốc + ổ khóa).
  Nếu chụp lại thì đặt tên `greet-countdown.png`, tool sẽ dùng ảnh đó trước.
- Nút "Xác nhận" của popup lên cấp có viền khác `Screenshot_2.png` (chỉ khớp 0.77), nên ngưỡng để 0.70.
  Nếu tool không nhấn được nút đó, hãy chụp nút "Xác nhận" trong popup lên cấp.

# daily_vip — Tự nhận thưởng VIP hằng ngày

Lúc 00:05 mỗi ngày (Task Scheduler), tool chạy lần lượt từng tài khoản: user chính, rồi kenvin.no1 → kenvin.no8.
Mỗi giờ game cho một phần thưởng ở rương "Phần thưởng". Trong khung 0h–1h, phần thưởng đó là VIP.

Với mỗi tài khoản:

1. Mở evony.exe bằng user đó. Nếu game của user đó đang mở sẵn thì dùng luôn.
2. **Chỉ user chính:** nhận Viễn Chinh trước. Nhấn rương đỏ "Viễn Chinh" → nhấn "Nhận" (cách xử lý quảng cáo giống bước 4). Nếu game đã vào (thấy rương Phần thưởng) mà sau 10s vẫn không thấy rương Viễn Chinh thì bỏ qua.
3. Chờ rương "Phần thưởng" hiện ra, tối đa 60s. Rương chỉ hiện khi có phần thưởng, thường khoảng 20s sau khi vào game. Không thấy thì ghi BỎ QUA, không thử lại.
4. Nhấn rương. Nếu không thấy "Nhận Tất cả" hiện ra thì có thể quảng cáo đang che (nhấn rương lần đầu chỉ làm tắt quảng cáo): nhấn lại rương, hoặc nhấn Close/Back nếu thấy. Tối đa 4 lần.
5. Nhấn "Nhận Tất cả", đóng màn phần thưởng. Rương biến mất nghĩa là đã nhận thành công.
6. Đóng game của user đó (thành công hay lỗi, kể cả game mở sẵn từ trước) rồi mới sang user kế tiếp.

Thứ tự 9 user: user chính → kenvin.no1 → … → kenvin.no8, mỗi lúc chỉ một game.

Tài khoản lỗi được thử lại một lần nữa, miễn là chưa quá 01:00.

## Lịch sử nhận thưởng

Mỗi ngày có một file `history/YYYY-MM-DD.csv`, mở được bằng Excel. Mỗi lần thử ghi một dòng:

```
Ngày,Giờ,User,Kết quả,Lần thử,Ghi chú
2026-10-18,00:06:41,main,THÀNH CÔNG,1,"Đã nhấn Nhận Tất cả, rương Phần thưởng đã mất"
2026-10-18,00:10:02,kenvin.no1,THẤT BẠI,1,Không thấy rương Phần thưởng sau 180s (...)
```

Cột "Kết quả" là kết quả nhận Phần thưởng (có VIP). Với user chính, cột "Ghi chú" ghi thêm kết quả Viễn Chinh, ví dụ `Viễn Chinh: đã nhận, ... | Phần thưởng: đã nhận, ...`.
User đã THÀNH CÔNG trong ngày sẽ được bỏ qua khi chạy lại. Thêm `--force` để chạy lại cả user đó.
Log chi tiết nằm trong `logs/`, kèm ảnh chụp màn hình lúc lỗi.

## Ảnh mẫu → `daily_vip/templates/`

Mỗi nút có 2 bản chụp: `...1.png` khi game maximize ở màn hình laptop, `...2.png` khi game ở màn hình rời.

| File | Nội dung |
|---|---|
| `PhanThuong1.png`, `PhanThuong2.png` | Rương "Phần thưởng" ở màn hình chính |
| `NhanTatCa1.png`, `NhanTatCa2.png` | Nút "Nhận Tất cả" |
| `VienChinh1.png`, `VienChinh2.png` | Rương đỏ "Viễn Chinh" (chỉ user chính) |
| `Nhan1.png`, `Nhan2.png` | Nút "Nhận" trong màn Viễn Chinh |
| `Close1.png`, `Close2.png` | Nút X của popup quảng cáo |
| `Back1.png`, `Back2.png` | Nút quay lại |

Kiểm tra ảnh mẫu (không click): chạy lệnh, chuyển sang game rồi nhấn F4.

```
uv run python daily_vip.py --check
```

## Chạy thử

Chạy ngoài khung giờ 0h–1h sẽ nhận phần thưởng của giờ đó, không có VIP.

```
uv run python daily_vip.py --now --force --users 8 --keep-open   # dùng game kenvin.no8 đang mở, không đóng
uv run python daily_vip.py --now --users main,1      # mở game user chính + kenvin.no1 -> nhận -> đóng
```

Nhấn F4 để dừng.

## Tạo lịch 00:05 hằng ngày

```
uv run python daily_vip.py --install      # xóa lịch: --uninstall
```

Lúc 00:05 máy phải bật (hoặc đang ngủ, vì tool có quyền đánh thức máy), **đã đăng nhập Windows và không khóa màn hình**.
Nếu màn hình đang khóa thì tool không chụp hay click được game.
Mật khẩu các user kenvin.no<N> được đọc từ file `.env` của project (`EVONY_RUNAS_PASSWORD`, hoặc `EVONY_RUNAS_PASSWORD_<N>` nếu user đó có mật khẩu riêng).

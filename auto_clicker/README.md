# Click Maker — tạo tool auto click không cần code

Chỉ cần Python 3 (thư viện chuẩn, không cài thêm gì). Copy nguyên thư mục `auto_clicker/` sang chỗ khác là dùng được.

## Mở
- Nhấp đúp **`Click Maker.bat`**, hoặc
- `python click_maker.py` (trong repo này: `uv run python auto_clicker/click_maker.py`)

## Tạo một tool
1. **F6** → đếm ngược 3 giây (bíp mỗi giây). Rê chuột tới chỗ cần click — vẫn click trong game bình thường được (mở menu…).
   Hết giờ tool lấy vị trí con trỏ, kêu bíp cao và thêm vào bảng.
2. **F6** tiếp cho vị trí sau. **F9** hủy lượt đang đếm. **F10** khi chọn xong.
3. Nhấp đúp một dòng để sửa: số lần click, cách nhau giữa các click, delay trước khi click, nút chuột (trái/phải/giữa/đúp), ghi chú.
   "Mặc định cho vị trí mới" áp dụng cho các vị trí sắp chọn, và có nút áp dụng lại cho các dòng đang chọn/tất cả.
4. Cài đặt: số vòng lặp (0 = vô hạn), delay giữa các vòng, chờ trước khi chạy, thời gian đếm ngược.
   **Khóa vào process** (vd. `evony.exe`): trước mỗi click kiểm tra điểm click nằm trên cửa sổ đó, bị che thì tự đưa lên trước.
5. **Ctrl+S** lưu vào `profiles/<tên>.json`. Mỗi profile là một tool.

## Chạy
- **F8** chạy / tạm dừng / tiếp tục — **F9** dừng — kéo chuột vào **góc trên-trái** màn hình để dừng khẩn.
- Mỗi vị trí: chờ *Delay trước* → click *Số click* lần, giữa các lần chờ *Cách nhau*.
- **File → Tạo file .bat chạy nhanh**: tạo `run_<tên>.bat`, nhấp đúp là chạy profile không cần mở giao diện.
  Hoặc: `python click_maker.py --run profiles/evony_boss.json [--repeat 0]`.
- Nút **Click thử** click ngay các dòng đang chọn; **Hiện vị trí** đánh số các vị trí lên màn hình 4 giây.

## Lưu ý
- Nếu game chạy bằng Administrator thì Click Maker (hoặc file .bat) cũng phải chạy bằng Administrator, nếu không Windows chặn click.
- Tọa độ là pixel thật (DPI-aware), dùng được với nhiều màn hình và scale 125%/150%.
- `legacy/auto_clicker.py` là bản console cũ, vẫn chạy được: `uv run python auto_clicker/legacy/auto_clicker.py`.
- `profiles/evony_boss.json` là 4 tọa độ cũ chuyển từ `legacy/auto_clicker_actions.json`.

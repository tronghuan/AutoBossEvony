# Hướng dẫn: cấu hình từ xa + thống kê cho Quay Tướng

App có 2 tính năng "từ xa", **tách riêng, làm cái nào cũng được**:

| Tính năng | Dùng để | Cần gì |
|---|---|---|
| **A. Cấu hình từ xa** | popup, quảng cáo, thông tin donate (ngân hàng/QR/MoMo/PayPal), báo có bản mới, khoá khẩn cấp, chỉnh mặc định | 1 repo GitHub **công khai** + khoá ký |
| **B. Thống kê ẩn danh** | đếm người dùng, tần suất, thời gian chạy, tướng tuyển được, màn hình… → tổng hợp mỗi ngày vào repo GitHub **riêng tư** | Cloudflare (miễn phí) + 1 repo GitHub **riêng tư** |

Chưa điền gì trong `endpoints.py` thì app chạy bình thường, không gọi mạng.

**Repo đã tạo sẵn:**

| Repo | Quyền xem | Dùng cho |
|---|---|---|
| [tronghuan/quaytuong](https://github.com/tronghuan/quaytuong) | **công khai** | cấu hình đã ký, ảnh QR, hướng dẫn cập nhật thủ công, Releases (file zip) |
| [tronghuan/quaytuong-stats](https://github.com/tronghuan/quaytuong-stats) | **riêng tư** | nhận thống kê hằng ngày từ Worker |

Các link tới 2 repo này đã được điền sẵn trong `endpoints.py`, `wrangler.toml` và `remote_config.example.json`. Ở các bước dưới, `<user>/<repo>` chính là `tronghuan/quaytuong`.

---

## A. Cấu hình từ xa

### A1. Tạo khoá ký (chỉ làm 1 lần)

```
server\sign_config.bat --init
```

- Khoá **bí mật** được lưu ở `C:\Users\<bạn>\.quaytuong\config_signing_key.pem`.
  - **Sao lưu file này** (USB, Google Drive cá nhân…). Không gửi cho ai và không đưa lên git.
  - Nếu mất khoá, bạn phải tạo khoá mới và phát hành bản app mới. Các bản cũ sẽ không nhận cấu hình nữa.
- Khoá **công khai** được tự ghi vào `endpoints.py` → `CONFIG_PUBLIC_KEY`. Khoá này chia sẻ thoải mái.

Vì sao phải ký? App chỉ tin file cấu hình có chữ ký đúng. Kẻ xấu có sửa được file trên mạng (đổi số tài khoản donate, chèn link lừa đảo) thì app cũng bỏ qua.

### A2. Soạn file cấu hình

1. Copy `server\remote_config.example.json` thành `server\remote_config.json`. File này đã được gitignore.
2. Sửa các phần theo bảng sau:

| Phần | Ý nghĩa |
|---|---|
| `update` | `latest_version` lớn hơn bản đang chạy → app hiện nút cam "Có bản mới". `min_version` lớn hơn bản đang chạy → **bắt buộc** cập nhật (không cho chạy). |
| `kill_switch` | `enabled: true` → khoá nút Bắt đầu, hiện thông báo. Dùng khi game đổi giao diện và tool có thể bấm sai, tốn gem. |
| `popups` | Hộp thông báo khi mở app. `show: "once"` chỉ hiện 1 lần cho mỗi `id`; `"always"` hiện mỗi lần mở. Muốn hiện lại cho mọi người thì đổi `id`. |
| `ads` | Ô quảng cáo nhỏ góc trái tab Chạy. Có nhiều mục thì tự đổi mỗi 30 giây; `weight` càng lớn càng hay hiện. |
| `donate` | Tab "Ủng hộ": ngân hàng, MoMo, PayPal. Bỏ trống mục nào thì mục đó bị ẩn. |
| `config_defaults` | Đổi giá trị mặc định (tốc độ, ngưỡng nhận diện…). Chỉ áp cho người **chưa tự sửa** giá trị đó. |

Quy tắc chung:

- Chữ có thể là `"chuỗi"` hoặc `{"vi": "...", "en": "..."}` (app hiện theo ngôn ngữ người dùng chọn).
- Mọi popup và quảng cáo đều có thể đặt `start`/`end` (ví dụ `"2026-12-31"` hay `"2026-12-31T20:00"`, giờ máy người dùng) và `min_version`/`max_version`.
- Ảnh và link phải là `https://`. Ảnh phải là PNG/JPG/GIF/WEBP (không nhận SVG) và không quá 5 MB.

### A3. Ảnh QR

- Lấy ảnh QR từ app ngân hàng hoặc MoMo (mục "QR nhận tiền" → Lưu ảnh). Đặt tên ví dụ `qr_bank.png`, `qr_momo.png`.
- Đưa ảnh lên cùng repo cấu hình ở bước A5. Điền link raw vào `qr_image`:
  `https://raw.githubusercontent.com/<user>/<repo>/main/qr_bank.png`

> Ghi chú: link `img.vietqr.io` hiện trả về ảnh SVG nên app **không** hiển thị được. Hãy dùng ảnh PNG.

### A4. Ký

```
server\sign_config.bat
```

Lệnh này tạo `server\remote_config.signed.json`. **Mỗi lần sửa `remote_config.json` đều phải ký lại.**

### A5. Đăng lên GitHub (repo công khai)

1. Tạo repo **Public** mới trên GitHub, ví dụ `quaytuong-config`.
2. Upload `remote_config.signed.json` và các ảnh QR/quảng cáo: Add file → Upload files → Commit.
3. Mở file vừa upload → bấm **Raw** → copy link. Link có dạng:
   `https://raw.githubusercontent.com/<user>/quaytuong-config/main/remote_config.signed.json`
4. Dán link vào `endpoints.py` → `CONFIG_URLS` (dòng đầu).

Lần sau đổi nội dung thì: sửa `remote_config.json` → ký → upload đè `remote_config.signed.json`. App tự đọc lại mỗi 30 phút. Không cần build lại app.

> Repo công khai thì ai cũng xem được nội dung (số tài khoản donate, quảng cáo). Đây là thông tin bạn muốn công khai nên không sao. **Không** để gì bí mật trong đó.

### A6. Phát hành bản mới (người dùng bấm "Cập nhật tự động")

1. Tăng `APP_VERSION` trong `endpoints.py`, ví dụ `1.0.1`.
2. Chạy `build.bat`. Kết quả gồm:
   - `dist\QuayTuong-1.0.1.zip`
   - `dist\QuayTuong-1.0.1.update.json`: chứa mã SHA-256 và kích thước gói.
3. Trên GitHub, vào repo phát hành → **Releases → Draft a new release**:
   - Tag `v1.0.1`.
   - Kéo file zip vào ô *Attach binaries*.
   - Bấm **Publish**.
4. Mở `QuayTuong-1.0.1.update.json`, chép phần `"update"` vào `server\remote_config.json`. Sửa `notes` (ghi chú bản mới) và kiểm tra lại các link.
5. Lần đầu, upload `server\huong_dan_cap_nhat.md` lên repo cấu hình. Đây là trang hướng dẫn cập nhật thủ công mà `guide_url` trỏ tới.
6. Ký lại (`sign_config.bat`) và upload `remote_config.signed.json`. Trong khoảng 30 phút, người dùng sẽ thấy nút "Có bản mới".

**Khi người dùng bấm "Cập nhật tự động":**

| Bước | Việc làm |
|---|---|
| Kiểm tra trước | Quyền ghi thư mục app, dung lượng ổ đĩa. |
| Tải gói | So **SHA-256 + kích thước** với file cấu hình đã ký. Lệch dù 1 byte là huỷ, nên không ai tráo được gói. |
| Thay thế | App tự đóng. Bản mới cất bản cũ vào `_update\old` rồi chép mình vào. |
| **Kiểm tra kết quả** | Chạy `--selftest` (đúng số phiên bản, đủ ảnh mẫu, OCR, chữ ký), rồi mở app thật và chờ app báo đã khởi động xong. |
| Thất bại ở bất kỳ bước nào | Khôi phục bản cũ, mở lại bản cũ, và hiện thông báo kèm nút **"Hướng dẫn cập nhật thủ công"** (`guide_url`) và **"Tải về thủ công"** (`download_url`). |

- Nhật ký cập nhật ở `logs\update.log` trong thư mục app.
- Thống kê ghi nhận các sự kiện `update_start`, `update_ok`, `update_failed` (kèm lý do).
- Muốn **bắt buộc** cập nhật thì đặt `min_version` bằng bản mới. Khi đó bản cũ không chạy được, và bấm Bắt đầu sẽ mở hộp cập nhật.

---

## B. Thống kê ẩn danh (Cloudflare Worker + GitHub riêng tư)

**App gửi:** mã máy ngẫu nhiên, phiên bản, Windows, màn hình và DPI, RAM, ngôn ngữ, múi giờ, thời gian mở app và chạy bot, số lần làm mới và gem, tướng gặp/tuyển, lý do dừng, tỉ lệ giao diện game, lượt bấm quảng cáo/popup/donate.

**App KHÔNG gửi:** tên máy hay người dùng, ảnh màn hình, tên nhân vật game, token Telegram. Worker không lưu IP, chỉ lưu mã quốc gia do Cloudflare suy ra.

Người dùng được hỏi đồng ý ở lần mở đầu tiên và có thể tắt trong Cài đặt → Quyền riêng tư.

### B1. Repo GitHub riêng tư nhận thống kê

1. Tạo repo **Private**, ví dụ `quaytuong-stats`. Tích "Add a README" để repo có nhánh `main`.
2. Tạo token cho Worker: GitHub → Settings → Developer settings → **Fine-grained tokens** → Generate new token.
   - Repository access: **Only select repositories** → chọn `quaytuong-stats`.
   - Permissions → Repository permissions → **Contents: Read and write**. Mọi quyền khác để nguyên (No access).
   - Expiration: tối đa 1 năm. Đặt nhắc lịch để gia hạn.
   - Copy token (`github_pat_...`). Token này **chỉ dán vào Cloudflare** (bước B3), không để vào app hay git.

### B2. Cài Cloudflare Worker

1. Đăng ký tài khoản miễn phí tại https://dash.cloudflare.com.
2. Cài Node.js LTS (https://nodejs.org) nếu máy chưa có.
3. Mở cmd trong thư mục `quay-tuong\server\worker` rồi chạy:

```
npm install -D wrangler
npx wrangler login
npx wrangler d1 create quaytuong
```

4. Lệnh cuối in ra `database_id = "...."`. Dán giá trị này vào `wrangler.toml` (thay `<DAN_DATABASE_ID_VAO_DAY>`).
5. Trong `wrangler.toml`, sửa `GITHUB_REPO` thành `<user>/quaytuong-stats` và `CONFIG_URL` thành link raw ở bước A5. `CONFIG_URL` là tuỳ chọn; nó giúp Worker làm nguồn cấu hình dự phòng.
6. Tạo bảng:

```
npx wrangler d1 execute quaytuong --remote --file=schema.sql
```

### B3. Đặt bí mật và triển khai

```
npx wrangler secret put GITHUB_TOKEN
npx wrangler secret put ADMIN_TOKEN
npx wrangler deploy
```

- `GITHUB_TOKEN`: dán token ở bước B1.
- `ADMIN_TOKEN`: tự đặt một chuỗi dài bất kỳ. Nó dùng để chạy tổng hợp bằng tay.
- `deploy` in ra địa chỉ dạng `https://quaytuong.<ten-ban>.workers.dev`.

Kiểm tra: mở `https://quaytuong.<ten-ban>.workers.dev/v1/health` trên trình duyệt. Thấy `{"ok":true}` là được.

### B4. Nối app với Worker

Sửa `endpoints.py`:

```python
CONFIG_URLS = [
    "https://raw.githubusercontent.com/<user>/quaytuong-config/main/remote_config.signed.json",
    "https://quaytuong.<ten-ban>.workers.dev/v1/config",
]
TELEMETRY_URL = "https://quaytuong.<ten-ban>.workers.dev/v1/events"
```

Sau đó **build lại** (`build.bat`) và phát hành bản mới.

### B5. Xem thống kê

**Cách nhanh nhất: trang Dashboard** (số liệu tức thời, xem được cả trên điện thoại)

https://quaytuong.quaytuong-tool.workers.dev/dashboard

- Đăng nhập bằng `ADMIN_TOKEN`. Trình duyệt sẽ nhớ; bấm "Đăng xuất" để xoá.
- Chọn khoảng thời gian: Hôm nay / 7 / 30 / 90 ngày. Trang tự làm mới mỗi phút.
- Nội dung: người dùng (hôm nay, 7 ngày, 30 ngày, người mới), biểu đồ theo ngày và giờ cao điểm (giờ VN), tướng tuyển được và tướng được săn, lý do dừng bot, kết quả tự cập nhật, popup/quảng cáo/ủng hộ, màn hình, Windows, phiên bản, quốc gia, 40 sự kiện mới nhất.
- Sửa giao diện: `worker/src/dashboard.html`. Sửa số liệu: hàm `dashboardStats` trong `worker/src/index.js`. Sau khi sửa, chạy `npx wrangler deploy` (PowerShell, trong thư mục `server\worker`).

**Bản tổng hợp hằng ngày trên GitHub:**

Mỗi ngày lúc 07:15 giờ VN, Worker tổng hợp ngày hôm trước rồi đẩy lên repo riêng tư:

| File | Nội dung |
|---|---|
| `README.md` | Bảng tóm tắt hôm qua và 30 ngày gần nhất (xem ngay trên GitHub). |
| `daily/YYYY-MM-DD.json` | Chi tiết: người dùng hoạt động/mới/7 ngày/30 ngày, phiên, thời gian dùng, giờ cao điểm, lượt chạy, làm mới, gem, tướng tuyển/gặp/săn, lý do dừng, phiên bản, Windows, màn hình, RAM, ngôn ngữ, múi giờ, quốc gia, quảng cáo/popup/donate. |
| `raw/YYYY-MM-DD.jsonl` | Toàn bộ sự kiện thô (ẩn danh) để bạn tự phân tích thêm. |

Muốn tổng hợp ngay một ngày bất kỳ (ví dụ hôm nay, để thử):

```
curl -X POST -H "Authorization: Bearer <ADMIN_TOKEN>" "https://quaytuong.<ten-ban>.workers.dev/v1/admin/aggregate?day=2026-12-11"
```

Sự kiện thô trong Cloudflare được giữ 180 ngày (`RETENTION_DAYS`). Bản tổng hợp trên GitHub giữ mãi.

Gói miễn phí của Cloudflare (100.000 request/ngày, D1 5 GB) dư cho vài nghìn người dùng. App gom sự kiện và gửi 5 phút một lần.

---

## Bảo mật: tóm tắt

| Thứ | Ở đâu | Lên git? |
|---|---|---|
| Khoá ký bí mật | `%USERPROFILE%\.quaytuong\` | **KHÔNG** |
| Khoá công khai | `endpoints.py` | được |
| `remote_config.json` | `server\` | không (gitignore); bản `.signed.json` thì đăng công khai |
| GitHub token | chỉ trong Cloudflare secret | **KHÔNG** |
| ADMIN_TOKEN | chỉ trong Cloudflare secret | **KHÔNG** |
| Repo thống kê | GitHub **Private** | — |

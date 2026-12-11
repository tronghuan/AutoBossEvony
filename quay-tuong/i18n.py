"""
i18n.py
=======
Chữ hiển thị tiếng Việt / tiếng Anh. Dùng: tr("key", name=...).
"""

LANGUAGES = {"vi": "Tiếng Việt", "en": "English"}
_lang = "vi"

T = {
    # ---------------------------------------------------------------- chung
    "app_title": ("Quay Tướng Evony", "Evony General Spinner"),
    "tab_run": ("Chạy", "Run"),
    "tab_targets": ("Tướng cần tuyển", "Target generals"),
    "tab_settings": ("Cài đặt", "Settings"),
    "tab_telegram": ("Telegram", "Telegram"),
    "language": ("Ngôn ngữ", "Language"),
    "appearance": ("Giao diện", "Theme"),
    "appearance_dark": ("Tối", "Dark"),
    "appearance_light": ("Sáng", "Light"),
    "save": ("💾  Lưu", "💾  Save"),
    "saved": ("Đã lưu ✔", "Saved ✔"),
    "yes": ("Có", "Yes"),
    "no": ("Không", "No"),
    "close": ("Đóng", "Close"),
    "running_locked": ("Đang chạy — dừng bot trước khi đổi mục này.",
                       "Running — stop the bot before changing this."),
    "invalid_number": ("{field}: số không hợp lệ", "{field}: invalid number"),

    # ---------------------------------------------------------------- tab Chạy
    "btn_start": ("▶  BẮT ĐẦU", "▶  START"),
    "btn_stop": ("■  DỪNG", "■  STOP"),
    "btn_check": ("🔍  Kiểm tra màn hình", "🔍  Check screen"),
    "btn_open_logs": ("📂  Thư mục ảnh/log", "📂  Logs folder"),
    "stop_keys_hint": ("Phím dừng trong game: {keys}", "In-game stop keys: {keys}"),
    "status_idle": ("Sẵn sàng — mở bảng Tuyển mộ Tướng trong game rồi bấm BẮT ĐẦU",
                    "Ready — open the Recruit General panel in game, then press START"),
    "status_starting": ("Đang khởi động…", "Starting…"),
    "status_burst": ("Đang bấm Làm mới…", "Clicking Refresh…"),
    "status_checking": ("Đang kiểm tra tướng…", "Checking generals…"),
    "status_skip": ("Bỏ qua {name}", "Skipping {name}"),
    "status_recruiting": ("Đang tuyển {name}…", "Recruiting {name}…"),
    "status_stopped": ("Đã dừng: {reason}", "Stopped: {reason}"),
    "stat_refresh": ("Lần làm mới", "Refreshes"),
    "stat_gems": ("Gem đã dùng (≈)", "Gems spent (≈)"),
    "stat_speed": ("Giây / lần", "Sec / refresh"),
    "stat_skipped": ("Historic bỏ qua", "Historic skipped"),
    "stat_elapsed": ("Thời gian chạy", "Run time"),
    "progress_title": ("Tiến độ tuyển", "Recruit progress"),
    "progress_none": ("Chưa có tướng cần tuyển — thêm ở tab \"Tướng cần tuyển\".",
                      "No target generals — add some in the \"Target generals\" tab."),
    "target_done": ("✔ ĐỦ", "✔ DONE"),
    "banner_recruited": ("🎉  ĐÃ TUYỂN  {name}  —  {count}/{need}  —  lúc {time}",
                         "🎉  RECRUITED  {name}  —  {count}/{need}  —  at {time}"),
    "banner_found": ("👀  GẶP  {name}  —  bot đã dừng, hãy tuyển tay  —  lúc {time}",
                     "👀  FOUND  {name}  —  bot stopped, recruit manually  —  at {time}"),
    "history_title": ("Tướng Historic đã gặp", "Historic generals seen"),
    "history_only_recruit": ("Chỉ hiện tướng đã tuyển", "Recruited only"),
    "history_empty": ("Chưa gặp tướng Historic nào.", "No Historic general seen yet."),
    "history_clear": ("Xoá lịch sử", "Clear history"),
    "history_clear_confirm": ("Xoá toàn bộ lịch sử tướng đã gặp?", "Clear the whole history?"),
    "history_click_hint": ("Bấm dòng có 🖼 để mở ảnh chụp", "Click a 🖼 row to open its screenshot"),
    "action_skip": ("Bỏ qua", "Skipped"),
    "action_skip_noconfirm": ("Bỏ qua (game không hỏi)", "Skipped (no prompt)"),
    "action_recruit": ("ĐÃ TUYỂN", "RECRUITED"),
    "action_found": ("GẶP — tuyển tay", "FOUND — manual"),
    "action_done_skip": ("Đã đủ — bỏ qua", "Already done — skipped"),
    "log_title": ("Nhật ký", "Log"),

    # ---------------------------------------------------------------- kiểm tra màn hình
    "check_title": ("Kết quả kiểm tra", "Check result"),
    "chk_window": ("Cửa sổ game: {region}", "Game window: {region}"),
    "chk_refresh": ("Nút Làm mới: khớp {score:.2f} → bấm tại {pos}", "Refresh button: score {score:.2f} → click at {pos}"),
    "chk_scale": ("Tỉ lệ giao diện game: {scale:.0f}%", "Game UI scale: {scale:.0f}%"),
    "chk_confirm": ("Nút Confirm: {value}", "Confirm button: {value}"),
    "chk_historic": ("Tướng Historic đang hiện: {value}", "Historic generals shown: {value}"),
    "chk_portrait": ("Vị trí bấm ảnh tướng: {pos}", "Portrait click position: {pos}"),
    "chk_none": ("không có", "none"),
    "chk_ok": ("✔ Bot nhìn thấy bảng Tuyển mộ — sẵn sàng chạy.", "✔ Bot sees the Recruit panel — ready to run."),
    "chk_legend": ("Khung xanh lá = nút Làm mới · vàng = vùng đọc tên · tím = icon Historic · đỏ = Confirm · chữ thập xanh dương = chỗ bấm ảnh tướng",
                   "Green = Refresh · yellow = name area · magenta = Historic icon · red = Confirm · blue cross = portrait click"),

    # ---------------------------------------------------------------- tab Tướng cần tuyển
    "targets_hint": ("Gặp tướng có tên dưới đây (chưa đủ số lượng) bot sẽ tuyển; đủ rồi thì bỏ qua như tướng thường.\n"
                     "Tên phải giống tên hiển thị trong game (game tiếng Việt có thể khác tiếng Anh).",
                     "When a listed general shows up (and is not yet complete) the bot recruits it; once complete it is skipped.\n"
                     "Names must match the in-game name (it may differ between game languages)."),
    "col_name": ("Tên tướng", "General name"),
    "col_need": ("Cần", "Need"),
    "col_recruited": ("Đã tuyển", "Recruited"),
    "btn_add_target": ("＋  Thêm tướng", "＋  Add general"),
    "btn_reset_count": ("Đặt lại 0", "Reset to 0"),
    "btn_delete": ("Xoá", "Delete"),
    "confirm_reset": ("Đặt số đã tuyển của {name} về 0?", "Reset recruited count of {name} to 0?"),
    "auto_buy": ("Tự động mua khi gặp (Cancel → bấm ảnh tướng → Buy General Token)",
                 "Auto-buy when found (Cancel → click portrait → Buy General Token)"),
    "auto_buy_hint": ("Tắt: gặp tướng cần tuyển thì bot DỪNG để bạn tuyển tay.",
                      "Off: the bot STOPS when a target appears so you can recruit manually."),
    "name_empty": ("Tên tướng không được trống", "General name cannot be empty"),

    # ---------------------------------------------------------------- tab Cài đặt
    "sec_speed": ("Tốc độ", "Speed"),
    "burst": ("Số lần bấm Làm mới mỗi đợt", "Refresh clicks per burst"),
    "click_gap": ("Giây giữa 2 lần bấm", "Seconds between clicks"),
    "after_burst": ("Chờ sau mỗi đợt (giây)", "Wait after burst (s)"),
    "after_confirm": ("Chờ sau khi bấm Confirm (giây)", "Wait after Confirm (s)"),
    "confirm_wait": ("Chờ Confirm hiện ra tối đa (giây)", "Max wait for Confirm (s)"),
    "sec_gems": ("Gem", "Gems"),
    "gem_per_refresh": ("Gem mỗi lần làm mới", "Gems per refresh"),
    "gem_limit": ("Dừng khi đã dùng (gem, 0 = không giới hạn)", "Stop after spending (gems, 0 = no limit)"),
    "sec_detect": ("Nhận diện", "Detection"),
    "th_refresh": ("Độ khớp nút Làm mới", "Refresh button match"),
    "th_his_icon": ("Độ khớp icon Historic", "Historic icon match"),
    "th_confirm": ("Độ khớp nút Confirm", "Confirm button match"),
    "th_recruit": ("Độ khớp Cancel / ảnh tướng / Buy", "Cancel / portrait / Buy match"),
    "th_name": ("Độ giống tên (OCR)", "Name similarity (OCR)"),
    "name_width": ("Bề ngang ô tên đem đọc (px)", "Name area width (px)"),
    "scale": ("Tỉ lệ giao diện game (0 = tự dò, vd 0.8)", "Game UI scale (0 = auto, e.g. 0.8)"),
    "process_name": ("Tên tiến trình game", "Game process name"),
    "sec_keys": ("Phím dừng", "Stop keys"),
    "sec_sound": ("Âm thanh", "Sound"),
    "sound_enabled": ("Bật âm thanh", "Enable sound"),
    "sound_on_recruit": ("Khi tuyển được / gặp tướng", "On recruit / target found"),
    "sound_on_stop": ("Khi bot dừng", "When the bot stops"),
    "btn_test_recruit_sound": ("▶ Thử tiếng tuyển", "▶ Test recruit sound"),
    "btn_test_stop_sound": ("▶ Thử tiếng dừng", "▶ Test stop sound"),
    "sec_templates": ("Ảnh mẫu", "Template images"),
    "tpl_hint": ("Bot thử MỌI ảnh của mỗi mục. Game đổi ngôn ngữ (Anh ↔ Việt) hoặc ảnh không khớp → tự chụp ảnh mới rồi bấm \"Thêm ảnh\".",
                 "The bot tries EVERY image of each item. If the game language changes (EN ↔ VI) or matching fails, capture a new image and press \"Add image\"."),
    "tpl_refresh": ("Nút Làm mới / Refresh", "Refresh button"),
    "tpl_his_icon": ("Icon tướng Historic", "Historic general icon"),
    "tpl_his_plate": ("Ô tên Historic (lấy chiều cao)", "Historic name plate (height only)"),
    "tpl_confirm": ("Nút Confirm (cảnh báo)", "Confirm button (warning)"),
    "tpl_cancel": ("Nút Cancel (cảnh báo)", "Cancel button (warning)"),
    "tpl_buy": ("Nút Buy General Token", "Buy General Token button"),
    "tpl_portrait": ("Ảnh tướng (học chỗ bấm)", "Portrait (learns click spot)"),
    "tpl_default": ("mặc định", "default"),
    "btn_add_image": ("＋ Thêm ảnh", "＋ Add image"),
    "tpl_remove": ("Bỏ ảnh này?", "Remove this image?"),
    "btn_defaults": ("Khôi phục mặc định", "Restore defaults"),
    "confirm_defaults": ("Đưa mọi cài đặt (trừ tướng cần tuyển, Telegram) về mặc định?",
                         "Reset all settings (except targets and Telegram) to defaults?"),

    # ---------------------------------------------------------------- tab Telegram
    "tg_enabled": ("Gửi thông báo qua Telegram", "Send Telegram notifications"),
    "tg_token": ("Bot token", "Bot token"),
    "tg_chat_id": ("Chat ID", "Chat ID"),
    "tg_show": ("Hiện", "Show"),
    "tg_get_chat": ("Lấy Chat ID tự động", "Detect Chat ID"),
    "tg_events": ("Gửi khi", "Send when"),
    "tg_on_recruit": ("Tuyển được tướng", "A general is recruited"),
    "tg_on_found": ("Gặp tướng cần tuyển (tự mua tắt)", "A target is found (auto-buy off)"),
    "tg_on_stop": ("Bot dừng (kể cả lỗi)", "The bot stops (incl. errors)"),
    "tg_send_photo": ("Kèm ảnh chụp màn hình", "Attach screenshot"),
    "tg_test": ("📨  Gửi thử", "📨  Send test"),
    "tg_guide": ("Cách cài đặt:\n"
                 "1. Trong Telegram, nhắn @BotFather → /newbot → đặt tên → nhận Bot token, dán vào ô trên.\n"
                 "2. Mở bot vừa tạo, bấm Start (hoặc nhắn 1 tin bất kỳ).\n"
                 "3. Bấm \"Lấy Chat ID tự động\" → bấm \"Gửi thử\" → bấm Lưu.\n"
                 "Gửi vào nhóm: thêm bot vào nhóm, nhắn 1 tin trong nhóm rồi lấy Chat ID.",
                 "Setup:\n"
                 "1. In Telegram, message @BotFather → /newbot → choose a name → copy the Bot token above.\n"
                 "2. Open your new bot and press Start (or send any message).\n"
                 "3. Press \"Detect Chat ID\" → \"Send test\" → Save.\n"
                 "For a group: add the bot to the group, send a message there, then detect the Chat ID."),
    "tg_test_msg": ("✅ Quay Tướng Evony: kết nối Telegram thành công!", "✅ Evony General Spinner: Telegram works!"),
    "tg_ok": ("Đã gửi ✔", "Sent ✔"),
    "tg_fail": ("Lỗi: {err}", "Error: {err}"),
    "tg_need_token": ("Nhập Bot token trước", "Enter the Bot token first"),
    "tg_chat_found": ("Tìm thấy: {chat}", "Found: {chat}"),
    "tg_chat_none": ("Chưa thấy tin nhắn nào — hãy nhắn cho bot 1 tin rồi thử lại",
                     "No messages yet — send your bot a message and try again"),
    "tg_msg_recruit": ("🎉 Đã tuyển {name} ({count}/{need})", "🎉 Recruited {name} ({count}/{need})"),
    "tg_msg_found": ("👀 Gặp {name} — bot đã dừng để bạn tuyển tay", "👀 {name} found — bot stopped for manual recruit"),
    "tg_msg_stop": ("⏹ Bot dừng: {reason}\nLàm mới {refreshes} lần · ≈{gems} gem · bỏ qua {skipped} Historic",
                    "⏹ Bot stopped: {reason}\n{refreshes} refreshes · ≈{gems} gems · {skipped} Historic skipped"),

    # ---------------------------------------------------------------- từ xa: cập nhật, quảng cáo, donate
    "tab_donate": ("❤ Ủng hộ", "❤ Donate"),
    "update_available": ("🔔 Có bản mới {v}", "🔔 New version {v}"),
    "update_download": ("Mở trang tải về", "Open the download page"),
    "update_forced": ("Phiên bản này đã cũ — hãy cập nhật lên {v} để tiếp tục dùng.",
                      "This version is outdated — please update to {v} to keep using the app."),
    # tự cập nhật
    "upd_current": ("Bạn đang dùng bản {v}", "You are using version {v}"),
    "upd_auto": ("⬇  Cập nhật tự động", "⬇  Update automatically"),
    "upd_manual": ("Tải về thủ công", "Download manually"),
    "upd_later": ("Để sau", "Later"),
    "upd_open_guide": ("📖  Hướng dẫn cập nhật thủ công", "📖  Manual update guide"),
    "upd_stop_bot_first": ("Hãy dừng bot trước khi cập nhật.", "Stop the bot before updating."),
    "upd_downloading": ("Đang tải bản mới… {done} / {total} MB", "Downloading… {done} / {total} MB"),
    "upd_restarting": ("Đã tải và kiểm tra xong. App sẽ tự đóng và mở lại sau khi cập nhật…",
                       "Downloaded and verified. The app will close and reopen after updating…"),
    "upd_applying": ("Đang cập nhật lên bản {v}", "Updating to version {v}"),
    "upd_step_wait": ("Đang chờ app cũ đóng…", "Waiting for the old app to close…"),
    "upd_step_backup": ("Đang cất bản cũ (để khôi phục nếu lỗi)…", "Backing up the old version…"),
    "upd_step_copy": ("Đang chép bản mới…", "Copying the new version…"),
    "upd_step_verify": ("Đang kiểm tra bản mới…", "Checking the new version…"),
    "upd_step_start": ("Đang mở bản mới…", "Starting the new version…"),
    "upd_step_rollback": ("Có lỗi — đang khôi phục bản cũ…", "Something failed — restoring the old version…"),
    "upd_success": ("✅ Đã cập nhật thành công lên bản {v} (từ {old}).\nCài đặt và lịch sử của bạn được giữ nguyên.",
                    "✅ Updated to version {v} (from {old}).\nYour settings and history were kept."),
    "upd_failed_title": ("⚠ Cập nhật tự động không thành công", "⚠ Automatic update failed"),
    "upd_rolled_back": ("App vẫn ở bản cũ và dùng bình thường. ", "The app is still on the old version and works normally. "),
    "upd_manual_hint": ("Vui lòng cập nhật thủ công: bấm nút bên dưới để xem hướng dẫn và tải bản mới.",
                        "Please update manually: press the button below for the guide and the download."),
    "upd_rollback_failed": ("Không khôi phục được bản cũ trong thư mục:\n{dir}\n"
                            "Hãy tải lại bản mới và giải nén đè vào thư mục này (cài đặt của bạn vẫn còn).",
                            "Could not restore the old version in:\n{dir}\n"
                            "Download the new version again and extract it over this folder (your settings are kept)."),
    "upd_err_not_frozen": ("Đang chạy từ mã nguồn — tự cập nhật chỉ dùng cho bản QuayTuong.exe.",
                           "Running from source — automatic update only works for QuayTuong.exe."),
    "upd_err_no_package": ("Bản này chưa hỗ trợ tự cập nhật — hãy tải về thủ công.",
                           "This release does not support automatic update — please download it manually."),
    "upd_err_no_write": ("Không có quyền ghi vào thư mục app:\n{dir}\n(Ví dụ app đặt trong Program Files). "
                         "Hãy chuyển thư mục app sang nơi khác như D:\\QuayTuong.",
                         "No permission to write to the app folder:\n{dir}\n(e.g. inside Program Files). "
                         "Move the app folder somewhere else such as D:\\QuayTuong."),
    "upd_err_disk": ("Ổ đĩa không đủ chỗ trống (cần khoảng {detail}).", "Not enough disk space (about {detail} needed)."),
    "upd_err_download": ("Tải bản mới thất bại (mạng chập chờn hoặc bị chặn).",
                         "Downloading the new version failed (network problem or blocked)."),
    "upd_err_cancelled": ("Đã huỷ cập nhật.", "Update cancelled."),
    "upd_err_checksum": ("File tải về bị hỏng hoặc không đúng bản phát hành (mã kiểm tra không khớp) — đã huỷ để an toàn.",
                         "The downloaded file is damaged or not the official release (checksum mismatch) — cancelled for safety."),
    "upd_err_bad_package": ("Gói cập nhật không đúng cấu trúc.", "The update package is malformed."),
    "upd_err_old_running": ("App cũ không đóng được để thay thế.", "The old app could not be closed."),
    "upd_err_replace": ("Không thay được file của app (có thể phần mềm diệt virus đang khoá file).",
                        "Could not replace the app files (an antivirus may be locking them)."),
    "upd_err_selftest": ("Bản mới không qua được bước kiểm tra sau khi cài.",
                         "The new version failed its post-install check."),
    "upd_err_start": ("Bản mới không khởi động được (có thể bị phần mềm diệt virus chặn).",
                      "The new version did not start (it may be blocked by an antivirus)."),
    "upd_err_version": ("Sau khi cập nhật, phiên bản không đúng như mong đợi.",
                        "After updating, the version is not the expected one."),
    "ad_label": ("Quảng cáo", "Sponsored"),
    "donate_intro": ("Tool miễn phí. Nếu thấy hữu ích, bạn có thể ủng hộ tác giả ❤",
                     "This tool is free. If it helps you, consider supporting the author ❤"),
    "donate_empty": ("Chưa có thông tin ủng hộ.", "No donation info yet."),
    "donate_bank": ("Ngân hàng", "Bank"),
    "account_number": ("Số tài khoản", "Account number"),
    "account_name": ("Chủ tài khoản", "Account name"),
    "transfer_note": ("Nội dung chuyển khoản", "Transfer note"),
    "phone": ("Số điện thoại", "Phone"),
    "copy": ("Chép", "Copy"),
    "copied": ("Đã chép: {value}", "Copied: {value}"),
    "donate_open_paypal": ("Mở PayPal", "Open PayPal"),

    # ---------------------------------------------------------------- quyền riêng tư
    "sec_privacy": ("Quyền riêng tư", "Privacy"),
    "consent_title": ("Giúp cải thiện Quay Tướng", "Help improve the General Spinner"),
    "consent_text": ("App có thể gửi THỐNG KÊ ẨN DANH về cách dùng: mã máy ngẫu nhiên, phiên bản app, Windows, "
                     "độ phân giải màn hình, thời gian chạy, số lần làm mới, tướng gặp/tuyển, lỗi gặp phải.\n\n"
                     "KHÔNG gửi: tên máy/người dùng, ảnh màn hình, tên nhân vật game, token Telegram.\n\n"
                     "Bạn có thể tắt bất cứ lúc nào trong Cài đặt → Quyền riêng tư.",
                     "The app can send ANONYMOUS usage statistics: a random install id, app version, Windows, "
                     "screen resolution, run time, refresh counts, generals seen/recruited, errors.\n\n"
                     "It does NOT send: computer/user names, screenshots, game character names, Telegram token.\n\n"
                     "You can turn this off any time in Settings → Privacy."),
    "consent_yes": ("Đồng ý", "Allow"),
    "consent_no": ("Không", "No thanks"),
    "telemetry_switch": ("Gửi thống kê ẩn danh", "Send anonymous statistics"),
    "telemetry_off_build": ("Bản này chưa cấu hình nơi nhận thống kê — không gửi gì.",
                            "This build has no statistics endpoint — nothing is sent."),

    # ---------------------------------------------------------------- nhật ký engine
    "log_start": ("Bắt đầu. Cần tuyển: {targets}", "Started. Targets: {targets}"),
    "log_refresh_found": ("Nút Làm mới ở {pos} (khớp {score:.2f}, tỉ lệ {scale:.0%})",
                          "Refresh button at {pos} (score {score:.2f}, scale {scale:.0%})"),
    "log_historic": ("Thấy tướng Historic (icon {score:.2f}) → tên: {name}", "Historic general (icon {score:.2f}) → name: {name}"),
    "log_skip": ("Bỏ qua {name} (bỏ qua {skipped}, làm mới {refreshes})", "Skip {name} ({skipped} skipped, {refreshes} refreshes)"),
    "log_skip_noconfirm": ("Bấm Làm mới để bỏ qua {name} nhưng không hiện Confirm — game đã làm mới thẳng",
                           "Refreshed to skip {name} but no Confirm appeared — game refreshed directly"),
    "log_done_skip": ("{name} đã tuyển đủ → bỏ qua", "{name} already complete → skip"),
    "log_epic": ("Cảnh báo nhưng không có icon Historic (tướng Epic) → bấm Confirm",
                 "Warning without Historic icon (Epic general) → Confirm"),
    "log_target": ("GẶP TƯỚNG CẦN TUYỂN: {name} (đọc được: {text})", "TARGET FOUND: {name} (read: {text})"),
    "log_cancel": ("Bấm Cancel", "Click Cancel"),
    "log_portrait": ("Bấm ảnh tướng {name}", "Click portrait of {name}"),
    "log_buy": ("Bấm Buy General Token", "Click Buy General Token"),
    "log_recruited": ("ĐÃ TUYỂN {name}: {count}/{need}", "RECRUITED {name}: {count}/{need}"),
    "log_remaining": ("Còn cần: {rest}", "Still needed: {rest}"),
    "log_portrait_learned": ("Lưu vị trí ảnh tướng {off}", "Saved portrait position {off}"),
    "log_refresh_moved": ("Nút Làm mới đổi chỗ → tìm lại", "Refresh button moved → locating again"),
    "log_not_found": ("Không thấy {what}. Ảnh: {shot}", "{what} not found. Screenshot: {shot}"),
    "log_stopped": ("DỪNG: {reason}", "STOPPED: {reason}"),
    "log_total": ("Tổng: làm mới {refreshes} lần ({per:.2f}s/lần), ≈{gems} gem, bỏ qua {skipped} Historic",
                  "Total: {refreshes} refreshes ({per:.2f}s each), ≈{gems} gems, {skipped} Historic skipped"),

    # ---------------------------------------------------------------- lý do dừng
    "stop_user": ("Bạn bấm Dừng", "Stop pressed"),
    "stop_key": ("Nhấn phím {key}", "{key} pressed"),
    "stop_failsafe": ("Chuột ở góc màn hình (failsafe)", "Mouse in screen corner (failsafe)"),
    "stop_no_game": ("Không thấy cửa sổ {proc} — game chưa mở hoặc đang thu nhỏ", "No {proc} window — game not open or minimized"),
    "stop_no_refresh": ("Không thấy nút Làm mới (khớp {score:.2f}) — chưa mở bảng Tuyển mộ? Ảnh: {shot}",
                        "Refresh button not found (score {score:.2f}) — Recruit panel not open? Screenshot: {shot}"),
    "stop_ocr_empty": ("Thấy tướng Historic nhưng không đọc được tên. Ảnh: {shot}",
                       "Historic general seen but its name could not be read. Screenshot: {shot}"),
    "stop_no_buy": ("Không thấy nút Buy General Token — hãy tuyển tay", "Buy General Token not found — recruit manually"),
    "stop_buy_still": ("Đã bấm Buy nhưng nút vẫn còn (thiếu vàng?). Ảnh: {shot}",
                       "Buy clicked but the button is still there (not enough gold?). Screenshot: {shot}"),
    "stop_found_manual": ("Gặp {name} — tự mua đang tắt, hãy tuyển tay", "{name} found — auto-buy is off, recruit manually"),
    "stop_all_done": ("Đã tuyển đủ mọi tướng 🎉", "All targets recruited 🎉"),
    "stop_no_targets": ("Không còn tướng nào cần tuyển (thêm tướng hoặc đặt lại số đã tuyển)",
                        "Nothing left to recruit (add a general or reset counts)"),
    "stop_gem_limit": ("Đã dùng ≈{gems} gem, chạm giới hạn {limit}", "Spent ≈{gems} gems, reached the {limit} limit"),
    "stop_error": ("Lỗi: {err}", "Error: {err}"),
}


def set_language(lang):
    global _lang
    _lang = lang if lang in LANGUAGES else "vi"


def get_language():
    return _lang


def tr(key, **kw):
    pair = T.get(key)
    if pair is None:
        return key
    text = pair[0] if _lang == "vi" else pair[1]
    if kw:
        try:
            return text.format(**kw)
        except (KeyError, ValueError, IndexError):
            return text
    return text

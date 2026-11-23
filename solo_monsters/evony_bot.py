"""
evony_bot.py
============
Bot SOLO GOBLIN cho Evony: lấy tọa độ Golden Goblin từ evonai.app, đánh solo
với tối đa MAX_MARCHES đạo quân cùng lúc, hết danh sách thì tự lấy danh sách mới.

Chạy:
    uv run python evony_bot.py           # chạy bot
    uv run python evony_bot.py --check   # kiểm tra (không click): cửa sổ game,
                                         # độ khớp ảnh mẫu, kết nối Chrome
    uv run python evony_bot.py --test-jump             # thử dịch chuyển tới tọa độ
                                                       # ngẫu nhiên, KHÔNG nhảy thật
    uv run python evony_bot.py --test-jump --drags 4   # ép kéo thành 4 lần, KHÔNG nhảy thật
    uv run python evony_bot.py --test-jump --x 500 --y 600 --confirm   # nhảy thật
Sau khi chạy: chuyển sang game, nhấn F4 (config.HOTKEY_NAME) -> bíp -> bắt đầu.
Nhấn F4 lần nữa -> bíp -> dừng. Kéo chuột vào góc màn hình chính cũng dừng bot.
"""

import ctypes

# Phải đặt TRƯỚC khi import pyautogui: dùng tọa độ pixel thật trên mọi màn hình
# (laptop scale 125% + màn hình rời 100% vẫn khớp tọa độ chụp/click).
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

import argparse
import logging
import os
import random
import sys
import threading
import time
import winsound

import pyautogui
import win32api
import win32con

import bot_memory
import config
import image_processor as img_proc
import jump_to_boss
import march_time_reader
import window_locator

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def start_hotkey_watcher():
    """
    Luồng nền theo dõi phím config.HOTKEY_NAME (mặc định F4) ở bất kỳ cửa sổ nào:
      - nhấn lần 1: kêu bíp -> bắt đầu chạy bot
      - nhấn lần 2: kêu bíp -> dừng bot ngay
    Trả về threading.Event được set khi nhấn lần 1.
    """
    name = config.HOTKEY_NAME
    vk = getattr(win32con, f"VK_{name}")
    started = threading.Event()

    def _watch():
        was_down = True   # bỏ qua nếu phím đang được giữ lúc khởi động
        while True:
            down = bool(win32api.GetAsyncKeyState(vk) & 0x8000)
            if down and not was_down:          # chỉ tính lúc vừa nhấn xuống
                if not started.is_set():
                    winsound.Beep(1000, 200)
                    logger.info(f"Đã nhấn {name} -> BẮT ĐẦU.")
                    started.set()
                else:
                    winsound.Beep(500, 400)
                    logger.warning(f"Đã nhấn {name} -> DỪNG BOT.")
                    jump_to_boss.release_mouse()   # phòng khi đang giữ chuột để kéo thành
                    logging.shutdown()
                    os._exit(0)
            was_down = down
            time.sleep(0.05)

    threading.Thread(target=_watch, daemon=True).start()
    return started


class EvonyAutoBot:
    """Bot săn Golden Goblin tự động cho game Evony."""

    def __init__(self):
        pyautogui.FAILSAFE = config.ENABLE_FAILSAFE
        pyautogui.PAUSE = config.UI_CLICK_DELAY

        self.running = True
        self.coordinates_list = list(config.COORDINATES_LIST)
        self.march_time_oneway = None   # thời gian hành quân 1 chiều đọc ở Step11
        self.march_panel_ok = False     # đọc được bảng "Hành quân x/6" ở lần kiểm tra gần nhất
        self.last_boss_pos = None
        self.reached_target = False     # lượt hiện tại đã bay tới tọa độ boss (qua Step5)

        # Nhớ giữa các lần chạy: boss đã đánh + vị trí nút đã học
        self.history = bot_memory.HuntHistory(config.HUNTED_MEMORY_MINUTES)
        self.positions = (bot_memory.PositionMemory(config.LEARN_CONFIRM_COUNT,
                                                    config.LEARN_RECHECK_EVERY)
                          if config.LEARN_POSITIONS else None)

        # Ước lượng giờ về của từng đạo quân - chỉ dùng khi không đọc được
        # bộ đếm "Hành quân x/6" trên màn hình
        self.slot_busy_until = [0.0] * max(1, config.MAX_MARCHES)

        self.game_window = window_locator.find_game_window()
        if self.game_window is None:
            raise SystemExit("Không tìm thấy cửa sổ game. Mở game rồi chạy lại.")
        logger.info(f"Cửa sổ game: {self.game_window}")
        self.jumper = jump_to_boss.BossJumper(self)

    # ======================================================
    # CỬA SỔ GAME & CLICK
    # ======================================================
    def _refresh_window(self):
        """Cập nhật vị trí cửa sổ game (phòng khi cửa sổ bị di chuyển)."""
        gw = window_locator.find_game_window()
        if gw is not None:
            self.game_window = gw

    def _client_region(self):
        return self.game_window.region

    def _ensure_game_active(self):
        window_locator.activate_window(self.game_window)
        time.sleep(0.3)

    def _click_at(self, x, y, description="điểm"):
        """
        Đưa chuột thật tới (x, y) (game đọc vị trí chuột để hiện menu/hover),
        rồi gửi click qua window message để click chắc chắn "ăn" vào game.
        """
        try:
            pyautogui.moveTo(x, y, duration=0.2)
            time.sleep(0.3)
        except pyautogui.FailSafeException:
            raise
        except Exception as e:
            logger.warning(f"  Không di chuyển được chuột tới ({x},{y}): {e}")
        logger.info(f"  click -> {description} ({x}, {y})")
        return window_locator.click_window(self.game_window, x, y)

    def _find_with_retry(self, template_path, region=None, desc="element",
                         attempts=3, delay=0.8, confidence=None):
        """Tìm template, thử lại vài lần để chờ UI load / animation."""
        if confidence is None:
            confidence = config.IMAGE_CONFIDENCE
        for _ in range(attempts):
            window_locator.ensure_foreground(self.game_window)
            pos = img_proc.find_image_on_screen(template_path, region, confidence)
            if pos:
                return pos
            time.sleep(delay)
        logger.warning(f"Không tìm thấy: {desc} ({os.path.basename(template_path)})")
        return None

    def _locate(self, name, template_path, desc, **kwargs):
        """
        Vị trí nút cố định `name` (vd "Step5"):
          - đã học chắc chắn (config.LEARN_CONFIRM_COUNT lần cùng vị trí)
            -> trả thẳng tọa độ, không chụp màn hình.
          - chưa -> tìm bằng ảnh như thường rồi ghi nhận vị trí để học.
        """
        learn = self.positions is not None and name in config.LEARN_STEPS
        if learn:
            pos = self.positions.learned(name, self.game_window)
            if pos:
                window_locator.ensure_foreground(self.game_window)
                time.sleep(config.LEARNED_CLICK_DELAY)
                logger.info(f"  {desc}: dùng tọa độ đã học {pos}")
                return pos
        pos = self._find_with_retry(template_path, self._client_region(), desc, **kwargs)
        if learn:
            if pos:
                self.positions.record(name, self.game_window, pos)
            else:
                self.positions.forget(name, self.game_window)
        return pos

    # ======================================================
    # LUỒNG SĂN 1 BOSS
    # ======================================================
    # -- BƯỚC 1: Nhấn vùng tọa độ (X/Y) trên World Map -> mở popup --
    def open_coord_popup(self, x: int, y: int) -> bool:
        logger.info(f"Đang tới tọa độ {x}, {y}")
        bar = self._locate("Step1", config.COORD_BAR, "vùng tọa độ (Step1)",
                           confidence=config.COORD_BAR_CONFIDENCE)
        if not bar:
            logger.error("Không tìm thấy vùng tọa độ trên màn hình (Step1).")
            return False
        dx, dy = config.COORD_BAR_CLICK_OFFSET
        s = config.TEMPLATE_SCALE
        self._ensure_game_active()
        pyautogui.click(bar[0] + int(dx * s), bar[1] + int(dy * s))
        time.sleep(config.UI_CLICK_DELAY)
        return True

    # -- BƯỚC 2: Chờ popup nhập tọa độ --
    def wait_coord_popup(self) -> bool:
        self.popup_pos = self._locate("Step2", config.COORD_POPUP,
                                      "popup nhập tọa độ (Step2)", attempts=5, delay=0.8)
        if not self.popup_pos:
            logger.error("Popup nhập tọa độ không hiện ra (Step2).")
            return False
        return True

    # -- BƯỚC 3-4: Nhập tọa độ X, Y (click ô -> select-all -> gõ) --
    def _input_field(self, template, value, desc) -> bool:
        """
        Số trong ô đổi liên tục nên không tìm ô trên màn hình: lấy vị trí ô
        bên trong ảnh Step2 rồi cộng vào vị trí popup. Không được thì tìm
        ô trên màn hình như cách cũ.
        """
        logger.info(f"Nhập {desc} = {value}")
        score, inner = img_proc.match_template(
            img_proc.load_template_bgr(config.COORD_POPUP), template)
        if inner is not None and score >= 0.9:
            popup = img_proc.load_template(config.COORD_POPUP)
            fx = self.popup_pos[0] - popup.shape[1] // 2 + inner[0]
            fy = self.popup_pos[1] - popup.shape[0] // 2 + inner[1]
        else:
            field = self._find_with_retry(template, self._client_region(), f"ô nhập {desc}")
            if not field:
                return False
            fx, fy = field
        self._ensure_game_active()
        pyautogui.click(fx, fy)
        time.sleep(0.3)
        pyautogui.typewrite(str(value), interval=0.05)
        time.sleep(config.UI_CLICK_DELAY)
        return True

    # -- BƯỚC 5: Bấm nút "Tiến hành" --
    def confirm_search(self) -> bool:
        confirm = self._locate("Step5", config.SEARCH_CONFIRM, "nút Tiến hành (Step5)")
        if not confirm:
            logger.error("Không tìm thấy nút Tiến hành (Step5).")
            return False
        self._ensure_game_active()
        pyautogui.click(confirm[0], confirm[1])
        self.reached_target = True   # bản đồ đã bay tới tọa độ boss
        logger.info(f"Đã xác nhận tọa độ. Chờ bản đồ load ({config.MAP_LOAD_DELAY}s)...")
        time.sleep(config.MAP_LOAD_DELAY)
        return True

    # -- BƯỚC 6: Tìm boss --
    def verify_boss(self) -> bool:
        region = self._client_region()
        for tpl in config.BOSS_TEMPLATES:
            pos = self._find_with_retry(tpl, region, "boss (Step6)", attempts=2,
                                        delay=0.8, confidence=config.BOSS_CONFIDENCE)
            if pos:
                self.last_boss_pos = pos
                logger.info(f"Tìm thấy boss tại {pos}.")
                return True
        logger.error("Không tìm thấy boss -> bỏ qua tọa độ này.")
        return False

    def _default_boss_pos(self):
        """Tâm CENTER_REGION (theo vùng client game) + BOSS_OFFSET."""
        rx, ry, rw, rh = config.CENTER_REGION
        dx, dy = config.BOSS_OFFSET
        return (self.game_window.left + rx + rw // 2 + dx,
                self.game_window.top + ry + rh // 2 + dy)

    # -- BƯỚC 7: Click boss -> menu -> nút "Tấn công" --
    def attack_from_boss_menu(self) -> bool:
        boss_pos = self.last_boss_pos or self._default_boss_pos()
        self._ensure_game_active()

        # Menu có thể cần vài giây mới hiện / click đầu chưa "ăn" -> thử 4 lần
        action = None
        for i in range(4):
            logger.info(f"  Click vào boss lần {i + 1}/4 tại {boss_pos}")
            self._click_at(boss_pos[0], boss_pos[1], "con boss")
            time.sleep(1)
            action = self._find_with_retry(config.BOSS_ACTION_MENU, self._client_region(),
                                           "nút Tấn công trong menu boss (Step7)",
                                           attempts=2, delay=0.8)
            if action:
                break
        if not action:
            logger.error("Không tìm thấy nút Tấn công quanh boss sau 4 lần click.")
            return False
        self._click_at(action[0], action[1], "nút Tấn công (Step7)")
        time.sleep(config.UI_CLICK_DELAY)
        return True

    # -- BƯỚC 8: Chọn "Tấn công" (solo) --
    def select_solo_attack(self) -> bool:
        solo = self._locate("Step8", config.SOLO_ATTACK_BUTTON, "nút Tấn công solo (Step8)")
        if not solo:
            logger.error("Không tìm thấy nút Tấn công solo (Step8).")
            return False
        self._click_at(solo[0], solo[1], "nút Tấn công solo (Step8)")
        time.sleep(config.UI_CLICK_DELAY)
        return True

    # -- BƯỚC 11: Đọc thời gian hành quân rồi bấm "Hành quân" --
    def click_march(self) -> bool:
        march = self._locate("Step11", config.MARCH_BUTTON, "nút Hành quân (Step11)")
        if not march:
            logger.error("Không tìm thấy nút Hành quân (Step11).")
            return False
        # Thời gian hành quân (đọc bằng Gemini/RapidOCR) chỉ cần khi KHÔNG đọc
        # được bảng "Hành quân x/6" -> bình thường bỏ qua cho nhanh.
        if not self.march_panel_ok:
            try:
                self._ensure_game_active()
                self.march_time_oneway = march_time_reader.read_march_time(self._client_region())
                if self.march_time_oneway:
                    logger.info(f"Thời gian hành quân 1 chiều: {self.march_time_oneway}s")
            except Exception as e:
                logger.warning(f"Lỗi khi đọc thời gian hành quân: {e}")
        self._click_at(march[0], march[1], "nút Hành quân (Step11)")
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã xuất quân.")
        return True

    # -- BƯỚC 12: Popup xác nhận (chỉ hiện khi boss mạnh hơn quân) - không bắt buộc --
    def confirm_after_march(self) -> bool:
        confirm = self._find_with_retry(config.MARCH_CONFIRM, self._client_region(),
                                        "nút xác nhận (Step12)", attempts=3, delay=0.8)
        if confirm:
            self._click_at(confirm[0], confirm[1], "nút xác nhận (Step12)")
            time.sleep(config.UI_CLICK_DELAY)
        return True

    # -- BƯỚC 13: Nhấn Step13 để về bản đồ chính trước khi sang boss mới --
    def click_after_confirm(self) -> bool:
        time.sleep(config.AFTER_CONFIRM_DELAY)
        btn = self._locate("Step13", config.AFTER_CONFIRM_BUTTON, "nút về bản đồ (Step13)",
                           attempts=3, delay=0.8, confidence=config.AFTER_CONFIRM_CONFIDENCE)
        if not btn:
            return False
        self._click_at(btn[0], btn[1], "nút về bản đồ (Step13)")
        time.sleep(config.UI_CLICK_DELAY)
        return True

    def hunt_boss(self, x: int, y: int) -> bool:
        """Step1 -> 5 (tới tọa độ), 6 (tìm boss), 7-8 (tấn công solo), 11-12 (xuất quân)."""
        self.last_boss_pos = None
        self.reached_target = False
        return (self.open_coord_popup(x, y)
                and self.wait_coord_popup()
                and self._input_field(config.COORD_FIELD_X, x, "X (Step3)")
                and self._input_field(config.COORD_FIELD_Y, y, "Y (Step4)")
                and self.confirm_search()
                and self.verify_boss()
                and self.attack_from_boss_menu()
                and self.select_solo_attack()
                and self.click_march()
                and self.confirm_after_march())

    def test_jump(self, x: int, y: int, confirm: bool, min_drags: int = 0) -> bool:
        """Thử dịch chuyển: bay tới (x, y) rồi nhảy cạnh giữa màn hình, coi đó là quái."""
        if not (self.open_coord_popup(x, y)
                and self.wait_coord_popup()
                and self._input_field(config.COORD_FIELD_X, x, "X (Step3)")
                and self._input_field(config.COORD_FIELD_Y, y, "Y (Step4)")
                and self.confirm_search()):
            return False
        gw = self.game_window
        return self.jumper.jump_near((gw.left + gw.width // 2, gw.top + gw.height // 2),
                                     confirm=confirm, min_drags=min_drags)

    # ======================================================
    # QUẢN LÝ ĐẠO QUÂN
    # ======================================================
    def _mark_march_sent(self):
        """
        Ghi nhận ước lượng giờ về (2 x thời gian hành quân + đánh + buffer).
        Chỉ dùng khi KHÔNG đọc được bộ đếm "Hành quân x/6" trên màn hình.
        """
        T = self.march_time_oneway
        busy = (2 * T + config.BATTLE_DURATION + config.MARCH_WAIT_BUFFER) if T \
            else config.MARCH_DEFAULT_ROUNDTRIP
        slot = self.slot_busy_until.index(min(self.slot_busy_until))
        self.slot_busy_until[slot] = time.time() + busy
        self.march_time_oneway = None

    def _read_march_status(self):
        """
        Kết hợp bộ đếm "Hành quân x/y" (OCR) và số icon ▶▶ / « trên bảng.
        Lấy số LỚN HƠN làm số đạo đang đi để không bao giờ gửi quá số đường.

        Returns:
            (đang đi, tối đa, mô tả) hoặc None nếu không đọc được gì.
        """
        window_locator.ensure_foreground(self.game_window)
        panel = img_proc.take_screenshot(march_time_reader.march_panel_area(self._client_region()))
        count = march_time_reader.read_march_count(panel)
        icons = march_time_reader.count_march_icons(panel)
        self.march_panel_ok = bool(count) or icons is not None

        if count:
            used, total = count
            if icons is None:
                return used, total, f"bộ đếm {used}/{total}"
            if icons != used:
                logger.warning(f"Bộ đếm {used}/{total} khác số icon ({icons}) -> lấy số lớn hơn.")
            return max(used, icons), total, f"bộ đếm {used}/{total}, {icons} icon"
        if icons is not None:
            return icons, config.MAX_MARCHES, f"{icons} icon, không đọc được bộ đếm"
        return None

    def _wait_free_march(self) -> bool:
        """
        Chờ tới khi còn đường hành quân trống.
        Ưu tiên đọc bộ đếm "Hành quân x/y" trong game: x < y -> đi tiếp.
        Không đọc được -> dùng ước lượng giờ về của từng đạo quân.
        """
        last_msg = None
        while self.running:
            status = self._read_march_status()
            if status:
                used, total, detail = status
                if used < total:
                    logger.info(f"Đang đi {used}/{total} ({detail}) -> còn đường trống, đi tiếp.")
                    return True
                msg = f"Đang đi {used}/{total} ({detail}) -> đủ đường, chờ đạo quân về..."
            else:
                if min(self.slot_busy_until) <= time.time():
                    logger.info("Không đọc được bộ đếm Hành quân -> theo ước lượng còn đạo rảnh.")
                    return True
                msg = "Không đọc được bộ đếm Hành quân, theo ước lượng đủ đường -> chờ..."
            if msg != last_msg:
                logger.info(msg)
                last_msg = msg
            time.sleep(config.MARCH_CHECK_INTERVAL)
        return False

    # ======================================================
    # VÒNG LẶP CHÍNH
    # ======================================================
    def run(self):
        logger.info("=" * 55)
        logger.info("🚀 EVONY AUTO BOT - SOLO GOBLIN")
        logger.info("=" * 55)

        round_no = 1
        while self.running:
            if self.coordinates_list:
                logger.info(f"===== LƯỢT {round_no}: {len(self.coordinates_list)} tọa độ =====")
                self._hunt_list(self.coordinates_list)
                round_no += 1
            if not (self.running and config.AUTO_REFRESH_BOSSES):
                break
            self.coordinates_list = self._refresh_coordinates(self.coordinates_list)

        logger.info("✅ KẾT THÚC SĂN BOSS")

    def _refresh_coordinates(self, done_list):
        """
        Lấy danh sách boss mới từ Chrome, bỏ tọa độ của danh sách vừa săn và
        mọi tọa độ đã đánh trong HUNTED_MEMORY_MINUTES phút (kể cả lần chạy trước).
        """
        import fetch_bosses_chrome as fbc

        while self.running:
            logger.info("Lấy danh sách boss mới từ evonai.app...")
            try:
                coords = fbc.fetch_new_coords(exclude=set(done_list) | self.history.recent(),
                                              port=config.CHROME_DEBUG_PORT)
            except Exception as e:
                logger.warning(f"Không lấy được danh sách boss từ Chrome: {e}")
                coords = []
            if coords:
                config.COORDINATES_LIST = coords
                logger.info(f"Có {len(coords)} tọa độ mới -> đã ghi vào config.COORDINATES_LIST.")
                return coords
            logger.info(f"Chưa có boss mới -> chờ {config.REFRESH_RETRY_SECONDS}s rồi thử lại.")
            time.sleep(config.REFRESH_RETRY_SECONDS)
        return []

    def _hunt_list(self, coordinates_list):
        total = len(coordinates_list)
        for index, (x, y) in enumerate(coordinates_list, start=1):
            if not self.running:
                break
            ago = self.history.done_ago(x, y)
            if ago is not None:
                logger.info(f"--- [{index}/{total}] Bỏ qua ({x}, {y}): đã đánh {ago:.0f} phút trước.")
                continue

            self._refresh_window()
            if not self._wait_free_march():
                break

            logger.info(f"--- [{index}/{total}] Tọa độ ({x}, {y}) ---")
            ok = self.hunt_boss(x, y)
            if ok:
                self._mark_march_sent()
            else:
                logger.warning(f"Không săn được boss tại ({x}, {y}).")
            # Đã bay tới tọa độ (đánh được hoặc boss không còn) -> nhớ để không quay lại
            if self.reached_target:
                self.history.add(x, y)

            # Luôn nhấn Step13 về bản đồ chính trước khi sang tọa độ mới
            if not self.click_after_confirm():
                logger.warning("Không nhấn được Step13. Vẫn tiếp tục.")


# ======================================================
# KIỂM TRA TRƯỚC KHI CHẠY (KHÔNG CLICK)
# ======================================================
def check():
    gw = window_locator.find_game_window()
    if gw is None:
        return 1
    print(f"\n[OK] Cửa sổ game: {gw}")
    for m in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(m[0])
        tag = " (màn hình CHÍNH)" if info["Flags"] & 1 else ""
        here = "  <-- game ở đây" if info["Device"] == gw.monitor else ""
        print(f"     {info['Device']}: {info['Monitor']}{tag}{here}")

    window_locator.activate_window(gw)
    time.sleep(1.5)
    gw = window_locator.find_game_window()
    screen = img_proc.take_screenshot(gw.region)
    shot = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_screenshot.png")
    import cv2
    cv2.imwrite(shot, screen)
    print(f"\n     Ảnh chụp game: {shot}")

    templates = [("Step1 vùng tọa độ (bản đồ)", config.COORD_BAR, config.COORD_BAR_CONFIDENCE),
                 ("Step13 nút về bản đồ", config.AFTER_CONFIRM_BUTTON, config.AFTER_CONFIRM_CONFIDENCE)]
    print(f"\nĐộ khớp ảnh mẫu (TEMPLATE_SCALE = {config.TEMPLATE_SCALE}). "
          f"Game cần đang ở BẢN ĐỒ THẾ GIỚI:")
    suggestions = []
    for name, path, need in templates:
        score, _ = img_proc.match_template(screen, path)
        best = max((img_proc.match_template(screen, path, s / 100)[0], s / 100)
                   for s in range(60, 155, 5))
        status = "OK " if score >= need else "LỖI"
        print(f"  [{status}] {name:28s} khớp {score:.2f} (cần {need})  "
              f"| tốt nhất {best[0]:.2f} ở scale {best[1]}")
        if score < need and best[0] >= need:
            suggestions.append(best[1])
    if suggestions:
        print(f"\n  -> Gợi ý: sửa TEMPLATE_SCALE = {suggestions[0]} trong config.py")
    elif any(img_proc.match_template(screen, p)[0] < n for _, p, n in templates):
        print("\n  -> Không khớp ở scale nào: kiểm tra game có đang ở bản đồ thế giới,"
              " không bị che; nếu vẫn lỗi thì chụp lại ảnh mẫu trên màn hình này.")

    s = config.TEMPLATE_SCALE
    panel = screen[:int(650 * s), :int(600 * s)]
    count = march_time_reader.read_march_count(panel)
    icons = march_time_reader.count_march_icons(panel)
    print(f"\nBảng Hành quân: bộ đếm = {'%d/%d' % count if count else 'KHÔNG đọc được'}, "
          f"số icon ▶▶/« = {icons if icons is not None else 'chưa có ảnh march_return.png / march_recall.png'}")

    import fetch_bosses_chrome as fbc
    try:
        coords = fbc.fetch_new_coords(port=config.CHROME_DEBUG_PORT, save_config=False)
        print(f"\n[OK] Chrome: đọc được {len(coords)} boss từ evonai.app")
    except Exception as e:
        print(f"\n[LỖI] Chrome: {e}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Bot Solo Goblin cho Evony")
    ap.add_argument("--check", action="store_true",
                    help="Chỉ kiểm tra cửa sổ game, ảnh mẫu, Chrome (không click)")
    ap.add_argument("--test-jump", action="store_true",
                    help="Thử dịch chuyển thành tới 1 tọa độ")
    ap.add_argument("--x", type=int, help="Tọa độ X khi --test-jump (mặc định ngẫu nhiên)")
    ap.add_argument("--y", type=int, help="Tọa độ Y khi --test-jump (mặc định ngẫu nhiên)")
    ap.add_argument("--confirm", action="store_true",
                    help="Khi --test-jump: bấm Xác nhận để NHẢY THẬT (mặc định chỉ tìm chỗ rồi Hủy)")
    ap.add_argument("--drags", type=int, default=0,
                    help="Khi --test-jump: ép kéo thành ít nhất N lần dù nút đã xanh")
    args = ap.parse_args()
    if args.check:
        return check()

    bot = EvonyAutoBot()   # tìm cửa sổ game ngay để báo lỗi sớm nếu chưa mở game
    started = start_hotkey_watcher()
    key = config.HOTKEY_NAME
    logger.info(f"Sẵn sàng. Chuyển sang màn hình game rồi nhấn {key} để BẮT ĐẦU "
                f"(nhấn {key} lần nữa để DỪNG).")
    try:
        started.wait()
    except KeyboardInterrupt:
        return 0
    bot._refresh_window()   # cửa sổ game có thể đã được di chuyển trong lúc chờ
    try:
        if args.test_jump:
            low, high = config.JUMP_TEST_RANGE
            x = args.x if args.x is not None else random.randint(low, high)
            y = args.y if args.y is not None else random.randint(low, high)
            logger.info(f"THỬ DỊCH CHUYỂN tới ({x}, {y}), nhảy thật: {args.confirm}")
            ok = bot.test_jump(x, y, args.confirm, args.drags)
            logger.info(f"Kết quả thử dịch chuyển: {'THÀNH CÔNG' if ok else 'THẤT BẠI'}")
        else:
            bot.run()
    except (KeyboardInterrupt, pyautogui.FailSafeException):
        logger.warning("Đã dừng bot.")
    except Exception as e:
        logger.exception(f"Xảy ra lỗi không mong muốn: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

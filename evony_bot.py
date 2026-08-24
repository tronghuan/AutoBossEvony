"""
evony_bot.py
============
Main bot logic cho Evony Auto Bot.
Triển khai workflow săn boss hoàn chỉnh theo spec.
"""

import time
import logging
import pyautogui
from typing import Optional, Tuple

import config
import image_processor as img_proc
import coord_loader
import window_locator

# ============================
# LOGGING SETUP
# ============================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


class EvonyAutoBot:
    """Bot săn boss tự động cho game Evony."""

    def __init__(self):
        # Cấu hình failsafe của pyautogui
        pyautogui.FAILSAFE = config.ENABLE_FAILSAFE
        # Thời gian delay giữa các lần click (tránh click quá nhanh bị game bỏ qua)
        pyautogui.PAUSE = config.UI_CLICK_DELAY

        # --- Nạp danh sách tọa độ boss ---
        # Tự động đọc từ file bosses.txt (nếu có) mỗi lần chạy.
        # Nếu không có file -> fallback về config.COORDINATES_LIST.
        self.coordinates_list = coord_loader.load_coordinates()
        self.current_index = 0
        self.running = True

        # --- Xác định cửa sổ game (theo PID hoặc fullscreen) ---
        # Kiểm tra xem module window có sẵn trên hệ thống không
        self.use_window_limit = False
        self.offset_x = 0
        self.offset_y = 0
        if window_locator.HAS_WINDOW_TOOLS:
            self._locate_game_window()
        else:
            logger.warning("Không có thư viện window -> quét toàn màn hình.")

        logger.info("Evony Auto Bot khởi tạo thành công.")
        logger.info(f"FAILSAFE: {'BẬT' if pyautogui.FAILSAFE else 'TẮT'} - "
                    f"di chuột ra góc màn hình để dừng khẩn cấp")

    # ======================================================
    # HỖ TRỢ: ĐỊNH VỊ & CĂN CHỈNH CỬA SỔ GAME
    # ======================================================
    def _locate_game_window(self):
        """
        Định vị cửa sổ game dựa trên config.GAME_PID.
        - Nếu GAME_PID hợp lệ: tìm cửa sổ của tiến trình đó, giới hạn
          hoạt động trong đó và cộng offset (window -> màn hình).
        - Nếu GAME_PID = 0: quét toàn màn hình (fullscreen).
        """
        gw_obj = window_locator.get_active_window_rect()

        if gw_obj is not None:
            self.use_window_limit = True
            self.offset_x = gw_obj.left
            self.offset_y = gw_obj.top + 30  # +30 bỏ qua thanh tiêu đề window
            self.game_window = gw_obj
            logger.info(
                f"Hoạt động trong cửa sổ game -> offset=({self.offset_x}, "
                f"{self.offset_y}). Mọi region sẽ được dịch theo offset."
            )
        else:
            self.use_window_limit = False
            logger.info("Quét TOÀN MÀN HÌNH (không giới hạn cửa sổ).")

    def _window_region(self, base_region):
        """
        Chuyển 1 region (x, y, w, h) từ hệ quy chiếu CỬA SỔ game sang
        hệ quy chiếu MÀN HÌNH (cộng offset). Nếu không giới hạn window,
        trả về region gốc.
        """
        if (not self.use_window_limit) or base_region is None:
            return base_region
        x, y, w, h = base_region
        return (x + self.offset_x, y + self.offset_y, w, h)

    def _client_region(self):
        """
        Vùng toàn bộ nội dung cửa sổ game, dùng để giới hạn việc tìm
        các nút (button) khi bot chiến đấu trong window mode.
        Trả về None nếu không giới hạn window (quét toàn màn hình).
        """
        if not self.use_window_limit:
            return None
        return (self.offset_x, self.offset_y,
                self.game_window.width,
                self.game_window.height)

    # ======================================================
    # CÔNG CỤ HỖ TRỢ: TÌM & CLICK TEMPLATE
    # ======================================================
    def _click_template(self, template_path, region=None, desc="element",
                        confidence=None):
        """
        Tìm 1 template trên màn hình và trả về tọa độ tâm tìm được.
        KHÔNG tự click (để bên ngoài kiểm soát thời điểm). Nếu không
        tìm thấy, log lỗi và trả về None.
        """
        if confidence is None:
            confidence = config.IMAGE_CONFIDENCE
        pos = img_proc.find_image_on_screen(
            template_path,
            region=region,
            confidence=confidence,
        )
        if not pos:
            logger.warning(f"Không tìm thấy: {desc} ({template_path})")
            return None
        return pos

    def _find_with_retry(self, template_path, region=None, desc="element",
                         attempts=3, delay=0.8, confidence=None):
        """
        Tìm template với số lần thử lại. Chỉ click khi tìm thấy.
        Giúp chờ UI load / popup animation hoàn tất.
        """
        for i in range(attempts):
            pos = self._click_template(template_path, region, desc, confidence)
            if pos:
                return pos
            time.sleep(delay)
        return None

    # ----------------------------------------------------------
    # LUỒNG SĂN BOSS 11 BƯỚC
    # ----------------------------------------------------------

    # -- BƯỚC 1: Nhấn vùng tọa độ (X/Y) trên World Map -> mở popup --
    def open_coord_popup(self, x: int, y: int) -> bool:
        """
        Bước 1: bấm vào vùng hiển thị tọa độ X/Y trên màn hình World Map
        để mở popup nhập tọa độ. (KHÔNG dùng nút kính lúp - đó là chức
        năng tìm boss khác, không dùng ở đây.)
        """
        logger.info(f"Đang tới tọa độ {x}, {y}")
        region = self._client_region()
        bar = self._find_with_retry(config.COORD_BAR, region,
                                    "vùng tọa độ (COORD_BAR)")
        if not bar:
            logger.error("Không tìm thấy vùng tọa độ trên màn hình (Step1).")
            return False
        self._ensure_game_active()
        pyautogui.click(bar[0], bar[1])
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã nhấn vùng tọa độ -> chờ popup mở.")
        return True

    # -- BƯỚC 2: Chờ popup nhập tọa độ xuất hiện --
    def wait_coord_popup(self) -> bool:
        """
        Bước 2: chờ popup nhập tọa độ (Server/X/Y) hiện ra trên màn hình.
        Dùng template Step2 (popup) để xác nhận.
        """
        region = self._client_region()
        popup = self._find_with_retry(config.COORD_POPUP, region,
                                      "popup nhập tọa độ (COORD_POPUP)",
                                      attempts=5, delay=0.8)
        if not popup:
            logger.error("Popup nhập tọa độ không hiện ra (Step2).")
            return False
        logger.info("Popup nhập tọa độ đã hiện.")
        return True

    # -- BƯỚC 3: Nhập tọa độ X --
    def input_coord_x(self, x: int) -> bool:
        """
        Bước 3: click vào ô giá trị X (để select-all), sau đó gõ giá trị X mới.
        Dùng template Step3 (ô X đang được chọn).
        """
        logger.info(f"Nhập tọa độ X = {x}")
        region = self._client_region()
        field_x = self._find_with_retry(config.COORD_FIELD_X, region,
                                        "ô nhập X (COORD_FIELD_X)")
        if not field_x:
            # fallback: click theo vị trí tương đối của popup
            logger.warning("Không tìm thấy ô X. Thử dùng tọa độ tương đối...")
            return False
        self._ensure_game_active()
        pyautogui.click(field_x[0], field_x[1])      # select-all
        time.sleep(0.3)
        pyautogui.typewrite(str(x), interval=0.05)   # gõ giá trị X
        time.sleep(config.UI_CLICK_DELAY)
        return True

    # -- BƯỚC 4: Nhập tọa độ Y --
    def input_coord_y(self, y: int) -> bool:
        """
        Bước 4: click vào ô giá trị Y (để select-all), sau đó gõ giá trị Y mới.
        Dùng template Step4 (ô Y đang được chọn).
        """
        logger.info(f"Nhập tọa độ Y = {y}")
        region = self._client_region()
        field_y = self._find_with_retry(config.COORD_FIELD_Y, region,
                                        "ô nhập Y (COORD_FIELD_Y)")
        if not field_y:
            logger.warning("Không tìm thấy ô Y.")
            return False
        self._ensure_game_active()
        pyautogui.click(field_y[0], field_y[1])      # select-all
        time.sleep(0.3)
        pyautogui.typewrite(str(y), interval=0.05)   # gõ giá trị Y
        time.sleep(config.UI_CLICK_DELAY)
        return True

    # -- BƯỚC 5: Bấm nút "Tiến hành" --
    def confirm_search(self) -> bool:
        """
        Bước 5: bấm nút "Tiến hành" để xác nhận nhập tọa độ, chờ bản đồ bay tới.
        """
        logger.info("Bấm nút Tiến hành để xác nhận tọa độ...")
        region = self._client_region()
        confirm = self._find_with_retry(config.SEARCH_CONFIRM, region,
                                        "nút Tiến hành (SEARCH_CONFIRM)")
        if not confirm:
            logger.error("Không tìm thấy nút Tiến hành (Step5).")
            return False
        self._ensure_game_active()
        pyautogui.click(confirm[0], confirm[1])
        time.sleep(config.MAP_LOAD_DELAY)
        logger.info(f"Đã xác nhận tọa độ. Chờ bản đồ load ({config.MAP_LOAD_DELAY}s)...")
        return True

    def _ensure_game_active(self):
        """
        Đưa cửa sổ game lên foreground trước khi thực hiện click chuột.

        Khi cửa sổ game bị mất focus/che khuất, pyautogui vẫn click vào đúng
        vị trí pixel trên màn hình NHƯNG game KHÔNG nhận sự kiện -> hiện tượng
        "thao tác chuột chưa được click". Hàm này active window để mọi click
        thực sự tác động vào game. Chỉ dùng cho chế độ window (GAME_PID).
        """
        if self.use_window_limit and getattr(self, "game_window", None) is not None:
            window_locator.activate_window(self.game_window)
            time.sleep(0.3)

    def _click_at(self, x, y, description="điểm"):
        """
        Click tại tọa độ (x, y) MÀN HÌNH một cách đáng tin cậy.

        Cách phối hợp 2 lớp cho chế độ CỬA SỔ GAME (GAME_PID):
          1. Di chuyển CON TRỎ CHUỘT THẬT đến đúng vị trí (x, y) bằng
             pyautogui.moveTo. Nhiều game (như Evony) đọc vị trí chuột thật
             (GetCursorPos / hover) để hiển thị menu/hiệu ứng — nếu chỉ gửi
             PostMessage mà không đưa chuột tới, game sẽ click "sai vị trí".
          2. Gửi click qua window handle bằng PostMessage (WM_LBUTTONDOWN +
             WM_LBUTTONUP) — GIỐNG option `--window` của click_test.py. Cách
             này đảm bảo click "ăn" vào game ngay cả khi foreground lock xảy ra.

        - Nếu chạy fullscreen (GAME_PID=0): chỉ cần pyautogui (vừa move vừa click).

        Args:
            x, y: Tọa độ màn hình.
            description: Mô tả điểm đang click (để log).
        """
        if self.use_window_limit and getattr(self, "game_window", None) is not None:
            # 1) Di chuyển con trỏ chuột THẬT đến đúng vị trí
            try:
                pyautogui.moveTo(x, y, duration=0.2)
                time.sleep(0.3)   # chờ game cập nhật hover/đọc cursor
            except Exception as e:
                logger.warning(f"  Không di chuyển được chuột tới ({x},{y}): {e}")

            # 2) Gửi click qua window message để click nằm đúng vị trí
            logger.info(f"  window-message click -> {description} ({x}, {y})")
            return window_locator.click_window(self.game_window, x, y)

        # Fullscreen: dùng pyautogui như cũ (move + click)
        self._ensure_game_active()
        logger.info(f"  pyautogui click -> {description} ({x}, {y})")
        pyautogui.click(x, y)
        return True

    # -- BƯỚC 6: Kiểm tra quái vật (boss) có tồn tại --
    def verify_boss(self) -> bool:
        """
        Bước 6: xác định vị trí boss.
        Sau khi bấm "Tiến hành", camera bay thẳng tới tọa độ đã nhập, boss nằm
        quanh vùng trung tâm bản đồ (CENTER_REGION).

        Chiến lược 2 lớp:
          1. Ưu tiên tìm boss bằng template Step6 (BOSS_TEMPLATE) để có vị trí
             chính xác tuyệt đối (chỉ cần cắt 1 phần TĨNH của boss như tên,
             level, đế chân theo hướng dẫn trong docs).
          2. Nếu không khớp template (boss có animation / template chưa chụp
             chuẩn), dùng vị trí trung tâm mặc định (CENTER_REGION + BOSS_OFFSET).

        Bước này luôn trả True để không bỏ sót boss chỉ vì template chưa khớp;
        nếu boss đã bị giết, bước 7 sẽ click không mở được menu và tự bỏ qua.
        """
        logger.info("Đang xác định vị trí boss...")
        region = self._client_region()

        # Lớp 1: tìm boss bằng template (độ chính xác cao nhất)
        pos = self._find_with_retry(
            config.BOSS_TEMPLATE, region,
            "quái vật/boss (Step6)",
            attempts=2, delay=0.8,
            confidence=config.BOSS_CONFIDENCE,
        )
        if pos:
            self.last_boss_pos = pos
            logger.info(f"Tìm thấy boss tại {pos} bằng template (Step6).")
            return True

        # Lớp 2: fallback về vị trí trung tâm mặc định
        logger.warning("Không khớp template boss (Step6) -> "
                       "dùng vị trí trung tâm mặc định (CENTER_REGION).")
        self.last_boss_pos = self._default_boss_pos()
        logger.info(f"Vị trí boss mặc định (trung tâm): {self.last_boss_pos}")
        return True

    def _default_boss_pos(self):
        """
        Trả về vị trí mặc định coi là boss = tâm vùng CENTER_REGION (vùng giữa
        bản đồ nơi boss thường xuất hiện) cộng thêm BOSS_OFFSET.
        CENTER_REGION được định nghĩa trong config, tính theo cửa sổ game nếu
        bật GAME_PID (sẽ tự được dịch offset), hoặc theo toàn màn hình nếu
        GAME_PID = 0.
        """
        dx, dy = config.BOSS_OFFSET
        region = self._window_region(config.CENTER_REGION)
        cx, cy, cw, ch = region
        return (cx + cw // 2 + dx, cy + ch // 2 + dy)

    # -- BƯỚC 7: Click quái vật -> menu -> nút "Tấn công" --
    def attack_from_boss_menu(self) -> bool:
        """
        Bước 7: click vào quái vật (boss) để mở menu hành động radial,
        sau đó click nút "Tấn công" trong menu.
        Dùng vị trí boss đã xác định ở bước 6.

        Lưu ý thực tế: trên bản đồ Evony, dù click vào chỗ nào cũng mở một
        menu phụ ở phía BÊN TRÁI chỗ click. Vì vậy chỉ cần click vào vị trí
        boss là menu sẽ hiện ra. Riêng lỗi "thao tác chuột chưa được click"
        thường do cửa sổ game mất focus -> gọi _ensure_game_active() trước.
        """
        logger.info("Click vào boss để mở menu hành động...")
        button_region = self._client_region()

        # Click vào boss (vị trí từ bước 6)
        boss_pos = getattr(self, "last_boss_pos", None)
        if not boss_pos:
            logger.warning("Chưa có vị trí boss. Gán vị trí mặc định.")
            boss_pos = self._default_boss_pos()
            self.last_boss_pos = boss_pos

        # Đảm bảo cửa sổ game active trước khi click (tránh click "không ăn")
        self._ensure_game_active()

        # Menu radial có thể cần vài giây để hiện ra hoặc click lần đầu chưa
        # "ăn". Thử click vào boss nhiều lần, mỗi lần chờ để tìm menu Step7.
        action = None
        for i in range(4):
            logger.info(f"  Click vào boss lần {i+1}/4 tại {boss_pos}")
            self._click_at(boss_pos[0], boss_pos[1], "con boss")
            # Chờ 5 giây giữa các lần click để game xử lý & menu hiện ra
            time.sleep(5)
            action = self._find_with_retry(
                config.BOSS_ACTION_MENU, button_region,
                "nút Tấn công trong menu boss (Step7)",
                attempts=2, delay=0.8)
            if action:
                break
            # Menu chưa hiện -> click lại boss ở vòng lặp sau

        if not action:
            logger.error("Không tìm thấy menu/nút Tấn công quanh boss sau 4 "
                         "lần click.")
            return False
        self._click_at(action[0], action[1], "nút Tấn công (Step7)")
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã click nút Tấn công trên menu.")
        return True

    # -- BƯỚC 8: Chọn "Tấn công" (Solo) --
    def select_solo_attack(self) -> bool:
        """
        Bước 8: cửa sổ chi tiết boss hiện lên với 2 lựa chọn
        "Tấn công" (Solo) và "Chiến Tranh" (Rally). Lần này chọn SOLO.
        Dùng template Step8 (cửa sổ chi tiết boss).
        """
        logger.info("Chọn hình thức tấn công SOLO...")
        button_region = self._client_region()
        solo = self._find_with_retry(config.SOLO_ATTACK_BUTTON, button_region,
                                     "nút Tấn công Solo (Step8)")
        if not solo:
            logger.error("Không tìm thấy nút Tấn công solo (Step8).")
            return False
        self._click_at(solo[0], solo[1], "nút Tấn công Solo (Step8)")
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã chọn tấn công solo.")
        return True

    # -- BƯỚC 9: Chờ màn hình "Hành quân" --
    def wait_march_screen(self) -> bool:
        """
        Bước 9: chờ màn hình "Hành quân" (chọn tướng & quân) hiện ra sau
        khi bấm Tấn công solo. Dùng template Step9.
        """
        logger.info("Chờ màn hình Hành quân...")
        region = self._client_region()
        screen = self._find_with_retry(config.MARCH_SCREEN, region,
                                       "màn hình Hành quân (Step9)",
                                       attempts=5, delay=0.8)
        if not screen:
            logger.error("Màn hình Hành quân không hiện ra (Step9).")
            return False
        logger.info("Màn hình Hành quân đã hiện.")
        return True

    # -- BƯỚC 10: Chọn Preset I --
    def select_preset(self) -> bool:
        """
        Bước 10: bấm thẻ Preset I (đội hình đã lưu) trong màn hình Hành quân.
        Dùng template Step10.
        """
        logger.info("Chọn Preset I...")
        region = self._client_region()
        preset = self._find_with_retry(config.PRESET_SELECT, region,
                                       "thẻ Preset I (Step10)")
        if not preset:
            logger.error("Không tìm thấy Preset I (Step10).")
            return False
        self._click_at(preset[0], preset[1], "thẻ Preset I (Step10)")
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã chọn Preset I.")
        return True

    # -- BƯỚC 11: Bấm nút "Hành quân" --
    def click_march(self) -> bool:
        """
        Bước 11: bấm nút "Hành quân" để xuất quân cuối cùng.
        Dùng template Step11.
        """
        logger.info("Bấm nút Hành quân để xuất quân...")
        region = self._client_region()
        march = self._find_with_retry(config.MARCH_BUTTON, region,
                                      "nút Hành quân (Step11)")
        if not march:
            logger.error("Không tìm thấy nút Hành quân (Step11).")
            return False
        self._click_at(march[0], march[1], "nút Hành quân (Step11)")
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã xuất quân thành công.")
        return True

    # -- BƯỚC 12: Bấm nút xác nhận cuối (popup sau khi xuất quân) --
    def confirm_after_march(self) -> bool:
        """
        Bước 12: sau khi bấm Hành quân (Step11), game hiện popup xác nhận cuối.
        Tìm và bấm nút xác nhận (Step12.png) để hoàn tất đợt xuất quân.
        """
        logger.info("Bấm nút xác nhận cuối sau khi xuất quân (Step12)...")
        region = self._client_region()
        confirm = self._find_with_retry(config.MARCH_CONFIRM, region,
                                        "nút xác nhận cuối (Step12)",
                                        attempts=5, delay=0.8)
        if not confirm:
            logger.error("Không tìm thấy nút xác nhận cuối (Step12).")
            return False
        self._click_at(confirm[0], confirm[1], "nút xác nhận cuối (Step12)")
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã nhấn xác nhận cuối; hoàn tất săn boss.")
        return True

    # -- BƯỚC 13: Click nút/ảnh Step13 sau khi xong bước 12 --
    def click_after_confirm(self) -> bool:
        """
        Bước 13: sau khi xong bước 12 (nhấn xác nhận cuối), chờ
        config.AFTER_CONFIRM_DELAY (giây) cho UI ổn định, rồi TÌM và
        CLICK vào ảnh Step13.png (config.AFTER_CONFIRM_BUTTON).
        """
        logger.info(f"Chờ {config.AFTER_CONFIRM_DELAY}s sau bước 12 rồi "
                    f"tìm & nhấn {config.AFTER_CONFIRM_BUTTON}...")
        time.sleep(config.AFTER_CONFIRM_DELAY)

        region = self._client_region()
        btn = self._find_with_retry(
            config.AFTER_CONFIRM_BUTTON, region,
            "nút/ảnh Step13",
            attempts=3, delay=0.8,
            confidence=config.MARCH_LINE_CONFIDENCE)
        if not btn:
            logger.error("Không tìm thấy ảnh Step13 để nhấn.")
            return False

        self._click_at(btn[0], btn[1], "nút/ảnh Step13 (Step13)")
        time.sleep(config.UI_CLICK_DELAY)
        logger.info("Đã nhấn ảnh Step13.")
        return True

    # ----------------------------------------------------------
    # TỔNG HỢP: SĂN 1 BOSS THEO 11 BƯỚC
    # ----------------------------------------------------------
    def hunt_boss(self, x: int, y: int) -> bool:
        """
        Chạy toàn bộ luồng săn boss cho 1 tọa độ (x, y) theo 11 bước.
        Trả về True nếu xuất quân thành công.
        """
        # Bước 1-2: mở & chờ popup nhập tọa độ
        if not self.open_coord_popup(x, y):
            return False
        if not self.wait_coord_popup():
            return False
        # Bước 3-4: nhập tọa độ X, Y
        if not self.input_coord_x(x):
            return False
        if not self.input_coord_y(y):
            return False
        # Bước 5: bấm "Tiến hành"
        if not self.confirm_search():
            return False
        # Bước 6: kiểm tra boss
        if not self.verify_boss():
            return False
        # Bước 7-8: mở menu boss & chọn solo
        if not self.attack_from_boss_menu():
            return False
        if not self.select_solo_attack():
            return False
        # Bước 9-11: chờ màn hình hành quân, chọn preset, bấm hành quân
        if not self.wait_march_screen():
            return False
        if not self.select_preset():
            return False
        if not self.click_march():
            return False
        # Bước 12: nhấn nút xác nhận cuối sau khi xuất quân
        if not self.confirm_after_march():
            return False
        # Bước 13: chờ 3s rồi tìm & nhấn ảnh Step13
        if not self.click_after_confirm():
            return False
        return True

    # ----------------------------------------------------------
    # 4+5. CHỜ QUÂN VỀ BẰNG CÁCH CHECK ẢNH ĐƯỜNG HÀNH QUÂN
    # ----------------------------------------------------------
    def _march_line_still_visible(self) -> bool:
        """
        Chụp màn hình trong vùng cửa sổ game và kiểm tra xem ảnh "thanh trạng
        thái hành quân" (config.MARCH_LINE_TEMPLATE = Step14.png) có còn khớp
        hay không.

        Returns:
            True  -> thanh trạng thái vẫn còn (quân đang hành quân / chưa về).
            False -> không còn thanh trạng thái (quân đã về) Hoặc template lỗi.
        """
        region = self._client_region()
        pos = img_proc.find_image_on_screen(
            config.MARCH_LINE_TEMPLATE,
            region=region,
            confidence=config.MARCH_LINE_CONFIDENCE,
        )
        return pos is not None

    def wait_until_march_done(self) -> bool:
        """
        Chờ quân hành quân & đánh boss xong (quân về) bằng cách QUAN SÁT ẢNH
        thay cho OCR (tránh lỗi Tesseract).

        Logic:
          - Mỗi config.MARCH_CHECK_INTERVAL giây (mặc định 60s) chụp màn hình
            và check xem ảnh "thanh trạng thái hành quân" (Step14.png) còn khớp.
          - CÒN khớp  -> quân vẫn đang hành quân -> chờ tiếp.
          - KHÔNG khớp -> thanh trạng thái đã mất -> quân đã về -> return True.
          - Nếu quá config.MARCH_MAX_WAIT giây mà Step14 vẫn không bao giờ
            khớp (do ảnh mẫu sai), sẽ tự thoát để tránh kẹt vô hạn.

        Returns:
            True nếu đã chờ xong (quân về / hoặc hết thời gian tối đa).
            False nếu bot bị dừng (Ctrl+C / failsafe).
        """
        logger.info("Chờ quân đánh boss & trở về...")
        logger.info(f"(Mỗi {config.MARCH_CHECK_INTERVAL}s kiểm tra "
                    f"đường hành quân ({config.MARCH_LINE_TEMPLATE}); tối đa "
                    f"{config.MARCH_MAX_WAIT}s)")

        # Delay tối thiểu ban đầu để trận đánh kịp diễn ra trước khi vòng lặp check
        time.sleep(config.BATTLE_DURATION)

        elapsed = config.BATTLE_DURATION
        interval = config.MARCH_CHECK_INTERVAL

        try:
            while self.running and elapsed < config.MARCH_MAX_WAIT:
                if not self._march_line_still_visible():
                    logger.info(
                        f"Không còn đường hành quân sau {elapsed}s "
                        f"-> quân đã về.")
                    return True

                logger.info(
                    f"Vẫn thấy đường hành quân (đã chờ {elapsed}s). "
                    f"Chờ thêm {interval}s rồi kiểm tra lại...")
                time.sleep(interval)
                elapsed += interval
        except KeyboardInterrupt:
            logger.warning("Bị gián đoạn khi đang chờ quân về. Sẽ dừng bot.")
            self.running = False
            return False

        if elapsed >= config.MARCH_MAX_WAIT:
            logger.warning(
                f"Đã đợi hết thời gian tối đa ({config.MARCH_MAX_WAIT}s) mà "
                f"không nhận biết được trạng thái. Tự thoát để tiếp tục.")
        return True

    # ----------------------------------------------------------
    # VÒNG LẶP CHÍNH (MAIN LOOP)
    # ----------------------------------------------------------
    def run(self):
        """
        Chạy vòng lặp săn boss cho toàn bộ danh sách tọa độ.
        """
        logger.info("=" * 55)
        logger.info("🚀 EVONY AUTO BOT - SĂN BOSS")
        logger.info("=" * 55)

        total_coords = len(self.coordinates_list)
        logger.info(f"Tổng số tọa độ cần săn: {total_coords}")

        for index, (x, y) in enumerate(self.coordinates_list, start=1):
            if not self.running:
                logger.info("Bot đã bị dừng theo yêu cầu.")
                break

            logger.info(f"\n--- [{index}/{total_coords}] Xử lý tọa độ ({x}, {y}) ---")

            # Chạy luồng săn boss 11 bước
            if not self.hunt_boss(x, y):
                logger.warning(f"Không thể săn boss tại ({x}, {y}). "
                               f"Chuyển tọa độ tiếp theo.")
                continue

            # Chờ quân đánh boss & trở về (kiểm tra ảnh đường hành quân,
            # thay cho OCR để tránh lỗi Tesseract)
            if not self.wait_until_march_done():
                logger.warning(f"Bị dừng khi chờ quân cho tọa độ ({x}, {y}).")
                break

            logger.info(f"Hoàn thành tọa độ ({x}, {y}).")

        logger.info("\n" + "=" * 55)
        logger.info("✅ HOÀN THÀNH TOÀN BỘ QUÁ TRÌNH SĂN BOSS")
        logger.info("=" * 55)


# ============================
# ĐIỂM VÀO CHƯƠNG TRÌNH
# ============================
def main():
    bot = EvonyAutoBot()
    try:
        bot.run()
    except KeyboardInterrupt:
        logger.warning("Đã nhấn Ctrl+C. Đang thoát...")
    except Exception as e:
        logger.exception(f"Xảy ra lỗi không mong muốn: {e}")


if __name__ == "__main__":
    main()

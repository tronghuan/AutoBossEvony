"""
evony_bot.py
============
Bot SOLO MONSTERS cho Evony - NHIỀU TÀI KHOẢN (cấu hình bằng bot_ui.py):
  1. Lấy danh sách boss từ evonai.app (danh sách lưu quá 2 tiếng -> lấy mới hoàn toàn).
  2. Mỗi tài khoản: giữ boss mà 1 trong các đạo quân của nó được giao đánh, gom
     cụm (K-Means), chọn cụm có điểm cao nhất = số boss / (1 + số tài khoản khác
     cùng khu) -> các tài khoản tự tách cụm, chỉ dồn chung khi cụm rất đông.
  3. Thành ở xa cụm -> bot TẠM DỪNG mọi tài khoản, đưa bản đồ của tài khoản đó
     tới tâm cụm, kêu bíp, chờ BẠN dịch chuyển thành rồi nhấn F5 (hoặc nút trong UI).
  4. Lần lượt từng tài khoản đánh 1 boss (gần thành nhất, có đạo quân rảnh).
     Boss đã có tài khoản bay tới thì mọi tài khoản bỏ qua (hunted_history.json).
  5. Tài khoản đánh hết cụm -> lấy danh sách mới, chọn cụm khác.
Chế độ KHÔNG NHẢY (tick trong UI): bỏ bước 2-3, đánh mọi boss hợp đạo quân từ chỗ
thành đang ở (biết tọa độ thành -> boss gần trước). Mọi chế độ: hành quân 1 chiều
> max_march_seconds (mặc định 400s) -> không xuất quân, bỏ qua boss đó.

Chạy:
    uv run python bot_ui.py                    # giao diện cấu hình + chạy (khuyên dùng)
    uv run python evony_bot.py                 # chạy không giao diện (dùng bot_settings.json)
    uv run python evony_bot.py --check         # kiểm tra (không click)
    uv run python evony_bot.py --reset-zoom    # chỉ đưa zoom bản đồ về mặc định (M, M)
    uv run python evony_bot.py --test-jump     # thử dịch chuyển tự động (xem jump_to_boss.py)
Chạy không giao diện: chuyển sang game, nhấn F4 -> bíp -> bắt đầu; nhấn F4 lần
nữa -> dừng. F5 = đã dịch chuyển thành xong. Kéo chuột vào góc màn hình chính
cũng dừng bot.
"""

import ctypes

# Phải đặt TRƯỚC khi import pyautogui: dùng tọa độ pixel thật trên mọi màn hình
# (laptop scale 125% + màn hình rời 100% vẫn khớp tọa độ chụp/click).
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

import argparse
import logging
import os
import random
import statistics
import sys
import threading
import time
import types
import winsound

import cv2
import pyautogui
import win32api
import win32con

import accounts
import attack_stats
import boss_catalog
import boss_list
import boss_planner
import boss_popup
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

LOG_DIR = os.path.join(config.BASE_DIR, "logs")


def add_file_log():
    """Ghi log ra logs/bot_<ngày>.log (để xem lại / gửi khi bot chạy sai)."""
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, time.strftime("bot_%Y-%m-%d.log"))
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s",
                                           "%Y-%m-%d %H:%M:%S"))
    logging.getLogger().addHandler(handler)
    return path


IDLE_SLEEP = 5           # không tài khoản nào làm được gì -> nghỉ bấy nhiêu giây
PANEL_CHECK_EVERY = 30    # đang chờ đạo quân -> bao lâu xem bảng Hành quân 1 lần
REFETCH_MIN_SECONDS = 60  # không lấy lại danh sách boss dày hơn mức này
MAX_FAIL_STREAK = 5       # tài khoản lỗi liên tiếp bấy nhiêu lần (mọi boss) -> tạm nghỉ
MAX_BOSS_ATTEMPTS = 3     # 1 boss lỗi bấy nhiêu lần -> tài khoản đó tạm bỏ qua boss (KHÔNG ghi đã đánh)

# Kết quả đánh 1 boss
SENT, GONE, FAILED, BUSY, TOO_FAR, SKIP = "sent", "gone", "failed", "busy", "too_far", "skip"
MAX_RATE_SAMPLES = 10     # giữ bấy nhiêu lần đo giây/ô gần nhất của mỗi đạo
MIN_RATE_DISTANCE = 5     # boss gần thành hơn -> không dùng để ước lượng giây/ô (sai số lớn)
PREVIEW_MAX_ROWS = 40     # "Xem kế hoạch" ở chế độ không nhảy: in tối đa bấy nhiêu boss / tài khoản


class BotStopped(Exception):
    """Người dùng dừng bot (F4 / nút Dừng)."""


class _Prefixed(logging.LoggerAdapter):
    def process(self, msg, kwargs):
        return f"[{self.extra}] {msg}", kwargs


def watch_hotkeys(handlers):
    """handlers {"F4": fn, ...}: gọi fn khi phím vừa được nhấn, ở bất kỳ cửa sổ nào."""
    vks = {getattr(win32con, f"VK_{key}"): fn for key, fn in handlers.items()}

    def _watch():
        was = {vk: True for vk in vks}   # bỏ qua phím đang giữ lúc khởi động
        while True:
            for vk, fn in vks.items():
                down = bool(win32api.GetAsyncKeyState(vk) & 0x8000)
                if down and not was[vk]:
                    try:
                        fn()
                    except Exception:
                        logger.exception("Lỗi khi xử lý phím tắt")
                was[vk] = down
            time.sleep(0.05)

    threading.Thread(target=_watch, daemon=True).start()


# ======================================================
# 1 TÀI KHOẢN = 1 CỬA SỔ GAME: mọi thao tác click / tìm ảnh
# ======================================================
class GameClient:
    def __init__(self, owner, name, finder, game_window, positions, army_images=None):
        self.owner = owner              # có thuộc tính .running (MultiBot)
        self.name = name
        self.log = _Prefixed(logger, name)
        self.finder = finder            # hàm tìm lại cửa sổ game của tài khoản này
        self.game_window = game_window
        self.positions = positions      # PositionMemory dùng chung (theo kích thước cửa sổ)
        self.army_images = army_images  # hàm n -> (Ready.png, Waiting.png) | None
        self.march_time_oneway = None
        self.last_boss_pos = None
        self.failed_step = None         # bước bị lỗi ở lượt đánh gần nhất
        self.gone_reason = None         # "label" / "no_attack" khi lượt gần nhất là GONE
        self.skip_reason = None         # lý do SKIP (popup: boss khác / quá mạnh)
        self.used_army = None           # đạo thực dùng ở lượt gần nhất (popup có thể đổi đạo)
        self.popup_info = None          # boss_popup.BossInfo đọc ở lượt gần nhất
        self.popup_pos = None
        self.army_busy_until = {n: 0.0 for n in config.ARMY_TEMPLATES}
        self.label_scales = {}          # ảnh nhãn -> tỉ lệ khớp trên cửa sổ này (zoom bản đồ)
        self._warned_images = set()
        self.jumper = jump_to_boss.BossJumper(self)

    @property
    def running(self):
        return self.owner.running

    def _check(self):
        if not self.owner.running:
            raise BotStopped()

    # -------------------- cửa sổ & click --------------------
    def refresh_window(self):
        """Cập nhật vị trí cửa sổ game. False nếu cửa sổ đã đóng."""
        gw = self.finder()
        if gw is not None:
            self.game_window = gw
        return gw is not None

    def _client_region(self):
        return self.game_window.region

    def _ensure_game_active(self):
        self._check()
        window_locator.activate_window(self.game_window)
        time.sleep(0.3)

    def _click_at(self, x, y, description="điểm"):
        """Đưa chuột thật tới (x, y) (game đọc vị trí chuột), rồi click qua window message."""
        self._check()
        try:
            pyautogui.moveTo(x, y, duration=0.2)
            time.sleep(0.3)
        except pyautogui.FailSafeException:
            raise
        except Exception as e:
            self.log.warning(f"  Không di chuyển được chuột tới ({x},{y}): {e}")
        self.log.info(f"  click -> {description} ({x}, {y})")
        return window_locator.click_window(self.game_window, x, y)

    def _find_with_retry(self, template_path, region=None, desc="element",
                         attempts=3, delay=0.8, confidence=None):
        """Tìm template, thử lại vài lần để chờ UI load / animation."""
        if confidence is None:
            confidence = config.IMAGE_CONFIDENCE
        region = region or self._client_region()
        best = 0.0
        for _ in range(attempts):
            self._check()
            window_locator.ensure_foreground(self.game_window)
            score, pos = img_proc.match_template(img_proc.take_screenshot(region), template_path)
            best = max(best, score)
            if pos is not None and score >= confidence:
                center = (pos[0] + region[0], pos[1] + region[1])
                logger.info(f"Tìm thấy image tại {center} với confidence {score:.2f}")
                return center
            time.sleep(delay)
        self.log.warning(f"Không tìm thấy: {desc} ({os.path.basename(template_path)}, "
                         f"khớp cao nhất {best:.2f}, cần {confidence})")
        return None

    def _locate(self, name, template_path, desc, **kwargs):
        """Nút cố định: đã học vị trí chắc chắn -> click thẳng; chưa -> tìm ảnh rồi học."""
        learn = self.positions is not None and name in config.LEARN_STEPS
        if learn:
            pos = self.positions.learned(name, self.game_window)
            if pos:
                window_locator.ensure_foreground(self.game_window)
                time.sleep(config.LEARNED_CLICK_DELAY)
                self.log.info(f"  {desc}: dùng tọa độ đã học {pos}")
                return pos
        pos = self._find_with_retry(template_path, self._client_region(), desc, **kwargs)
        if learn:
            if pos:
                self.positions.record(name, self.game_window, pos)
            else:
                self.positions.forget(name, self.game_window)
        return pos

    # -------------------- bay tới tọa độ (Step1-5) --------------------
    def open_coord_popup(self, x, y):
        self.log.info(f"Đang tới tọa độ {x}, {y}")
        bar = self._locate("Step1", config.COORD_BAR, "vùng tọa độ (Step1)",
                           confidence=config.COORD_BAR_CONFIDENCE)
        if not bar:
            self.log.error("Không tìm thấy vùng tọa độ (Step1) - game có đang ở bản đồ thế giới?")
            return False
        dx, dy = config.COORD_BAR_CLICK_OFFSET
        s = config.TEMPLATE_SCALE
        self._ensure_game_active()
        pyautogui.click(bar[0] + int(dx * s), bar[1] + int(dy * s))
        time.sleep(config.UI_CLICK_DELAY)
        return True

    def wait_coord_popup(self):
        self.popup_pos = self._locate("Step2", config.COORD_POPUP,
                                      "popup nhập tọa độ (Step2)", attempts=5, delay=0.8)
        if not self.popup_pos:
            self.log.error("Popup nhập tọa độ không hiện ra (Step2).")
            return False
        return True

    def _input_field(self, template, value, desc):
        """Vị trí ô X/Y lấy từ bên trong ảnh Step2 (số trong ô đổi liên tục)."""
        self.log.info(f"Nhập {desc} = {value}")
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

    def confirm_search(self):
        confirm = self._locate("Step5", config.SEARCH_CONFIRM, "nút Tiến hành (Step5)")
        if not confirm:
            self.log.error("Không tìm thấy nút Tiến hành (Step5).")
            return False
        self._ensure_game_active()
        pyautogui.click(confirm[0], confirm[1])
        time.sleep(config.MAP_LOAD_DELAY)
        return True

    def go_to(self, x, y):
        """Đưa bản đồ thế giới tới tọa độ (x, y)."""
        return (self.open_coord_popup(x, y)
                and self.wait_coord_popup()
                and self._input_field(config.COORD_FIELD_X, x, "X (Step3)")
                and self._input_field(config.COORD_FIELD_Y, y, "Y (Step4)")
                and self.confirm_search())

    # -------------------- đánh 1 boss (Step6-12) --------------------
    def verify_boss(self, boss):
        """Boss còn ở tọa độ không: ảnh nhãn (ưu tiên) -> ảnh hình boss -> không kiểm tra."""
        if not config.BOSS_LABEL_CHECK:   # kiểm tra bằng popup sau khi bấm Tấn công
            self.last_boss_pos = None
            return True
        label = boss_list.label_path(boss)
        if label:
            return self._check_label(label)
        path = boss_list.image_path(boss)
        if not path:
            key = (boss.category, boss.level)
            if key not in self._warned_images:
                self._warned_images.add(key)
                self.log.warning(f"Chưa có ảnh nhãn cho {boss.category} Lv.{boss.level} "
                                 f"(thêm vào BOSS_LABELS trong config.py) -> không kiểm tra, "
                                 f"click giữa màn hình.")
            self.last_boss_pos = None
            return True
        pos = self._find_with_retry(path, self._client_region(), f"boss {boss.name}",
                                    attempts=2, delay=0.8, confidence=config.BOSS_CONFIDENCE)
        if not pos:
            self.log.error(f"Không thấy boss {boss.name} trên bản đồ -> bỏ qua.")
            return False
        self.last_boss_pos = pos
        return True

    def _check_label(self, label):
        """
        Tìm nhãn tên boss quanh giữa màn hình (dò tỉ lệ vì mỗi cửa sổ zoom bản đồ
        khác nhau), rồi so riêng vòng số level.
        """
        gw = self.game_window
        w = min(gw.width, config.BOSS_LABEL_AREA[0])
        h = min(gw.height, config.BOSS_LABEL_AREA[1])
        region = (gw.left + (gw.width - w) // 2, gw.top + (gw.height - h) // 2, w, h)
        name = os.path.basename(label)
        siblings = boss_list.sibling_label_paths(label)
        lo, hi = config.BOSS_LABEL_SCALES
        best = (0.0, 0.0, 1.0)
        rival = None
        for attempt in range(2):
            self._check()
            window_locator.ensure_foreground(gw)
            gray = cv2.cvtColor(img_proc.take_screenshot(region), cv2.COLOR_BGR2GRAY)
            ranges = []
            known = self.label_scales.get(name)
            if known:   # tỉ lệ đã khớp lần trước -> dò hẹp quanh đó trước (nhanh)
                ranges.append((max(lo, known - 0.03), min(hi, known + 0.03)))
            ranges.append((lo, hi))
            for r_lo, r_hi in ranges:
                m = img_proc.match_label(gray, label, r_lo, r_hi, siblings,
                                         config.BOSS_LABEL_CONFIDENCE, config.BOSS_LEVEL_CONFIDENCE,
                                         config.BOSS_LEVEL_RIVAL_MARGIN)
                if m.tpl is None:
                    continue
                best = max(best, (m.score, m.badge, m.scale))
                rival = m.rival or rival
                if m.ok:
                    dx = m.loc[0] + m.tpl.shape[1] // 2 - w // 2
                    dy = m.loc[1] + m.tpl.shape[0] // 2 - h // 2
                    self.label_scales[name] = m.scale
                    self.log.info(f"Thấy nhãn {name} (khớp {m.score:.2f} ở tỉ lệ {m.scale:.3f}, "
                                  f"số level {m.badge:.2f}, lệch giữa màn hình {dx:+d},{dy:+d}) "
                                  f"-> boss còn.")
                    self.last_boss_pos = None   # bản đồ đã đưa boss về giữa -> click giữa màn hình
                    return True
            if attempt == 0:
                time.sleep(0.8)
        if rival:
            self.log.warning(f"Nhãn giống {name} nhưng vòng số level khớp {rival[0]} hơn "
                             f"({rival[1]:.2f} > {best[1]:.2f}) -> boss ở đây khác level, bỏ qua.")
            return False
        self.log.warning(f"Không thấy nhãn {name} quanh giữa màn hình (khớp cao nhất "
                         f"{best[0]:.2f}/{config.BOSS_LABEL_CONFIDENCE} ở tỉ lệ {best[2]:.3f}, "
                         f"số level {best[1]:.2f}/{config.BOSS_LEVEL_CONFIDENCE}) "
                         f"-> boss không còn, bỏ qua.")
        return False

    def _default_boss_pos(self):
        """Giữa cửa sổ game (bản đồ vừa bay tới đúng tọa độ boss) + BOSS_OFFSET."""
        gw = self.game_window
        dx, dy = config.BOSS_OFFSET
        return (gw.left + gw.width // 2 + dx, gw.top + gw.height // 2 + dy)

    def attack_from_boss_menu(self):
        """Bấm vào boss, chờ menu có nút Tấn công (Step7) rồi bấm. False = không có nút -> bỏ qua boss."""
        boss_pos = self.last_boss_pos or self._default_boss_pos()
        self._ensure_game_active()
        action = None
        for i in range(4):   # menu có thể hiện chậm / click đầu chưa "ăn"
            self._click_at(boss_pos[0], boss_pos[1], f"con boss (lần {i + 1}/4)")
            time.sleep(1)
            action = self._find_with_retry(config.BOSS_ACTION_MENU, self._client_region(),
                                           "nút Tấn công trong menu boss (Step7)",
                                           attempts=2, delay=0.8)
            if action:
                break
        if not action:
            self.log.warning("Bấm vào boss 4 lần không thấy nút Tấn công -> boss không còn, bỏ qua.")
            return False
        self._click_at(action[0], action[1], "nút Tấn công (Step7)")
        time.sleep(config.UI_CLICK_DELAY)
        return True

    def select_solo_attack(self):
        solo = self._locate("Step8", config.SOLO_ATTACK_BUTTON, "nút Tấn công solo (Step8)")
        if not solo:
            return False
        self._click_at(solo[0], solo[1], "nút Tấn công solo (Step8)")
        time.sleep(config.UI_CLICK_DELAY)
        return True

    def select_army(self, army):
        tpl = config.ARMY_TEMPLATES.get(army)
        if not tpl or not os.path.isfile(tpl):
            self.log.error(f"Không có ảnh nút đạo quân {army} (templates/March{army}.png).")
            return False
        pos = self._find_with_retry(tpl, self._client_region(), f"nút đạo quân {army}",
                                    confidence=config.ARMY_CONFIDENCE)
        if not pos:
            return False
        self._click_at(pos[0], pos[1], f"đạo quân {army} (March{army})")
        time.sleep(config.UI_CLICK_DELAY)
        return True

    def army_ready(self, army):
        """
        Sau khi bấm MarchN: ô tướng của đạo đó trống "+" (Waiting) mà không thấy tướng
        (Ready) -> tướng đang đi, đạo chưa về -> False. Còn lại -> True.
        Chưa có ảnh Ready/Waiting của tài khoản -> không kiểm tra (True).
        """
        state = self.army_state(army)
        if state == "no_images":
            if ("army", army) not in self._warned_images:
                self._warned_images.add(("army", army))
                self.log.info(f"Chưa có ảnh Ready/Waiting cho đạo {army} -> không kiểm tra đạo đã về.")
            return True
        if state == "unknown":
            self.log.warning(f"-> vẫn hành quân. Ảnh Ready.png của đạo {army} có đúng tướng?")
        return state != "waiting"

    def army_state(self, army):
        """
        Sau khi bấm MarchN, xem ô tướng: "ready" (thấy tướng), "waiting" (ô trống "+", đạo
        chưa về), "unknown" (không khớp ảnh nào), "no_images" (tài khoản chưa có ảnh).
        """
        images = self.army_images(army) if self.army_images else None
        if not images:
            return "no_images"
        ready, waiting = images
        time.sleep(config.ARMY_STATE_DELAY)
        conf = config.ARMY_STATE_CONFIDENCE
        r = w = 0.0
        for attempt in range(2):   # ô tướng có thể đổi hình chậm -> xem 2 lần
            self._check()
            window_locator.ensure_foreground(self.game_window)
            screen = img_proc.take_screenshot(self._client_region())
            r = img_proc.match_template(screen, ready)[0]
            w = img_proc.match_template(screen, waiting)[0]
            if r >= conf:
                self.log.info(f"Đạo {army} sẵn sàng (Ready {r:.2f}).")
                return "ready"
            if w < conf:
                break
            if attempt == 0:
                time.sleep(0.8)
        if w >= conf:
            self.log.info(f"Đạo {army} chưa về: ô tướng trống (Waiting {w:.2f}, Ready {r:.2f}).")
            return "waiting"
        self.log.warning(f"Không nhận ra ô tướng của đạo {army} (Ready {r:.2f}, Waiting {w:.2f}, "
                         f"cần {conf}).")
        return "unknown"

    def find_march_button(self):
        return self._locate("Step11", config.MARCH_BUTTON, "nút Hành quân (Step11)")

    def read_march_time(self):
        """Đọc thời gian hành quân 1 chiều trên nút Hành quân -> self.march_time_oneway."""
        try:
            self._ensure_game_active()
            self.march_time_oneway = march_time_reader.read_march_time(self._client_region())
            if self.march_time_oneway:
                self.log.info(f"Thời gian hành quân 1 chiều: {self.march_time_oneway}s")
        except BotStopped:
            raise
        except Exception as e:
            self.log.warning(f"Lỗi khi đọc thời gian hành quân: {e}")
        return self.march_time_oneway

    def click_march(self, march):
        self._click_at(march[0], march[1], "nút Hành quân (Step11)")
        time.sleep(config.UI_CLICK_DELAY)
        self.log.info("Đã xuất quân.")

    def confirm_after_march(self):
        """Popup xác nhận chỉ hiện khi boss mạnh hơn quân - không bắt buộc."""
        confirm = self._find_with_retry(config.MARCH_CONFIRM, self._client_region(),
                                        "nút xác nhận (Step12)", attempts=3, delay=0.8)
        if confirm:
            self._click_at(confirm[0], confirm[1], "nút xác nhận (Step12)")
            time.sleep(config.UI_CLICK_DELAY)
        return True

    def click_after_confirm(self):
        """Step13: về bản đồ chính trước khi sang boss mới."""
        time.sleep(config.AFTER_CONFIRM_DELAY)
        btn = self._locate("Step13", config.AFTER_CONFIRM_BUTTON, "nút về bản đồ (Step13)",
                           attempts=3, delay=0.8, confidence=config.AFTER_CONFIRM_CONFIDENCE)
        if not btn:
            return False
        self._click_at(btn[0], btn[1], "nút về bản đồ (Step13)")
        time.sleep(config.UI_CLICK_DELAY)
        return True

    def back_to_map(self):
        """
        Sau khi 1 bước lỗi giữa chừng (vd đang ở màn hình Hành quân): đóng các màn
        hình đang mở cho tới khi thấy thanh tọa độ (Step1) của bản đồ thế giới.
        Thử lần lượt: nút Back.png (nếu bạn có chụp) -> phím Esc -> nút Step13.
        """
        gw = self.game_window
        tries = []
        if os.path.isfile(config.BACK_BUTTON):
            tries.append("back")
        tries += ["esc", "esc", "m", "step13"]
        for how in [None] + tries:
            if how == "back":
                pos = self._find_with_retry(config.BACK_BUTTON, gw.region, "nút Back", attempts=1)
                if pos:
                    self._click_at(pos[0], pos[1], "nút Back")
            elif how == "esc":
                self._press("esc", "đóng màn hình đang mở")
            elif how == "m":   # có thể đang ở trong thành -> M ra bản đồ
                self._press(config.CITY_TOGGLE_KEY, "thử ra bản đồ (nếu đang trong thành)")
                time.sleep(config.CITY_TOGGLE_DELAY)
            elif how == "step13":
                self.click_after_confirm()
            if how:
                time.sleep(config.UI_CLICK_DELAY)
            if self.on_world_map():
                if how:
                    self.log.info("Đã về bản đồ thế giới.")
                return True
        self.log.warning("Không về được bản đồ thế giới (không thấy Step1).")
        return False

    def _press(self, key, why=""):
        self._ensure_game_active()
        self.log.info(f"  nhấn phím {key.upper()}" + (f" - {why}" if why else ""))
        pyautogui.press(key)

    def on_world_map(self):
        """Đang ở bản đồ thế giới, không popup che: thấy thanh tọa độ (Step1)."""
        self._check()
        window_locator.ensure_foreground(self.game_window)
        return img_proc.find_image_on_screen(config.COORD_BAR, self.game_window.region,
                                             config.COORD_BAR_CONFIDENCE) is not None

    def reset_zoom(self):
        """Đưa zoom bản đồ về mặc định: nhấn M vào thành rồi nhấn M ra lại bản đồ."""
        if not self.back_to_map():
            self.log.warning("Không về được bản đồ thế giới -> chưa đưa được zoom về mặc định.")
            return False
        self.log.info("Đưa zoom bản đồ về mặc định: M vào thành, M ra bản đồ.")
        self._press(config.CITY_TOGGLE_KEY, "vào thành")
        time.sleep(config.CITY_TOGGLE_DELAY)
        if self.on_world_map():
            self.log.warning("Nhấn M nhưng vẫn thấy bản đồ thế giới (chưa vào được thành) "
                             "-> chưa đưa được zoom về mặc định.")
            return False
        for attempt in range(3):
            self._press(config.CITY_TOGGLE_KEY, "ra bản đồ")
            time.sleep(config.CITY_TOGGLE_DELAY)
            if self.on_world_map():
                self.label_scales.clear()   # zoom đã đổi -> dò lại tỉ lệ nhãn
                self.log.info("Đã ra bản đồ thế giới với zoom mặc định.")
                return True
            self.log.info("Chưa ra được bản đồ (có popup trong thành chặn phím M?) -> Esc rồi thử lại.")
            self._press("esc", "đóng popup trong thành")
            time.sleep(config.UI_CLICK_DELAY)
        self.log.warning("Không ra được bản đồ thế giới sau khi vào thành.")
        return False

    def read_boss_popup(self):
        """Đọc level / lực chiến / tọa độ trên popup boss đang mở (boss_popup.py)."""
        self._check()
        window_locator.ensure_foreground(self.game_window)
        try:
            info = boss_popup.read_boss_info(img_proc.take_screenshot(self._client_region()))
        except BotStopped:
            raise
        except Exception as e:
            self.log.warning(f"Lỗi khi đọc popup boss: {e}")
            info = boss_popup.BossInfo(source="lỗi")
        self.log.info(f"Popup: {info}")
        return info

    def close_popup(self):
        self._press("esc", "đóng popup boss")
        time.sleep(config.UI_CLICK_DELAY)
        self.back_to_map()

    def hunt_boss(self, boss, army, max_seconds=0, judge=None):
        """
        Đánh 1 boss. Trả về:
          SENT    - đã bấm Hành quân (đánh thật)
          GONE    - boss không còn: không thấy nhãn, hoặc bấm vào boss không có nút
                    Tấn công (self.gone_reason = "label" / "no_attack")
          SKIP    - popup cho thấy không nên đánh (boss khác / quá mạnh) -> self.skip_reason
          BUSY    - đạo quân chưa về (ô tướng trống) -> chưa đánh
          TOO_FAR - hành quân 1 chiều > max_seconds (0 = không giới hạn) -> chưa đánh
          FAILED  - 1 bước không làm được (nhận diện ảnh sai...) -> self.failed_step
        judge(info, army) -> ("ok", đạo dùng) / ("skip", lý do) / ("fail", lý do): quyết định
        theo popup. Đạo thực dùng ở self.used_army.
        """
        self.last_boss_pos = None
        self.march_time_oneway = None
        self.failed_step = None
        self.gone_reason = None
        self.skip_reason = None
        self.used_army = army
        self.popup_info = None
        if not self.go_to(boss.x, boss.y):
            self.failed_step = "bay tới tọa độ (Step1-5)"
            return FAILED
        if not self.verify_boss(boss):
            self.gone_reason = "label"
            return GONE
        if not self.attack_from_boss_menu():
            self.gone_reason = "no_attack"
            return GONE
        solo = self._locate("Step8", config.SOLO_ATTACK_BUTTON, "nút Tấn công solo (Step8)")
        if not solo:
            self.failed_step = "nút Tấn công solo (Step8)"
            return FAILED
        if config.POPUP_CHECK and judge:
            self.popup_info = info = self.read_boss_popup()
            verdict, value = judge(info, army)
            if verdict != "ok":
                self.log.warning(f"Không đánh: {value}")
                self.close_popup()
                if verdict == "skip":
                    self.skip_reason = value
                    return SKIP
                self.failed_step = value
                return FAILED
            if value != army:
                self.log.info(f"-> dùng đạo {value} thay đạo {army}.")
                army = self.used_army = value
        self._click_at(solo[0], solo[1], "nút Tấn công solo (Step8)")
        time.sleep(config.UI_CLICK_DELAY)
        for step, name in [(lambda: self.select_army(army), f"nút đạo quân March{army}.png")]:
            if not step():
                self.failed_step = name
                return FAILED
        if not self.army_ready(army):
            return BUSY
        march = self.find_march_button()
        if not march:
            self.failed_step = "nút Hành quân (Step11)"
            return FAILED
        seconds = self.read_march_time()
        if max_seconds and seconds and seconds > max_seconds:
            self.log.info(f"Hành quân 1 chiều {seconds}s > {max_seconds}s -> KHÔNG xuất quân.")
            return TOO_FAR
        if max_seconds and not seconds:
            self.log.warning(f"Không đọc được thời gian hành quân -> không biết có quá "
                             f"{max_seconds}s không, vẫn xuất quân.")
        self.click_march(march)
        self.confirm_after_march()
        return SENT

    def test_jump(self, x, y, confirm, min_drags=0):
        """Thử dịch chuyển tự động: bay tới (x, y) rồi nhảy cạnh giữa màn hình."""
        if not self.go_to(x, y):
            return False
        gw = self.game_window
        return self.jumper.jump_near((gw.left + gw.width // 2, gw.top + gw.height // 2),
                                     confirm=confirm, min_drags=min_drags)

    # -------------------- đạo quân --------------------
    def mark_army_sent(self, army):
        """Giờ về ước lượng = 2 x thời gian hành quân + đánh + buffer."""
        T = self.march_time_oneway
        busy = (2 * T + config.BATTLE_DURATION + config.MARCH_WAIT_BUFFER) if T \
            else config.ARMY_DEFAULT_ROUNDTRIP
        self.army_busy_until[army] = time.time() + busy
        self.log.info(f"Đạo quân {army} bận khoảng {busy:.0f}s.")

    def read_march_status(self):
        """
        Bộ đếm "Hành quân x/y" (OCR) + số icon ▶▶ / « trên bảng, lấy số LỚN HƠN.
        Bảng báo 0 đạo đang đi -> mọi đạo quân đã về, xóa giờ về ước lượng.
        Returns: (đang đi, tối đa, mô tả) hoặc None nếu không đọc được gì.
        """
        self._check()
        window_locator.ensure_foreground(self.game_window)
        panel = img_proc.take_screenshot(march_time_reader.march_panel_area(self._client_region()))
        count = march_time_reader.read_march_count(panel)
        icons = march_time_reader.count_march_icons(panel)
        if count:
            used, total = count
            status = ((used, total, f"bộ đếm {used}/{total}") if icons is None else
                      (max(used, icons), total, f"bộ đếm {used}/{total}, {icons} icon"))
        elif icons is not None:
            status = (icons, config.MAX_MARCHES, f"{icons} icon")
        else:
            return None
        if status[0] == 0 and any(t > time.time() for t in self.army_busy_until.values()):
            self.log.info("Bảng Hành quân trống -> mọi đạo quân đã về.")
            self.army_busy_until = {n: 0.0 for n in self.army_busy_until}
        return status

    def march_slot_free(self):
        """Còn đường hành quân trống? Không đọc được bảng -> coi như còn."""
        status = self.read_march_status()
        if not status:
            return True
        used, total, detail = status
        if used >= total:
            self.log.info(f"Đang đi {used}/{total} ({detail}) -> đủ đường, chờ đạo quân về.")
            return False
        return True


# ======================================================
# ĐIỀU PHỐI NHIỀU TÀI KHOẢN
# ======================================================
class Runner:
    """Trạng thái chạy của 1 tài khoản."""

    def __init__(self, account):
        self.acc = account
        self.log = _Prefixed(logger, account.name)
        self.client = None
        self.cluster = None
        self.pending = []
        self.needs_plan = True
        self.plan_failed = False
        self.retry_at = 0.0
        self.panel_check_at = 0.0
        self.fail_streak = 0
        self.boss_fails = {}     # (x, y) -> số lần đánh lỗi liên tiếp (do nhận diện ảnh)
        self.given_up = {}       # (x, y) -> lúc tạm bỏ qua (lỗi quá MAX_BOSS_ATTEMPTS lần)
        self.too_far = {}        # (x, y) -> vị trí thành lúc đo thấy hành quân quá lâu
        self.march_rates = {}    # đạo -> [giây/ô] đo được (cần biết tọa độ thành)
        self.planned_no_jump = None   # chế độ lúc chọn boss lần cuối (đổi chế độ -> chọn lại)
        self.status = "chưa bắt đầu"

    def set_status(self, text, log_level=None):
        if log_level and text != self.status:
            self.log.log(log_level, text)
        self.status = text


class MultiBot:
    def __init__(self, settings, account_list, on_change=None, stats=None):
        pyautogui.FAILSAFE = config.ENABLE_FAILSAFE
        pyautogui.PAUSE = config.UI_CLICK_DELAY
        self.settings = settings
        self.on_change = on_change or (lambda: None)   # gọi khi vị trí thành đổi -> lưu cấu hình
        self.stats = stats if stats is not None else attack_stats.AttackStats()
        self.power_memory = boss_popup.PowerMemory(config.BOSS_POWER_FILE)
        self.running = True
        self._stop_event = threading.Event()
        self.history = bot_memory.HuntHistory(settings.hunted_minutes)
        self.positions = (bot_memory.PositionMemory(config.LEARN_CONFIRM_COUNT,
                                                    config.LEARN_RECHECK_EVERY)
                          if config.LEARN_POSITIONS else None)
        self.runners = [Runner(a) for a in account_list if a.enabled]
        self.bosses = []
        self.fetched_at = None
        self._last_refresh = 0.0       # lần cuối thử lấy danh sách boss mới
        # Chờ bạn dịch chuyển thành
        self.jump_request = None        # dict khi đang chờ, None khi không
        self.jump_answer = None
        self.jump_event = threading.Event()

    # -------------------- điều khiển từ UI / phím tắt --------------------
    def stop(self):
        self.running = False
        self._stop_event.set()
        self.jump_event.set()

    def answer_jump(self, jumped=True):
        """jumped=True: đã nhảy tới tâm cụm. False: không nhảy, đánh từ chỗ cũ."""
        if self.jump_request:
            self.jump_answer = jumped
            self.jump_event.set()

    def _sleep(self, seconds):
        if self._stop_event.wait(seconds):
            raise BotStopped()

    def snapshot(self):
        """Trạng thái từng tài khoản cho UI."""
        now = time.time()
        rows = []
        for r in self.runners:
            busy = ""
            if r.client:
                busy = ", ".join(f"{n}: {int(t - now)}s"
                                 for n, t in r.client.army_busy_until.items() if t > now)
            city = f"{r.acc.city[0]}:{r.acc.city[1]}" if r.acc.city else "?"
            cluster = (f"{r.cluster.center[0]}:{r.cluster.center[1]}" if r.cluster else
                       "không nhảy" if r.planned_no_jump else "-")
            rows.append((r.acc.name, "có" if r.client else "không", city, cluster,
                         len(r.pending), busy, r.status))
        return rows

    # -------------------- danh sách boss --------------------
    def _wanted_levels(self):
        """{loại boss: [level]} mà đạo quân của các tài khoản đang chạy được giao đánh."""
        wanted = {}
        for r in self.runners:
            for chosen in r.acc.armies.values():
                for cat, levels in chosen.items():
                    wanted.setdefault(cat, set()).update(levels)
        return {cat: sorted(levels) for cat, levels in wanted.items()}

    def _sync_filter(self):
        """
        Bật đúng các loại/level cần trên bộ lọc evonai.app (trang chỉ liệt kê boss của
        level đang bật). Trả về số nút đã bấm (0 nếu không đổi / không đọc được Chrome).
        """
        if not config.DASHBOARD_FILTER_SYNC:
            return 0
        import fetch_bosses_chrome as fbc
        wanted = self._wanted_levels()
        try:
            clicks, _state, left = fbc.dashboard_filter(config.CHROME_DEBUG_PORT, wanted, apply=True)
        except Exception as e:
            logger.warning(f"Không đồng bộ được bộ lọc evonai.app: {e}")
            return 0
        if clicks:
            need = ", ".join(f"{cat} {boss_catalog.format_levels(lv)}" for cat, lv in wanted.items())
            logger.info(f"Đã bật/tắt {clicks} level trên bộ lọc evonai.app cho khớp đạo quân ({need}).")
            time.sleep(2)   # chờ trang cập nhật danh sách boss
        if left:
            logger.warning(f"Bộ lọc evonai.app còn {left} level chưa khớp đạo quân.")
        return clicks

    def _get_bosses(self, want_fresh, retry=True):
        """
        want_fresh=True: lấy mới từ Chrome (đồng bộ bộ lọc trước). Không lấy được thì
        dùng tạm boss_list.json nếu chưa quá settings.max_age_minutes; quá hạn thì chờ
        rồi thử lại (retry=True). want_fresh=False: dùng file nếu chưa quá hạn.
        """
        import fetch_bosses_chrome as fbc

        if self._sync_filter():
            want_fresh = True    # bộ lọc vừa đổi -> danh sách cũ thiếu boss
        elif want_fresh and self.fetched_at and time.time() - self.fetched_at < REFETCH_MIN_SECONDS:
            return self.bosses
        max_age = self.settings.max_age_minutes
        while self.running:
            saved, fetched_at = boss_list.load()
            age = boss_list.age_minutes(fetched_at)
            stale = age is None or age > max_age
            if not want_fresh and not stale:
                logger.info(f"Dùng danh sách boss đã lưu: {len(saved)} boss, lấy {age:.0f} phút trước.")
                self.fetched_at = fetched_at
                return saved
            if stale and age is not None:
                logger.info(f"Danh sách boss đã lưu từ {age:.0f} phút trước (> {max_age}) "
                            f"-> lấy mới hoàn toàn.")
            logger.info("Lấy danh sách boss từ evonai.app...")
            try:
                fresh = fbc.fetch_bosses(port=config.CHROME_DEBUG_PORT, save=True)
                if fresh:
                    self.fetched_at = time.time()
                    logger.info(f"Lấy được {len(fresh)} boss.")
                    return fresh
                logger.warning("Trang evonai.app không có boss nào.")
            except Exception as e:
                logger.warning(f"Không lấy được danh sách boss từ Chrome: {e}")
            if saved and (not stale or not retry):
                logger.info(f"-> Dùng tạm danh sách đã lưu ({len(saved)} boss).")
                self.fetched_at = fetched_at
                return saved
            if not retry:
                return []
            logger.info(f"Chờ {config.REFRESH_RETRY_SECONDS}s rồi thử lại.")
            self._sleep(config.REFRESH_RETRY_SECONDS)
        return []

    # -------------------- chọn cụm & boss --------------------
    def _available(self, r, b):
        """
        Boss b còn để tài khoản r đánh: chưa ai đánh, r có đạo được giao, r chưa tạm bỏ
        qua, và không phải mọi đạo được giao đều đã ĐO thấy hành quân quá lâu.
        """
        arms = r.acc.armies_for(b)
        if self.history.done_ago(b.x, b.y) is not None or not arms:
            return False
        if all(self._too_far(r, b, a, predict=False) or not self._power_ok(r, b, a) for a in arms):
            return False
        t = r.given_up.get(b.xy)
        return t is None or time.time() - t >= self.settings.hunted_minutes * 60

    def _power_ok(self, r, b, army):
        """Lực chiến đã biết của loại+level này không quá tối đa của đạo (chưa biết -> True)."""
        known = self.power_memory.get(b.category, b.level) if config.POPUP_CHECK else None
        return known is None or known <= r.acc.power_limit(army)

    @staticmethod
    def _origin(r):
        """Điểm tính khoảng cách: vị trí thành, chưa biết thì tâm cụm, không có cụm -> None."""
        return r.acc.city or (r.cluster.center if r.cluster else None)

    def _estimate_seconds(self, r, b, army):
        """Ước lượng giây hành quân 1 chiều của đạo army tới b (giây/ô đã đo x khoảng cách)."""
        rates = r.march_rates.get(army)
        if not r.acc.city or not rates or len(rates) < config.MARCH_RATE_MIN_SAMPLES:
            return None
        return statistics.median(rates) * boss_list.distance(r.acc.city, b.xy)

    def _too_far(self, r, b, army, predict=True):
        """
        Đạo army tới boss b mất quá max_march_seconds: đã đo thấy (ở vị trí thành hiện
        tại), hoặc predict=True và ước lượng theo giây/ô vượt giới hạn x MARCH_RATE_MARGIN.
        """
        limit = self.settings.max_march_seconds
        if not limit:
            return False
        key = (b.xy, army)
        if key in r.too_far and r.too_far[key] == r.acc.city:
            return True
        if not predict:
            return False
        est = self._estimate_seconds(r, b, army)
        return est is not None and est > limit * config.MARCH_RATE_MARGIN

    def _record_march_time(self, r, boss, army):
        """Lưu giây/ô của đạo army (cần tọa độ thành) để đoán trước boss nào quá xa."""
        seconds = r.client.march_time_oneway
        if not seconds or not r.acc.city:
            return
        d = boss_list.distance(r.acc.city, boss.xy)
        if d < MIN_RATE_DISTANCE:
            return
        rates = r.march_rates.setdefault(army, [])
        rates.append(seconds / d)
        del rates[:-MAX_RATE_SAMPLES]

    def _plan(self, r, interactive=True):
        """
        Chọn boss cho tài khoản r.
        Chế độ không nhảy: mọi boss hợp đạo quân (biết vị trí thành -> gần trước).
        Còn lại: chọn cụm; interactive=True -> hỏi nhảy thành nếu cần.
        """
        targets = [b for b in self.bosses if self._available(r, b)]
        r.planned_no_jump = self.settings.no_jump
        if not targets:
            r.cluster, r.pending = None, []
            r.set_status("không có boss hợp với các đạo quân (hoặc đã đánh hết)", logging.INFO)
            return False
        if self.settings.no_jump:
            city = r.acc.city
            if city:
                targets.sort(key=lambda b: boss_list.distance(city, b.xy))
            r.cluster, r.pending, r.needs_plan = None, targets, False
            where = (f"từ thành X:{city[0]} Y:{city[1]}, boss gần trước" if city else
                     "chưa nhập tọa độ thành -> theo thứ tự danh sách")
            r.log.info(f"Không nhảy: {len(targets)} boss hợp đạo quân ({where}).")
            r.set_status(f"không nhảy, {len(targets)} boss")
            return True
        clusters = boss_planner.plan(targets, self.settings.k)
        others = [o.cluster.center for o in self.runners if o is not r and o.cluster]

        def shared(c):
            return sum(1 for oc in others
                       if boss_list.distance(oc, c.center) <= self.settings.share_radius)

        city = r.acc.city

        def score(c):   # nhiều boss / ít tài khoản chung khu -> gần thành -> cụm gọn
            gap = boss_list.distance(city, c.center) if city else 0
            return (c.count / (1 + shared(c)), -gap, -c.max_radius)

        best = max(clusters, key=score)
        r.cluster, r.pending, r.needs_plan = best, [b for b, _ in best.members], False
        n = shared(best)
        r.log.info(f"Chọn cụm X:{best.center[0]} Y:{best.center[1]}: {best.count} boss, "
                   f"bán kính {best.max_radius:.0f} ô"
                   + (f", chung khu với {n} tài khoản khác." if n else "."))
        r.set_status(f"cụm {best.center[0]}:{best.center[1]}")
        if interactive:
            need, why = self._needs_jump(r.acc.city, best)
            if need:
                self._request_jump(r, best)
            else:
                r.log.info(why)
        return True

    def _needs_jump(self, city, cluster):
        """(có cần hỏi nhảy không, lý do nếu không)."""
        if city is None:
            return True, ""
        gap = boss_list.distance(city, cluster.center)
        if gap <= self.settings.jump_skip_distance:
            return False, f"Thành cách tâm cụm {gap:.0f} ô -> không cần nhảy."
        if cluster.count < self.settings.min_jump_bosses:
            return False, (f"Cụm chỉ có {cluster.count} boss (< {self.settings.min_jump_bosses}) "
                           f"-> không nhảy, đánh từ chỗ thành đang ở (cách {gap:.0f} ô).")
        return True, ""

    def _pick(self, r):
        """
        Chọn (boss, đạo) để đánh ngay, KHÔNG đợi theo thứ tự danh sách:
          1. Boss trong cụm, gần thành trước; boss chỉ hợp đạo đang bận -> bỏ qua, xét boss kế.
          2. Trong cụm không còn boss nào hợp đạo rảnh -> boss ngoài cụm nhưng không xa
             thành hơn boss xa nhất của cụm.
        Đạo có bật thứ tự ưu tiên -> boss xếp trên đánh trước, cùng hạng mới xét gần/xa.
        Boss hợp nhiều đạo rảnh -> dùng đạo ÍT boss khác cần nhất (giữ đạo hiếm cho boss
        chỉ đạo đó đánh được). Đạo đo/đoán hành quân quá lâu tới boss -> không dùng.
        Không biết vị trí thành lẫn cụm (chế độ không nhảy) -> theo thứ tự danh sách.
        Không có gì để đánh -> (None, None).
        """
        r.pending = [b for b in r.pending if self._available(r, b)]
        self._drop_predicted_too_far(r)
        origin = self._origin(r)
        now = time.time()
        free = {a for a, t in r.client.army_busy_until.items() if t <= now}
        if not free:
            return None, None
        pending_armies = [r.acc.armies_for(b) for b in r.pending]
        need = {a: sum(1 for arms in pending_armies if a in arms) for a in free}
        ranks = {a: r.acc.rank_map(a) for a in free}

        def dist(b):
            return boss_list.distance(origin, b.xy) if origin else 0

        def choose(candidates):
            best, best_key = (None, None), None
            for i, b in enumerate(candidates):
                d = dist(b)
                for a in r.acc.armies_for(b):
                    if a not in free or self._too_far(r, b, a) or not self._power_ok(r, b, a):
                        continue
                    m = ranks[a]
                    rank = 0 if m is None else m.get((b.category, b.level), len(m))
                    key = (rank, d, i, need[a], a)
                    if best_key is None or key < best_key:
                        best, best_key = (b, a), key
            return best

        boss, army = choose(r.pending)
        if boss is None and r.cluster is not None:
            reach = max(boss_list.distance(origin, b.xy) for b, _ in r.cluster.members)
            in_cluster = {b.xy for b, _ in r.cluster.members}
            near = [b for b in self.bosses if b.xy not in in_cluster and self._available(r, b)
                    and boss_list.distance(origin, b.xy) <= reach]
            boss, army = choose(near)
            if boss is not None:
                r.log.info(f"Cụm không còn boss hợp đạo rảnh {sorted(free)} -> đánh boss ngoài cụm "
                           f"{boss.label} (cách thành {boss_list.distance(origin, boss.xy):.0f} ô, "
                           f"<= {reach:.0f} ô).")
        return boss, army

    def _judge(self, r, boss, info, army):
        """
        Quyết định sau khi đọc popup boss. ("ok", đạo) / ("skip", lý do) / ("fail", lý do).
          - tọa độ / level khác boss trong danh sách -> bấm nhầm boss khác: skip
          - không đọc được lực chiến -> fail (KHÔNG đánh, thử lại sau)
          - lực chiến khác lần trước của loại+level này -> boss khác: skip
          - lực chiến > tối đa của đạo -> đạo rảnh khác đủ mạnh, không có thì skip
        """
        P = boss_popup.format_power
        if info.x is not None and info.y is not None and (info.x, info.y) != boss.xy:
            return "skip", (f"popup là boss ở X:{info.x} Y:{info.y}, không phải X:{boss.x} "
                            f"Y:{boss.y} (bấm nhầm boss khác)")
        if info.level is not None and boss.level is not None and info.level != boss.level:
            return "skip", f"popup là Lv.{info.level}, danh sách ghi Lv.{boss.level}"
        if info.power is None:
            return "fail", "không đọc được lực chiến trên popup"
        known = self.power_memory.get(boss.category, boss.level)
        if known and abs(info.power - known) > known * config.POPUP_POWER_TOLERANCE:
            return "skip", (f"lực chiến {P(info.power)} khác {boss.category} Lv.{boss.level} "
                            f"đã gặp ({P(known)}) -> không phải boss này")
        if info.power <= r.acc.power_limit(army):
            return "ok", army
        now = time.time()
        others = [a for a in r.acc.armies_for(boss)
                  if a != army and r.client.army_busy_until.get(a, 0) <= now
                  and not self._too_far(r, boss, a) and info.power <= r.acc.power_limit(a)]
        if others:
            return "ok", min(others, key=lambda a: (r.acc.power_limit(a), a))   # đạo yếu nhất vẫn đủ
        limits = ", ".join(f"đạo {a} ≤ {r.acc.max_power.get(a)}" for a in r.acc.armies_for(boss))
        return "skip", f"lực chiến {P(info.power)} quá mạnh ({limits}, đạo khác bận)"

    def _drop_predicted_too_far(self, r):
        """Boss mà MỌI đạo được giao đều đoán hành quân quá lâu -> ghi lại, bỏ khỏi danh sách chờ."""
        limit = self.settings.max_march_seconds
        if not limit or not r.acc.city or not r.march_rates:
            return
        keep, dropped = [], 0
        for b in r.pending:
            arms = r.acc.armies_for(b)
            if all(self._too_far(r, b, a) for a in arms):
                for a in arms:
                    r.too_far[(b.xy, a)] = r.acc.city
                dropped += 1
            else:
                keep.append(b)
        if dropped:
            r.pending = keep
            rates = ", ".join(f"đạo {a} ~{statistics.median(v):.1f}s/ô"
                              for a, v in sorted(r.march_rates.items())
                              if len(v) >= config.MARCH_RATE_MIN_SAMPLES)
            r.log.info(f"Bỏ {dropped} boss đoán hành quân 1 chiều > {limit}s ({rates}).")

    def _request_jump(self, r, cluster):
        """TẠM DỪNG mọi tài khoản, chờ bạn dịch chuyển thành của tài khoản r."""
        x, y = cluster.center
        self.jump_event.clear()
        self.jump_answer = None
        self.jump_request = {"account": r.acc.name, "x": x, "y": y, "count": cluster.count}
        r.set_status(f"CHỜ BẠN NHẢY tới X:{x} Y:{y}")
        logger.warning("=" * 60)
        logger.warning(f"[{r.acc.name}] HÃY DỊCH CHUYỂN THÀNH TỚI  X:{x} Y:{y}  "
                       f"({cluster.count} boss, bán kính {cluster.max_radius:.0f} ô)")
        if r.acc.city:
            logger.warning(f"(thành đang ở X:{r.acc.city[0]} Y:{r.acc.city[1]}, "
                           f"cách {boss_list.distance(r.acc.city, cluster.center):.0f} ô)")
        logger.warning(f"Mọi tài khoản tạm dừng. Nhảy xong, để game ở BẢN ĐỒ THẾ GIỚI rồi "
                       f"nhấn {config.JUMP_DONE_HOTKEY} (hoặc nút 'Đã nhảy xong' trong UI).")
        logger.warning("=" * 60)
        if r.client.refresh_window():
            r.client.go_to(x, y)   # đưa bản đồ tới đó cho bạn dễ nhảy

        next_beep = 0.0
        while self.running and not self.jump_event.is_set():
            if time.time() >= next_beep:
                for _ in range(3):
                    winsound.Beep(1200, 150)
                next_beep = time.time() + 60
            self.jump_event.wait(1)
        self.jump_request = None
        if not self.running:
            raise BotStopped()
        if self.jump_answer is False:
            r.log.info("Không nhảy -> đánh cụm từ vị trí thành hiện tại.")
            return
        r.acc.city = (x, y)
        self.on_change()
        r.log.info(f"Thành đã ở X:{x} Y:{y}. Tiếp tục.")

    # -------------------- vòng lặp --------------------
    def _attach(self, r):
        user = r.acc.windows_user
        gw = window_locator.find_account_window(user)
        if gw is None:
            r.set_status(f"không thấy game của user Windows '{user}'", logging.WARNING)
            return False
        r.client = GameClient(self, r.acc.name,
                              lambda u=user: window_locator.find_account_window(u),
                              gw, self.positions, army_images=r.acc.army_state_images)
        r.log.info(f"Cửa sổ game: {gw}")
        if config.ZOOM_RESET_ON_START:
            r.set_status("đưa zoom về mặc định")
            r.client.reset_zoom()
        r.set_status("sẵn sàng")
        return True

    def _step(self, r):
        """Cho tài khoản r đánh 1 boss nếu được. True nếu đã làm gì đó trên game."""
        now = time.time()
        if now < r.retry_at:
            return False
        if r.client is None and not self._attach(r):
            r.retry_at = now + config.ACCOUNT_RETRY_SECONDS
            return False
        if r.planned_no_jump is not None and r.planned_no_jump != self.settings.no_jump:
            r.log.info("Đã đổi chế độ " + ("-> KHÔNG nhảy" if self.settings.no_jump else "-> có nhảy")
                       + ", chọn lại boss.")
            r.needs_plan, r.plan_failed, r.cluster = True, False, None
        if r.needs_plan:
            if r.plan_failed:   # lần trước không có boss phù hợp -> xem danh sách mới
                self.bosses = self._get_bosses(want_fresh=True)
            r.plan_failed = not self._plan(r)
            if r.plan_failed:
                r.retry_at = now + config.REFRESH_RETRY_SECONDS
                return False

        boss, army = self._pick(r)
        if boss is None:
            if not r.pending:
                r.log.info("Hết boss để đánh -> lấy danh sách mới." if self.settings.no_jump else
                           "Đã đánh hết boss trong cụm -> lấy danh sách mới, chọn cụm tiếp theo.")
                r.needs_plan, r.cluster = True, None
                self.bosses = self._get_bosses(want_fresh=True)
            else:
                if any(t <= now for t in r.client.army_busy_until.values()):
                    r.set_status(f"đạo rảnh không có boss hợp / trong tầm ({len(r.pending)} boss "
                                 f"còn lại chờ đạo khác về hoặc danh sách mới)")
                else:
                    r.set_status(f"chờ đạo quân về ({len(r.pending)} boss còn lại)")
                if now >= r.panel_check_at and r.client.refresh_window():
                    r.panel_check_at = now + PANEL_CHECK_EVERY
                    r.client.read_march_status()   # bảng trống -> coi mọi đạo đã về
            return False

        if not r.client.refresh_window():
            r.log.warning("Mất cửa sổ game -> tìm lại sau.")
            r.client = None
            return False
        if not r.client.march_slot_free():
            r.set_status("đủ đường hành quân, chờ")
            r.retry_at = now + IDLE_SLEEP
            return True
        origin = self._origin(r)
        r.set_status(f"đánh {boss.label} (đạo {army})")
        attempt = r.boss_fails.get(boss.xy, 0) + 1
        est = self._estimate_seconds(r, boss, army)
        where = (f" (cách thành {boss_list.distance(origin, boss.xy):.0f} ô"
                 + (f", đoán ~{est:.0f}s" if est else "") + ")") if origin else ""
        ranks = r.acc.rank_map(army)
        prio = ranks.get((boss.category, boss.level)) if ranks else None
        r.log.info(f"--- {boss.label} X:{boss.x} Y:{boss.y}{where} -> đạo quân {army}"
                   + (f" (ưu tiên #{prio + 1})" if prio is not None else "")
                   + (f" (lần thử {attempt}/{MAX_BOSS_ATTEMPTS})" if attempt > 1 else "") + " ---")
        result = r.client.hunt_boss(boss, army, self.settings.max_march_seconds,
                                    judge=lambda info, a: self._judge(r, boss, info, a))
        army = r.client.used_army or army   # popup có thể đã đổi sang đạo khác đủ mạnh
        info = r.client.popup_info
        if result in (SENT, TOO_FAR):
            self._record_march_time(r, boss, army)
        if (result == SENT and info and info.power is not None and boss.level is not None
                and self.power_memory.get(boss.category, boss.level) is None):
            self.power_memory.learn(boss.category, boss.level, info.power)   # chỉ ghi lần đầu

        if result == SKIP:
            # Popup cho thấy boss khác / quá mạnh: tài khoản này bỏ qua, KHÔNG ghi đã đánh
            r.given_up[boss.xy] = time.time()
            r.boss_fails.pop(boss.xy, None)
            r.fail_streak = 0
            if boss in r.pending:
                r.pending.remove(boss)
            r.log.info(f"Bỏ qua {boss.label} ({self.settings.hunted_minutes} phút): "
                       f"{r.client.skip_reason}")
            return True

        if result == TOO_FAR:
            # Chưa đánh: KHÔNG ghi đã đánh (tài khoản khác ở gần hơn vẫn đánh được)
            r.too_far[(boss.xy, army)] = r.acc.city
            r.boss_fails.pop(boss.xy, None)
            r.fail_streak = 0
            others = [a for a in r.acc.armies_for(boss) if not self._too_far(r, boss, a)]
            if others:
                r.log.info(f"Đạo {army} quá xa {boss.label} -> sẽ thử bằng đạo {others}.")
            else:
                if boss in r.pending:
                    r.pending.remove(boss)
                r.log.info(f"{boss.label} quá xa -> tài khoản này bỏ qua (không ghi đã đánh).")
            r.client.back_to_map()
            return True

        if result in (SENT, GONE):
            # Chỉ ghi "đã đánh" khi đánh thật hoặc boss đã biến mất -> mọi tài khoản bỏ qua
            self.history.add(boss.x, boss.y)
            r.boss_fails.pop(boss.xy, None)
            if boss in r.pending:
                r.pending.remove(boss)
            if result == SENT:
                r.fail_streak = 0
                r.client.mark_army_sent(army)
                try:
                    self.stats.add(r.acc.name, boss, army, power=info.power if info else None)
                except Exception as e:   # lỗi ghi thống kê không được làm dừng bot
                    r.log.warning(f"Không ghi được thống kê: {e}")
                if not r.client.click_after_confirm():
                    r.log.warning("Không nhấn được Step13. Vẫn tiếp tục.")
                return True
            r.log.info(f"{boss.label} không còn ở ({boss.x}, {boss.y}) -> bỏ qua.")
            # Không bấm Step13: game đang ở bản đồ, bấm vào chỗ nút đó = bấm lên bản đồ
            r.client.back_to_map()
            if r.client.gone_reason == "no_attack":
                # Nhiều boss liền không có nút Tấn công -> có thể do ảnh Step7 / chỗ bấm, không phải boss
                r.fail_streak += 1
                self._pause_if_failing(r, "boss liền bấm vào không thấy nút Tấn công (Step7) - "
                                          "nếu boss vẫn còn, kiểm tra Step7.png / BOSS_OFFSET")
            else:
                r.fail_streak = 0
            return True

        if result == BUSY:
            # Đạo quân chưa về -> không đánh, không tính là lỗi; 1 phút sau mới dùng lại đạo đó
            r.client.army_busy_until[army] = time.time() + config.ARMY_BUSY_RETRY_SECONDS
            r.log.info(f"Dừng lượt này, thử lại đạo {army} sau {config.ARMY_BUSY_RETRY_SECONDS}s "
                       f"({boss.label} vẫn trong danh sách chờ đánh).")
            r.client.back_to_map()
            return True

        # FAILED: nhận diện ảnh sai ở 1 bước -> KHÔNG ghi đã đánh, về bản đồ rồi làm lại từ đầu
        r.boss_fails[boss.xy] = attempt
        r.fail_streak += 1
        if attempt < MAX_BOSS_ATTEMPTS:
            r.log.warning(f"Lỗi ở bước: {r.client.failed_step} -> về bản đồ, đánh lại "
                          f"{boss.label} từ đầu (lần {attempt + 1}/{MAX_BOSS_ATTEMPTS}).")
        else:
            r.log.warning(f"Lỗi ở bước: {r.client.failed_step} - đã thử {attempt} lần -> tạm bỏ qua "
                          f"{boss.label} ({self.settings.hunted_minutes} phút), KHÔNG ghi là đã đánh.")
            r.given_up[boss.xy] = time.time()
            r.boss_fails.pop(boss.xy, None)
            if boss in r.pending:
                r.pending.remove(boss)
        r.client.back_to_map()
        self._pause_if_failing(r, "lần lỗi liên tiếp (game không ở bản đồ thế giới?)")
        return True

    @staticmethod
    def _pause_if_failing(r, what):
        """Lỗi MAX_FAIL_STREAK lần liền -> tài khoản nghỉ REFRESH_RETRY_SECONDS."""
        if r.fail_streak >= MAX_FAIL_STREAK:
            r.fail_streak = 0
            r.retry_at = time.time() + config.REFRESH_RETRY_SECONDS
            r.set_status(f"{MAX_FAIL_STREAK} {what} -> nghỉ {config.REFRESH_RETRY_SECONDS}s",
                         logging.WARNING)

    def run(self):
        logger.info("=" * 55)
        logger.info("🚀 EVONY AUTO BOT - SOLO MONSTERS")
        logger.info("=" * 55)
        if not self.runners:
            logger.error("Không có tài khoản nào được bật.")
            return
        for r in self.runners:
            for n in accounts.ARMY_NUMBERS:
                r.log.info(f"Đạo {n}: {r.acc.army_summary(n)}"
                           + (f" | ưu tiên: {r.acc.priority_summary(n)}" if r.acc.uses_priority(n) else ""))
        limit = self.settings.max_march_seconds
        logger.info(("Chế độ KHÔNG NHẢY: đánh từ chỗ thành đang ở." if self.settings.no_jump else
                     "Chế độ có nhảy: chọn cụm, hỏi bạn dịch chuyển thành khi cần.")
                    + (f" Hành quân 1 chiều > {limit}s -> bỏ qua boss." if limit else ""))
        try:
            self._refresh_list()   # luôn lấy danh sách mới khi bắt đầu (file đã lưu chỉ để dự phòng)
            replan_at = time.time() + self.settings.max_age_minutes * 60
            while self.running:
                now = time.time()
                if now >= replan_at:
                    logger.info(f"Đã chạy {self.settings.max_age_minutes} phút -> lấy danh sách "
                                f"mới, mọi tài khoản chọn lại cụm.")
                    self._refresh_list()
                    for r in self.runners:
                        r.needs_plan = True
                        r.too_far.clear()   # đo lại boss từng thấy quá xa
                    replan_at = now + self.settings.max_age_minutes * 60
                elif now - self._last_refresh >= config.BOSS_LIST_REFRESH_MINUTES * 60:
                    logger.info(f"Đã {config.BOSS_LIST_REFRESH_MINUTES} phút -> lấy danh sách boss mới.")
                    self._refresh_list()
                acted = False
                for r in self.runners:
                    if not self.running:
                        break
                    acted = self._step(r) or acted
                if not acted:
                    self._sleep(IDLE_SLEEP)
        except BotStopped:
            pass
        finally:
            self.running = False
            jump_to_boss.release_mouse()
            logger.info("✅ ĐÃ DỪNG BOT")

    def _refresh_list(self):
        """Lấy danh sách boss mới; bỏ khỏi cụm các boss không còn trên danh sách."""
        self._last_refresh = time.time()
        self.bosses = self._get_bosses(want_fresh=True)
        alive = {b.xy for b in self.bosses}
        for r in self.runners:
            if self.settings.no_jump and r.planned_no_jump:
                r.needs_plan = True   # không nhảy: lấy luôn boss mới xuất hiện
                continue
            before = len(r.pending)
            r.pending = [b for b in r.pending if b.xy in alive]
            if len(r.pending) < before:
                r.log.info(f"{before - len(r.pending)} boss trong cụm không còn trên danh sách -> bỏ.")

    def preview(self):
        """Lập kế hoạch thử cho mọi tài khoản (không click, không hỏi nhảy) rồi in ra log."""
        try:
            self.bosses = self._get_bosses(want_fresh=True, retry=False)
        except BotStopped:
            return
        lines = [f"=== KẾ HOẠCH THỬ: {len(self.bosses)} boss trong danh sách ==="]
        for r in self.runners:
            r.cluster = None
        limit = self.settings.max_march_seconds
        if limit:
            lines.append(f"(Hành quân 1 chiều > {limit}s -> bot bỏ qua boss khi đọc được thời gian.)")
        for r in self.runners:
            if not self._plan(r, interactive=False):
                lines.append(f"[{r.acc.name}] không có boss hợp với các đạo quân.")
                continue
            if r.cluster is None:   # chế độ không nhảy
                city = r.acc.city
                lines.append(f"\n[{r.acc.name}] KHÔNG NHẢY - {len(r.pending)} boss, "
                             + (f"từ thành X:{city[0]} Y:{city[1]}, gần trước" if city else
                                "chưa nhập tọa độ thành -> theo thứ tự danh sách"))
                shown = sorted(r.pending, key=lambda b: self._best_rank(r, b))   # giữ thứ tự gần/xa
                for b in shown[:PREVIEW_MAX_ROWS]:
                    gap = f"cách {boss_list.distance(city, b.xy):.0f} | " if city else ""
                    lines.append(f"  - X:{b.x} Y:{b.y} | {gap}{b.label} ({b.category}) | "
                                 f"{self._army_text(r, b)}")
                if len(r.pending) > PREVIEW_MAX_ROWS:
                    lines.append(f"  ... và {len(r.pending) - PREVIEW_MAX_ROWS} boss nữa")
                continue
            c = r.cluster
            city = r.acc.city
            need, why = self._needs_jump(city, c)
            jump = ("chưa biết vị trí thành -> sẽ hỏi nhảy" if city is None else
                    "sẽ hỏi nhảy" if need else why)
            lines.append(f"\n[{r.acc.name}] CỤM X:{c.center[0]} Y:{c.center[1]} "
                         f"({c.count} boss, bán kính {c.max_radius:.0f}) - {jump}")
            origin = city or c.center
            for b in sorted(r.pending, key=lambda b: (self._best_rank(r, b),
                                                      boss_list.distance(origin, b.xy))):
                lines.append(f"  - X:{b.x} Y:{b.y} | cách {boss_list.distance(origin, b.xy):.0f} "
                             f"| {b.label} ({b.category}) | {self._army_text(r, b)}")
        logger.info("\n".join(lines))

    @staticmethod
    def _best_rank(r, b):
        """Hạng ưu tiên tốt nhất của boss b trong các đạo được giao (0 nếu không đạo nào bật ưu tiên)."""
        ranks = []
        for a in r.acc.armies_for(b):
            m = r.acc.rank_map(a)
            ranks.append(0 if m is None else m.get((b.category, b.level), len(m)))
        return min(ranks, default=0)

    @staticmethod
    def _army_text(r, b):
        """'đạo 1 (ưu tiên #2), 3' cho dòng kế hoạch."""
        parts = []
        for a in r.acc.armies_for(b):
            m = r.acc.rank_map(a)
            k = m.get((b.category, b.level)) if m else None
            parts.append(f"{a} (ưu tiên #{k + 1})" if k is not None else str(a))
        return "đạo " + ", ".join(parts)


def reset_zoom_accounts(account_list, owner=None):
    """Đưa zoom bản đồ về mặc định (M vào thành, M ra bản đồ) cho mọi tài khoản đang bật."""
    owner = owner or types.SimpleNamespace(running=True)
    try:
        for acc in account_list:
            if not acc.enabled or not owner.running:
                continue
            user = acc.windows_user
            gw = window_locator.find_account_window(user)
            if gw is None:
                _Prefixed(logger, acc.name).warning(f"Không thấy game của user Windows '{user}'.")
                continue
            client = GameClient(owner, acc.name,
                                lambda u=user: window_locator.find_account_window(u), gw, None)
            client.reset_zoom()
    except BotStopped:
        logger.warning("Đã dừng.")


# ======================================================
# KIỂM TRA TRƯỚC KHI CHẠY (KHÔNG CLICK)
# ======================================================
def check():
    settings, account_list = accounts.load()
    procs = window_locator.evony_processes()
    print("\nGame đang mở:", ", ".join(f"{u or '?'} (PID {p})" for p, u in procs) or "KHÔNG CÓ")
    print("\nTài khoản (bot_settings.json):")
    first_gw = None
    for acc in account_list:
        gw = window_locator.find_account_window(acc.windows_user) if acc.enabled else None
        first_gw = first_gw or gw
        state = "TẮT" if not acc.enabled else ("có cửa sổ game" if gw else "KHÔNG thấy game")
        print(f"  {acc.name} (user Windows '{acc.windows_user}'): {state}, "
              f"thành {acc.city or 'chưa biết'}")
        folder = acc.army_dir()
        print(f"     Ảnh Ready/Waiting: {folder or 'chưa chọn thư mục -> không kiểm tra đạo đã về'}")
        for n in accounts.ARMY_NUMBERS:
            has = os.path.isfile(config.ARMY_TEMPLATES[n])
            rw = "có Ready+Waiting" if acc.army_state_images(n) else "thiếu Ready/Waiting"
            print(f"     Đạo {n} [{'có' if has else 'THIẾU'} March{n}.png, {rw}]: {acc.army_summary(n)}")

    gw = first_gw or window_locator.find_game_window()
    if gw is not None:
        window_locator.activate_window(gw)
        time.sleep(1.5)
        screen = img_proc.take_screenshot(gw.region)
        print(f"\nĐộ khớp ảnh mẫu trên {gw} (TEMPLATE_SCALE = {config.TEMPLATE_SCALE}), "
              f"game cần ở BẢN ĐỒ THẾ GIỚI:")
        for name, path, need in [("Step1 vùng tọa độ", config.COORD_BAR, config.COORD_BAR_CONFIDENCE),
                                 ("Step13 nút về bản đồ", config.AFTER_CONFIRM_BUTTON,
                                  config.AFTER_CONFIRM_CONFIDENCE)]:
            score, _ = img_proc.match_template(screen, path)
            best = max((img_proc.match_template(screen, path, s / 100)[0], s / 100)
                       for s in range(60, 155, 5))
            print(f"  [{'OK ' if score >= need else 'LỖI'}] {name:22s} khớp {score:.2f} "
                  f"(cần {need}) | tốt nhất {best[0]:.2f} ở scale {best[1]}")
        s = config.TEMPLATE_SCALE
        panel = screen[:int(650 * s), :int(600 * s)]
        count = march_time_reader.read_march_count(panel)
        print(f"  Bảng Hành quân: {'%d/%d' % count if count else 'KHÔNG đọc được'}")

    print("\nẢnh nhãn boss (BOSS_LABELS):")
    for (cat, lv), name in sorted(config.BOSS_LABELS.items()):
        path = boss_list.find_image_file(name)
        print(f"  {cat:16s} Lv.{lv:<3d} -> {name:28s} {'OK' if path else 'THIẾU FILE'}")

    saved, fetched_at = boss_list.load()
    age = boss_list.age_minutes(fetched_at)
    print(f"\nboss_list.json: {len(saved)} boss" +
          (f", lấy {age:.0f} phút trước" if age is not None else " (chưa có)"))

    import fetch_bosses_chrome as fbc
    try:
        bosses = fbc.fetch_bosses(port=config.CHROME_DEBUG_PORT)
    except Exception as e:
        print(f"\n[LỖI] Chrome: {e}")
        return 0
    print(f"\n[OK] Chrome: {len(bosses)} boss trên evonai.app")
    for acc in account_list:
        if acc.enabled:
            per_army = ", ".join(f"đạo {n}: {sum(1 for b in bosses if n in acc.armies_for(b))}"
                                 for n in accounts.ARMY_NUMBERS if acc.armies.get(n))
            print(f"  {acc.name}: đánh được {sum(1 for b in bosses if acc.can_hit(b))} boss ({per_army})")
    wanted = MultiBot(settings, account_list)._wanted_levels()
    try:
        _, state, left = fbc.dashboard_filter(config.CHROME_DEBUG_PORT, wanted, apply=False)
        print(f"\nBộ lọc evonai.app: {'KHỚP' if not left else f'{left} level LỆCH'} với đạo quân"
              + ("" if not left else " (bot sẽ tự bật/tắt khi chạy)" if config.DASHBOARD_FILTER_SYNC
                 else " -> bật trên trang cho đúng"))
        for cat, levels in wanted.items():
            on = state.get(cat, [])
            print(f"  {cat:16s} cần {boss_catalog.format_levels(levels):14s} đang bật "
                  f"{boss_catalog.format_levels(on) or '-'}")
    except Exception as e:
        print(f"\n[LỖI] Không đọc được bộ lọc evonai.app: {e}")
    print("\nBoss trên dashboard -> loại -> cách kiểm tra boss còn tồn tại:")
    seen = {}
    for b in bosses:
        seen.setdefault((b.category, b.level or 0, b.name), b)
    for (cat, lv, name), b in sorted(seen.items()):
        label, img = boss_list.label_path(b), boss_list.image_path(b)
        how = (f"nhãn {os.path.basename(label)}" if label else
               f"hình {os.path.basename(img)}" if img else "KHÔNG kiểm tra (chưa có ảnh nhãn)")
        hit = " [có đạo đánh]" if any(a.can_hit(b) for a in account_list) else ""
        print(f"  Lv.{lv:<3d} {name:28s} -> {cat:16s} -> {how}{hit}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Bot Solo Monsters cho Evony (nhiều tài khoản)")
    ap.add_argument("--check", action="store_true", help="Chỉ kiểm tra, không click")
    ap.add_argument("--reset-zoom", action="store_true",
                    help="Chỉ đưa zoom bản đồ về mặc định (M vào thành, M ra bản đồ) cho các tài khoản đang bật")
    ap.add_argument("--test-jump", action="store_true",
                    help="Thử dịch chuyển thành tự động tới 1 tọa độ (cửa sổ game lớn nhất)")
    ap.add_argument("--x", type=int, help="Tọa độ X khi --test-jump (mặc định ngẫu nhiên)")
    ap.add_argument("--y", type=int, help="Tọa độ Y khi --test-jump (mặc định ngẫu nhiên)")
    ap.add_argument("--confirm", action="store_true",
                    help="Khi --test-jump: bấm Xác nhận để NHẢY THẬT (mặc định chỉ tìm chỗ rồi Hủy)")
    ap.add_argument("--drags", type=int, default=0,
                    help="Khi --test-jump: ép kéo thành ít nhất N lần dù nút đã xanh")
    args = ap.parse_args()
    if args.check:
        return check()

    logger.info(f"Ghi log vào {add_file_log()}")
    started = threading.Event()
    if args.test_jump:
        owner = types.SimpleNamespace(running=True)
        gw = window_locator.find_game_window()
        if gw is None:
            return 1
        bot = GameClient(owner, "test", window_locator.find_game_window, gw, None)
    else:
        settings, account_list = accounts.load()
        bot = MultiBot(settings, account_list,
                       on_change=lambda: accounts.save(settings, account_list))

    def on_f4():
        if not started.is_set():
            winsound.Beep(1000, 200)
            started.set()
        else:
            winsound.Beep(500, 400)
            logger.warning("Đã nhấn F4 -> DỪNG BOT.")
            jump_to_boss.release_mouse()
            logging.shutdown()
            os._exit(0)

    def on_f5():
        if isinstance(bot, MultiBot) and bot.jump_request:
            winsound.Beep(1500, 150)
            bot.answer_jump(True)

    watch_hotkeys({config.HOTKEY_NAME: on_f4, config.JUMP_DONE_HOTKEY: on_f5})
    key = config.HOTKEY_NAME
    logger.info(f"Sẵn sàng. Chuyển sang game rồi nhấn {key} để BẮT ĐẦU (nhấn {key} lần nữa để DỪNG).")
    try:
        started.wait()
    except KeyboardInterrupt:
        return 0
    try:
        if args.reset_zoom:
            reset_zoom_accounts(account_list, bot)
        elif args.test_jump:
            bot.refresh_window()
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

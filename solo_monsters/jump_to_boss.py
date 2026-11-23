"""
jump_to_boss.py
===============
Dịch chuyển thành tới cạnh quái vật:

  1. Click 1 ô đất gần quái -> menu -> nút "Dịch chuyển" (jump/dich_chuyen.png).
  2. Game hiện thành + 2 nút Hủy / Xác nhận ngay dưới thành:
       - Xác nhận XANH: 4 ô dưới thành trống -> nhảy được.
       - Xác nhận XÁM : có vật cản -> phải kéo thành sang chỗ khác.
  3. Nút xám -> nhấn giữ giữa thành và kéo, đi vòng quanh quái theo từng vòng
     mở rộng dần (tối đa config.JUMP_MAX_RINGS ô tính từ quái) tới khi nút xanh.
  4. Bấm Xác nhận xanh. Hết vòng mà không có chỗ -> bấm Hủy.

Hai ảnh nút gần như giống nhau khi so ở ảnh xám, nên bot chỉ dùng ảnh xám để TÌM
nút; còn xanh hay xám thì đo bằng màu tại vị trí nút (button_is_green).
"""

import logging
import math
import time

import cv2
import numpy as np
import pyautogui
import win32api
import win32con

import config
import image_processor as img_proc
import window_locator

logger = logging.getLogger(__name__)


def ring_cells(r):
    """Các ô thuộc vòng bán kính r (tính bằng ô bản đồ), liền kề nhau theo thứ tự đi."""
    u, v = r, -r
    cells = []
    for du, dv in ((0, 1), (-1, 0), (0, -1), (1, 0)):
        for _ in range(2 * r):
            cells.append((u, v))
            u += du
            v += dv
    return cells


def cell_to_screen(origin, cell):
    """Tọa độ màn hình của ô `cell` (u, v) so với `origin` (bản đồ isometric)."""
    s = config.TEMPLATE_SCALE
    u, v = cell
    return (int(origin[0] + (u - v) * config.JUMP_TILE_W * s / 2),
            int(origin[1] + (u + v) * config.JUMP_TILE_H * s / 2))


def button_is_green(screen_bgr, center, scale=1.0):
    """Nút Xác nhận tại `center` (tọa độ trong ảnh) có màu xanh không."""
    hw, hh = int(config.JUMP_BUTTON_HALF[0] * scale), int(config.JUMP_BUTTON_HALF[1] * scale)
    cx, cy = center
    crop = screen_bgr[max(0, cy - hh):cy + hh, max(0, cx - hw):cx + hw]
    if crop.size == 0:
        return False
    h, sat, val = cv2.split(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV))
    ratio = float(((h >= 35) & (h <= 85) & (sat >= 80) & (val >= 50)).mean())
    logger.debug(f"Tỉ lệ pixel xanh của nút: {ratio:.3f}")
    return ratio >= config.JUMP_GREEN_RATIO


def release_mouse():
    """Nhả chuột trái (không qua pyautogui để không dính failsafe khi đang dọn dẹp)."""
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


class BossJumper:
    """Thực hiện dịch chuyển thành tới cạnh một vị trí trên màn hình."""

    def __init__(self, bot):
        self.bot = bot
        self.confirm_scale = None       # tỉ lệ ảnh nút Xác nhận đã dò được trên game
        self.best_confirm_score = 0.0   # độ khớp cao nhất, để ghi log khi không thấy nút
        self.clicked = None             # ô đất vừa click để mở nút Dịch chuyển

    @property
    def gw(self):
        return self.bot.game_window

    def _grab(self):
        window_locator.ensure_foreground(self.gw)
        return img_proc.take_screenshot(self.gw.region)

    def _in_safe_area(self, pos):
        """Thành đặt ở `pos` còn nằm trong cửa sổ, nút không bị thanh UI của game che."""
        left, top, right, bottom = config.JUMP_SAFE_MARGIN
        return (self.gw.left + left <= pos[0] <= self.gw.left + self.gw.width - right
                and self.gw.top + top <= pos[1] <= self.gw.top + self.gw.height - bottom)

    # ------------------------------------------------------
    # Đọc nút Xác nhận
    # ------------------------------------------------------
    def _read_confirm(self):
        """Trả về ((x, y) màn hình của nút Xác nhận, có xanh không) hoặc None."""
        screen = self._grab()
        scales = [self.confirm_scale] if self.confirm_scale else config.JUMP_CONFIRM_SCALES
        score, pos, scale = max(((*img_proc.match_template(screen, t, sc), sc)
                                 for t in config.JUMP_CONFIRM_TEMPLATES for sc in scales),
                                key=lambda r: r[0])
        self.best_confirm_score = max(self.best_confirm_score, score)
        if pos is None or score < config.JUMP_BUTTON_CONFIDENCE:
            return None
        if self.confirm_scale is None:
            self.confirm_scale = scale
            logger.info(f"Nút Xác nhận khớp {score:.2f} ở tỉ lệ {scale}.")
        return ((pos[0] + self.gw.left, pos[1] + self.gw.top),
                button_is_green(screen, pos, scale))

    def _wait_confirm(self, attempts=4, delay=0.5):
        for i in range(attempts):
            state = self._read_confirm()
            if state:
                return state
            if i < attempts - 1:
                time.sleep(delay)
        return None

    # ------------------------------------------------------
    # Bước 1: Click ô đất -> nút Dịch chuyển
    # ------------------------------------------------------
    def _click_candidates(self, boss):
        """Các ô gần quái để click, ưu tiên vòng gần rồi tới chỗ ít chi tiết (đất trống)."""
        screen = self._grab()
        gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
        items = []
        for ring in config.JUMP_CLICK_RINGS:
            for cell in ring_cells(ring):
                p = cell_to_screen(boss, cell)
                if not self._in_safe_area(p):
                    continue
                cx, cy = p[0] - self.gw.left, p[1] - self.gw.top
                rough = float(gray[max(0, cy - 20):cy + 20, max(0, cx - 40):cx + 40].std())
                items.append((ring, rough, p))
        items.sort()
        return [p for _, _, p in items[:config.JUMP_MAX_CLICK_TRIES]]

    def _find_teleport_button(self):
        """Trả về ((x, y) màn hình | None, độ khớp cao nhất)."""
        screen = self._grab()
        score, pos = img_proc.match_template(screen, config.JUMP_TELEPORT_BUTTON)
        if pos is None or score < config.JUMP_TELEPORT_CONFIDENCE:
            return None, score
        return (pos[0] + self.gw.left, pos[1] + self.gw.top), score

    def _open_placement(self, boss):
        """Mở chế độ đặt thành. Trả về trạng thái nút Xác nhận hoặc None."""
        best = 0.0
        for p in self._click_candidates(boss):
            # Click đầu có thể chỉ đóng menu cũ / mở menu của vật khác -> thử 2 lần
            for _ in range(2):
                if not self.bot.running:
                    return None
                self.bot._click_at(p[0], p[1], "ô đất gần quái")
                self.clicked = p
                time.sleep(config.JUMP_MENU_DELAY)
                btn, score = self._find_teleport_button()
                best = max(best, score)
                if not btn:
                    continue
                logger.info(f"Thấy nút Dịch chuyển (độ khớp {score:.2f}).")
                self.bot._click_at(btn[0], btn[1], "nút Dịch chuyển")
                state = self._wait_confirm(attempts=6)
                if state:
                    return state
                logger.warning("Đã bấm Dịch chuyển nhưng không thấy nút Xác nhận "
                               f"(độ khớp cao nhất {self.best_confirm_score:.2f}, "
                               f"cần {config.JUMP_BUTTON_CONFIDENCE}).")
                return None
        logger.error(f"Không mở được nút Dịch chuyển quanh {boss} "
                     f"(độ khớp cao nhất {best:.2f}, cần {config.JUMP_TELEPORT_CONFIDENCE}).")
        return None

    # ------------------------------------------------------
    # Bước 3: Kéo thành vòng quanh quái
    # ------------------------------------------------------
    def _drag(self, start, end):
        """Nhấn giữ tại start, kéo chuột thật tới end rồi thả."""
        pyautogui.moveTo(start[0], start[1], duration=0.15, _pause=False)
        time.sleep(0.2)
        pyautogui.mouseDown(_pause=False)
        try:
            time.sleep(config.JUMP_DRAG_HOLD)
            pyautogui.moveTo(end[0], end[1], duration=config.JUMP_DRAG_SECONDS, _pause=False)
            time.sleep(0.2)
        finally:
            release_mouse()

    def _city_snapshot(self, city):
        """Cắt vùng giữa thành (trong bộ nhớ) để tìm lại thành sau mỗi lần kéo."""
        s = self.confirm_scale
        hw, hh = int(config.JUMP_CITY_TRACK_HALF[0] * s), int(config.JUMP_CITY_TRACK_HALF[1] * s)
        gray = cv2.cvtColor(self._grab(), cv2.COLOR_BGR2GRAY)
        cx, cy = city[0] - self.gw.left, city[1] - self.gw.top
        return gray[max(0, cy - hh):cy + hh, max(0, cx - hw):cx + hw]

    def _locate_city(self, snapshot):
        """Vị trí màn hình của thành, None nếu không chắc."""
        if snapshot.size == 0:
            return None
        gray = cv2.cvtColor(self._grab(), cv2.COLOR_BGR2GRAY)
        _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(gray, snapshot, cv2.TM_CCOEFF_NORMED))
        if score < config.JUMP_CITY_TRACK_CONFIDENCE:
            return None
        h, w = snapshot.shape
        return (loc[0] + w // 2 + self.gw.left, loc[1] + h // 2 + self.gw.top)

    def _city_from_confirm(self, confirm_pos):
        """Tâm thành trên màn hình, suy từ vị trí nút Xác nhận."""
        s = self.confirm_scale
        dx, dy = config.JUMP_CITY_FROM_CONFIRM
        return (confirm_pos[0] + int(dx * s), confirm_pos[1] + int(dy * s))

    def _boss_after_recenter(self, boss, confirm_pos):
        """
        Vào chế độ đặt thành, game đưa ô vừa click về giữa màn hình nên quái cũng
        dịch theo đúng khoảng đó. Trả về vị trí mới của quái trên màn hình.
        """
        city = self._city_from_confirm(confirm_pos)
        moved = (boss[0] + city[0] - self.clicked[0], boss[1] + city[1] - self.clicked[1])
        logger.info(f"Bản đồ dịch khi đặt thành: quái {boss} -> {moved}, thành ở {city}.")
        return moved

    def _search_green(self, boss, confirm_pos, min_drags=1):
        """
        Đang xám: kéo thành qua từng ô theo vòng mở rộng quanh quái.
        Trả về vị trí nút Xác nhận khi đã xanh (sau ít nhất min_drags lần kéo),
        None nếu hết vòng vẫn xám.
        """
        city = self._city_from_confirm(confirm_pos)
        snapshot = self._city_snapshot(city)
        min_move = config.JUMP_TILE_H * config.TEMPLATE_SCALE / 3
        drags = 0

        for ring in range(1, config.JUMP_MAX_RINGS + 1):
            for cell in ring_cells(ring):
                if not self.bot.running:
                    return None
                target = cell_to_screen(boss, cell)
                if not self._in_safe_area(target):
                    continue
                if math.dist(city, target) < min_move:
                    continue    # thành đã ở sẵn ô này
                self._drag(city, target)
                drags += 1
                time.sleep(config.JUMP_SETTLE)
                found = self._locate_city(snapshot)
                state = self._wait_confirm(attempts=2)
                color = "không thấy" if not state else ("xanh" if state[1] else "xám")
                logger.info(f"  Kéo lần {drags} tới ô {cell}: đích {target}, "
                            f"thành ở {found or 'không tìm thấy'}, nút {color}.")
                if found and math.dist(found, city) < min_move:
                    logger.warning("  Thành không nhúc nhích sau khi kéo.")
                city = found or target
                if state and state[1] and drags >= min_drags:
                    logger.info(f"Nút Xác nhận đã xanh ở vòng {ring}, ô {cell}.")
                    return state[0]
        logger.warning(f"Đã đi hết {config.JUMP_MAX_RINGS} vòng mà nút vẫn xám.")
        return None

    def _cancel(self):
        """Bấm Hủy (nút nằm bên trái nút Xác nhận) để thoát chế độ đặt thành."""
        state = self._wait_confirm(attempts=2)
        if not state:
            return
        s = self.confirm_scale
        dx, dy = config.JUMP_CANCEL_FROM_CONFIRM
        self.bot._click_at(state[0][0] + int(dx * s), state[0][1] + int(dy * s), "nút Hủy")
        time.sleep(config.UI_CLICK_DELAY)

    # ------------------------------------------------------
    # Hàm chính
    # ------------------------------------------------------
    def jump_near(self, boss, confirm=True, min_drags=0):
        """
        Dịch chuyển thành tới cạnh vị trí màn hình `boss`.
        confirm=False: tìm được chỗ xanh thì bấm Hủy (chạy thử, không mất lượt nhảy).
        min_drags > 0: ép kéo thành ít nhất ngần ấy lần dù nút đã xanh (để test kéo).
        """
        state = self._open_placement(boss)
        if state is None:
            return False
        btn, green = state
        if not green or min_drags:
            logger.info("Nút Xác nhận đang xám hoặc đang ép kéo -> kéo thành tìm chỗ trống.")
            boss = self._boss_after_recenter(boss, btn)
            btn = self._search_green(boss, btn, max(1, min_drags))
            if btn is None:
                self._cancel()
                return False

        if not confirm:
            logger.info("[CHẠY THỬ] Đã tìm được chỗ nhảy (nút xanh) -> bấm Hủy, không nhảy.")
            self._cancel()
            return True

        self.bot._click_at(btn[0], btn[1], "nút Xác nhận (xanh)")
        time.sleep(config.JUMP_AFTER_CONFIRM)
        if self._read_confirm() is not None:
            logger.error("Đã bấm Xác nhận nhưng nút vẫn còn -> hủy.")
            self._cancel()
            return False
        logger.info("Đã dịch chuyển thành.")
        return True

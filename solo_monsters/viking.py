"""
viking.py
=========
Solo Viking cho nhiều tài khoản (cấu hình + chạy ở tab "Viking" của bot_ui.py).

Ảnh chụp theo màn hình: templates/Vikings/<thư mục màn hình>/ (chọn ở tab Viking, vd
DELL_DISPLAY) -> không phải chỉnh tỉ lệ ảnh.
Mỗi tài khoản, lần lượt:
  1. Thấy nút Triệu hồi (TrieuHoi.png) -> bấm, kiểm tra nút đã biến mất (bấm được thật).
  2. Chờ 2 giây, tìm con Viking (VikingMonster.png) -> bấm.
  3. Tấn công (TanCong.png) -> 4. Tấn công dùng thể lực (TanCongAction.png)
  5. Đạo 1 (March1.png) -> xem ô tướng (<thư mục màn hình>/March1/Ready.png, Waiting.png;
     không có thì dùng ảnh của tài khoản như bot boss): chưa về -> bấm Quay lại (Back.png),
     5 giây sau bấm lại con Viking;
     không nhận ra -> dừng (đi đánh khi không có tướng = quân bị thương).
  6. Hành quân (HanhQuan.png)
     => xong 1 level: "level sẽ đánh tiếp" + 1 và lưu lại.
  7. 10 giây sau tìm lại nút Triệu hồi; chưa thấy thì cứ 10 giây tìm lại.
Đánh xong level tối đa -> tài khoản đó dừng (tránh quân bị thương).
Bot KHÔNG đọc level trên màn hình: tự đếm từ "level bắt đầu" trong UI.
"""

import logging
import os
import threading
import time

import config
import evony_bot
import window_locator
from evony_bot import BotStopped, GameClient

logger = logging.getLogger(__name__)

STEPS = [   # (ảnh, mô tả, chờ sau khi bấm) - tới chọn đạo, rồi kiểm tra đạo đã về
    ("TanCong", "nút Tấn công", 1.5),
    ("TanCongAction", "nút Tấn công (thể lực)", 2.0),
    ("March1", "đạo quân 1 (March1)", 1.5),
]
ARMY = 1
SENT, WAITING, ERROR = "sent", "waiting", "error"


def list_displays():
    """Các thư mục màn hình trong templates/Vikings/ (có ảnh TrieuHoi.png)."""
    if not os.path.isdir(config.VIKING_DIR):
        return []
    return sorted(d for d in os.listdir(config.VIKING_DIR)
                  if os.path.isfile(os.path.join(config.VIKING_DIR, d, "TrieuHoi.png")))


def missing_images(display):
    """Tên các ảnh còn thiếu trong thư mục màn hình (rỗng = đủ)."""
    base = os.path.join(config.VIKING_DIR, display or "")
    return [f"{n}.png" for n in config.VIKING_IMAGE_NAMES
            if not display or not os.path.isfile(os.path.join(base, f"{n}.png"))]


class _Runner:
    def __init__(self, acc):
        self.acc = acc
        self.log = evony_bot._Prefixed(logger, f"Viking/{acc.name}")
        self.client = None
        self.next_at = 0.0
        self.wait_since = None    # lúc bắt đầu chờ đạo quân về (Viking đã triệu hồi, chưa đánh)
        self.done = False
        self.status = "chưa bắt đầu"


class VikingBot:
    def __init__(self, account_list, on_change=None, display=None):
        self.running = True
        self._stop_event = threading.Event()
        self.on_change = on_change or (lambda: None)   # level đổi -> UI lưu cấu hình
        self.display = display or (list_displays() or [""])[0]
        self.dir = os.path.join(config.VIKING_DIR, self.display)
        self.runners = [_Runner(a) for a in account_list if a.viking["on"]]

    def image(self, name):
        return os.path.join(self.dir, f"{name}.png")

    def army_images(self, acc):
        """Hàm đạo -> (Ready.png, Waiting.png): của thư mục màn hình, không có thì của tài khoản."""
        def images(n):
            ready = os.path.join(self.dir, f"March{n}", "Ready.png")
            waiting = os.path.join(self.dir, f"March{n}", "Waiting.png")
            if os.path.isfile(ready) and os.path.isfile(waiting):
                return ready, waiting
            return acc.army_state_images(n)
        return images

    def stop(self):
        self.running = False
        self._stop_event.set()

    def snapshot(self):
        """[(tài khoản, chế độ, level tiếp, tối đa, trạng thái)] cho UI."""
        return [(r.acc.name, r.acc.viking["mode"].capitalize(), *r.acc.viking_levels, r.status)
                for r in self.runners]

    # -------------------- vòng lặp --------------------
    def run(self):
        logger.info("=" * 55)
        logger.info("⚔ SOLO VIKING")
        missing = missing_images(self.display)
        if missing:
            logger.error(f"Thư mục ảnh templates/Vikings/{self.display or '?'} thiếu: "
                         f"{', '.join(missing)} -> không chạy.")
            self.running = False
            return
        logger.info(f"Ảnh Viking: templates/Vikings/{self.display}")
        for r in self.runners:
            nxt, mx = r.acc.viking_levels
            r.log.info(f"Chế độ {r.acc.viking['mode'].capitalize()}: đánh từ level {nxt} tới {mx}.")
            if nxt > mx:
                r.done, r.status = True, f"đã xong (level tối đa {mx})"
            elif not self.army_images(r.acc)(ARMY):
                r.done = True
                r.status = f"LỖI: thiếu ảnh March{ARMY}/Ready.png, Waiting.png -> không chạy"
                r.log.warning(f"Thiếu March{ARMY}/Ready.png và Waiting.png (trong templates/Vikings/"
                              f"{self.display}/ hoặc thư mục ảnh của tài khoản) -> không biết đạo "
                              f"{ARMY} đã về chưa, KHÔNG chạy tài khoản này để tránh quân bị thương.")
        try:
            while self.running and any(not r.done for r in self.runners):
                for r in self.runners:
                    if not self.running:
                        break
                    if not r.done and time.time() >= r.next_at:
                        self._step(r)
                self._sleep(1)
        except BotStopped:
            pass
        finally:
            self.running = False
            logger.info("✅ ĐÃ DỪNG SOLO VIKING")

    def _sleep(self, seconds):
        if self._stop_event.wait(seconds):
            raise BotStopped()

    def _step(self, r):
        r.next_at = time.time() + config.VIKING_RECHECK
        if r.client is None or not r.client.refresh_window():
            user = r.acc.windows_user
            gw = window_locator.find_account_window(user)
            if gw is None:
                r.status = f"không thấy game của user Windows '{user}'"
                r.client = None
                return
            r.client = GameClient(self, f"Viking/{r.acc.name}",
                                  lambda u=user: window_locator.find_account_window(u), gw, None,
                                  army_images=self.army_images(r.acc))
        nxt, mx = r.acc.viking_levels
        if nxt > mx:
            r.done, r.status = True, f"đã xong (level tối đa {mx})"
            return
        if r.wait_since is None:        # chưa triệu hồi con nào -> triệu hồi
            if not self._summon(r, nxt):
                return
            time.sleep(config.VIKING_AFTER_SUMMON)
        result = self._attack(r)
        if result == WAITING:
            if r.wait_since is None:
                r.wait_since = time.time()
            waited = time.time() - r.wait_since
            if waited > config.VIKING_ARMY_WAIT_MAX:
                self._fail(r, nxt, f"đạo {ARMY} chờ {waited / 60:.0f} phút vẫn chưa về")
                return
            r.status = (f"level {nxt}: đạo {ARMY} chưa về, đã chờ {waited:.0f}s -> "
                        f"{config.VIKING_ARMY_RETRY}s sau thử lại")
            if not self._close_march_screen(r):
                self._fail(r, nxt, "bấm Quay lại không về được chỗ thấy con Viking (thiếu nút Back.png?)")
                return
            r.next_at = time.time() + config.VIKING_ARMY_RETRY   # thử lại từ bước 2
            return
        if result == ERROR:
            self._fail(r, nxt, "không thấy nút / không nhận ra ô tướng (xem log)")
            return
        r.wait_since = None
        r.acc.viking_levels[0] = nxt + 1
        self.on_change()
        r.log.info(f"Đã xuất quân đánh Viking level {nxt}.")
        if nxt >= mx:
            r.done = True
            r.status = f"đã đánh tới level tối đa {mx} -> dừng"
            r.log.info(f"Đã đánh tới level tối đa {mx} -> dừng tài khoản này.")
        else:
            r.status = f"đã đánh level {nxt}, chờ nút Triệu hồi (level {nxt + 1})"

    def _find(self, r, name, desc, attempts=3, confidence=None):
        return r.client._find_with_retry(self.image(name), r.client._client_region(),
                                         desc, attempts=attempts, delay=0.8,
                                         confidence=confidence or config.VIKING_CONFIDENCE)

    def _summon(self, r, level):
        """Bước 1: bấm Triệu hồi và chắc chắn đã bấm được (nút biến mất)."""
        btn = self._find(r, "TrieuHoi", "nút Triệu hồi", attempts=1)
        if not btn:
            r.status = f"chờ nút Triệu hồi (level {level}), tìm lại sau {config.VIKING_RECHECK}s"
            return False
        for i in range(3):
            r.client._click_at(btn[0], btn[1], f"nút Triệu hồi (level {level})")
            time.sleep(1.0)
            again = self._find(r, "TrieuHoi", "nút Triệu hồi", attempts=1)
            if not again:
                r.status = f"đã triệu hồi level {level}"
                return True
            btn = again
            r.log.info(f"Nút Triệu hồi vẫn còn -> bấm lại ({i + 2}/3).")
        r.done = True
        r.status = "LỖI: bấm Triệu hồi 3 lần không được -> đã dừng"
        r.log.warning("Bấm Triệu hồi 3 lần mà nút vẫn còn -> dừng tài khoản này.")
        return False

    @staticmethod
    def _fail(r, level, why):
        """Lỗi giữa chừng: nút Triệu hồi sẽ không hiện lại -> dừng tài khoản, giữ nguyên màn hình."""
        r.done = True
        r.status = f"LỖI ở level {level} -> đã dừng: {why}"
        r.log.warning(f"Lỗi khi đánh Viking level {level}: {why} -> dừng tài khoản này. Hãy tự xử "
                      f"lý trong game, sửa 'Level đánh tiếp' nếu cần rồi chạy lại.")

    def _attack(self, r):
        """
        Bước 2-6: con Viking -> Tấn công -> Tấn công (thể lực) -> March1 -> kiểm tra ô tướng
        -> Hành quân. Trả về SENT / WAITING (đạo chưa về, CHƯA bấm Hành quân) / ERROR.
        """
        monster = self._find(r, "VikingMonster", "con Viking", attempts=4,
                             confidence=config.VIKING_MONSTER_CONFIDENCE)
        if not monster:
            return ERROR
        r.client._click_at(monster[0], monster[1], "con Viking")
        time.sleep(1.5)
        for name, desc, wait in STEPS:
            pos = self._find(r, name, desc)
            if not pos:
                r.log.warning(f"Không thấy {desc}.")
                return ERROR
            r.client._click_at(pos[0], pos[1], desc)
            time.sleep(wait)
        state = r.client.army_state(ARMY)   # tướng chưa về mà đi đánh -> quân bị thương
        if state == "waiting":
            return WAITING
        if state != "ready":
            r.log.warning(f"Không chắc đạo {ARMY} đã về (ô tướng: {state}) -> KHÔNG hành quân.")
            return ERROR
        pos = self._find(r, "HanhQuan", "nút Hành quân")
        if not pos:
            r.log.warning("Không thấy nút Hành quân.")
            return ERROR
        r.client._click_at(pos[0], pos[1], "nút Hành quân")
        time.sleep(1.5)
        return SENT

    def _close_march_screen(self, r):
        """Đạo chưa về: bấm nút Quay lại (Back.png) tới khi thấy lại con Viking (để lần sau bấm lại)."""
        for _ in range(3):
            back = self._find(r, "Back", "nút Quay lại")
            if not back:
                return False
            r.client._click_at(back[0], back[1], "nút Quay lại (đạo quân chưa về)")
            time.sleep(1.5)
            if self._find(r, "VikingMonster", "con Viking", attempts=1,
                          confidence=config.VIKING_MONSTER_CONFIDENCE):
                return True
        return False

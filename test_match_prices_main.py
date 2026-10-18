"""
Ban cho MAN HINH CHINH (laptop) cua test_match_prices.py.

Khac biet so voi ban man hinh roi:
- Toa do panel / slot / nut refresh / nut confirm KHONG hardcode, ma duoc tinh tu
  file calibrate (black_market/main_screen_calibration.json).
- Template trong items/prices/ va items/icons/ duoc chup tren man hinh roi, nen
  duoc resize theo ti le scale truoc khi match (thu them vai scale lan can).

Lan dau (hoac khi doi do phan giai / kich thuoc cua so game):
    uv run python test_match_prices_main.py --calibrate
Ve lai anh kiem tra (khong calibrate lai):
    uv run python test_match_prices_main.py --check
Chay binh thuong:
    uv run python test_match_prices_main.py
    -> Chuyen sang game, nhan F4 de bat dau; nhan F4 lan nua de tam dung / chay tiep.
       Ctrl+C o terminal de thoat han.
"""
import ctypes
import json
import sys
import threading
import time

import cv2
import numpy as np
from pathlib import Path

from image_processor import take_screenshot, find_image_on_screen
from black_market.bm_config import (
    SLOT_REGIONS,
    BLACK_MARKET_PANEL,
    BUY_CONFIRM_TEMPLATE,
    CONFIRM_BUTTON_CONFIDENCE,
)

BASE_DIR = Path(__file__).parent
PRICES_DIR = BASE_DIR / "black_market" / "items" / "prices"
ICONS_DIR = BASE_DIR / "black_market" / "items" / "icons"
CALIB_FILE = BASE_DIR / "black_market" / "main_screen_calibration.json"
DEBUG_IMAGE = BASE_DIR / "main_screen_calibration_check.png"

# An toan: de True de chi log, khong click thuc. Doi thanh False de mua thuc.
DRY_RUN = False

MATCH_THRESHOLD = 0.88  # Thap hon ban goc (0.9) mot chut vi template bi resize
MARGIN = 15  # (pixel tren man hinh roi) mo rong vung crop
# Kich thuoc vung icon (w, h) tinh theo pixel man hinh roi, thay cho 300x300 trong
# bm_config (qua to, de len slot ben canh). Luc match icon, vung crop se tu keo dai
# xuong het badge gia (vi template icon nhu stamina-300.png gom ca badge gia).
ICON_SIZE = (180, 180)
SCALE_STEPS = (0.96, 1.0, 1.04)  # Thu them cac scale lan can quanh scale calibrate
MAX_ROUNDS = 10000

# Thoi gian cho (giay) de chuyen sang cua so game sau khi chay lenh.
# Co the doi khi chay: --delay 15
START_DELAY = 10
# Thoi gian (giay) de di chuot toi tung diem khi calibrate
POINT_DELAY = 5

# Phim tat bat dau / tam dung khi chay mua (nghe ca khi dang o trong game)
HOTKEY_VK = 0x73  # VK_F4
HOTKEY_NAME = "F4"

# ---- Toa do goc tren MAN HINH ROI (dung lam moc de tinh scale) ----
REF_PANEL_X, REF_PANEL_Y = BLACK_MARKET_PANEL[0], BLACK_MARKET_PANEL[1]
REF_REFRESH = (1270, 1116)  # Nut refresh (tuyet doi, man hinh roi)
REF_CONFIRM = (1280, 818)   # Nut confirm (tuyet doi, man hinh roi)


def _price_center(slot_idx):
    """Tam badge gia cua slot, tuong doi voi goc panel (toa do man hinh roi)."""
    x, y, w, h = SLOT_REGIONS[slot_idx]["price"]
    return (x + w / 2, y + h / 2)


# =====================================================================
# PHIM TAT F4: bat dau / tam dung
# =====================================================================

class HotkeyToggle:
    """Luong nen theo doi phim HOTKEY_VK; moi lan nhan se dao trang thai chay/tam dung."""

    def __init__(self, vk: int):
        self.vk = vk
        self.running = threading.Event()  # set = dang chay, clear = tam dung
        threading.Thread(target=self._poll, daemon=True).start()

    def _poll(self):
        get_state = ctypes.windll.user32.GetAsyncKeyState
        was_down = bool(get_state(self.vk) & 0x8000)
        while True:
            is_down = bool(get_state(self.vk) & 0x8000)
            if is_down and not was_down:  # Chi tinh luc vua nhan xuong
                if self.running.is_set():
                    self.running.clear()
                    print(f"\n[{HOTKEY_NAME}] TAM DUNG. Nhan {HOTKEY_NAME} de chay tiep.", flush=True)
                else:
                    self.running.set()
                    print(f"\n[{HOTKEY_NAME}] BAT DAU / CHAY TIEP.", flush=True)
                _beep()
            was_down = is_down
            time.sleep(0.03)

    def wait_until_running(self):
        """Neu dang tam dung thi dung o day cho toi khi nhan phim lai."""
        if not self.running.is_set():
            print(f"Dang cho... nhan {HOTKEY_NAME} (trong game) de bat dau.", flush=True)
            while not self.running.wait(0.5):
                pass

    def sleep(self, seconds: float):
        """Ngu nhung dung lai neu bi tam dung giua chung."""
        end = time.time() + seconds
        while time.time() < end:
            self.wait_until_running()
            time.sleep(min(0.1, max(0, end - time.time())))


hotkey = None  # Khoi tao trong main() khi chay mua


# =====================================================================
# CALIBRATE
# =====================================================================

def countdown(seconds: int, message: str):
    """Dem nguoc de nguoi dung kip chuyen sang cua so game."""
    print(f"\n{message}")
    for remaining in range(seconds, 0, -1):
        print(f"   {remaining}...", flush=True)
        time.sleep(1)


def _beep():
    try:
        import winsound
        winsound.Beep(1000, 150)
    except Exception:
        pass


def _ask_point(prompt: str):
    """Dem nguoc POINT_DELAY giay roi lay vi tri chuot (khong can bam Enter,
    vi tren 1 man hinh cua so game se che terminal)."""
    import pyautogui
    countdown(POINT_DELAY, f">> {prompt}")
    pos = pyautogui.position()
    _beep()  # Bao hieu da lay xong diem, chuyen sang diem tiep theo
    print(f"   -> ({pos.x}, {pos.y})")
    return (pos.x, pos.y)


def _yes_no(question: str) -> bool:
    return input(f"{question} (y/N): ").strip().lower() == "y"


def calibrate(start_delay: int = START_DELAY):
    print("=" * 70)
    print("CALIBRATE CHO MAN HINH CHINH")
    print("Sau khi het dem nguoc, moi diem co", POINT_DELAY, "giay de di chuot toi.")
    print("Nghe tieng 'bip' la da lay xong 1 diem.")
    print("=" * 70)

    # Hoi truoc khi chuyen sang game (vi sau do khong go phim duoc vao terminal)
    want_refresh = _yes_no("Calibrate nut REFRESH? (khuyen nghi)")
    want_confirm = _yes_no("Calibrate nut CONFIRM? (phai tu click 1 mon de mo popup mua trong luc dem nguoc)")

    print("\nThu tu cac diem:")
    print("  1. Giua badge gia SLOT 0 (hang tren, cot trai)")
    print("  2. Giua badge gia SLOT 5 (hang duoi, cot phai)")
    if want_refresh:
        print("  3. Nut REFRESH")
    if want_confirm:
        print("  4. Nut CONFIRM (click 1 mon de mo popup truoc)")
    countdown(start_delay, f"Chuyen sang game va mo Black Market trong {start_delay} giay...")

    p0 = _ask_point("Tro chuot vao GIUA badge gia cua SLOT 0 (hang tren, cot trai)")
    p5 = _ask_point("Tro chuot vao GIUA badge gia cua SLOT 5 (hang duoi, cot phai)")

    r0, r5 = _price_center(0), _price_center(5)
    scale_x = (p5[0] - p0[0]) / (r5[0] - r0[0])
    scale_y = (p5[1] - p0[1]) / (r5[1] - r0[1])
    scale = (scale_x + scale_y) / 2
    panel_x = p0[0] - r0[0] * scale
    panel_y = p0[1] - r0[1] * scale
    print(f"\nscale_x={scale_x:.4f}, scale_y={scale_y:.4f} -> scale={scale:.4f}")
    print(f"Goc panel tren man hinh chinh: ({panel_x:.0f}, {panel_y:.0f})")

    def estimate(ref_abs):
        return (round(panel_x + (ref_abs[0] - REF_PANEL_X) * scale),
                round(panel_y + (ref_abs[1] - REF_PANEL_Y) * scale))

    refresh = _ask_point("Tro chuot vao nut REFRESH") if want_refresh else estimate(REF_REFRESH)
    confirm = (
        _ask_point("Click 1 mon de mo popup, roi tro chuot vao nut CONFIRM")
        if want_confirm else estimate(REF_CONFIRM)
    )

    calib = {
        "scale": scale,
        "panel_x": panel_x,
        "panel_y": panel_y,
        "refresh": list(refresh),
        "confirm": list(confirm),
    }
    CALIB_FILE.write_text(json.dumps(calib, indent=2), encoding="utf-8")
    print(f"\nDa luu calibrate vao {CALIB_FILE}")
    print(f"  refresh={refresh}, confirm={confirm}")

    _save_debug_image(calib)
    return calib


def load_calibration(start_delay: int = START_DELAY):
    if not CALIB_FILE.exists():
        print(f"Chua co file calibrate ({CALIB_FILE.name}), chay calibrate truoc...")
        return calibrate(start_delay)
    return json.loads(CALIB_FILE.read_text(encoding="utf-8"))


# =====================================================================
# TOA DO DA SCALE
# =====================================================================

def scaled_region(calib, slot_idx, region_key, margin=0):
    """Vung (x, y, w, h) TUYET DOI tren man hinh chinh cua icon/price cua slot."""
    s = calib["scale"]
    x, y, w, h = SLOT_REGIONS[slot_idx][region_key]
    if region_key == "icon":
        w, h = ICON_SIZE
    x0 = calib["panel_x"] + (x - margin) * s
    y0 = calib["panel_y"] + (y - margin) * s
    return (round(x0), round(y0), round((w + 2 * margin) * s), round((h + 2 * margin) * s))


def _save_debug_image(calib):
    """Ve cac vung slot len anh chup man hinh de kiem tra calibrate co dung khong."""
    img = take_screenshot()
    for slot_idx in range(6):
        for key, color in (("icon", (0, 255, 0)), ("price", (0, 0, 255))):
            x, y, w, h = scaled_region(calib, slot_idx, key)
            cv2.rectangle(img, (x, y), (x + w, y + h), color, 2)
        x, y, _, _ = scaled_region(calib, slot_idx, "price")
        cv2.putText(img, str(slot_idx), (x, y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    for name in ("refresh", "confirm"):
        cv2.circle(img, tuple(calib[name]), 10, (255, 0, 255), 2)
    cv2.imwrite(str(DEBUG_IMAGE), img)
    print(f"Da luu anh kiem tra: {DEBUG_IMAGE.name} (xanh=icon, do=price, tim=refresh/confirm)")


# =====================================================================
# MATCH
# =====================================================================

def load_templates(png_files, scale):
    """Doc template va resize san theo cac scale. Tra ve list (name, [img_scaled...])."""
    templates = []
    for png_file in png_files:
        img = cv2.imread(str(png_file), cv2.IMREAD_COLOR)
        if img is None:
            print(f"{png_file.name}: LOI - khong doc duoc file anh")
            continue
        variants = []
        for step in SCALE_STEPS:
            s = scale * step
            w, h = max(1, round(img.shape[1] * s)), max(1, round(img.shape[0] * s))
            interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
            variants.append(cv2.resize(img, (w, h), interpolation=interp))
        templates.append((png_file.name, variants))
    return templates


def match_confidence(crop: np.ndarray, template: np.ndarray) -> float:
    if template.shape[0] > crop.shape[0] or template.shape[1] > crop.shape[1]:
        return 0.0
    result = cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED)
    return float(np.max(result))


def _crop_slots(screen_img, calib, region_key):
    crops = {}
    H, W = screen_img.shape[:2]
    for slot_idx in range(6):
        x, y, w, h = scaled_region(calib, slot_idx, region_key, MARGIN)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(W, x + w), min(H, y + h)
        crops[slot_idx] = screen_img[y0:y1, x0:x1]
    return crops


def _match_templates_against_crops(templates, slot_crops, best_match_per_slot):
    for name, variants in templates:
        for slot_idx in range(6):
            crop = slot_crops[slot_idx]
            conf = max(match_confidence(crop, t) for t in variants)
            if conf >= MATCH_THRESHOLD:
                prev = best_match_per_slot.get(slot_idx)
                if prev is None or conf > prev[0]:
                    best_match_per_slot[slot_idx] = (conf, name)


def scan_and_match(calib, price_templates, icon_templates):
    try:
        screen_img = take_screenshot()
    except Exception as e:
        print(f"LOI: Khong chup duoc man hinh: {e}")
        return None

    best_match_per_slot = {}
    _match_templates_against_crops(price_templates, _crop_slots(screen_img, calib, "price"), best_match_per_slot)
    if icon_templates:
        _match_templates_against_crops(icon_templates, _icon_crops(screen_img, calib), best_match_per_slot)
    return best_match_per_slot


def _icon_crops(screen_img, calib):
    """
    Vung crop de match template icon: tu mep tren khung icon keo xuong HET badge gia
    cua slot (template icon gom ca badge gia ben duoi), cong them MARGIN moi phia.
    """
    crops = {}
    H, W = screen_img.shape[:2]
    for slot_idx in range(6):
        ix, iy, iw, ih = scaled_region(calib, slot_idx, "icon", MARGIN)
        px, py, pw, ph = scaled_region(calib, slot_idx, "price", MARGIN)
        x0, y0 = max(0, min(ix, px)), max(0, min(iy, py))
        x1, y1 = min(W, max(ix + iw, px + pw)), min(H, max(iy + ih, py + ph))
        crops[slot_idx] = screen_img[y0:y1, x0:x1]
    return crops


# =====================================================================
# CLICK / MUA
# =====================================================================

def _click_at(x, y):
    import pyautogui
    pyautogui.moveTo(x, y)
    time.sleep(0.1)
    pyautogui.click(x, y)
    time.sleep(0.2)


def _find_confirm(calib):
    """Uu tien template BuyConfirm.png neu co, khong thi dung toa do calibrate."""
    if Path(BUY_CONFIRM_TEMPLATE).exists():
        try:
            loc = find_image_on_screen(BUY_CONFIRM_TEMPLATE, region=None, confidence=CONFIRM_BUTTON_CONFIDENCE)
            if loc:
                return (loc[0] + 20, loc[1] + 20)
        except Exception:
            pass
    return tuple(calib["confirm"])


def buy_slot_main(calib, slot_idx):
    """Giong buyer.buy_slot nhung dung toa do da scale cho man hinh chinh."""
    x, y, w, h = scaled_region(calib, slot_idx, "price")
    click_x = x + round(20 * calib["scale"])  # Click vao icon tien ben trai badge
    click_y = y + h // 2

    if DRY_RUN:
        print(f"  [DRY-RUN] Se click gia tai ({click_x}, {click_y}) roi confirm tai {_find_confirm(calib)}")
        return True, "dry_run"

    try:
        _click_at(click_x, click_y)
        time.sleep(0.5)
        confirm = _find_confirm(calib)
        time.sleep(0.5)
        _click_at(*confirm)
        time.sleep(1.5)
        return True, "success"
    except Exception as e:
        return False, f"error: {e}"


def click_refresh(calib):
    import pyautogui
    refresh = tuple(calib["refresh"])
    print(f"\nKhong con slot nao khop. Bam refresh tai {refresh}...")
    if DRY_RUN:
        print("  [DRY-RUN] bo qua click refresh")
        hotkey.sleep(1.0)
        return
    pyautogui.click(*refresh)
    hotkey.sleep(1.0)


# =====================================================================
# MAIN
# =====================================================================

def _parse_delay() -> int:
    if "--delay" in sys.argv:
        try:
            return int(sys.argv[sys.argv.index("--delay") + 1])
        except (IndexError, ValueError):
            print(f"--delay khong hop le, dung mac dinh {START_DELAY}s")
    return START_DELAY


def main():
    start_delay = _parse_delay()

    if "--calibrate" in sys.argv:
        calibrate(start_delay)
        return

    if "--check" in sys.argv:
        # Chi ve lai anh kiem tra bang calibrate hien co, khong calibrate lai
        calib = load_calibration(start_delay)
        countdown(start_delay, f"Chuyen sang game va mo Black Market trong {start_delay} giay...")
        _save_debug_image(calib)
        _beep()
        return

    calib = load_calibration(start_delay)
    scale = calib["scale"]

    print("=" * 70)
    print(f"AUTO-BUY (MAN HINH CHINH): scale={scale:.3f}, DRY_RUN={DRY_RUN}")
    print("=" * 70)

    price_files = sorted(PRICES_DIR.glob("*.png")) if PRICES_DIR.exists() else []
    icon_files = sorted(ICONS_DIR.glob("*.png")) if ICONS_DIR.exists() else []
    if not price_files and not icon_files:
        print("LOI: Khong co file .png nao trong items/prices/ hoac items/icons/")
        return

    price_templates = load_templates(price_files, scale)
    icon_templates = load_templates(icon_files, scale)
    print(f"\n{len(price_templates)} template gia, {len(icon_templates)} template icon.")

    global hotkey
    hotkey = HotkeyToggle(HOTKEY_VK)
    print("\n" + "-" * 70)
    print(f"Chuyen sang game, mo Black Market roi nhan {HOTKEY_NAME} de BAT DAU.")
    print(f"Nhan {HOTKEY_NAME} lan nua de TAM DUNG / CHAY TIEP. Ctrl+C o terminal de thoat.")
    print(f"(Chi nhan {HOTKEY_NAME}, KHONG giu Alt: Alt+{HOTKEY_NAME} se dong game!)")
    print("-" * 70)

    for round_idx in range(1, MAX_ROUNDS + 1):
        hotkey.wait_until_running()
        print("\n" + "=" * 70)
        print(f"VONG {round_idx}/{MAX_ROUNDS}")
        print("=" * 70)

        best_match_per_slot = scan_and_match(calib, price_templates, icon_templates)
        if best_match_per_slot is None:
            return

        if not best_match_per_slot:
            print("Khong khop slot nao trong vong nay.")
            click_refresh(calib)
            continue

        print(f"Khop {len(best_match_per_slot)} slot:")
        for slot_idx, (conf, name) in sorted(best_match_per_slot.items()):
            print(f"  Slot {slot_idx}: {name} (confidence={conf:.3f})")

        for slot_idx, (conf, name) in sorted(best_match_per_slot.items()):
            if not hotkey.running.is_set():
                break  # Bi tam dung: bo cac slot con lai, vong sau se chup lai man hinh
            print(f"\nSlot {slot_idx} (khop voi {name}):")
            success, reason = buy_slot_main(calib, slot_idx)
            print(f"  -> success={success}, reason={reason}")

        if DRY_RUN:
            # Khong mua thuc nen man hinh khong doi -> tam dung de tranh lap vo han
            hotkey.running.clear()
            print(f"\n[DRY-RUN] Tam dung sau vong co match. Nhan {HOTKEY_NAME} de quet lai, "
                  "doi DRY_RUN=False de chay that.")

    print(f"\nDa chay {MAX_ROUNDS} vong, dung lai.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDa thoat (Ctrl+C).")

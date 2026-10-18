"""
Standalone test: chup man hinh Black Market, tim tung icon trong items/prices/
xem co match duoc voi SLOT nao (trong 6 slot co dinh) khong, mua cac slot khop,
neu khong con slot nao khop thi bam refresh va lap lai.

Chay: uv run python test_match_prices.py
"""
import time

import cv2
import numpy as np
from pathlib import Path

from black_market.capture import capture_market_panel
from black_market.bm_config import SLOT_REGIONS, PANEL_OFFSET_X, PANEL_OFFSET_Y
from black_market.buyer import buy_slot

PRICES_DIR = Path(__file__).parent / "black_market" / "items" / "prices"
ICONS_DIR = Path(__file__).parent / "black_market" / "items" / "icons"

# An toan: de True de chi log, khong click thuc. Doi thanh False de mua thuc.
DRY_RUN = False

MATCH_THRESHOLD = 0.9
MARGIN = 15  # Mo rong vung crop price de luon chua duoc template

REFRESH_BUTTON = (1270, 1116)  # Toa do man hinh tuyet doi cua nut refresh
MAX_ROUNDS = 10000  # Gioi han an toan, tranh lap vo han


def match_confidence(crop: np.ndarray, template: np.ndarray) -> float:
    """Tra ve confidence (0-1) cua template trong crop."""
    if template.shape[0] > crop.shape[0] or template.shape[1] > crop.shape[1]:
        return 0.0
    result = cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED)
    return float(np.max(result))


def _crop_slots(panel_img, region_key: str, margin: int):
    """Crop vung 'icon' hoac 'price' cua tung slot (0-5), mo rong them margin."""
    crops = {}
    for slot_idx, regions in SLOT_REGIONS.items():
        x, y, w, h = regions[region_key]
        x0 = max(0, x - margin)
        y0 = max(0, y - margin)
        x1 = min(panel_img.shape[1], x + w + margin)
        y1 = min(panel_img.shape[0], y + h + margin)
        crops[slot_idx] = panel_img[y0:y1, x0:x1]
    return crops


def _match_templates_against_crops(png_files, slot_crops, best_match_per_slot):
    """Match moi template trong png_files voi tung slot_crops, cap nhat best_match_per_slot tai cho."""
    for png_file in png_files:
        template = cv2.imread(str(png_file), cv2.IMREAD_COLOR)
        if template is None:
            print(f"{png_file.name}: LOI - khong doc duoc file anh")
            continue

        for slot_idx in range(6):
            crop = slot_crops[slot_idx]
            conf = match_confidence(crop, template)
            if conf >= MATCH_THRESHOLD:
                prev = best_match_per_slot.get(slot_idx)
                if prev is None or conf > prev[0]:
                    best_match_per_slot[slot_idx] = (conf, png_file.name)


def scan_and_match(price_files, icon_files):
    """
    Chup man hinh hien tai, match template trong items/prices/ voi vung "price"
    va template trong items/icons/ voi vung "icon" cua tung slot.
    Tra ve dict {slot_idx: (confidence, template_name)} cho cac slot khop >= MATCH_THRESHOLD.
    """
    panel_img = capture_market_panel()
    if panel_img is None:
        print("LOI: Khong chup duoc panel. Kiem tra game co dang mo khong.")
        return None

    price_crops = _crop_slots(panel_img, "price", MARGIN)
    icon_crops = _crop_slots(panel_img, "icon", MARGIN)

    best_match_per_slot = {}
    _match_templates_against_crops(price_files, price_crops, best_match_per_slot)
    _match_templates_against_crops(icon_files, icon_crops, best_match_per_slot)

    return best_match_per_slot


def click_refresh():
    import pyautogui
    print(f"\nKhong con slot nao khop. Bam refresh tai {REFRESH_BUTTON}...")
    pyautogui.click(*REFRESH_BUTTON)
    time.sleep(1.0)


def main():
    print("=" * 70)
    print("AUTO-BUY: Match + mua + refresh, lap lai toi da", MAX_ROUNDS, "vong")
    print("=" * 70)

    if not PRICES_DIR.exists():
        print(f"LOI: Khong tim thay thu muc {PRICES_DIR}")
        return

    price_files = sorted(PRICES_DIR.glob("*.png"))
    icon_files = sorted(ICONS_DIR.glob("*.png")) if ICONS_DIR.exists() else []

    if not price_files and not icon_files:
        print(f"LOI: Khong co file .png nao trong items/prices/ hoac items/icons/")
        return

    print(f"\nTim thay {len(price_files)} template trong items/prices/:")
    for f in price_files:
        print(f"  - {f.name}")

    print(f"\nTim thay {len(icon_files)} template trong items/icons/:")
    for f in icon_files:
        print(f"  - {f.name}")

    for round_idx in range(1, MAX_ROUNDS + 1):
        print("\n" + "=" * 70)
        print(f"VONG {round_idx}/{MAX_ROUNDS}")
        print("=" * 70)

        best_match_per_slot = scan_and_match(price_files, icon_files)
        if best_match_per_slot is None:
            return  # Loi chup panel, dung luon

        if not best_match_per_slot:
            print("Khong khop slot nao trong vong nay.")
            click_refresh()
            continue

        print(f"Khop {len(best_match_per_slot)} slot:")
        for slot_idx, (conf, name) in sorted(best_match_per_slot.items()):
            print(f"  Slot {slot_idx}: {name} (confidence={conf:.3f})")

        print(f"\nTHUC HIEN MUA (DRY_RUN={DRY_RUN})")
        for slot_idx, (conf, template_name) in sorted(best_match_per_slot.items()):
            price_x, price_y, price_w, price_h = SLOT_REGIONS[slot_idx]["price"]
            screen_x = PANEL_OFFSET_X + price_x
            screen_y = PANEL_OFFSET_Y + price_y
            price_region = (screen_x, screen_y, price_w, price_h)

            print(f"\nSlot {slot_idx} (khop voi {template_name}): mua tai {price_region}")
            success, reason = buy_slot(slot_idx, price_region, dry_run=DRY_RUN)
            print(f"  -> success={success}, reason={reason}")

        # Sau khi mua, quay lai dau loop de chup lai va kiem tra tiep
        # (khong can refresh thu cong, vi slot vua mua se tu doi noi dung)

    print("\n" + "=" * 70)
    print(f"Da chay {MAX_ROUNDS} vong, dung lai.")
    print("=" * 70)


if __name__ == "__main__":
    main()

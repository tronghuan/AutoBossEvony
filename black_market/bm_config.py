"""Black Market panel calibration (regions, thresholds)."""

# 📌 THAY ĐỔI TẠI ĐÂY: Dùng capture_helper.py để tìm toạ độ pixel thực tế của:
# 1. Black Market panel (x, y, w, h)
# 2. 6 slot regions (2x3 grid, each slot có 2 sub-regions: icon + price)

# Stub values (must be calibrated for your screen resolution via capture_helper.py)
BLACK_MARKET_PANEL = (927, 87, 696, 1237)  # (x, y, width, height) of full market panel
PANEL_OFFSET_X = 927  # Top-left x of market panel
PANEL_OFFSET_Y = 87  # Top-left y of market panel

# 6 slot positions (3 columns x 2 rows) relative to panel top-left
# Layout:
# ┌──────────┬──────────┬──────────┐
# │ Slot 0   │ Slot 1   │ Slot 2   │  Hang 1 (Tren)
# ├──────────┼──────────┼──────────┤
# │ Slot 3   │ Slot 4   │ Slot 5   │  Hang 2 (Duoi)
# └──────────┴──────────┴──────────┘
#   Cot 1      Cot 2      Cot 3
#  (Trai)    (Giua)     (Phai)
SLOT_REGIONS = {
    0: {  # Slot 0 (Hang 1, Cot 1 - Tren-Trai)
        "icon": (55, 422, 200, 200),
        "price": (62, 617, 160, 55),
    },
    1: {  # Slot 1 (Hang 1, Cot 2 - Tren-Giua)
        "icon": (262, 426, 200, 200),
        "price": (268, 617, 160, 55),
    },
    2: {  # Slot 2 (Hang 1, Cot 3 - Tren-Phai)
        "icon": (467, 428, 200, 200),
        "price": (474, 617, 160, 55),
    },
    3: {  # Slot 3 (Hang 2, Cot 1 - Duoi-Trai)
        "icon": (55, 698, 200, 200),
        "price": (62, 888, 160, 55),
    },
    4: {  # Slot 4 (Hang 2, Cot 2 - Duoi-Giua)
        "icon": (265, 699, 200, 200),
        "price": (267, 888, 160, 55),
    },
    5: {  # Slot 5 (Hang 2, Cot 3 - Duoi-Phai)
        "icon": (468, 699, 200, 200),
        "price": (474, 888, 160, 55),
    },
}

# Template matching thresholds
ICON_MATCH_CONFIDENCE = 0.75  # cv2.matchTemplate confidence for icon matching
CONFIRM_BUTTON_CONFIDENCE = 0.80  # Template match confidence for BUY_CONFIRM

# Gemini Vision model
GEMINI_MODEL = "gemini-3.8-flash"  # Latest available model (gemini-2.5-flash no longer available)

# Template image paths
BUY_CONFIRM_TEMPLATE = "templates/BuyConfirm.png"  # Must be captured before Phase 4

# Delays (seconds)
CLICK_DELAY = 0.1  # Delay after clicking
POPUP_WAIT_TIMEOUT = 3  # Timeout waiting for confirm popup
AFTER_CLICK_SCREENSHOT_DELAY = 0.5  # Delay before screenshotting after click

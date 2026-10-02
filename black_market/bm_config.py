"""Black Market panel calibration (regions, thresholds)."""

# 📌 THAY ĐỔI TẠI ĐÂY: Dùng capture_helper.py để tìm toạ độ pixel thực tế của:
# 1. Black Market panel (x, y, w, h)
# 2. 6 slot regions (2x3 grid, each slot có 2 sub-regions: icon + price)

# Stub values (must be calibrated for your screen resolution via capture_helper.py)
BLACK_MARKET_PANEL = (250, 100, 800, 600)  # (x, y, width, height) of full market panel
PANEL_OFFSET_X = 250  # Top-left x of market panel
PANEL_OFFSET_Y = 100  # Top-left y of market panel

# 6 slot positions (2 columns x 3 rows) relative to panel top-left
# Each slot has: (icon_region, price_region) as (x, y, w, h) tuples relative to panel
SLOT_REGIONS = {
    0: {  # Slot 0 (top-left)
        "icon": (20, 10, 80, 80),  # (x, y, w, h) of icon box within slot
        "price": (20, 100, 80, 30),  # (x, y, w, h) of price badge below icon
    },
    1: {  # Slot 1 (top-right)
        "icon": (420, 10, 80, 80),
        "price": (420, 100, 80, 30),
    },
    2: {  # Slot 2 (middle-left)
        "icon": (20, 200, 80, 80),
        "price": (20, 280, 80, 30),
    },
    3: {  # Slot 3 (middle-right)
        "icon": (420, 200, 80, 80),
        "price": (420, 280, 80, 30),
    },
    4: {  # Slot 4 (bottom-left)
        "icon": (20, 390, 80, 80),
        "price": (20, 470, 80, 30),
    },
    5: {  # Slot 5 (bottom-right)
        "icon": (420, 390, 80, 80),
        "price": (420, 470, 80, 30),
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

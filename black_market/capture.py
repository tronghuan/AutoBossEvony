"""Screenshot capture and slot cropping for Black Market."""
import logging
from typing import List, Tuple

import cv2
import numpy as np

from window_locator import get_active_window_rect
from image_processor import take_screenshot
from black_market.bm_config import BLACK_MARKET_PANEL, SLOT_REGIONS, PANEL_OFFSET_X, PANEL_OFFSET_Y

logger = logging.getLogger(__name__)

SlotCrop = Tuple[int, dict]  # (slot_index, {icon_crop_bgr, price_crop_bgr})


def capture_market_panel() -> np.ndarray:
    """
    Capture the Black Market panel region from screen.

    Returns:
        np.ndarray: BGR image of the panel region (or None on failure)
    """
    try:
        x, y, w, h = BLACK_MARKET_PANEL
        panel_img = take_screenshot(region=(x, y, w, h))
        logger.info(f"Captured market panel at ({x},{y}) size {w}x{h}")
        return panel_img
    except Exception as e:
        logger.error(f"Failed to capture market panel: {e}")
        return None


def crop_slots(panel_img: np.ndarray) -> List[SlotCrop]:
    """
    Crop the 6 slot regions (icon + price) from the market panel image.

    Args:
        panel_img: BGR image of Black Market panel

    Returns:
        List of (slot_index, {icon_crop_bgr, price_crop_bgr}) tuples
    """
    results = []

    if panel_img is None:
        logger.error("Panel image is None, cannot crop slots")
        return results

    try:
        for slot_idx, regions in SLOT_REGIONS.items():
            icon_x, icon_y, icon_w, icon_h = regions["icon"]
            price_x, price_y, price_w, price_h = regions["price"]

            # Crop icon region (BGR)
            icon_crop = panel_img[
                icon_y:icon_y+icon_h,
                icon_x:icon_x+icon_w
            ]

            # Crop price region (BGR)
            price_crop = panel_img[
                price_y:price_y+price_h,
                price_x:price_x+price_w
            ]

            results.append((slot_idx, {
                "icon_crop": icon_crop,
                "price_crop": price_crop,
            }))

        logger.debug(f"Cropped {len(results)} slots from panel")
        return results

    except Exception as e:
        logger.error(f"Failed to crop slots: {e}")
        return results


def get_panel_screenshot_base64() -> str:
    """
    Capture market panel and encode as base64 PNG (for Gemini Vision).

    Returns:
        Base64 string of panel PNG, or None on failure
    """
    import base64
    import io

    try:
        panel_img = capture_market_panel()
        if panel_img is None:
            return None

        # Convert BGR to RGB for PNG encoding
        panel_rgb = cv2.cvtColor(panel_img, cv2.COLOR_BGR2RGB)

        # Encode to PNG
        ok, buf = cv2.imencode(".png", panel_rgb)
        if not ok:
            logger.error("Failed to encode panel image")
            return None

        # Base64 encode
        b64 = base64.b64encode(buf.tobytes()).decode("utf-8")
        logger.debug(f"Panel encoded to base64 ({len(b64)} chars)")
        return b64

    except Exception as e:
        logger.error(f"Failed to encode panel screenshot: {e}")
        return None

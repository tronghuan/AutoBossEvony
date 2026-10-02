"""Purchase execution with confirmation popup detection."""
import logging
import time
from typing import Tuple

import cv2
import numpy as np

from image_processor import find_image_on_screen, take_screenshot
from black_market.bm_config import BUY_CONFIRM_TEMPLATE, CONFIRM_BUTTON_CONFIDENCE, POPUP_WAIT_TIMEOUT

logger = logging.getLogger(__name__)


def buy_slot(
    slot_index: int,
    price_crop_coords: Tuple[int, int, int, int],
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """
    Execute a purchase for a single slot.

    Args:
        slot_index: Slot number (0-5)
        price_crop_coords: (x, y, w, h) of price badge region on screen
        dry_run: If True, log intent without clicking

    Returns:
        (success: bool, reason: str)
    """
    if dry_run:
        logger.info(f"[DRY-RUN] Slot {slot_index}: Would click price badge at {price_crop_coords}")
        return (True, "dry_run")

    try:
        # Click the currency icon (left side of price badge)
        x, y, w, h = price_crop_coords
        click_x = x + 20  # Offset to hit icon on the left
        click_y = y + h // 2

        logger.info(f"Slot {slot_index}: Clicking price icon at ({click_x}, {click_y})")
        _click_at(click_x, click_y)
        time.sleep(0.5)

        # Wait for and detect Confirm popup
        popup_found, confirm_loc = _wait_for_confirm_popup(timeout=POPUP_WAIT_TIMEOUT)
        if not popup_found:
            logger.warning(f"Slot {slot_index}: Confirm popup did not appear (sold out or timeout)")
            return (False, "popup_not_found")

        # Click Confirm button
        logger.info(f"Slot {slot_index}: Clicking Confirm button at {confirm_loc}")
        _click_at(confirm_loc[0] + 20, confirm_loc[1] + 20)
        time.sleep(1.0)

        # Verify popup is gone
        popup_still_visible = _is_confirm_popup_visible()
        if popup_still_visible:
            logger.warning(f"Slot {slot_index}: Confirm popup still visible after click")
            return (False, "popup_still_visible")

        logger.info(f"Slot {slot_index}: Purchase complete")
        return (True, "success")

    except Exception as e:
        logger.error(f"Slot {slot_index}: Error during purchase: {e}")
        return (False, f"error: {e}")


def _click_at(x: int, y: int) -> None:
    """
    Click at absolute screen coordinates using pyautogui.
    """
    import pyautogui

    try:
        # Move cursor to show hover state
        pyautogui.moveTo(x, y)
        time.sleep(0.1)

        # Click with pyautogui (direct, reliable)
        pyautogui.click(x, y)
        logger.debug(f"Clicked at ({x}, {y})")

        time.sleep(0.2)
    except Exception as e:
        logger.error(f"Click at ({x}, {y}) failed: {e}")
        raise


def _wait_for_confirm_popup(timeout: int = 3) -> Tuple[bool, Tuple[int, int] | None]:
    """
    Wait for the purchase confirmation popup and locate the Confirm button.

    Args:
        timeout: Seconds to wait for popup

    Returns:
        (found: bool, button_center: (x, y) or None)
    """
    start_time = time.time()

    while time.time() - start_time < timeout:
        if _is_confirm_popup_visible():
            # Found popup, locate Confirm button
            button_loc = _find_confirm_button()
            if button_loc:
                logger.debug(f"Confirm popup found with button at {button_loc}")
                return (True, button_loc)

        time.sleep(0.3)

    logger.debug("Timeout waiting for Confirm popup")
    return (False, None)


def _is_confirm_popup_visible() -> bool:
    """Check if Confirm popup is currently visible on screen."""
    return _find_confirm_button() is not None


def _find_confirm_button() -> Tuple[int, int] | None:
    """
    Locate the Confirm button.

    First tries template matching if BuyConfirm.png exists,
    else returns hardcoded position.
    """
    try:
        # Try template matching first
        screenshot = take_screenshot()
        if screenshot is not None:
            match_loc = find_image_on_screen(
                BUY_CONFIRM_TEMPLATE,
                region=None,
                confidence=CONFIRM_BUTTON_CONFIDENCE,
            )
            if match_loc:
                x, y = match_loc
                return (x + 20, y + 20)
    except Exception as e:
        logger.debug(f"Template matching failed: {e}")

    # Fallback: hardcoded confirm button position (calibrated by user)
    logger.debug("Using hardcoded Confirm button position (1280, 818)")
    return (1280, 818)

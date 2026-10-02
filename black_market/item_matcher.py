"""Item matching using local OpenCV template matching + Gemini for price reading."""
import cv2
import logging
import numpy as np
import os
from pathlib import Path
from typing import Dict, List, Optional

from black_market.bm_config import SLOT_REGIONS, PANEL_OFFSET_X, PANEL_OFFSET_Y

logger = logging.getLogger(__name__)

ITEMS_DIR = Path(__file__).parent / "items"
ICONS_DIR = ITEMS_DIR / "icons"
PRICES_DIR = ITEMS_DIR / "prices"

# Template matching confidence threshold (0-1, higher = stricter)
ICON_MATCH_THRESHOLD = 0.65
PRICE_MATCH_THRESHOLD = 0.60


def match_items_in_panel(panel_img: np.ndarray) -> List[Dict]:
    """
    Match items in Black Market panel using OpenCV template matching.

    Args:
        panel_img: BGR image from capture_market_panel()

    Returns:
        List of 6 dicts with {slot_index, item_name, price, currency, purchasable}
    """
    results = []

    try:
        # Load templates
        icon_templates = _load_icon_templates()
        price_templates = _load_price_templates()

        logger.info(f"Loaded {len(icon_templates)} icon templates, {len(price_templates)} price templates")

        # Process each slot
        for slot_idx in range(6):
            slot_data = SLOT_REGIONS.get(slot_idx)
            if not slot_data:
                results.append(_empty_match(slot_idx))
                continue

            # Crop price area from panel (this is where icons/prices are shown)
            price_rel = slot_data["price"]
            x = price_rel[0]
            y = price_rel[1]
            w = price_rel[2]
            h = price_rel[3]

            price_crop = panel_img[y:y+h, x:x+w]
            if price_crop.size == 0:
                results.append(_empty_match(slot_idx))
                continue

            # Try to match icon templates (loại 2: price + item icon)
            item_name = None
            confidence = 0
            for name, template in icon_templates.items():
                conf = _match_template(price_crop, template)
                if conf > ICON_MATCH_THRESHOLD:
                    item_name = name
                    confidence = conf
                    logger.debug(f"Slot {slot_idx}: matched icon {name} ({conf:.2f})")
                    break

            # If no icon match, try price templates (loại 1: price only)
            if item_name is None:
                for name, template in price_templates.items():
                    conf = _match_template(price_crop, template)
                    if conf > PRICE_MATCH_THRESHOLD:
                        logger.debug(f"Slot {slot_idx}: matched price template {name} ({conf:.2f})")
                        # Price templates don't have item_name, just indicate price was recognized
                        break

            # Parse match result to get price/currency/purchasable
            # For now, we'll estimate from template name or mark as unknown
            price, currency, purchasable = _parse_template_info(item_name)

            results.append({
                "slot_index": slot_idx,
                "item_name": item_name,
                "price": price,
                "currency": currency,
                "purchasable": purchasable,
            })

        return results

    except Exception as e:
        logger.error(f"Error matching items: {e}")
        return []


def _load_icon_templates() -> Dict[str, np.ndarray]:
    """Load item icon templates from items/icons/."""
    templates = {}
    if not ICONS_DIR.exists():
        logger.warning(f"Icons dir not found: {ICONS_DIR}")
        return templates

    for png_file in sorted(ICONS_DIR.glob("*.png")):
        name = png_file.stem  # Filename without .png
        img = cv2.imread(str(png_file), cv2.IMREAD_COLOR)
        if img is not None:
            templates[name] = img
            logger.debug(f"Loaded icon template: {name}")
        else:
            logger.warning(f"Failed to load: {png_file}")

    return templates


def _load_price_templates() -> Dict[str, np.ndarray]:
    """Load price-only templates from items/prices/."""
    templates = {}
    if not PRICES_DIR.exists():
        logger.warning(f"Prices dir not found: {PRICES_DIR}")
        return templates

    for png_file in sorted(PRICES_DIR.glob("*.png")):
        name = png_file.stem  # Filename without .png
        img = cv2.imread(str(png_file), cv2.IMREAD_COLOR)
        if img is not None:
            templates[name] = img
            logger.debug(f"Loaded price template: {name}")
        else:
            logger.warning(f"Failed to load: {png_file}")

    return templates


def _match_template(image: np.ndarray, template: np.ndarray) -> float:
    """
    Match template in image using OpenCV.

    Returns:
        Confidence (0-1, higher = better match)
    """
    if template.shape[0] > image.shape[0] or template.shape[1] > image.shape[1]:
        return 0

    result = cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED)
    max_val = np.max(result)
    return max(0, max_val)  # Clamp to 0-1


def _parse_template_info(item_name: Optional[str]) -> tuple:
    """
    Parse price/currency/purchasable from item template name.

    Returns:
        (price, currency, purchasable)
    """
    if not item_name:
        return None, None, True

    # Extract price from name like "ore-75000" -> 75000
    parts = item_name.split("-")
    if len(parts) >= 2:
        try:
            price = float(parts[-1])

            # Infer currency from item type
            item_type = parts[0].lower()
            if "ore" in item_type or "stone" in item_type:
                currency = "resource"
            elif "stamina" in item_type:
                currency = "gem"
            else:
                currency = "resource"

            return price, currency, True
        except ValueError:
            pass

    return None, None, True


def _empty_match(slot_idx: int) -> Dict:
    """Return empty match for a slot."""
    return {
        "slot_index": slot_idx,
        "item_name": None,
        "price": None,
        "currency": None,
        "purchasable": False,
    }

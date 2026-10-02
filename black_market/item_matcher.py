"""Item matching using Gemini Vision with icon library."""
import base64
import json
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

import requests
from dotenv import load_dotenv

from black_market.bm_config import GEMINI_MODEL

logger = logging.getLogger(__name__)

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

ITEMS_DIR = Path(__file__).parent / "items"


def load_item_icons() -> Dict[str, str]:
    """Load icon files from items/ folder. Returns {item_name: base64_encoded_image}."""
    items = {}

    logger.info(f"Loading items from: {ITEMS_DIR}")

    if not ITEMS_DIR.exists():
        logger.error(f"Items directory NOT found: {ITEMS_DIR}")
        return items

    icon_files = list(ITEMS_DIR.glob("*.png"))
    logger.info(f"Found {len(icon_files)} icon files")

    for icon_file in icon_files:
        item_name = icon_file.stem
        try:
            with open(icon_file, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("utf-8")
                items[item_name] = encoded
                logger.info(f"✓ Loaded icon: {item_name}")
        except Exception as e:
            logger.error(f"✗ Failed to load {icon_file}: {e}")

    logger.info(f"Total items loaded: {len(items)}")
    return items


def match_items_in_panel(panel_b64: str) -> List[Dict]:
    """
    Use Gemini Vision to find items in Black Market panel screenshot.

    Args:
        panel_b64: Base64-encoded PNG of Black Market panel

    Returns:
        List of {slot_index, item_name, price, currency, purchasable}
    """
    if not GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY not set")
        return []

    # Load item icons
    items = load_item_icons()
    if not items:
        logger.warning("No item icons found in items/ folder")
        return []

    item_names = list(items.keys())

    # Build prompt
    prompt = f"""Analyze this Evony Black Market screenshot.

CRITICAL: Compare the VISUAL APPEARANCE of each item template image (provided) with the icon in each market slot.

For each market slot (0-5, left-to-right, top-to-bottom):
1. Look at the item icon in the slot
2. Compare it visually with each provided item template image
3. If the icon MATCHES any template visually (same appearance), note that item_name
4. Read the price number and currency icon (gold coin = gold, diamond = gem, resource icon = resource)
5. Check if it's purchasable (not grayed out/sold out)

Return ONLY a JSON array with exactly 6 objects:
[
  {{
    "slot_index": 0,
    "item_name": "{item_names[0] if item_names else 'null'}" | null (only if visually matches),
    "price": 50000,
    "currency": "gold",
    "purchasable": true
  }},
  ...
]

No other text, ONLY valid JSON."""

    try:
        url = f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent"

        # Build request with panel + item icons
        parts = [{"text": prompt}]

        # Add panel screenshot
        parts.append({"inline_data": {"mime_type": "image/png", "data": panel_b64}})

        # Add item icons
        for item_name, item_b64 in items.items():
            parts.append({
                "inline_data": {
                    "mime_type": "image/png",
                    "data": item_b64
                }
            })

        payload = {
            "contents": [{"parts": parts}]
        }

        headers = {"Content-Type": "application/json"}
        params = {"key": GEMINI_API_KEY}

        response = requests.post(url, json=payload, headers=headers, params=params, timeout=30)
        response.raise_for_status()

        data = response.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        logger.debug(f"Gemini response: {text[:200]}...")

        # Parse JSON
        return _parse_item_matches(text)

    except requests.RequestException as e:
        logger.error(f"Gemini API request failed: {e}")
        return []
    except Exception as e:
        logger.error(f"Failed to match items: {e}")
        return []


def _parse_item_matches(json_text: str) -> List[Dict]:
    """Parse Gemini JSON response into item matches."""
    try:
        data = json.loads(json_text)
        if not isinstance(data, list):
            raise ValueError("Expected JSON array")

        results = []
        for item in data[:6]:
            results.append({
                "slot_index": item.get("slot_index", len(results)),
                "item_name": item.get("item_name"),
                "price": float(item.get("price", 0)) if item.get("price") else 0,
                "currency": item.get("currency", "unknown"),
                "purchasable": item.get("purchasable", True),
            })

        # Ensure exactly 6 slots
        while len(results) < 6:
            results.append({
                "slot_index": len(results),
                "item_name": None,
                "price": 0,
                "currency": "unknown",
                "purchasable": False,
            })

        return results[:6]

    except json.JSONDecodeError as e:
        logger.error(f"JSON parse failed: {e}")
        return []
    except Exception as e:
        logger.error(f"Failed to parse item matches: {e}")
        return []

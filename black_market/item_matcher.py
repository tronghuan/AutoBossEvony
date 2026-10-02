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

CRITICAL: For EACH SLOT, compare the PRICE ICON (currency symbol next to price number) with each item template image.

For each slot (0-5, left-to-right, top-to-bottom):
1. Find the price section at bottom of slot
2. Look at the CURRENCY ICON next to the price number
3. Compare this icon visually with each provided item template image - check if they look the SAME
4. If icon MATCHES a template image, record that item_name
5. Read the price number
6. Identify currency: gold coin = "gold", blue gem = "gem", ore/stone = "resource"
7. Check if slot is purchasable (not grayed/locked)

Return ONLY JSON array with exactly 6 objects:
[
  {{
    "slot_index": 0,
    "item_name": null,
    "price": 50000,
    "currency": "gold",
    "purchasable": true
  }},
  ...
]

ONLY JSON, no other text."""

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

        logger.info(f"Sending {len(items)} items + screenshot to Gemini...")
        response = requests.post(url, json=payload, headers=headers, params=params, timeout=30)

        logger.warning(f"Gemini HTTP {response.status_code}")
        logger.warning(f"Raw response (first 500 chars): {response.text[:500]}")

        response.raise_for_status()

        data = response.json()
        logger.warning(f"Parsed JSON: {str(data)[:300]}")

        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        logger.info(f"✓ Gemini returned text (first 150 chars): {text[:150]}")

        # Parse JSON
        return _parse_item_matches(text)

    except requests.RequestException as e:
        logger.error(f"✗ Gemini API request failed: {e}")
        return []
    except Exception as e:
        logger.error(f"✗ Failed to match items: {type(e).__name__}: {e}")
        return []


def _parse_item_matches(json_text: str) -> List[Dict]:
    """Parse Gemini JSON response into item matches."""
    try:
        # Extract JSON from markdown code block if present
        text = json_text.strip()
        if text.startswith("```json"):
            text = text[7:]  # Remove ```json prefix
        if text.startswith("```"):
            text = text[3:]  # Remove ``` prefix
        if text.endswith("```"):
            text = text[:-3]  # Remove ``` suffix
        text = text.strip()

        data = json.loads(text)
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

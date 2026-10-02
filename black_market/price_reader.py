"""Gemini Vision API for reading Black Market slot prices."""
import json
import logging
import os
import re
from typing import Dict, List, Optional

import requests
from dotenv import load_dotenv

from black_market.bm_config import GEMINI_MODEL  # Now uses gemini-3.8-flash

logger = logging.getLogger(__name__)

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class SlotReading:
    """Reading of price/currency/purchasable status for a single slot."""

    def __init__(
        self,
        slot_index: int,
        currency: Optional[str] = None,
        price: Optional[float] = None,
        purchasable: bool = True,
        error: Optional[str] = None,
    ):
        self.slot_index = slot_index
        self.currency = currency  # 'gold', 'gem', 'resource:wood', etc.
        self.price = price
        self.purchasable = purchasable
        self.error = error

    def to_dict(self) -> Dict:
        return {
            "slot_index": self.slot_index,
            "currency": self.currency,
            "price": self.price,
            "purchasable": self.purchasable,
            "error": self.error,
        }


def read_slot_prices(panel_b64: str) -> List[SlotReading]:
    """
    Call Gemini Vision to read prices from Black Market panel screenshot.

    Args:
        panel_b64: Base64-encoded PNG of the Black Market panel

    Returns:
        List of SlotReading (one per slot, errors recorded in SlotReading.error)
    """
    if not GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY not set in .env")
        return [SlotReading(i, error="No API key") for i in range(6)]

    prompt = """Analyze this Evony game Black Market screenshot.

Return a JSON array with exactly 6 objects (one per slot, indices 0-5 from left-to-right, top-to-bottom in 2x3 grid):
[
  {
    "slot_index": 0,
    "currency": "gold" or "gem" or "resource:wood" or "resource:food" or "resource:ore" or "resource:stone" (the specific currency type shown on this slot's price badge),
    "price": (numeric price value shown on badge, e.g. 50000 for gold or 10 for gems),
    "purchasable": true (if slot can be bought) or false (if sold out or locked)
  },
  ...
]

Be precise with currency type (if it says "resource" icon, identify which specific resource). Return ONLY valid JSON, no other text."""

    try:
        url = f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent"
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/png", "data": panel_b64}},
                    ]
                }
            ]
        }
        headers = {"Content-Type": "application/json"}
        params = {"key": GEMINI_API_KEY}

        response = requests.post(url, json=payload, headers=headers, params=params, timeout=30)
        response.raise_for_status()

        data = response.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        logger.debug(f"Gemini response: {text[:200]}...")

        # Parse JSON response
        return _parse_slot_readings(text)

    except requests.RequestException as e:
        logger.error(f"Gemini API request failed: {e}")
        return [SlotReading(i, error=f"API error: {e}") for i in range(6)]
    except Exception as e:
        logger.error(f"Failed to read prices: {e}")
        return [SlotReading(i, error=str(e)) for i in range(6)]


def _parse_slot_readings(json_text: str) -> List[SlotReading]:
    """
    Parse JSON response from Gemini into SlotReading objects.

    Args:
        json_text: JSON string from Gemini

    Returns:
        List of SlotReading objects (6 per call)
    """
    try:
        # Try direct JSON parse
        data = json.loads(json_text)
        if not isinstance(data, list) or len(data) < 6:
            raise ValueError(f"Expected array of 6+ items, got {len(data) if isinstance(data, list) else 'non-list'}")

        results = []
        for item in data[:6]:  # Take first 6
            slot_idx = item.get("slot_index", len(results))
            results.append(
                SlotReading(
                    slot_index=slot_idx,
                    currency=item.get("currency"),
                    price=float(item["price"]) if item.get("price") else None,
                    purchasable=item.get("purchasable", True),
                )
            )

        # Ensure we have exactly 6
        while len(results) < 6:
            results.append(SlotReading(len(results), error="Missing from response"))

        logger.debug(f"Parsed {len(results)} slot readings")
        return results[:6]

    except json.JSONDecodeError as e:
        logger.error(f"JSON parse failed: {e}, attempting regex fallback")
        return _parse_slot_readings_regex(json_text)
    except Exception as e:
        logger.error(f"Failed to parse slot readings: {e}")
        return [SlotReading(i, error=str(e)) for i in range(6)]


def _parse_slot_readings_regex(text: str) -> List[SlotReading]:
    """
    Fallback: try to extract slot data via regex if JSON parse fails.

    This is a best-effort fallback and may not work well.
    """
    results = []

    # Try to find JSON array pattern
    json_match = re.search(r"\[\s*\{.*?\}\s*\]", text, re.DOTALL)
    if json_match:
        try:
            data = json.loads(json_match.group())
            for item in data[:6]:
                results.append(
                    SlotReading(
                        slot_index=item.get("slot_index", len(results)),
                        currency=item.get("currency"),
                        price=float(item.get("price", 0)),
                        purchasable=item.get("purchasable", True),
                    )
                )
        except Exception as e:
            logger.warning(f"Regex-extracted JSON still failed: {e}")

    # Fill remaining slots with errors
    while len(results) < 6:
        results.append(SlotReading(len(results), error="Parse failed"))

    return results[:6]

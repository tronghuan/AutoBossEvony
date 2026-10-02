"""Background runner loop for Black Market auto-buy."""
import logging
import threading
import time
from collections import deque
from datetime import datetime
from typing import Dict, List, Optional

from black_market.capture import capture_market_panel, crop_slots, get_panel_screenshot_base64
from black_market.config_store import ConfigStore
from black_market.icon_library import IconLibrary
from black_market.price_reader import read_slot_prices
from black_market.rules import evaluate_slot
from black_market.history_store import HistoryStore, PurchaseRecord
from black_market.buyer import buy_slot
from black_market.bm_config import SLOT_REGIONS, PANEL_OFFSET_X, PANEL_OFFSET_Y

logger = logging.getLogger(__name__)


class Runner:
    """Background thread that runs the Black Market scan-and-buy loop."""

    def __init__(self):
        self.thread: Optional[threading.Thread] = None
        self.running = False
        self._stop_event = threading.Event()
        self._status_lock = threading.Lock()

        # State
        self.last_scan_ts: Optional[str] = None
        self.last_scan_results: List[Dict] = []  # Last scan results per slot
        self.session_gems_spent: float = 0.0
        self.log_buffer = deque(maxlen=50)  # Ring buffer of recent logs

        # Stores
        self.config_store = ConfigStore()
        self.history_store = HistoryStore()
        self.icon_library = IconLibrary()

    def start(self) -> bool:
        """Start the background runner thread."""
        if self.running:
            logger.warning("Runner already running")
            return False

        self.running = True
        self._stop_event.clear()
        self.session_gems_spent = 0.0

        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        logger.info("Runner started")
        return True

    def stop(self) -> bool:
        """Stop the background runner thread."""
        if not self.running:
            logger.warning("Runner not running")
            return False

        self._stop_event.set()
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        logger.info("Runner stopped")
        return True

    def _log(self, level: int, message: str) -> None:
        """Log to both logger and internal buffer."""
        log_entry = f"[{datetime.now().isoformat()}] {message}"
        self.log_buffer.append(log_entry)
        logger.log(level, message)

    def _loop(self) -> None:
        """Main background loop."""
        try:
            while not self._stop_event.is_set():
                self._log(logging.INFO, "Starting Black Market scan...")
                self._do_scan()

                # Sleep with periodic checks for stop signal
                poll_interval = self.config_store.get("poll_interval_seconds", 300)
                poll_interval = max(30, min(3600, poll_interval))  # Clamp 30s-1h

                sleep_chunk = 1  # Check stop signal every 1 second
                for _ in range(int(poll_interval / sleep_chunk)):
                    if self._stop_event.is_set():
                        break
                    time.sleep(sleep_chunk)

        except Exception as e:
            self._log(logging.ERROR, f"Runner loop crashed: {e}")
        finally:
            self.running = False

    def _do_scan(self) -> None:
        """Perform one full scan: capture -> match -> read prices -> evaluate -> buy."""
        try:
            # Capture panel
            panel_img = capture_market_panel()
            if panel_img is None:
                self._log(logging.ERROR, "Failed to capture market panel")
                return

            # Crop slots
            slots = crop_slots(panel_img)
            if not slots:
                self._log(logging.ERROR, "Failed to crop slots")
                return

            # Get base64 for Gemini
            panel_b64 = get_panel_screenshot_base64()
            if panel_b64 is None:
                self._log(logging.ERROR, "Failed to encode panel for Gemini")
                return

            # Read prices via Gemini
            slot_readings = read_slot_prices(panel_b64)
            if not slot_readings:
                self._log(logging.ERROR, "Failed to read slot prices")
                return

            with self._status_lock:
                self.last_scan_ts = datetime.utcnow().isoformat() + "Z"
                self.last_scan_results = [r.to_dict() for r in slot_readings]

            # Evaluate and log each slot
            config = self.config_store.get_all()
            icon_rules = self._build_icon_rules()

            purchased_count = 0
            for slot_idx, slot_data in slots:
                icon_crop = slot_data["icon_crop"]

                # Match icon
                icon_id, icon_name, icon_conf = self.icon_library.match_icon(icon_crop)

                # Get reading for this slot
                reading = next((r for r in slot_readings if r.slot_index == slot_idx), None)
                if not reading:
                    self._log(logging.WARNING, f"Slot {slot_idx}: no reading from Gemini")
                    continue

                if reading.error:
                    self._log(logging.WARNING, f"Slot {slot_idx}: {reading.error}")
                    continue

                # Evaluate rule
                decision = evaluate_slot(
                    matched_icon_id=icon_id,
                    matched_icon_name=icon_name,
                    currency=reading.currency or "unknown",
                    price=reading.price or 0,
                    purchasable=reading.purchasable,
                    config=config,
                    session_gems_spent=self.session_gems_spent,
                    icon_rules=icon_rules,
                )

                item_name = icon_name or "unknown"
                log_msg = f"Slot {slot_idx} ({item_name}): {decision.reason}"

                if not decision.buy:
                    self._log(logging.DEBUG, f"Skip: {log_msg}")
                    continue

                # Execute purchase
                self._log(logging.INFO, f"Buy: {log_msg}")

                # Calculate screen coordinates of price badge
                price_rel = SLOT_REGIONS[slot_idx]["price"]  # (x, y, w, h) relative to panel
                price_x = PANEL_OFFSET_X + price_rel[0]
                price_y = PANEL_OFFSET_Y + price_rel[1]
                price_region = (price_x, price_y, price_rel[2], price_rel[3])

                dry_run = config.get("dry_run", True)
                success, reason = buy_slot(slot_idx, price_region, dry_run=dry_run)

                if not success and not dry_run:
                    self._log(logging.WARNING, f"Slot {slot_idx}: purchase failed - {reason}")
                    continue

                # Log the purchase
                record = PurchaseRecord(
                    ts=self.last_scan_ts or datetime.utcnow().isoformat(),
                    slot_index=slot_idx,
                    icon_id=icon_id,
                    item_name=item_name,
                    currency=reading.currency or "unknown",
                    unit_price=reading.price or 0,
                    quantity="1",  # TODO: parse quantity from price badge
                    total_spent=reading.price or 0,
                    dry_run=1 if dry_run else 0,
                    rule_reason=decision.reason,
                )
                self.history_store.log_purchase(record)
                purchased_count += 1

                # Track gems spent
                if reading.currency == "gem":
                    self.session_gems_spent += reading.price or 0

            self._log(logging.INFO, f"Scan complete: {purchased_count} purchased (dry_run={config.get('dry_run', True)})")

            # Click refresh button after purchases
            if purchased_count > 0:
                self._click_refresh_button()

        except Exception as e:
            self._log(logging.ERROR, f"Error during scan: {e}")

    def _click_refresh_button(self) -> None:
        """Click refresh button to reload item list."""
        import pyautogui
        import time
        try:
            self._log(logging.INFO, "Clicking refresh button at (1270, 1116)...")
            time.sleep(0.5)
            pyautogui.click(1270, 1116)
            self._log(logging.DEBUG, "Refresh button clicked")
        except Exception as e:
            self._log(logging.WARNING, f"Failed to click refresh button: {e}")

    def _build_icon_rules(self) -> Dict[str, List[str]]:
        """Build icon_id -> allowed_currencies dict from library."""
        icon_rules = {}
        for icon_info in self.icon_library.list_icons():
            icon_id = icon_info.get("id")
            allowed = icon_info.get("allowed_currencies", [])
            if icon_id:
                icon_rules[icon_id] = allowed
        return icon_rules

    def get_status(self) -> Dict:
        """Get current runner status."""
        with self._status_lock:
            return {
                "running": self.running,
                "dry_run": self.config_store.get("dry_run", True),
                "last_scan_ts": self.last_scan_ts,
                "session_gems_spent": self.session_gems_spent,
                "recent_log": list(self.log_buffer),
                "last_scan_slots": self.last_scan_results,
            }

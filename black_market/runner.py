"""Background runner loop for Black Market auto-buy."""
import logging
import threading
import time
from collections import deque
from datetime import datetime
from typing import Dict, List, Optional

from black_market.capture import capture_market_panel
from black_market.config_store import ConfigStore
from black_market.item_matcher import match_items_in_panel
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
        """Perform one full scan: capture -> match items with Gemini -> buy."""
        try:
            # Capture panel
            panel_img = capture_market_panel()
            if panel_img is None:
                self._log(logging.ERROR, "Failed to capture market panel")
                return

            # Match items using OpenCV template matching
            matches = match_items_in_panel(panel_img)
            if not matches:
                self._log(logging.WARNING, "No item matches found")
                return

            with self._status_lock:
                self.last_scan_ts = datetime.utcnow().isoformat() + "Z"
                self.last_scan_results = matches

            # Debug: log all matches
            for m in matches:
                self._log(logging.INFO, f"Match slot {m['slot_index']}: {m['item_name']} @ {m['price']} {m['currency']} (purchasable={m['purchasable']})")

            # Process each slot
            config = self.config_store.get_all()
            purchased_count = 0

            for match in matches:
                slot_idx = match["slot_index"]
                item_name = match["item_name"]
                price = match["price"]
                currency = match["currency"]
                purchasable = match["purchasable"]

                # Skip if no item matched or not purchasable
                if not item_name or not purchasable:
                    self._log(logging.INFO, f"Slot {slot_idx}: skip (no match={not item_name} or sold out={not purchasable})")
                    continue

                # Skip if gem limit exceeded
                if currency == "gem":
                    if self.session_gems_spent + price > config.get("max_gems_per_session", 100000):
                        self._log(logging.INFO, f"Slot {slot_idx}: skip (gem limit exceeded: {self.session_gems_spent} + {price} > {config.get('max_gems_per_session', 100000)})")
                        continue

                # Buy!
                self._log(logging.INFO, f"Buy: Slot {slot_idx} ({item_name}) - {price} {currency}")

                # Calculate screen coordinates of price badge
                price_rel = SLOT_REGIONS[slot_idx]["price"]
                price_x = PANEL_OFFSET_X + price_rel[0]
                price_y = PANEL_OFFSET_Y + price_rel[1]
                price_region = (price_x, price_y, price_rel[2], price_rel[3])

                dry_run = config.get("dry_run", False)
                success, reason = buy_slot(slot_idx, price_region, dry_run=dry_run)

                if success or dry_run:
                    # Log purchase
                    record = PurchaseRecord(
                        ts=self.last_scan_ts or datetime.utcnow().isoformat(),
                        slot_index=slot_idx,
                        icon_id=None,
                        item_name=item_name,
                        currency=currency,
                        unit_price=price,
                        quantity="1",
                        total_spent=price,
                        dry_run=1 if dry_run else 0,
                        rule_reason="matched_item",
                    )
                    self.history_store.log_purchase(record)
                    purchased_count += 1

                    # Track gems
                    if currency == "gem":
                        self.session_gems_spent += price
                else:
                    self._log(logging.WARNING, f"Slot {slot_idx}: purchase failed - {reason}")

            self._log(logging.INFO, f"Scan complete: {purchased_count} purchased (dry_run={config.get('dry_run', False)})")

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

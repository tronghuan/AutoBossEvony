"""Unit tests for Black Market auto-buy feature (Phase 1)."""
import json
import logging
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from black_market.config_store import ConfigStore, DEFAULT_SETTINGS
from black_market.history_store import HistoryStore, PurchaseRecord
from black_market.rules import Decision, evaluate_slot

logging.basicConfig(level=logging.DEBUG)


class TestConfigStore(unittest.TestCase):
    """Test config_store.py"""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.config_file = Path(self.tmp_dir.name) / "test_settings.json"

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_default_config_creation(self):
        """Test creating config with defaults."""
        store = ConfigStore(self.config_file)
        self.assertEqual(store.get("general_rule_enabled"), True)
        self.assertEqual(store.get("max_gems_per_session"), 200)
        self.assertTrue(self.config_file.exists())  # Saved on init

    def test_config_persistence(self):
        """Test that config saves and loads correctly."""
        store1 = ConfigStore(self.config_file)
        store1.set("max_gems_per_session", 500)
        self.assertTrue(self.config_file.exists())

        store2 = ConfigStore(self.config_file)
        self.assertEqual(store2.get("max_gems_per_session"), 500)
        self.assertEqual(store2.get("general_rule_enabled"), True)  # Still default

    def test_config_update_multiple(self):
        """Test partial update."""
        store = ConfigStore(self.config_file)
        store.update(max_gems_per_session=1000, dry_run=False)
        self.assertEqual(store.get("max_gems_per_session"), 1000)
        self.assertEqual(store.get("dry_run"), False)
        self.assertEqual(store.get("general_rule_enabled"), True)  # Unchanged

    def test_config_reset(self):
        """Test reset to defaults."""
        store = ConfigStore(self.config_file)
        store.set("max_gems_per_session", 999)
        store.reset_to_defaults()
        self.assertEqual(store.get("max_gems_per_session"), 200)


class TestHistoryStore(unittest.TestCase):
    """Test history_store.py"""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_file = Path(self.tmp_dir.name) / "test.db"

    def tearDown(self):
        import gc
        import time
        gc.collect()  # Force garbage collection to close DB connections
        time.sleep(0.1)  # Give OS time to release file locks
        try:
            self.tmp_dir.cleanup()
        except (OSError, PermissionError):
            pass  # Windows file lock issue

    def test_db_init(self):
        """Test database initialization."""
        store = HistoryStore(self.db_file)
        self.assertTrue(self.db_file.exists())

    def test_log_purchase(self):
        """Test logging a purchase."""
        store = HistoryStore(self.db_file)
        rec = PurchaseRecord(
            ts=datetime.now().isoformat(),
            slot_index=0,
            item_name="Speedup 8h",
            currency="gold",
            unit_price=50000,
            quantity="1",
            total_spent=50000,
            icon_id="speedup_8h",
            dry_run=0,
            rule_reason="icon_rule_match(Speedup 8h)",
        )
        store.log_purchase(rec)

        purchases = store.get_all_purchases(include_dry_run=False, limit=10)
        self.assertEqual(len(purchases), 1)
        self.assertEqual(purchases[0]["item_name"], "Speedup 8h")
        self.assertEqual(purchases[0]["total_spent"], 50000)

    def test_totals_by_currency(self):
        """Test currency aggregation."""
        store = HistoryStore(self.db_file)
        store.log_purchase(
            PurchaseRecord(
                ts=datetime.now().isoformat(),
                slot_index=0,
                item_name="Item1",
                currency="gold",
                unit_price=100,
                quantity="1",
                total_spent=100,
            )
        )
        store.log_purchase(
            PurchaseRecord(
                ts=datetime.now().isoformat(),
                slot_index=1,
                item_name="Item2",
                currency="gold",
                unit_price=50,
                quantity="1",
                total_spent=50,
            )
        )
        store.log_purchase(
            PurchaseRecord(
                ts=datetime.now().isoformat(),
                slot_index=2,
                item_name="Item3",
                currency="gem",
                unit_price=10,
                quantity="1",
                total_spent=10,
            )
        )

        totals = store.totals_by_currency()
        self.assertEqual(len(totals), 2)
        gold_total = next(t for t in totals if t["currency"] == "gold")
        gem_total = next(t for t in totals if t["currency"] == "gem")
        self.assertEqual(gold_total["total"], 150)
        self.assertEqual(gem_total["total"], 10)

    def test_totals_by_item(self):
        """Test item aggregation."""
        store = HistoryStore(self.db_file)
        for i in range(3):
            store.log_purchase(
                PurchaseRecord(
                    ts=datetime.now().isoformat(),
                    slot_index=i,
                    item_name="Speedup 8h",
                    currency="gold",
                    unit_price=50000,
                    quantity="1",
                    total_spent=50000,
                )
            )

        totals = store.totals_by_item()
        self.assertEqual(len(totals), 1)
        self.assertEqual(totals[0]["item_name"], "Speedup 8h")
        self.assertEqual(totals[0]["count"], 3)
        self.assertEqual(totals[0]["total"], 150000)

    def test_dry_run_filter(self):
        """Test that dry_run purchases are excluded by default."""
        store = HistoryStore(self.db_file)
        store.log_purchase(
            PurchaseRecord(
                ts=datetime.now().isoformat(),
                slot_index=0,
                item_name="Real",
                currency="gold",
                unit_price=100,
                quantity="1",
                total_spent=100,
                dry_run=0,
            )
        )
        store.log_purchase(
            PurchaseRecord(
                ts=datetime.now().isoformat(),
                slot_index=1,
                item_name="Simulated",
                currency="gold",
                unit_price=200,
                quantity="1",
                total_spent=200,
                dry_run=1,
            )
        )

        # Exclude dry-run (default)
        totals = store.totals_by_currency(include_dry_run=False)
        total_spent = sum(t["total"] for t in totals)
        self.assertEqual(total_spent, 100)

        # Include dry-run
        totals_with_dry = store.totals_by_currency(include_dry_run=True)
        total_spent_with_dry = sum(t["total"] for t in totals_with_dry)
        self.assertEqual(total_spent_with_dry, 300)


class TestRulesEngine(unittest.TestCase):
    """Test rules.py"""

    def setUp(self):
        self.base_config = {
            "general_rule_enabled": True,
            "general_allowed_currencies": ["gold", "resource"],
            "max_gems_per_purchase": 0,
            "max_gems_per_session": 200,
            "dry_run": True,
        }

    def test_not_purchasable(self):
        """Test that non-purchasable slots are skipped."""
        decision = evaluate_slot(
            matched_icon_id=None,
            matched_icon_name=None,
            currency="gold",
            price=100,
            purchasable=False,
            config=self.base_config,
            session_gems_spent=0,
        )
        self.assertFalse(decision.buy)
        self.assertIn("not_purchasable", decision.reason)

    def test_icon_rule_match(self):
        """Test icon-specific rule allows purchase."""
        decision = evaluate_slot(
            matched_icon_id="speedup_8h",
            matched_icon_name="Speedup 8h",
            currency="gold",
            price=50000,
            purchasable=True,
            config=self.base_config,
            session_gems_spent=0,
            icon_rules={"speedup_8h": ["gold"]},
        )
        self.assertTrue(decision.buy)
        self.assertIn("icon_rule_match", decision.reason)

    def test_icon_rule_currency_mismatch(self):
        """Test icon rule rejects wrong currency."""
        decision = evaluate_slot(
            matched_icon_id="speedup_8h",
            matched_icon_name="Speedup 8h",
            currency="gem",
            price=100,
            purchasable=True,
            config=self.base_config,
            session_gems_spent=0,
            icon_rules={"speedup_8h": ["gold"]},
        )
        self.assertFalse(decision.buy)
        self.assertIn("currency_mismatch", decision.reason)

    def test_icon_rule_empty_allows_any_currency(self):
        """Test icon rule with empty list allows any currency."""
        decision = evaluate_slot(
            matched_icon_id="any_item",
            matched_icon_name="Any Item",
            currency="gem",
            price=100,
            purchasable=True,
            config=self.base_config,
            session_gems_spent=0,
            icon_rules={"any_item": []},
        )
        self.assertTrue(decision.buy)

    def test_general_rule_enabled(self):
        """Test general rule allows gold/resource."""
        decision = evaluate_slot(
            matched_icon_id=None,
            matched_icon_name=None,
            currency="gold",
            price=50000,
            purchasable=True,
            config=self.base_config,
            session_gems_spent=0,
        )
        self.assertTrue(decision.buy)
        self.assertIn("general_rule_match", decision.reason)

    def test_general_rule_rejects_gems(self):
        """Test general rule rejects gems by default."""
        decision = evaluate_slot(
            matched_icon_id=None,
            matched_icon_name=None,
            currency="gem",
            price=10,
            purchasable=True,
            config=self.base_config,
            session_gems_spent=0,
        )
        self.assertFalse(decision.buy)
        self.assertIn("currency_not_allowed", decision.reason)

    def test_general_rule_disabled(self):
        """Test disabling general rule."""
        config = self.base_config.copy()
        config["general_rule_enabled"] = False
        decision = evaluate_slot(
            matched_icon_id=None,
            matched_icon_name=None,
            currency="gold",
            price=50000,
            purchasable=True,
            config=config,
            session_gems_spent=0,
        )
        self.assertFalse(decision.buy)
        self.assertIn("general_rule_disabled", decision.reason)

    def test_gem_cap_per_session(self):
        """Test session gem limit."""
        decision = evaluate_slot(
            matched_icon_id=None,
            matched_icon_name=None,
            currency="gem",
            price=100,
            purchasable=True,
            config=self.base_config,
            session_gems_spent=150,
            icon_rules={},
        )
        self.assertFalse(decision.buy)
        self.assertIn("would_exceed_gem_cap", decision.reason)

    def test_gem_cap_allows_exact_limit(self):
        """Test gem purchase at exact session limit."""
        config = self.base_config.copy()
        config["general_allowed_currencies"].append("gem")  # Allow gems for this test
        decision = evaluate_slot(
            matched_icon_id=None,
            matched_icon_name=None,
            currency="gem",
            price=100,
            purchasable=True,
            config=config,
            session_gems_spent=100,
            icon_rules={},
        )
        self.assertTrue(decision.buy)

    def test_gem_cap_per_purchase(self):
        """Test per-purchase gem limit."""
        config = self.base_config.copy()
        config["max_gems_per_purchase"] = 50
        decision = evaluate_slot(
            matched_icon_id=None,
            matched_icon_name=None,
            currency="gem",
            price=75,
            purchasable=True,
            config=config,
            session_gems_spent=0,
            icon_rules={},
        )
        self.assertFalse(decision.buy)
        self.assertIn("per_purchase_limit", decision.reason)


if __name__ == "__main__":
    unittest.main()

"""SQLite purchases history store."""
import logging
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DB_FILE = Path("black_market/history.db")


class PurchaseRecord:
    """Dataclass-like for a purchase entry."""

    def __init__(
        self,
        ts: str,
        slot_index: int,
        item_name: str,
        currency: str,
        unit_price: float,
        quantity: str,
        total_spent: float,
        icon_id: Optional[str] = None,
        dry_run: int = 0,
        rule_reason: Optional[str] = None,
    ):
        self.ts = ts
        self.slot_index = slot_index
        self.icon_id = icon_id
        self.item_name = item_name
        self.currency = currency
        self.unit_price = unit_price
        self.quantity = quantity
        self.total_spent = total_spent
        self.dry_run = dry_run
        self.rule_reason = rule_reason

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ts": self.ts,
            "slot_index": self.slot_index,
            "icon_id": self.icon_id,
            "item_name": self.item_name,
            "currency": self.currency,
            "unit_price": self.unit_price,
            "quantity": self.quantity,
            "total_spent": self.total_spent,
            "dry_run": self.dry_run,
            "rule_reason": self.rule_reason,
        }


class HistoryStore:
    """Thread-safe SQLite purchases history."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_FILE
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self) -> None:
        """Initialize database schema if missing."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS purchases (
                        id            INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts            TEXT NOT NULL,
                        slot_index    INTEGER NOT NULL,
                        icon_id       TEXT,
                        item_name     TEXT NOT NULL,
                        currency      TEXT NOT NULL,
                        unit_price    REAL NOT NULL,
                        quantity      TEXT NOT NULL,
                        total_spent   REAL NOT NULL,
                        dry_run       INTEGER NOT NULL DEFAULT 0,
                        rule_reason   TEXT
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_purchases_ts ON purchases(ts)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_purchases_item ON purchases(item_name)"
                )
                conn.commit()
        logger.info(f"Initialized purchases database at {self.db_path}")

    def log_purchase(self, record: PurchaseRecord) -> None:
        """Log a single purchase."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO purchases
                    (ts, slot_index, icon_id, item_name, currency, unit_price, quantity, total_spent, dry_run, rule_reason)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.ts,
                        record.slot_index,
                        record.icon_id,
                        record.item_name,
                        record.currency,
                        record.unit_price,
                        record.quantity,
                        record.total_spent,
                        record.dry_run,
                        record.rule_reason,
                    ),
                )
                conn.commit()

    def get_all_purchases(
        self, include_dry_run: bool = False, limit: int = 100, offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Fetch recent purchases (newest first)."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                where = "" if include_dry_run else "WHERE dry_run = 0"
                rows = conn.execute(
                    f"""
                    SELECT * FROM purchases
                    {where}
                    ORDER BY ts DESC
                    LIMIT ? OFFSET ?
                    """,
                    (limit, offset),
                ).fetchall()
                return [dict(row) for row in rows]

    def totals_by_day(
        self, days: int = 30, include_dry_run: bool = False
    ) -> List[Dict[str, Any]]:
        """Aggregate purchases by date (last N days)."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                where_extra = "" if include_dry_run else "AND dry_run = 0"
                rows = conn.execute(
                    f"""
                    SELECT
                        DATE(ts) as day,
                        COUNT(*) as count,
                        SUM(total_spent) as total,
                        SUM(CASE WHEN currency = 'gold' THEN total_spent ELSE 0 END) as gold_spent,
                        SUM(CASE WHEN currency = 'gem' THEN total_spent ELSE 0 END) as gems_spent,
                        SUM(CASE WHEN currency LIKE 'resource:%' THEN total_spent ELSE 0 END) as resource_spent
                    FROM purchases
                    WHERE ts >= datetime('now', '-{days} days')
                    {where_extra}
                    GROUP BY DATE(ts)
                    ORDER BY day DESC
                    """,
                ).fetchall()
                return [dict(row) for row in rows]

    def totals_by_item(
        self, include_dry_run: bool = False
    ) -> List[Dict[str, Any]]:
        """Aggregate purchases by item name."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                where = "" if include_dry_run else "WHERE dry_run = 0"
                rows = conn.execute(
                    f"""
                    SELECT
                        item_name,
                        COUNT(*) as count,
                        SUM(total_spent) as total,
                        GROUP_CONCAT(DISTINCT currency) as currencies
                    FROM purchases
                    {where}
                    GROUP BY item_name
                    ORDER BY total DESC
                    """,
                ).fetchall()
                return [dict(row) for row in rows]

    def totals_by_currency(
        self, include_dry_run: bool = False
    ) -> List[Dict[str, Any]]:
        """Aggregate purchases by currency type."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                where = "" if include_dry_run else "WHERE dry_run = 0"
                rows = conn.execute(
                    f"""
                    SELECT
                        currency,
                        COUNT(*) as count,
                        SUM(total_spent) as total
                    FROM purchases
                    {where}
                    GROUP BY currency
                    ORDER BY total DESC
                    """,
                ).fetchall()
                return [dict(row) for row in rows]

    def clear_all(self) -> None:
        """Clear all purchase history (for testing)."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("DELETE FROM purchases")
                conn.commit()
        logger.warning("Cleared all purchase history")

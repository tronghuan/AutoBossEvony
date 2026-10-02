"""Runtime configuration store (settings.json) with thread-safe I/O."""
import json
import logging
import os
import threading
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS = {
    "general_rule_enabled": True,
    "general_allowed_currencies": ["gold", "gem", "resource"],
    "max_gems_per_purchase": 0,
    "max_gems_per_session": 100000,
    "poll_interval_seconds": 300,
    "dry_run": False,
}

SETTINGS_FILE = Path("settings.json")


class ConfigStore:
    """Thread-safe settings.json load/save."""

    def __init__(self, file_path: Optional[Path] = None):
        self.file_path = file_path or SETTINGS_FILE
        self._lock = threading.Lock()
        self._cache: Dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        """Load settings from disk, use defaults if missing."""
        with self._lock:
            if self.file_path.exists():
                try:
                    with open(self.file_path, "r") as f:
                        self._cache = json.load(f)
                    logger.info(f"Loaded settings from {self.file_path}")
                except Exception as e:
                    logger.error(f"Failed to load settings: {e}, using defaults")
                    self._cache = DEFAULT_SETTINGS.copy()
            else:
                self._cache = DEFAULT_SETTINGS.copy()
                self._save_unlocked()

    def _save_unlocked(self) -> None:
        """Save settings to disk (assumes lock is held)."""
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", dir=self.file_path.parent, delete=False, suffix=".json"
            ) as tmp:
                json.dump(self._cache, tmp, indent=2)
                tmp_path = tmp.name

            os.replace(tmp_path, self.file_path)
            logger.info(f"Saved settings to {self.file_path}")
        except Exception as e:
            logger.error(f"Failed to save settings: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        """Get a setting value."""
        with self._lock:
            return self._cache.get(key, default)

    def get_all(self) -> Dict[str, Any]:
        """Get all settings."""
        with self._lock:
            return self._cache.copy()

    def set(self, key: str, value: Any) -> None:
        """Set a single setting."""
        with self._lock:
            self._cache[key] = value
            self._save_unlocked()

    def update(self, **kwargs) -> None:
        """Update multiple settings (partial OK)."""
        with self._lock:
            self._cache.update(kwargs)
            self._save_unlocked()

    def reset_to_defaults(self) -> None:
        """Reset all settings to defaults."""
        with self._lock:
            self._cache = DEFAULT_SETTINGS.copy()
            self._save_unlocked()

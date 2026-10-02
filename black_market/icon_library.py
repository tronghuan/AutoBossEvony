"""Icon library management and matching."""
import json
import logging
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from black_market.bm_config import ICON_MATCH_CONFIDENCE

logger = logging.getLogger(__name__)

ICONS_DIR = Path("black_market/icons")
ICONS_INDEX_FILE = Path("black_market/icons.json")


class IconLibrary:
    """Manage user-captured icon templates and matching."""

    def __init__(self):
        self.icons_dir = ICONS_DIR
        self.icons_index_file = ICONS_INDEX_FILE
        self._lock = threading.Lock()
        self._cache: Dict[str, dict] = {}
        self._template_cache: Dict[str, np.ndarray] = {}
        self._index_mtime = None

        self.icons_dir.mkdir(parents=True, exist_ok=True)
        self._load_index()

    def _load_index(self) -> None:
        """Load icon index from JSON."""
        with self._lock:
            if self.icons_index_file.exists():
                try:
                    mtime = self.icons_index_file.stat().st_mtime
                    if self._index_mtime == mtime:
                        return  # No changes
                    self._index_mtime = mtime

                    with open(self.icons_index_file, "r") as f:
                        data = json.load(f)

                    self._cache = {icon["id"]: icon for icon in data.get("icons", [])}
                    self._template_cache.clear()  # Invalidate template cache
                    logger.info(f"Loaded {len(self._cache)} icons from library")
                except Exception as e:
                    logger.error(f"Failed to load icon index: {e}")
            else:
                self._cache = {}
                self._template_cache.clear()

    def _save_index(self) -> None:
        """Save icon index to JSON (assumes lock is held)."""
        try:
            data = {"icons": list(self._cache.values())}
            with open(self.icons_index_file, "w") as f:
                json.dump(data, f, indent=2)
            logger.info(f"Saved {len(self._cache)} icons to library")
        except Exception as e:
            logger.error(f"Failed to save icon index: {e}")

    def _load_template(self, icon_id: str) -> Optional[np.ndarray]:
        """Load template PNG for an icon (cached)."""
        if icon_id in self._template_cache:
            return self._template_cache[icon_id]

        icon_info = self._cache.get(icon_id)
        if not icon_info:
            return None

        template_path = Path(icon_info["template_file"])
        if not template_path.exists():
            logger.warning(f"Icon template not found: {template_path}")
            return None

        try:
            template = cv2.imread(str(template_path), cv2.IMREAD_COLOR)
            if template is None:
                logger.error(f"Failed to load template: {template_path}")
                return None
            self._template_cache[icon_id] = template
            return template
        except Exception as e:
            logger.error(f"Error loading template {icon_id}: {e}")
            return None

    def match_icon(self, crop_bgr: np.ndarray) -> Tuple[Optional[str], Optional[str], float]:
        """
        Match a crop against all library templates.

        Args:
            crop_bgr: BGR image crop of an icon

        Returns:
            (icon_id, icon_name, confidence) or (None, None, 0.0) if no match
        """
        self._load_index()  # Hot-reload in case index changed on disk

        with self._lock:
            best_id = None
            best_name = None
            best_conf = 0.0

            for icon_id, icon_info in self._cache.items():
                template = self._load_template(icon_id)
                if template is None:
                    continue

                # Resize crop to match template dimensions if needed
                if crop_bgr.shape != template.shape:
                    crop_resized = cv2.resize(crop_bgr, (template.shape[1], template.shape[0]))
                else:
                    crop_resized = crop_bgr

                # Template match
                result = cv2.matchTemplate(crop_resized, template, cv2.TM_CCOEFF_NORMED)
                min_val, max_conf, min_loc, max_loc = cv2.minMaxLoc(result)

                if max_conf > best_conf:
                    best_conf = max_conf
                    best_id = icon_id
                    best_name = icon_info.get("name", "Unknown")

            if best_conf >= ICON_MATCH_CONFIDENCE:
                logger.debug(f"Matched icon {best_name} (id={best_id}, conf={best_conf:.3f})")
                return best_id, best_name, best_conf
            else:
                return None, None, 0.0

    def add_icon(self, template_bgr: np.ndarray, name: str, allowed_currencies: List[str]) -> str:
        """
        Add a new icon to the library.

        Args:
            template_bgr: BGR image of the icon template
            name: Display name for the icon
            allowed_currencies: List of allowed currencies ([] = any)

        Returns:
            icon_id (slug based on name)
        """
        import uuid
        from datetime import datetime

        with self._lock:
            icon_id = uuid.uuid4().hex[:12]  # Short UUID
            timestamp = datetime.utcnow().isoformat() + "Z"

            # Save template image
            template_path = self.icons_dir / f"{icon_id}.png"
            if not cv2.imwrite(str(template_path), template_bgr):
                logger.error(f"Failed to save template image: {template_path}")
                return None

            # Add to index
            icon_info = {
                "id": icon_id,
                "name": name,
                "template_file": str(template_path),
                "allowed_currencies": allowed_currencies,
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            self._cache[icon_id] = icon_info
            self._template_cache[icon_id] = template_bgr  # Cache the template
            self._save_index()

            logger.info(f"Added icon '{name}' (id={icon_id})")
            return icon_id

    def update_icon(
        self,
        icon_id: str,
        name: Optional[str] = None,
        allowed_currencies: Optional[List[str]] = None,
        template_bgr: Optional[np.ndarray] = None,
    ) -> bool:
        """Update an existing icon."""
        from datetime import datetime

        with self._lock:
            if icon_id not in self._cache:
                logger.error(f"Icon not found: {icon_id}")
                return False

            icon_info = self._cache[icon_id]
            if name is not None:
                icon_info["name"] = name
            if allowed_currencies is not None:
                icon_info["allowed_currencies"] = allowed_currencies
            if template_bgr is not None:
                template_path = Path(icon_info["template_file"])
                if not cv2.imwrite(str(template_path), template_bgr):
                    logger.error(f"Failed to update template: {template_path}")
                    return False
                self._template_cache[icon_id] = template_bgr

            icon_info["updated_at"] = datetime.utcnow().isoformat() + "Z"
            self._save_index()
            logger.info(f"Updated icon: {icon_id}")
            return True

    def delete_icon(self, icon_id: str) -> bool:
        """Delete an icon from the library."""
        with self._lock:
            if icon_id not in self._cache:
                logger.error(f"Icon not found: {icon_id}")
                return False

            icon_info = self._cache.pop(icon_id)
            template_path = Path(icon_info.get("template_file", ""))
            if template_path.exists():
                try:
                    template_path.unlink()
                except Exception as e:
                    logger.warning(f"Failed to delete template file: {e}")

            self._template_cache.pop(icon_id, None)
            self._save_index()
            logger.info(f"Deleted icon: {icon_id}")
            return True

    def list_icons(self) -> List[dict]:
        """List all icons in the library."""
        self._load_index()
        with self._lock:
            return list(self._cache.values())

    def get_icon_rule(self, icon_id: str) -> Optional[List[str]]:
        """Get allowed currencies for an icon (None = no rule, allow any)."""
        with self._lock:
            icon_info = self._cache.get(icon_id)
            if icon_info:
                return icon_info.get("allowed_currencies", [])
        return None

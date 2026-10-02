"""FastAPI server for Black Market auto-buy control panel."""
import base64
import logging
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import cv2
import numpy as np
from pydantic import BaseModel

from black_market.config_store import ConfigStore
from black_market.history_store import HistoryStore
from black_market.icon_library import IconLibrary
from black_market.runner import Runner
from black_market.capture import crop_slots

# Setup logging (single call, shared with all modules)
log_file = Path(__file__).parent / "black_market.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding="utf-8"),
        logging.StreamHandler(),
    ]
)
logger = logging.getLogger(__name__)
logger.info(f"Logs saved to: {log_file}")

# FastAPI app
app = FastAPI(title="Black Market Auto-Buy", version="1.0")

# Global singleton runner instance
_runner: Optional[Runner] = None


def get_runner() -> Runner:
    """Get or create the singleton runner."""
    global _runner
    if _runner is None:
        _runner = Runner()
    return _runner


# ============================================================================
# Pydantic models for request/response
# ============================================================================

class StatusResponse(BaseModel):
    running: bool
    dry_run: bool
    last_scan_ts: Optional[str]
    session_gems_spent: float
    recent_log: List[str]
    last_scan_slots: List[Dict]


class SettingsRequest(BaseModel):
    general_rule_enabled: Optional[bool] = None
    general_allowed_currencies: Optional[List[str]] = None
    max_gems_per_purchase: Optional[int] = None
    max_gems_per_session: Optional[int] = None
    poll_interval_seconds: Optional[int] = None
    dry_run: Optional[bool] = None


class IconRequest(BaseModel):
    crop_base64: str  # Base64-encoded PNG crop
    name: str
    allowed_currencies: List[str] = []


class IconUpdateRequest(BaseModel):
    name: Optional[str] = None
    allowed_currencies: Optional[List[str]] = None
    crop_base64: Optional[str] = None


class OkResponse(BaseModel):
    ok: bool


# ============================================================================
# REST Endpoints
# ============================================================================

@app.get("/api/status", response_model=StatusResponse)
async def get_status():
    """Get current runner status."""
    runner = get_runner()
    status = runner.get_status()
    return StatusResponse(**status)


@app.post("/api/start", response_model=OkResponse)
async def start_runner():
    """Start the background runner loop."""
    runner = get_runner()
    ok = runner.start()
    return OkResponse(ok=ok)


@app.post("/api/stop", response_model=OkResponse)
async def stop_runner():
    """Stop the background runner loop."""
    runner = get_runner()
    ok = runner.stop()
    return OkResponse(ok=ok)


@app.get("/api/settings")
async def get_settings():
    """Get all runtime settings."""
    config_store = ConfigStore()
    return config_store.get_all()


@app.put("/api/settings", response_model=Dict)
async def update_settings(req: SettingsRequest):
    """Update runtime settings (partial OK)."""
    config_store = ConfigStore()

    updates = {}
    if req.general_rule_enabled is not None:
        updates["general_rule_enabled"] = req.general_rule_enabled
    if req.general_allowed_currencies is not None:
        updates["general_allowed_currencies"] = req.general_allowed_currencies
    if req.max_gems_per_purchase is not None:
        updates["max_gems_per_purchase"] = max(0, req.max_gems_per_purchase)
    if req.max_gems_per_session is not None:
        updates["max_gems_per_session"] = max(0, req.max_gems_per_session)
    if req.poll_interval_seconds is not None:
        # Enforce minimum 30s to avoid hammering Gemini
        updates["poll_interval_seconds"] = max(30, req.poll_interval_seconds)
    if req.dry_run is not None:
        updates["dry_run"] = req.dry_run

    if updates:
        config_store.update(**updates)

    return config_store.get_all()


@app.get("/api/icons")
async def list_icons():
    """List all icons in library."""
    library = IconLibrary()
    icons = library.list_icons()
    # Don't return full PNG data, just metadata
    return {
        "icons": [
            {
                "id": icon["id"],
                "name": icon["name"],
                "allowed_currencies": icon.get("allowed_currencies", []),
                "created_at": icon.get("created_at"),
            }
            for icon in icons
        ]
    }


@app.post("/api/icons/capture")
async def capture_and_preview():
    """Capture live market panel and return slot crops for preview."""
    from black_market.capture import capture_market_panel, crop_slots

    try:
        panel_img = capture_market_panel()
        if panel_img is None:
            raise HTTPException(status_code=400, detail="Failed to capture market panel")

        slots = crop_slots(panel_img)
        if not slots:
            raise HTTPException(status_code=400, detail="Failed to crop slots")

        library = IconLibrary()
        result_slots = []

        for slot_idx, slot_data in slots:
            icon_crop = slot_data["icon_crop"]

            # Encode icon crop to base64
            ok, buf = cv2.imencode(".png", icon_crop)
            if not ok:
                logger.warning(f"Failed to encode slot {slot_idx} icon")
                continue
            icon_b64 = base64.b64encode(buf.tobytes()).decode("utf-8")

            # Try to match against library
            icon_id, icon_name, conf = library.match_icon(icon_crop)

            result_slots.append({
                "index": slot_idx,
                "icon_crop_base64": icon_b64,
                "matched_icon_id": icon_id,
                "matched_name": icon_name,
                "confidence": conf,
            })

        return {"slots": result_slots}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error capturing/previewing: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/icons", response_model=Dict)
async def add_icon(req: IconRequest):
    """Add a new icon to the library."""
    try:
        # Decode base64 PNG
        img_data = base64.b64decode(req.crop_base64)
        nparr = np.frombuffer(img_data, np.uint8)
        img_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img_bgr is None:
            raise HTTPException(status_code=400, detail="Invalid image data")

        library = IconLibrary()
        icon_id = library.add_icon(img_bgr, req.name, req.allowed_currencies)

        if not icon_id:
            raise HTTPException(status_code=500, detail="Failed to save icon")

        return {
            "id": icon_id,
            "name": req.name,
            "created_at": datetime.utcnow().isoformat() + "Z",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error adding icon: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/icons/{icon_id}", response_model=Dict)
async def update_icon(icon_id: str, req: IconUpdateRequest):
    """Update an existing icon."""
    try:
        library = IconLibrary()

        template_bgr = None
        if req.crop_base64:
            img_data = base64.b64decode(req.crop_base64)
            nparr = np.frombuffer(img_data, np.uint8)
            template_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if template_bgr is None:
                raise HTTPException(status_code=400, detail="Invalid image data")

        ok = library.update_icon(
            icon_id,
            name=req.name,
            allowed_currencies=req.allowed_currencies,
            template_bgr=template_bgr,
        )

        if not ok:
            raise HTTPException(status_code=404, detail="Icon not found")

        icons = [i for i in library.list_icons() if i["id"] == icon_id]
        if icons:
            icon = icons[0]
            return {
                "id": icon["id"],
                "name": icon["name"],
                "allowed_currencies": icon.get("allowed_currencies", []),
                "updated_at": icon.get("updated_at"),
            }

        return {"ok": True}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating icon: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/icons/{icon_id}", response_model=OkResponse)
async def delete_icon(icon_id: str):
    """Delete an icon from the library."""
    try:
        library = IconLibrary()
        ok = library.delete_icon(icon_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Icon not found")
        return OkResponse(ok=True)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting icon: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/history")
async def get_history(
    group_by: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    include_dry_run: bool = False,
    limit: int = 100,
    offset: int = 0,
):
    """Get purchase history with optional aggregation."""
    history_store = HistoryStore()

    try:
        if group_by == "day":
            days = 30  # Last 30 days
            totals = history_store.totals_by_day(days=days, include_dry_run=include_dry_run)
            return {"group_by": "day", "totals": totals}

        elif group_by == "item":
            totals = history_store.totals_by_item(include_dry_run=include_dry_run)
            return {"group_by": "item", "totals": totals}

        elif group_by == "currency":
            totals = history_store.totals_by_currency(include_dry_run=include_dry_run)
            return {"group_by": "currency", "totals": totals}

        else:
            # Return raw purchases (newest first)
            purchases = history_store.get_all_purchases(
                include_dry_run=include_dry_run,
                limit=limit,
                offset=offset,
            )
            return {"rows": purchases}

    except Exception as e:
        logger.error(f"Error fetching history: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Static file serving
# ============================================================================

@app.get("/")
async def root():
    """Serve index.html."""
    static_dir = Path("static")
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(index_file, media_type="text/html")
    return {"message": "Black Market Auto-Buy API running. Open /static/index.html in browser."}


# Mount static directory
static_dir = Path("static")
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


# ============================================================================
# Startup/Shutdown
# ============================================================================

@app.on_event("startup")
async def startup_event():
    """Initialize on startup."""
    logger.info("Black Market Auto-Buy server starting...")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    runner = get_runner()
    if runner.running:
        runner.stop()
    logger.info("Black Market Auto-Buy server shutting down.")


if __name__ == "__main__":
    import uvicorn

    logger.info("Starting Black Market Auto-Buy web server on http://localhost:8000")
    uvicorn.run(
        "server:app",
        host="127.0.0.1",
        port=8000,
        reload=True,  # Auto-reload on file changes (config.py, etc)
        log_level="info",
    )

# Black Market Auto-Buy — User Guide

## Overview

The Black Market Auto-Buy feature automates purchasing items from Evony's Black Market based on user-defined rules. It:
- Captures live market screenshots
- Matches icons against a user-curated library (using OpenCV, fast & free)
- Reads prices via Gemini Vision API (handles dynamic currencies/prices)
- Evaluates rules (per-item + general rule) with gem spending caps
- Logs all purchases to SQLite history
- Provides a local web control panel (http://localhost:8000)

## Quick Start

### 1. Install Dependencies

```bash
cd D:\Game\AutoBossEvony
uv sync
```

### 2. Set Up Gemini API Key

Create or edit `.env` file in the repo root:

```
GEMINI_API_KEY=your-gemini-api-key-here
```

Get your API key from [Google AI Studio](https://aistudio.google.com/apikey).

### 3. Start the Web Server

```bash
uv run python server.py
```

Open http://localhost:8000 in your browser.

### 4. Calibrate Market Panel Region

**You must do this once before any scans work.**

1. In the web UI, go to **Icon Library** tab
2. Click **Capture Market Now**
   - If the crop preview is empty or off, the panel region is miscalibrated

3. **Calibrate using `capture_helper.py`:**
   ```bash
   uv run python capture_helper.py
   ```
   This tool helps you find pixel coordinates:
   - Move your mouse over the top-left corner of the Black Market panel → note X, Y
   - Move to the bottom-right corner → note X, Y
   - Calculate WIDTH = right_X - left_X, HEIGHT = right_Y - left_Y
   - Edit `black_market/bm_config.py`:
     ```python
     BLACK_MARKET_PANEL = (left_X, left_Y, width, height)
     ```

4. Also calibrate the 6 slot sub-regions in `bm_config.py`:
   - Each slot has an icon region (top part) and price region (bottom)
   - Use `capture_helper.py` to find coordinates relative to the panel top-left
   - Update `SLOT_REGIONS` dictionary

After calibration, test by clicking **Capture Market Now** again — you should see 6 slot crops.

## Building Your Icon Library

1. **Capture market panel** (Icon Library tab → Capture Market Now)
2. **For each unmatched (new) icon:**
   - Enter a recognizable name (e.g., "Speedup 8h", "Troop Revive")
   - Check which currency type this icon can be bought with:
     - **Gold**: checked if you want to auto-buy this item when priced in gold
     - **Gems**: checked if you allow gem purchases (use with caution!)
     - **Resources**: checked for resource-priced items
   - Click **Save Icon**

3. **The library persists** — next time you run, these icons are remembered
4. **Icons are matched via template matching** — if a slot's icon visually matches a saved template (>75% confidence), your rules for that icon apply

## Understanding Rules

### Icon-Specific Rules (Priority: High)

If an icon matches your library:
- **Currencies specified** (e.g., `["gold"]`): Buy ONLY if slot shows that currency
  - Example: "Speedup 8h" rule is `["gold"]` → buys if price is gold, skips if gems
- **No currencies specified** (e.g., `[]`): Buy regardless of currency (even gems!)

### General Rule (Priority: Low, Fallback)

Applied to unmatched icons or if icon rule allows purchase:
- **Enabled**: Buy items if currency is in "Allowed Currencies"
- **Disabled**: Don't buy unmatched items

**Default General Rule:**
- Allowed currencies: gold, resources (NOT gems)

### Gem Spending Caps (Priority: Highest, Always Enforced)

Hard limits that override all rules:
- **Max Gems Per Purchase**: Reject any single item >X gems (0 = disable)
- **Max Gems Per Session**: Total gems spent this session capped at X (applies to full runner session)

**Example:** If session cap is 200 gems and you already spent 150:
- Next gem item for 100 gems → rejected (150 + 100 > 200)
- Next gem item for 50 gems → allowed (150 + 50 ≤ 200)

## Running Scans

### Dashboard Tab

1. **Start / Stop buttons**: Toggle the background runner loop
2. **Status panel**: Shows running state, dry-run mode, gems spent, last scan time
3. **Recent log**: Live logs of captures, matches, rule evaluations, purchases

### Dry-Run Mode (Recommended for Testing)

In **Settings** tab, check **"Dry Run Mode"** to:
- Capture and evaluate rules normally
- Log purchases to history **AS IF** you bought them
- **Do NOT actually click to purchase**

This lets you validate your icon library and rules before enabling real purchases.

## Settings

### Purchase Rules

- **Enable General Rule**: Checkbox to toggle fallback rule for unmatched items
- **Allowed Currencies**: Select gold/gems/resources for general rule

### Gem Limits

- **Max Per Purchase**: Skip individual items exceeding this gem cost (0 = no limit per item)
- **Max Per Session**: Hard cap on total gems spent this session

### Runner Settings

- **Poll Interval**: Seconds between market scans (default 300 = 5 min; minimum 30 seconds to avoid API hammering)
- **Dry Run Mode**: Toggle simulation without actual purchases

## History

View all purchases across multiple dimensions:

- **By Day**: Date, count, totals per currency type
- **By Item**: Item name, count, total spent
- **By Currency**: Currency type (gold/gem/resource), count, total
- **Raw**: Full purchase log with timestamps

## Phase 4: Real Purchasing (Not Yet Enabled)

Phase 4 requires:
1. **User must provide**: Cropped screenshot of the purchase confirmation popup's "Confirm" button
   - Save to `templates/BuyConfirm.png`
   - Use this command to take a crop: `uv run python capture_helper.py`

2. **Once template is ready**: Edit runner.py to actually call `buy_slot()` (currently stubbed with placeholder coordinates)

3. **Conservative approach**:
   - Start with `dry_run=True` to validate purchases
   - Set `max_gems_per_session=0` to disable gems entirely
   - Run with 1-2 known-gold items
   - Observe logs and in-game balance
   - Gradually expand

## Troubleshooting

### "Confirm popup did not appear"
- Black Market panel coordinates are wrong (recalibrate `bm_config.py`)
- Purchase button region coordinates are off (adjust `SLOT_REGIONS`)
- Popup already auto-confirmed (game latency)

### Icons not matching
- Confidence threshold too high (lower `ICON_MATCH_CONFIDENCE` in `bm_config.py`)
- Icon template crop is different from live icon (re-capture and re-save)
- Check icon matching logs for confidence scores

### Gemini Vision API errors
- Invalid `GEMINI_API_KEY` in `.env`
- API quota exceeded
- Network timeout (increase `price_reader.py` timeout if needed)

### Web UI not responding
- Server crashed; check console for errors
- Port 8000 already in use; change in `server.py`
- JavaScript console errors in browser (F12 → Console tab)

## Files & Structure

```
D:\Game\AutoBossEvony\
├── black_market/
│   ├── bm_config.py          ← Calibrate regions here
│   ├── capture.py            ← Screenshot capture
│   ├── icon_library.py       ← Icon matching
│   ├── price_reader.py       ← Gemini Vision
│   ├── rules.py              ← Rule evaluation
│   ├── runner.py             ← Main loop
│   ├── buyer.py              ← Click execution (Phase 4)
│   ├── config_store.py       ← Settings persistence
│   ├── history_store.py      ← Purchase log
│   ├── icons/                ← User-captured icon templates
│   ├── icons.json            ← Icon library index
│   └── history.db            ← SQLite purchase log
├── server.py                 ← FastAPI web server
├── static/
│   ├── index.html            ← Control panel HTML
│   ├── app.js                ← Frontend logic
│   └── style.css             ← Styling
├── templates/
│   └── BuyConfirm.png        ← (Phase 4) Confirm button template
├── .env                      ← Gemini API key (keep secret!)
└── capture_helper.py         ← Interactive calibration tool
```

## API Endpoints (for Developers)

- `GET /api/status` — Runner status, logs, gems spent
- `POST /api/start` / `POST /api/stop` — Control runner
- `GET/PUT /api/settings` — Settings CRUD
- `GET /api/icons` — List icons
- `POST /api/icons/capture` — Capture + preview
- `POST /api/icons` — Add icon
- `PUT /api/icons/{id}` — Edit icon
- `DELETE /api/icons/{id}` — Delete icon
- `GET /api/history` — Query history (group_by: day/item/currency)

All endpoints return JSON. See `server.py` for details.

## Advanced: Running Without Web UI

For headless operation or scripting:

```python
from black_market.runner import Runner

runner = Runner()
runner.start()
time.sleep(600)  # Run for 10 minutes
runner.stop()
```

See `runner.py` for the `Runner` class API.

## Notes

- **Dry-run by default**: Start with dry-run enabled to test rules before real purchases
- **Icon matching is local**: No API calls, instant and free (unlike price reading)
- **Price reading is dynamic**: Gemini re-reads prices each scan to catch changes
- **Session state**: Gems spent & recent logs reset when runner restarts
- **History is persistent**: All purchases logged to SQLite, survives restarts

## Support

Check logs in the Dashboard tab for detailed error messages. If stuck, verify:
1. `.env` has valid `GEMINI_API_KEY`
2. `bm_config.py` regions are calibrated
3. `templates/BuyConfirm.png` exists (if running real purchases in Phase 4)

# Black Market Auto-Buy Feature — Implementation Plan

## Context

The existing `AutoBossEvony` codebase is a Windows automation tool for the Evony game that automatically hunts bosses using screenshot-based template matching, Gemini Vision API for dynamic text reading, and pyautogui/pywin32 for game window interaction.

**Goal**: extend this with a new **Black Market Auto-Buy** feature — a local web UI control panel that allows the user to:
- Capture and label item icons from the Black Market grid (6-slot 2×3 layout)
- Define rules for auto-buying: general rule (buy any gold/resource items) + per-icon rules (with override currency constraints)
- Run a background loop that captures the market, matches icons, reads prices via Gemini Vision, evaluates rules, and auto-clicks purchases
- Log all purchases to persistent history and view totals by day/item/currency type
- Control the loop via web UI (Start/Stop, dry-run mode, config tuning live)

**Motivation**: User has confirmed they want to auto-buy Black Market items with a web UI, not via command-line config alone. Icon matching should be local (OpenCV template match, user-curated), not Gemini-based, for speed/cost/control. The feature reuses existing patterns from the bot (window targeting, Gemini Vision calls, click automation, template matching).

---

## High-Level Approach

1. **Icon Library (user-curated)**
   - User triggers "Capture Market Panel" → backend crops the 6 fixed slot regions
   - UI shows each slot crop; user labels new/unmatched icons with a name and allowed-currency rule(s)
   - Icons stored as PNG files on disk + JSON index (hot-reloads, no restart needed)
   - Icon matching via OpenCV `cv2.matchTemplate` (same as existing bot), not Gemini

2. **Price Reading (Gemini Vision)**
   - Each scan, send the full market panel screenshot to Gemini with a strict JSON-format prompt
   - Gemini returns: per-slot currency type (gold/gem/resource:wood/etc.), numeric price, purchasable flag
   - Parse with `json.loads`, regex fallback, retry once on failure

3. **Rule Evaluation (pure function)**
   - Per slot: compare matched icon (if any) against icon rules → if rule specifies currency, enforce it; if no match, apply general rule
   - Hard cap: never spend gems beyond `max_gems_per_session` (overrides all rules)
   - Return Buy/Skip decision + reason for logging

4. **Purchase Loop**
   - Background thread runs: capture → crop → match icons → read prices (Gemini) → evaluate rules → buy/log
   - Respects dry-run flag (logs intent, doesn't click)
   - Polls at user-configured interval (e.g. minutes, since natural refresh is ~2h)
   - Detects & respects purchase confirmation popup (template match + click Confirm)
   - Logs every action to SQLite with full detail (timestamp, icon, currency, price, spent, reason)

5. **Web UI (local, single-user)**
   - Dashboard: Start/Stop, status, recent log, session stats
   - Icon Library: capture button, label new icons, edit existing ones
   - Settings: general rule on/off, allowed currencies, gem limits, poll interval, dry-run toggle
   - History: totals by day/item/currency, raw purchase table

---

## Architecture & File Structure

### New Backend Modules (under `black_market/` package)

| File | Responsibility |
|------|-----------------|
| `__init__.py` | Package marker. |
| `bm_config.py` | Calibrated pixel regions (Black Market panel, 6 slot sub-regions per `bm_config.SLOT_REGIONS`); confidence thresholds; path to `templates/BuyConfirm.png`. Analogous to `config.py`'s `CENTER_REGION`/`MARCH_TIME_REGION`. **Requires calibration via `capture_helper.py` before live testing.** |
| `capture.py` | `capture_market_panel()` → screenshot via `image_processor.take_screenshot()`. `crop_slots(panel_img)` → 6 tuples of `(slot_index, icon_crop_bgr, price_crop_bgr)`. Uses fixed grid from `bm_config.SLOT_REGIONS`. |
| `icon_library.py` | CRUD on disk: JSON index + PNG template files. `match_icon(crop_bgr)` → `(icon_id \| None, name, confidence)` by looping `cv2.matchTemplate` against each library template. Hot-reloads index on file mtime change. Thread-safe file I/O via lock. |
| `price_reader.py` | `read_slot_prices(panel_img)` → calls Gemini Vision once per full panel (single REST call, structured JSON prompt, robust parsing). Returns list of 6 `SlotReading` objects: `{currency, price, purchasable}` per slot, or `None` on error. Handles parse failures gracefully. |
| `rules.py` | Pure functions. `evaluate_slot(icon_match, currency, price, purchasable, config, session_gems_spent)` → `Decision(buy: bool, reason: str)`. Implements icon-override-vs-general-rule precedence, hard gem cap check. No I/O, unit-testable. |
| `buyer.py` | `buy_slot(slot_index, price_crop_coords, window, dry_run=False)` → clicks price badge via shared click helper, waits, template-matches `BuyConfirm.png`, clicks Confirm, verifies closure. Returns success/failure. Dry-run branch logs intent without clicking. |
| `history_store.py` | SQLite (stdlib `sqlite3`). `init_db()`, `log_purchase(...)`, `totals_by_day()`, `totals_by_item()`, `totals_by_currency()`. Filters by `dry_run=0` by default. Thread-safe via lock. |
| `config_store.py` | JSON load/save for `settings.json` (general_rule_enabled, allowed_currencies, gem limits, poll_interval, dry_run flag). Thread-safe via lock. Atomic writes (temp-then-rename). |
| `runner.py` | `Runner` class: background thread loop. Start/stop/get_status. One iteration: capture → crop → match icons → read prices → evaluate rules → buy/log (respecting dry-run) → sleep(poll_interval). Stop flag checked at loop top & during sleep (incremental sleep for responsiveness). Maintains ring buffer of recent log lines. |

### Server & Frontend

| File | Responsibility |
|------|-----------------|
| `server.py` (repo root) | FastAPI + Uvicorn app. Owns `logging.basicConfig()` (single call, shared with existing code). Holds module-level `Runner` singleton. Defines 10 REST endpoints (see API spec below). Serves `static/` directory. Loaded/run via `uv run python server.py` or entry point. |
| `static/index.html` | Single-page vanilla JS panel: four tabs (Dashboard, Icon Library, Settings, History). Polls `/api/status` every ~2s while running. Icon Library tab includes a "Capture Now" button. |
| `static/app.js` | Frontend logic: tab navigation, form handling, API calls, status polling, render functions for icon crops/history table. |
| `static/style.css` | Styling for the control panel. Responsive, light/dark-mode aware. |

### Data Files

| Path | Purpose |
|------|---------|
| `.env` | Already exists; holds `GEMINI_API_KEY`. No changes needed (server.py reuses it via `python-dotenv`). |
| `settings.json` | Runtime config: general_rule_enabled, allowed_currencies, gem limits, poll_interval, dry_run. Created on first server start if missing. |
| `black_market/icons.json` | Icon library index: id, name, template filename, allowed_currencies per icon. Auto-created, hot-reloaded by `icon_library.py`. |
| `black_market/icons/` | Directory holding user-captured icon PNG templates (one per library entry). |
| `black_market/history.db` | SQLite purchases log. Auto-created by `history_store.py` on first write. |
| `templates/BuyConfirm.png` | **User must provide**: a cropped screenshot of the purchase confirmation popup's Confirm button region. Needed for real (non-dry-run) purchasing. This is a **blocking dependency** for Phase 4. |

### Dependency Changes

Add to `pyproject.toml`:
```toml
fastapi>=0.100.0
uvicorn[standard]>=0.24.0
```

Add to `.gitignore`:
```
*.db
black_market/icons/
```

---

## Database & Config Schemas

### SQLite (`black_market/history.db`)

```sql
CREATE TABLE purchases (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,         -- ISO8601 UTC timestamp
    slot_index    INTEGER NOT NULL,      -- 0-5
    icon_id       TEXT,                  -- nullable: NULL = matched no icon (general rule)
    item_name     TEXT NOT NULL,         -- icon name or "unknown"
    currency      TEXT NOT NULL,         -- 'gold' | 'gem' | 'resource:wood' | 'resource:food' | etc.
    unit_price    REAL NOT NULL,
    quantity      TEXT NOT NULL,         -- displayed string ("5M", "1", etc.)
    total_spent   REAL NOT NULL,         -- unit_price * parsed quantity
    dry_run       INTEGER NOT NULL DEFAULT 0,  -- 1 = simulated
    rule_reason   TEXT                   -- "icon_rule:IconName" | "general_rule:gold"
);
CREATE INDEX idx_purchases_ts ON purchases(ts);
CREATE INDEX idx_purchases_item ON purchases(item_name);
```

### `settings.json`

```json
{
  "general_rule_enabled": true,
  "general_allowed_currencies": ["gold", "resource"],
  "max_gems_per_purchase": 0,
  "max_gems_per_session": 200,
  "poll_interval_seconds": 300,
  "dry_run": true
}
```

### `black_market/icons.json`

```json
{
  "icons": [
    {
      "id": "icon-uuid-or-slug",
      "name": "Speedup 8h",
      "template_file": "icons/speedup_8h.png",
      "allowed_currencies": ["gold"],
      "created_at": "2026-10-02T12:00:00Z",
      "updated_at": "2026-10-02T12:00:00Z"
    }
  ]
}
```

---

## REST API Endpoints

All endpoints return JSON. Base path: `/api`.

| Method | Path | Request | Response | Purpose |
|--------|------|---------|----------|---------|
| GET | `/status` | — | `{running, dry_run, last_scan_ts, session_gems_spent, recent_log: [log lines], last_scan_slots: [...]}` | Live status: is runner active, current session spend, recent logs. |
| POST | `/start` | — | `{ok: true \| false}` | Start the background runner loop. |
| POST | `/stop` | — | `{ok: true \| false}` | Stop the background runner loop. |
| GET | `/settings` | — | `{general_rule_enabled, allowed_currencies, max_gems_per_session, poll_interval_seconds, dry_run}` | Fetch current settings. |
| PUT | `/settings` | `{general_rule_enabled?, allowed_currencies?, max_gems_per_session?, poll_interval_seconds?, dry_run?}` | Updated settings object. | Update settings (partial OK). |
| GET | `/icons` | — | `{icons: [id, name, allowed_currencies, ...]}` | List all icons in library. |
| POST | `/icons/capture` | — | `{slots: [{index, icon_crop_base64, price_crop_base64, matched_icon_id, matched_name, confidence}]}` | Trigger live screenshot, crop 6 slots, match each, return crops + match results. UI uses this to show "new icon" cards. |
| POST | `/icons` | `{crop_base64, name, allowed_currencies: []}` | `{id, created_at}` | Save new icon to library (decode crop, save PNG, add to index). |
| PUT | `/icons/{id}` | `{name?, allowed_currencies?, crop_base64?}` | Updated icon object. | Edit icon (name, rules, or template image). |
| DELETE | `/icons/{id}` | — | `{ok: true}` | Remove icon from library + delete PNG file. |
| GET | `/history` | `?group_by=day\|item\|currency&from=YYYY-MM-DD&to=YYYY-MM-DD&include_dry_run=false` | `{totals: [...], rows: [...]}` | Aggregate purchase history. |

---

## Implementation Phases

### Phase 1: Backend Core (no Web UI, no Live Game)
**Goal**: validate rule logic and storage layer with synthetic data.

- [ ] `black_market/config_store.py` (settings.json load/save)
- [ ] `black_market/rules.py` (rule evaluation, unit-testable)
- [ ] `black_market/history_store.py` (SQLite schema + CRUD)
- [ ] Unit tests for rules + history queries
- [ ] Synthetic test data to validate schema

**Verification**: Run unit tests, manually inspect `history.db` and `settings.json` content.

### Phase 2: Capture & Recognition (Real Game, no Buying)
**Goal**: validate screenshot capture, icon matching, and price reading end-to-end with dry-run.

- [ ] `black_market/bm_config.py` (stub regions)
- [ ] `black_market/capture.py` (crop slots from screenshot)
- [ ] `black_market/icon_library.py` (match icons via cv2.matchTemplate)
- [ ] `black_market/price_reader.py` (Gemini Vision call for prices)
- [ ] `black_market/runner.py` (loop core, hard-coded `dry_run=True`)
- [ ] Calibrate `bm_config.py` slot regions using existing `capture_helper.py`
- [ ] Manual calibration of icon library: capture market, label first 2-3 icons, test matching

**Verification**: Run bot with dry-run; confirm in recent logs that icons are matched, prices are read, rules are evaluated, and "purchases" are logged but not actually clicked.

### Phase 3: Web UI
**Goal**: expose the Phase 1/2 backend via web interface.

- [ ] `server.py` (FastAPI + logging setup)
- [ ] `static/index.html`, `app.js`, `style.css` (control panel)
- [ ] 10 REST endpoints (GET/POST/PUT/DELETE on status, settings, icons, history)
- [ ] Integration test: UI Start → backend runner starts, UI Settings change → backend config updates, UI capture → backend screenshots

**Verification**: Open `http://localhost:8000` in browser, confirm Start/Stop buttons work, Icon Library capture shows live crops, Settings changes are persisted, History queries return data.

### Phase 4: Real Purchasing
**Goal**: enable actual game interaction with confirmation popup detection.

- [ ] **User captures** `templates/BuyConfirm.png` (cropped Confirm button region from a live purchase popup)
- [ ] `black_market/buyer.py` (click price badge, detect Confirm popup, click it, verify)
- [ ] Integration with `runner.py`: replace hardcoded `dry_run=True` with config-driven `dry_run` flag
- [ ] Conservative live test: set `max_gems_per_session=0` (gems permanently disabled), run with 1-2 known-gold items, observe log + in-game balance
- [ ] Gradually expand: add more icons, increase poll interval to real value, enable gems with a small session cap

**Verification**: Manual play: run bot on live market, observe purchases in game match logged history, in-game balance decreases as expected.

---

## Key Design Decisions

1. **Icon matching is local (OpenCV), not Gemini**: Speed, cost, user control. User builds/edits the library live via the web UI without restarting.

2. **Price reading is Gemini (not OpenCV OCR)**: Dynamic text + multi-currency ambiguity make vision-LLM more reliable than hand-tuned OCR.

3. **One Gemini call per full panel, not per slot**: Reduces API calls, latency, and cost.

4. **Purchase loop does one buy per iteration, then re-scans next cycle**: Simpler than trying to atomically buy multiple slots; safe given ~2h natural refresh means poll intervals are minutes-scale.

5. **No session persistence**: Runner state (recent logs, session gems spent) is in-memory; survives `Runner` restarts but not server restarts. History is persistent in SQLite. Settings are persistent in JSON. This is appropriate for a single-user local tool.

6. **Thread-safe I/O via locks, not async**: `Runner` is a simple `threading.Thread`; file I/O guarded by `threading.Lock`. FastAPI handles concurrent HTTP requests gracefully; Lock contention is negligible at single-user scale.

7. **Dry-run is a persistent setting, not just a test mode**: User can toggle it live in the UI to observe behavior before switching to real purchases.

---

## Known Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| Confirm popup template (`BuyConfirm.png`) doesn't exist until live testing | Structured `buyer.py` so dry-run and icon/price pipeline are fully testable without it. Block Phase 4 explicitly on this dependency. |
| Window resize / DPI scaling breaks fixed-grid slot coordinates | On `Runner` start, template-match a fixed anchor (e.g., Black Market panel title) at expected location; if not found within loose confidence, pause loop and surface error in `/api/status` rather than silently click wrong coords. Full DPI-independence (percentage-based regions) is deferred to v2. |
| Gemini rate-limit / cost / parse failures | On HTTP error or parse failure, skip iteration (log + sleep) rather than crash. Enforce minimum `poll_interval_seconds >= 30` in API validation so misconfiguration can't hammer the API. |
| Thread-safety of config/icon-library files edited live via web UI while runner reads them | Each file guarded by `threading.Lock`; runner re-reads from disk at loop top (not cached across iterations). Writes via temp-then-rename for atomicity. |
| Double-buying same slot if state changes mid-iteration | After each successful buy, either re-screenshot+re-crop (skip Gemini call) before next slot, or process one buy per iteration and re-scan fully next cycle. Recommend the latter for v1 (simpler, safe, adequate given minute-scale poll intervals). |
| Purchasable-vs-sold-out detection ambiguity | Cross-check: if Gemini says "purchasable" yet Confirm popup doesn't appear after click (timeout), treat as sold-out/misread, log, skip rather than retry. |
| Incorrect Gemini model name in existing code | Current codebase uses `"gemini-3.6-flash"` which does not exist. Correct to `"gemini-2.5-flash"` or `"gemini-flash-latest"` in new `price_reader.py`. Note as a pre-existing bug for future cleanup of `locate_boss.py` / `march_time_reader.py`. |
| Currency sub-type ambiguity (resource:wood vs generic "resource") | Gemini prompt should return specific resource type. Rules match on coarse bucket (any resource), history logs fine-grained type. Confirm scope with user. |

---

## Critical Existing Code to Reuse

- **`image_processor.py`**: `take_screenshot()`, `find_image_on_screen()` (for Confirm button matching)
- **`window_locator.py`**: `get_active_window_rect()`, `click_window()` (for game window targeting)
- **`evony_bot.py`**: `_click_at()` pattern (dual-layer pyautogui + PostMessage click); extract or reuse as template
- **`march_time_reader.py`**: `_read_with_gemini()` pattern (REST Gemini call + parse + fallback) — reference for `price_reader.py`
- **`locate_boss.py`**: Gemini prompt with strict format (e.g. `BOSS=(X,Y)`) + regex parse — reference for `price_reader.py`
- **`config.py`**: calibration pattern (regions, thresholds)
- **`capture_helper.py`**: interactive region calibration tool — use as-is for `bm_config.py` tuning

---

## Verification Strategy (Phase 3/4)

1. **Unit tests** (Phase 1): `test_rules.py`, `test_history_store.py` with synthetic data.
2. **Integration (Phase 2)**: Manual test with dry-run: observe console logs, check `history.db` + JSON files, confirm icon matching and price reading are correct.
3. **Web UI (Phase 3)**: Manual browser test: Start/Stop, Icon Library capture, Settings persistence, History queries.
4. **Live (Phase 4)**: Conservative real purchase test with `max_gems_per_session=0`, one known-gold icon, observe in-game + log alignment.

---

## Next Steps

1. **User approval of this plan** (any changes/clarifications?)
2. Phase 1 implementation (backend core + tests)
3. Phase 2 implementation (capture + recognition + calibration)
4. Phase 3 implementation (web UI)
5. Phase 4 implementation + live testing (user provides `BuyConfirm.png`)

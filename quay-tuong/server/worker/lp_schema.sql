-- Bảng sự kiện thống kê của LordPilot (cùng D1 với Quay Tướng). Chạy 1 lần:
--   npx wrangler d1 execute quaytuong --remote --file=lp_schema.sql
CREATE TABLE IF NOT EXISTS lp_events (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  day         TEXT NOT NULL,        -- YYYY-MM-DD (UTC) theo thời điểm sự kiện
  ts          REAL NOT NULL,        -- unix time (giây) của sự kiện
  received    REAL NOT NULL,        -- unix time server nhận
  install_id  TEXT NOT NULL,        -- mã máy ngẫu nhiên (không định danh người)
  session     TEXT,
  type        TEXT NOT NULL,
  app_version TEXT,
  country     TEXT,                 -- mã quốc gia do Cloudflare suy ra (KHÔNG lưu IP)
  data        TEXT                  -- JSON
);
CREATE INDEX IF NOT EXISTS idx_lp_day ON lp_events(day);
CREATE INDEX IF NOT EXISTS idx_lp_ts_type ON lp_events(ts, type);
CREATE INDEX IF NOT EXISTS idx_lp_install_ts ON lp_events(install_id, ts);

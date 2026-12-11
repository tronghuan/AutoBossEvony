-- Bảng sự kiện thống kê (Cloudflare D1). Chạy 1 lần:
--   npx wrangler d1 execute quaytuong --remote --file=schema.sql
CREATE TABLE IF NOT EXISTS events (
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
CREATE INDEX IF NOT EXISTS idx_events_day ON events(day);
CREATE INDEX IF NOT EXISTS idx_events_day_type ON events(day, type);
CREATE INDEX IF NOT EXISTS idx_events_install ON events(install_id);

/**
 * Cloudflare Worker - Quay Tướng
 *
 *   GET  /v1/config              -> trả file cấu hình đã ký (lấy từ CONFIG_URL, cache 5 phút) - dự phòng cho app
 *   POST /v1/events              -> nhận thống kê ẩn danh từ app, lưu vào D1 (KHÔNG lưu IP)
 *   GET  /v1/health              -> kiểm tra Worker sống
 *   GET  /dashboard              -> trang xem thống kê (đăng nhập bằng ADMIN_TOKEN)
 *   GET  /v1/admin/stats?days=30 (Authorization: Bearer ADMIN_TOKEN) -> số liệu cho dashboard (giờ VN)
 *   POST /v1/admin/aggregate?day=YYYY-MM-DD   (Authorization: Bearer ADMIN_TOKEN) -> tổng hợp bằng tay
 *   /lordpilot, /v1/lp/*, /v1/admin/lp/*      -> thống kê app LordPilot (xem lordpilot.js, bảng lp_events)
 *   cron hằng ngày               -> tổng hợp ngày hôm trước, đẩy lên repo GitHub riêng tư (GITHUB_REPO)
 */

import DASHBOARD from "./dashboard.html";
import { lpCleanup, lpRoute } from "./lordpilot.js";

const MAX_EVENTS = 500;
const VN = 7 * 3600;          // giờ Việt Nam = UTC+7
const MAX_EVENT_BYTES = 16 * 1024;
const MAX_BODY_BYTES = 2 * 1024 * 1024;
const CHUNK_BYTES = 800 * 1024;
const RAW_LIMIT = 50000;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    try {
      if (url.pathname === "/v1/health") return json({ ok: true });
      if (url.pathname === "/v1/config" && request.method === "GET") return await getConfig(env);
      if (url.pathname === "/v1/events" && request.method === "POST") return await postEvents(request, env);
      if (url.pathname === "/dashboard" || url.pathname === "/dashboard/") {
        return new Response(DASHBOARD, {
          headers: {
            "content-type": "text/html; charset=utf-8", "cache-control": "no-store",
            "x-frame-options": "DENY", "referrer-policy": "no-referrer",
            "content-security-policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
          },
        });
      }
      if (url.pathname === "/v1/admin/stats" && request.method === "GET") {
        if (!isAdmin(request, env)) return json({ error: "unauthorized" }, 401);
        const days = [1, 7, 30, 90].includes(Number(url.searchParams.get("days"))) ? Number(url.searchParams.get("days")) : 30;
        return json(await dashboardStats(env, days));
      }
      if (url.pathname === "/v1/admin/aggregate" && request.method === "POST") {
        if (!isAdmin(request, env)) return json({ error: "unauthorized" }, 401);
        const day = url.searchParams.get("day") || yesterday();
        return json(await aggregate(env, day));
      }
      const lp = await lpRoute(request, env, url, { json, isAdmin });
      if (lp) return lp;
      return json({ error: "not found" }, 404);
    } catch (e) {
      return json({ error: String(e && e.message || e) }, 500);
    }
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(aggregate(env, yesterday()));
  },
};

// ---------------------------------------------------------------- tiện ích
function isAdmin(request, env) {
  const got = request.headers.get("Authorization") || "";
  const want = `Bearer ${env.ADMIN_TOKEN || ""}`;
  if (!env.ADMIN_TOKEN || got.length !== want.length) return false;
  let diff = 0;
  for (let i = 0; i < want.length; i++) diff |= got.charCodeAt(i) ^ want.charCodeAt(i);
  return diff === 0;
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*" },
  });
}

function yesterday() {
  return new Date(Date.now() - 86400000).toISOString().slice(0, 10);
}

function dayOf(ts) {
  return new Date(ts * 1000).toISOString().slice(0, 10);
}

function b64utf8(str) {
  const bytes = new TextEncoder().encode(str);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

// ---------------------------------------------------------------- cấu hình
async function getConfig(env) {
  if (!env.CONFIG_URL) return json({ error: "CONFIG_URL not set" }, 404);
  const r = await fetch(env.CONFIG_URL, { cf: { cacheTtl: 300, cacheEverything: true } });
  if (!r.ok) return json({ error: `upstream ${r.status}` }, 502);
  return new Response(await r.text(), {
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "public, max-age=300" },
  });
}

// ---------------------------------------------------------------- nhận sự kiện
async function postEvents(request, env) {
  const len = Number(request.headers.get("content-length") || 0);
  if (len > MAX_BODY_BYTES) return json({ error: "too large" }, 413);
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ error: "bad json" }, 400);
  }
  const id = String(body.install_id || "");
  if (!/^[0-9a-f]{32}$/.test(id)) return json({ error: "bad install_id" }, 400);
  const version = String(body.app_version || "").slice(0, 20);
  const events = Array.isArray(body.events) ? body.events.slice(0, MAX_EVENTS) : [];
  const now = Date.now() / 1000;
  const country = (request.cf && request.cf.country) || "";

  const rows = [];
  for (const ev of events) {
    if (!ev || typeof ev.type !== "string" || !/^[a-z_]{1,40}$/.test(ev.type)) continue;
    let ts = Number(ev.t);
    if (!isFinite(ts) || ts < now - 30 * 86400 || ts > now + 86400) ts = now;
    const data = JSON.stringify(ev.data && typeof ev.data === "object" ? ev.data : {});
    if (data.length > MAX_EVENT_BYTES) continue;
    rows.push({ day: dayOf(ts), ts, received: now, install_id: id, session: String(ev.session || "").slice(0, 32),
                type: ev.type, app_version: version, country, data });
  }

  // chèn theo khối: 1 câu lệnh / khối (json_each) để không vượt giới hạn số truy vấn của D1
  const sql = `INSERT INTO events (day, ts, received, install_id, session, type, app_version, country, data)
    SELECT json_extract(value,'$.day'), json_extract(value,'$.ts'), json_extract(value,'$.received'),
           json_extract(value,'$.install_id'), json_extract(value,'$.session'), json_extract(value,'$.type'),
           json_extract(value,'$.app_version'), json_extract(value,'$.country'), json_extract(value,'$.data')
    FROM json_each(?)`;
  let chunk = [], size = 0;
  const stmts = [];
  for (const row of rows) {
    const s = JSON.stringify(row);
    if (size + s.length > CHUNK_BYTES && chunk.length) {
      stmts.push(env.DB.prepare(sql).bind(JSON.stringify(chunk)));
      chunk = []; size = 0;
    }
    chunk.push(row); size += s.length;
  }
  if (chunk.length) stmts.push(env.DB.prepare(sql).bind(JSON.stringify(chunk)));
  if (stmts.length) await env.DB.batch(stmts);
  return json({ ok: true, stored: rows.length });
}

// ---------------------------------------------------------------- tổng hợp
async function all(env, sql, ...args) {
  return (await env.DB.prepare(sql).bind(...args).all()).results;
}

async function one(env, sql, ...args) {
  return (await env.DB.prepare(sql).bind(...args).first()) || {};
}

function toObj(rows, k = "k", v = "n") {
  const o = {};
  for (const r of rows) o[r[k] ?? "(none)"] = r[v];
  return o;
}

async function summarize(env, day) {
  const d = day;
  const t = (type) => `day = ? AND type = '${type}'`;
  const s = {};
  s.day = d;
  s.generated_at = new Date().toISOString();
  s.active_installs = (await one(env, "SELECT COUNT(DISTINCT install_id) n FROM events WHERE day = ?", d)).n || 0;
  s.new_installs = (await one(env,
    "SELECT COUNT(*) n FROM (SELECT install_id, MIN(day) first FROM events GROUP BY install_id) WHERE first = ?", d)).n || 0;
  s.active_7d = (await one(env,
    "SELECT COUNT(DISTINCT install_id) n FROM events WHERE day BETWEEN date(?, '-6 day') AND ?", d, d)).n || 0;
  s.active_30d = (await one(env,
    "SELECT COUNT(DISTINCT install_id) n FROM events WHERE day BETWEEN date(?, '-29 day') AND ?", d, d)).n || 0;
  s.sessions = (await one(env, "SELECT COUNT(DISTINCT session) n FROM events WHERE day = ?", d)).n || 0;
  s.events_by_type = toObj(await all(env, "SELECT type k, COUNT(*) n FROM events WHERE day = ? GROUP BY type", d));
  s.versions = toObj(await all(env,
    "SELECT app_version k, COUNT(DISTINCT install_id) n FROM events WHERE day = ? GROUP BY app_version ORDER BY n DESC", d));
  s.countries = toObj(await all(env,
    "SELECT country k, COUNT(DISTINCT install_id) n FROM events WHERE day = ? GROUP BY country ORDER BY n DESC", d));

  // thiết bị (từ app_open)
  s.windows = toObj(await all(env, `SELECT json_extract(data,'$.os_release') || ' build ' || json_extract(data,'$.os_build') k,
    COUNT(DISTINCT install_id) n FROM events WHERE ${t("app_open")} GROUP BY k ORDER BY n DESC`, d));
  s.monitors = toObj(await all(env, `SELECT json_extract(m.value,'$.w') || 'x' || json_extract(m.value,'$.h') || ' @' ||
    json_extract(m.value,'$.scale') || '%' k, COUNT(DISTINCT e.install_id) n
    FROM events e, json_each(e.data, '$.monitors') m WHERE e.day = ? AND e.type = 'app_open' GROUP BY k ORDER BY n DESC`, d));
  s.ram_gb = toObj(await all(env, `SELECT json_extract(data,'$.ram_gb') k, COUNT(DISTINCT install_id) n
    FROM events WHERE ${t("app_open")} GROUP BY k ORDER BY k`, d));
  s.language = toObj(await all(env, `SELECT json_extract(data,'$.lang') k, COUNT(DISTINCT install_id) n
    FROM events WHERE ${t("app_open")} GROUP BY k`, d));
  s.timezone_offset_min = toObj(await all(env, `SELECT json_extract(data,'$.tz_offset_min') k, COUNT(DISTINCT install_id) n
    FROM events WHERE ${t("app_open")} GROUP BY k`, d));

  // thời gian dùng
  const usage = await one(env, `SELECT COUNT(*) closes, SUM(json_extract(data,'$.duration_s')) total,
    AVG(json_extract(data,'$.duration_s')) avg FROM events WHERE ${t("app_close")}`, d);
  s.app_usage = { app_closes: usage.closes || 0, total_minutes: Math.round((usage.total || 0) / 60),
                  avg_minutes_per_session: Math.round((usage.avg || 0) / 6) / 10 };
  s.opens_by_hour_utc = toObj(await all(env, `SELECT CAST(strftime('%H', ts, 'unixepoch') AS INTEGER) k, COUNT(*) n
    FROM events WHERE ${t("app_open")} GROUP BY k ORDER BY k`, d));
  s.runs_by_hour_utc = toObj(await all(env, `SELECT CAST(strftime('%H', ts, 'unixepoch') AS INTEGER) k, COUNT(*) n
    FROM events WHERE ${t("run_start")} GROUP BY k ORDER BY k`, d));

  // các lượt chạy bot
  const runs = await one(env, `SELECT COUNT(*) runs, COUNT(DISTINCT install_id) users,
    SUM(json_extract(data,'$.duration_s')) dur, SUM(json_extract(data,'$.refreshes')) refreshes,
    SUM(json_extract(data,'$.gems')) gems, SUM(json_extract(data,'$.skipped')) skipped,
    AVG(NULLIF(json_extract(data,'$.per'), 0)) per FROM events WHERE ${t("run_end")}`, d);
  s.runs = { runs: runs.runs || 0, users: runs.users || 0, run_minutes: Math.round((runs.dur || 0) / 60),
             refreshes: runs.refreshes || 0, gems: runs.gems || 0, historic_skipped: runs.skipped || 0,
             avg_sec_per_refresh: Math.round((runs.per || 0) * 100) / 100 };
  s.stop_reasons = toObj(await all(env, `SELECT json_extract(data,'$.reason') k, COUNT(*) n
    FROM events WHERE ${t("run_end")} GROUP BY k ORDER BY n DESC`, d));
  s.game_scale = toObj(await all(env, `SELECT ROUND(json_extract(data,'$.scale'), 1) k, COUNT(*) n
    FROM events WHERE ${t("run_end")} GROUP BY k ORDER BY k`, d));
  s.game_window = toObj(await all(env, `SELECT json_extract(data,'$.window[0]') || 'x' || json_extract(data,'$.window[1]') k,
    COUNT(*) n FROM events WHERE ${t("run_end")} GROUP BY k ORDER BY n DESC LIMIT 30`, d));
  s.target_generals = toObj(await all(env, `SELECT json_extract(g.value,'$.name') k, COUNT(DISTINCT e.install_id) n
    FROM events e, json_each(e.data, '$.targets') g WHERE e.day = ? AND e.type = 'run_start' GROUP BY k ORDER BY n DESC`, d));
  s.recruited = toObj(await all(env, `SELECT json_extract(data,'$.name') k, COUNT(*) n
    FROM events WHERE ${t("recruited")} GROUP BY k ORDER BY n DESC`, d));
  s.historic_seen_top = toObj(await all(env, `SELECT json_extract(data,'$.name') k, COUNT(*) n
    FROM events WHERE ${t("historic")} GROUP BY k ORDER BY n DESC LIMIT 60`, d));
  s.settings_auto_buy = toObj(await all(env, `SELECT json_extract(data,'$.auto_buy') k, COUNT(*) n
    FROM events WHERE ${t("run_start")} GROUP BY k`, d));
  s.settings_telegram = toObj(await all(env, `SELECT json_extract(data,'$.telegram') k, COUNT(DISTINCT install_id) n
    FROM events WHERE ${t("run_start")} GROUP BY k`, d));

  // tính năng, quảng cáo, popup, donate
  s.features = toObj(await all(env, `SELECT json_extract(data,'$.name') k, COUNT(*) n
    FROM events WHERE ${t("feature")} GROUP BY k ORDER BY n DESC`, d));
  s.ads = toObj(await all(env, `SELECT type || ':' || json_extract(data,'$.ad') k, COUNT(*) n
    FROM events WHERE day = ? AND type IN ('ad_view','ad_click') GROUP BY k ORDER BY k`, d));
  s.popups = toObj(await all(env, `SELECT type || ':' || json_extract(data,'$.popup') k, COUNT(*) n
    FROM events WHERE day = ? AND type IN ('popup_view','popup_click') GROUP BY k ORDER BY k`, d));
  s.donate = toObj(await all(env, `SELECT type || ':' || json_extract(data,'$.kind') k, COUNT(*) n
    FROM events WHERE day = ? AND type IN ('donate_copy','donate_click') GROUP BY k ORDER BY k`, d));
  s.consent = toObj(await all(env, `SELECT json_extract(data,'$.value') k, COUNT(*) n
    FROM events WHERE ${t("consent")} GROUP BY k`, d));
  return s;
}

async function history(env, day) {
  return await all(env, `SELECT day,
      COUNT(DISTINCT install_id) active,
      COUNT(DISTINCT session) sessions,
      SUM(type = 'run_start') runs,
      SUM(CASE WHEN type = 'run_end' THEN json_extract(data,'$.refreshes') ELSE 0 END) refreshes,
      SUM(type = 'recruited') recruited
    FROM events WHERE day BETWEEN date(?, '-29 day') AND ? GROUP BY day ORDER BY day DESC`, day, day);
}

function readme(s, hist) {
  const top = (o, n = 10) => Object.entries(o).slice(0, n).map(([k, v]) => `${k} (${v})`).join(", ") || "—";
  const rows = hist.map((h) => `| ${h.day} | ${h.active} | ${h.sessions} | ${h.runs} | ${h.refreshes} | ${h.recruited} |`);
  return `# Thống kê Quay Tướng

Cập nhật: ${s.generated_at} — ngày gần nhất: **${s.day}**

| Chỉ số (${s.day}) | Giá trị |
|---|---|
| Người dùng hoạt động (ngày / 7 ngày / 30 ngày) | ${s.active_installs} / ${s.active_7d} / ${s.active_30d} |
| Người dùng mới | ${s.new_installs} |
| Phiên mở app | ${s.sessions} |
| Thời gian dùng TB / phiên | ${s.app_usage.avg_minutes_per_session} phút |
| Lượt chạy bot | ${s.runs.runs} (${s.runs.users} người, ${s.runs.run_minutes} phút) |
| Làm mới / gem | ${s.runs.refreshes} / ${s.runs.gems} |
| Tướng đã tuyển | ${top(s.recruited)} |
| Tướng được săn | ${top(s.target_generals)} |
| Phiên bản | ${top(s.versions)} |
| Màn hình | ${top(s.monitors, 6)} |
| Lý do dừng | ${top(s.stop_reasons, 6)} |
| Quốc gia | ${top(s.countries, 6)} |

## 30 ngày gần nhất

| Ngày | Hoạt động | Phiên | Lượt chạy | Làm mới | Tuyển được |
|---|---|---|---|---|---|
${rows.join("\n")}

Chi tiết từng ngày: \`daily/YYYY-MM-DD.json\` · Sự kiện thô (ẩn danh): \`raw/YYYY-MM-DD.jsonl\`
`;
}

async function ghPut(env, path, content, message) {
  const api = `https://api.github.com/repos/${env.GITHUB_REPO}/contents/${path}`;
  const headers = {
    Authorization: `Bearer ${env.GITHUB_TOKEN}`, "User-Agent": "quaytuong-worker",
    Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
  };
  const branch = env.GITHUB_BRANCH || "main";
  let sha;
  const cur = await fetch(`${api}?ref=${branch}`, { headers });
  if (cur.ok) sha = (await cur.json()).sha;
  const r = await fetch(api, {
    method: "PUT", headers,
    body: JSON.stringify({ message, content: b64utf8(content), branch, ...(sha ? { sha } : {}) }),
  });
  if (!r.ok) throw new Error(`GitHub ${path}: ${r.status} ${await r.text()}`);
}

async function aggregate(env, day) {
  const s = await summarize(env, day);
  const hist = await history(env, day);
  const raw = await all(env, `SELECT ts, install_id, session, type, app_version, country, data FROM events
    WHERE day = ? ORDER BY ts LIMIT ${RAW_LIMIT}`, day);
  const rawText = raw.map((r) => JSON.stringify({ ...r, data: JSON.parse(r.data || "{}") })).join("\n");

  const out = { day, events: raw.length, pushed: false };
  if (env.GITHUB_TOKEN && env.GITHUB_REPO) {
    await ghPut(env, `daily/${day}.json`, JSON.stringify(s, null, 2), `stats ${day}`);
    if (raw.length) await ghPut(env, `raw/${day}.jsonl`, rawText, `raw events ${day}`);
    await ghPut(env, "README.md", readme(s, hist), `README ${day}`);
    out.pushed = true;
  }
  const keep = Number(env.RETENTION_DAYS || 180);
  await env.DB.prepare("DELETE FROM events WHERE day < date(?, ?)").bind(day, `-${keep} day`).run();
  await lpCleanup(env, day);
  out.summary = s;
  return out;
}

// ---------------------------------------------------------------- dashboard (số liệu tức thời, theo giờ VN)
function vnDayStart(nowSec, daysBack) {
  return Math.floor((nowSec + VN) / 86400) * 86400 - daysBack * 86400 - VN;
}

async function dashboardStats(env, days) {
  const now = Date.now() / 1000;
  const since = vnDayStart(now, days - 1);
  const d1 = vnDayStart(now, 0), d7 = vnDayStart(now, 6), d30 = vnDayStart(now, 29);
  const vday = `date(ts + ${VN}, 'unixepoch')`;
  const q = (sql, ...args) => env.DB.prepare(sql).bind(...args);
  const top = (expr, type, distinct = false, limit = 15) =>
    q(`SELECT ${expr} k, ${distinct ? "COUNT(DISTINCT install_id)" : "COUNT(*)"} n FROM events
       WHERE ts >= ? AND type = '${type}' AND ${expr} IS NOT NULL GROUP BY k ORDER BY n DESC LIMIT ${limit}`, since);

  const stmts = {
    kpi: q(`SELECT
        COUNT(DISTINCT CASE WHEN ts >= ?1 THEN install_id END) active_today,
        COUNT(DISTINCT CASE WHEN ts >= ?2 THEN install_id END) active_7d,
        COUNT(DISTINCT CASE WHEN ts >= ?3 THEN install_id END) active_30d,
        COUNT(DISTINCT CASE WHEN ts >= ?4 THEN install_id END) active_period,
        COUNT(DISTINCT CASE WHEN ts >= ?4 THEN session END) sessions,
        SUM(ts >= ?4 AND type = 'run_start') runs,
        SUM(ts >= ?4 AND type = 'recruited') recruited,
        SUM(ts >= ?4 AND type = 'historic') historic,
        SUM(CASE WHEN ts >= ?4 AND type = 'run_end' THEN json_extract(data,'$.refreshes') END) refreshes,
        SUM(CASE WHEN ts >= ?4 AND type = 'run_end' THEN json_extract(data,'$.gems') END) gems,
        SUM(CASE WHEN ts >= ?4 AND type = 'run_end' THEN json_extract(data,'$.duration_s') END) run_s,
        SUM(CASE WHEN ts >= ?4 AND type = 'app_close' THEN json_extract(data,'$.duration_s') END) use_s,
        SUM(ts >= ?4 AND type = 'app_close') closes,
        COUNT(DISTINCT install_id) installs_all,
        MAX(ts) last_event
      FROM events`, d1, d7, d30, since),
    firsts: q(`SELECT date(first + ${VN}, 'unixepoch') d, COUNT(*) n FROM
        (SELECT install_id, MIN(ts) first FROM events GROUP BY install_id) WHERE first >= ? GROUP BY d`, since),
    newToday: q(`SELECT COUNT(*) n FROM (SELECT install_id, MIN(ts) first FROM events GROUP BY install_id) WHERE first >= ?`, d1),
    daily: q(`SELECT ${vday} d, COUNT(DISTINCT install_id) active, COUNT(DISTINCT session) sessions,
        SUM(type = 'run_start') runs, SUM(type = 'recruited') recruited
        FROM events WHERE ts >= ? GROUP BY d ORDER BY d`, since),
    hours: q(`SELECT CAST(strftime('%H', ts + ${VN}, 'unixepoch') AS INTEGER) h, COUNT(*) n
        FROM events WHERE ts >= ? AND type IN ('app_open', 'run_start') GROUP BY h`, since),
    recruited: top("json_extract(data,'$.name')", "recruited"),
    historic: top("json_extract(data,'$.name')", "historic"),
    targets: q(`SELECT json_extract(g.value,'$.name') k, COUNT(DISTINCT e.install_id) n
        FROM events e, json_each(e.data, '$.targets') g WHERE e.ts >= ? AND e.type = 'run_start'
        GROUP BY k ORDER BY n DESC LIMIT 15`, since),
    stops: top("json_extract(data,'$.reason')", "run_end"),
    monitors: q(`SELECT json_extract(m.value,'$.w') || '×' || json_extract(m.value,'$.h') || ' · ' ||
        json_extract(m.value,'$.scale') || '%' k, COUNT(DISTINCT e.install_id) n
        FROM events e, json_each(e.data, '$.monitors') m WHERE e.ts >= ? AND e.type = 'app_open'
        GROUP BY k ORDER BY n DESC LIMIT 12`, since),
    scale: top("CAST(ROUND(json_extract(data,'$.scale') * 100) AS INTEGER) || '%'", "run_end"),
    windows: top("'Windows ' || json_extract(data,'$.os_release') || ' (' || json_extract(data,'$.os_build') || ')'", "app_open", true),
    versions: q(`SELECT app_version k, COUNT(DISTINCT install_id) n FROM events WHERE ts >= ? GROUP BY k ORDER BY n DESC LIMIT 10`, since),
    countries: q(`SELECT country k, COUNT(DISTINCT install_id) n FROM events WHERE ts >= ? GROUP BY k ORDER BY n DESC LIMIT 12`, since),
    language: top("json_extract(data,'$.lang')", "app_open", true),
    updates: q(`SELECT type k, COUNT(*) n FROM events WHERE ts >= ? AND type IN
        ('update_click','update_start','update_ok','update_failed','update_manual') GROUP BY k`, since),
    updFail: top("json_extract(data,'$.reason')", "update_failed"),
    engage: q(`SELECT type || '|' || COALESCE(json_extract(data,'$.popup'), json_extract(data,'$.ad'),
        json_extract(data,'$.kind'), json_extract(data,'$.name'), '') k, COUNT(*) n FROM events WHERE ts >= ? AND type IN
        ('popup_view','popup_click','ad_view','ad_click','donate_copy','donate_click','feature') GROUP BY k ORDER BY n DESC`, since),
    consent: top("CASE json_extract(data,'$.value') WHEN 1 THEN 'yes' ELSE 'no' END", "consent"),
    recent: q(`SELECT ts, type, app_version v, country c, substr(install_id, 1, 6) who, data FROM events
        ORDER BY ts DESC LIMIT 40`),
  };
  const keys = Object.keys(stmts);
  const res = await env.DB.batch(keys.map((k) => stmts[k]));
  const r = {};
  keys.forEach((k, i) => (r[k] = res[i].results));
  const list = (rows) => rows.map((x) => [x.k ?? "(không rõ)", x.n]);
  const k = r.kpi[0] || {};
  return {
    generated: now, days, since, tz: "UTC+7",
    kpi: {
      active_today: k.active_today || 0, active_7d: k.active_7d || 0, active_30d: k.active_30d || 0,
      active_period: k.active_period || 0, new_today: (r.newToday[0] || {}).n || 0,
      new_period: r.firsts.reduce((a, x) => a + x.n, 0), installs_all: k.installs_all || 0,
      sessions: k.sessions || 0, runs: k.runs || 0, recruited: k.recruited || 0, historic: k.historic || 0,
      refreshes: k.refreshes || 0, gems: k.gems || 0, run_minutes: Math.round((k.run_s || 0) / 60),
      avg_use_minutes: k.closes ? Math.round((k.use_s || 0) / k.closes / 6) / 10 : 0, last_event: k.last_event || null,
    },
    daily: r.daily, new_by_day: r.firsts, hours: r.hours,
    recruited: list(r.recruited), historic: list(r.historic), targets: list(r.targets), stops: list(r.stops),
    monitors: list(r.monitors), scale: list(r.scale), windows: list(r.windows), versions: list(r.versions),
    countries: list(r.countries), language: list(r.language), updates: Object.fromEntries(list(r.updates)),
    update_fail: list(r.updFail), engage: list(r.engage), consent: Object.fromEntries(list(r.consent)),
    recent: r.recent.map((x) => ({ ...x, data: JSON.parse(x.data || "{}") })),
  };
}

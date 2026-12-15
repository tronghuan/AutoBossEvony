/**
 * LordPilot - thống kê ẩn danh (dùng chung Worker / D1 / ADMIN_TOKEN với Quay Tướng, bảng riêng lp_events)
 *
 *   POST /v1/lp/events                         -> nhận sự kiện từ app LordPilot
 *   GET  /lordpilot                            -> trang thống kê (đăng nhập bằng ADMIN_TOKEN, chung với /dashboard)
 *   GET  /v1/admin/lp/stats?days=30            -> số liệu tổng (giờ VN)
 *   GET  /v1/admin/lp/users?days=30            -> bảng người dùng (mỗi máy 1 dòng)
 *   GET  /v1/admin/lp/user?id=<mã máy>         -> chi tiết 1 máy (mã đủ 32 ký tự hoặc >= 6 ký tự đầu)
 * Bảng: lp_schema.sql (chạy 1 lần).
 */

import PAGE from "./lordpilot.html";

const VN = 7 * 3600;
const MAX_EVENTS = 500;
const MAX_EVENT_BYTES = 16 * 1024;
const MAX_BODY_BYTES = 2 * 1024 * 1024;
const CHUNK_BYTES = 800 * 1024;

export async function lpRoute(request, env, url, { json, isAdmin }) {
  const p = url.pathname;
  if (p === "/v1/lp/events" && request.method === "POST") return await postEvents(request, env, json);
  if (p === "/lordpilot" || p === "/lordpilot/") {
    return new Response(PAGE, {
      headers: {
        "content-type": "text/html; charset=utf-8", "cache-control": "no-store",
        "x-frame-options": "DENY", "referrer-policy": "no-referrer",
        "content-security-policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
      },
    });
  }
  if (!p.startsWith("/v1/admin/lp/")) return null;
  if (!isAdmin(request, env)) return json({ error: "unauthorized" }, 401);
  const days = [1, 7, 30, 90, 180].includes(Number(url.searchParams.get("days"))) ? Number(url.searchParams.get("days")) : 30;
  if (p === "/v1/admin/lp/stats") return json(await stats(env, days));
  if (p === "/v1/admin/lp/users") return json(await users(env, days));
  if (p === "/v1/admin/lp/user") {
    const id = String(url.searchParams.get("id") || "").toLowerCase();
    if (!/^[0-9a-f]{6,32}$/.test(id)) return json({ error: "bad id" }, 400);
    return json(await user(env, id));
  }
  return json({ error: "not found" }, 404);
}

/** Xoá sự kiện cũ (gọi từ cron tổng hợp hằng ngày của Quay Tướng). */
export async function lpCleanup(env, day) {
  const keep = Number(env.RETENTION_DAYS || 180);
  await env.DB.prepare("DELETE FROM lp_events WHERE day < date(?, ?)").bind(day, `-${keep} day`).run();
}

// ---------------------------------------------------------------- nhận sự kiện
async function postEvents(request, env, json) {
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
    rows.push({ day: new Date(ts * 1000).toISOString().slice(0, 10), ts, received: now, install_id: id,
                session: String(ev.session || "").slice(0, 32), type: ev.type, app_version: version, country, data });
  }
  const sql = `INSERT INTO lp_events (day, ts, received, install_id, session, type, app_version, country, data)
    SELECT json_extract(value,'$.day'), json_extract(value,'$.ts'), json_extract(value,'$.received'),
           json_extract(value,'$.install_id'), json_extract(value,'$.session'), json_extract(value,'$.type'),
           json_extract(value,'$.app_version'), json_extract(value,'$.country'), json_extract(value,'$.data')
    FROM json_each(?)`;
  const stmts = [];
  let chunk = [], size = 0;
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

// ---------------------------------------------------------------- tiện ích
function vnDayStart(nowSec, daysBack) {
  return Math.floor((nowSec + VN) / 86400) * 86400 - daysBack * 86400 - VN;
}

async function batch(env, stmts) {
  const keys = Object.keys(stmts);
  const res = await env.DB.batch(keys.map((k) => stmts[k]));
  const r = {};
  keys.forEach((k, i) => (r[k] = res[i].results));
  return r;
}

const list = (rows) => rows.map((x) => [x.k ?? "(không rõ)", x.n]);
const parse = (rows) => rows.map((x) => ({ ...x, data: JSON.parse(x.data || "{}") }));

// ---------------------------------------------------------------- tổng quan
async function stats(env, days) {
  const now = Date.now() / 1000;
  const since = vnDayStart(now, days - 1);
  const d1 = vnDayStart(now, 0), d7 = vnDayStart(now, 6), d30 = vnDayStart(now, 29);
  const vday = `date(ts + ${VN}, 'unixepoch')`;
  const q = (sql, ...args) => env.DB.prepare(sql).bind(...args);
  const top = (expr, type, distinct = false, limit = 15) =>
    q(`SELECT ${expr} k, ${distinct ? "COUNT(DISTINCT install_id)" : "COUNT(*)"} n FROM lp_events
       WHERE ts >= ? AND type = '${type}' AND ${expr} IS NOT NULL GROUP BY k ORDER BY n DESC LIMIT ${limit}`, since);
  const each = (path, type, agg = "COUNT(*)", limit = 20, key = "m.value") =>
    q(`SELECT ${key} k, ${agg} n FROM lp_events e, json_each(e.data, '${path}') m
       WHERE e.ts >= ? AND e.type = '${type}' GROUP BY k ORDER BY n DESC LIMIT ${limit}`, since);
  const M = (k) => `json_extract(data,'$.metrics.${k}')`;
  const F = `json_extract(data,'$.feature')`;

  const r = await batch(env, {
    kpi: q(`SELECT
        COUNT(DISTINCT CASE WHEN ts >= ?1 THEN install_id END) active_today,
        COUNT(DISTINCT CASE WHEN ts >= ?2 THEN install_id END) active_7d,
        COUNT(DISTINCT CASE WHEN ts >= ?3 THEN install_id END) active_30d,
        COUNT(DISTINCT CASE WHEN ts >= ?4 THEN install_id END) active_period,
        COUNT(DISTINCT CASE WHEN ts >= ?4 THEN session END) sessions,
        SUM(ts >= ?4 AND type = 'run_start') runs,
        SUM(ts >= ?4 AND type = 'crash') crashes,
        SUM(CASE WHEN ts >= ?4 AND type = 'run_end' THEN json_extract(data,'$.duration_s') END) run_s,
        SUM(CASE WHEN ts >= ?4 AND type = 'app_close' THEN json_extract(data,'$.duration_s') END) use_s,
        SUM(ts >= ?4 AND type = 'app_close') closes,
        COUNT(DISTINCT install_id) installs_all,
        MAX(ts) last_event
      FROM lp_events`, d1, d7, d30, since),
    firsts: q(`SELECT date(first + ${VN}, 'unixepoch') d, COUNT(*) n FROM
        (SELECT install_id, MIN(ts) first FROM lp_events GROUP BY install_id) WHERE first >= ? GROUP BY d`, since),
    newToday: q(`SELECT COUNT(*) n FROM (SELECT install_id, MIN(ts) first FROM lp_events GROUP BY install_id) WHERE first >= ?`, d1),
    daily: q(`SELECT ${vday} d, COUNT(DISTINCT install_id) active, COUNT(DISTINCT session) sessions,
        SUM(type = 'run_start') runs, SUM(type = 'crash') crashes FROM lp_events WHERE ts >= ? GROUP BY d ORDER BY d`, since),
    hours: q(`SELECT CAST(strftime('%H', ts + ${VN}, 'unixepoch') AS INTEGER) h, COUNT(*) n
        FROM lp_events WHERE ts >= ? AND type IN ('app_open', 'run_start') GROUP BY h`, since),
    features: q(`SELECT ${F} f, COUNT(DISTINCT install_id) users, COUNT(*) runs,
        SUM(json_extract(data,'$.duration_s')) run_s,
        SUM(json_extract(data,'$.reason') = 'finished') finished, SUM(json_extract(data,'$.reason') = 'user') user_stop,
        SUM(json_extract(data,'$.reason') = 'crash') crash
        FROM lp_events WHERE ts >= ? AND type = 'run_end' GROUP BY f ORDER BY runs DESC`, since),
    totals: q(`SELECT
        SUM(CASE WHEN ${F} = 'boss_hunt' THEN ${M("sent")} END) boss_sent,
        SUM(CASE WHEN ${F} = 'viking' THEN ${M("levels")} END) viking_levels,
        SUM(CASE WHEN ${F} = 'rallies' THEN ${M("joined")} END) rallies_joined,
        SUM(CASE WHEN ${F} = 'greet' THEN ${M("greets")} END) greets,
        SUM(CASE WHEN ${F} = 'tavern' THEN ${M("refreshes")} END) tavern_refreshes,
        SUM(CASE WHEN ${F} = 'tavern' THEN ${M("gems")} END) tavern_gems,
        SUM(CASE WHEN ${F} = 'tavern' THEN json_array_length(data, '$.metrics.recruited') END) tavern_recruited,
        SUM(CASE WHEN ${F} = 'black_market' THEN ${M("refreshes")} END) market_refreshes,
        SUM(CASE WHEN ${F} = 'black_market' THEN ${M("buys")} END) market_buys,
        SUM(CASE WHEN ${F} = 'daily_vip' THEN ${M("ok")} END) vip_ok,
        SUM(CASE WHEN ${F} = 'daily_vip' THEN ${M("fail")} END) vip_fail,
        SUM(CASE WHEN ${F} = 'clicker' THEN ${M("rounds")} END) clicker_rounds
        FROM lp_events WHERE ts >= ? AND type = 'run_end'`, since),
    bosses: each("$.metrics.killed", "run_end", "SUM(m.value)", 25, "m.key"),
    bossConfig: q(`SELECT m.value k, COUNT(DISTINCT e.install_id) n FROM lp_events e, json_each(e.data, '$.bosses') m
        WHERE e.ts >= ? AND e.type = 'run_start' GROUP BY k ORDER BY n DESC LIMIT 25`, since),
    recruited: each("$.metrics.recruited", "run_end"),
    targets: q(`SELECT json_extract(m.value,'$.name') k, COUNT(DISTINCT e.install_id) n FROM lp_events e,
        json_each(e.data, '$.targets') m WHERE e.ts >= ? AND e.type = 'run_start' GROUP BY k ORDER BY n DESC LIMIT 15`, since),
    items: each("$.metrics.items", "run_end"),
    vikingModes: q(`SELECT m.key k, SUM(m.value) n FROM lp_events e, json_each(e.data, '$.modes') m
        WHERE e.ts >= ? AND e.type = 'run_start' GROUP BY k ORDER BY n DESC`, since),
    crashes: q(`SELECT ${F} || ' · ' || json_extract(data,'$.error') || ' · ' || COALESCE(json_extract(data,'$.where'), '') k,
        COUNT(*) n FROM lp_events WHERE ts >= ? AND type = 'crash' GROUP BY k ORDER BY n DESC LIMIT 20`, since),
    stops: q(`SELECT ${F} || ' · ' || json_extract(data,'$.reason') ||
        COALESCE(' (' || json_extract(data,'$.metrics.end') || ')', '') k, COUNT(*) n
        FROM lp_events WHERE ts >= ? AND type = 'run_end' GROUP BY k ORDER BY n DESC LIMIT 20`, since),
    templates: q(`SELECT json_extract(e.data,'$.feature') f, json_extract(m.value,'$.name') name,
        json_extract(m.value,'$.lang') lang, SUM(json_extract(m.value,'$.tries')) tries, SUM(json_extract(m.value,'$.hits')) hits,
        MAX(json_extract(m.value,'$.best')) best, COUNT(DISTINCT e.install_id) users
        FROM lp_events e, json_each(e.data, '$.templates') m WHERE e.ts >= ? AND e.type = 'run_end'
        GROUP BY f, name, lang HAVING tries >= 5 ORDER BY (1.0 * hits / tries), tries DESC LIMIT 40`, since),
    pages: top("json_extract(data,'$.name')", "page", false, 20),
    games: q(`SELECT json_extract(m.value,'$[0]') || '×' || json_extract(m.value,'$[1]') k, COUNT(DISTINCT e.install_id) n
        FROM lp_events e, json_each(e.data, '$.games') m WHERE e.ts >= ? AND e.type IN ('app_open', 'run_start')
        GROUP BY k ORDER BY n DESC LIMIT 12`, since),
    monitors: q(`SELECT json_extract(m.value,'$.w') || '×' || json_extract(m.value,'$.h') || ' · ' ||
        json_extract(m.value,'$.scale') || '%' k, COUNT(DISTINCT e.install_id) n
        FROM lp_events e, json_each(e.data, '$.monitors') m WHERE e.ts >= ? AND e.type = 'app_open'
        GROUP BY k ORDER BY n DESC LIMIT 12`, since),
    windows: top("'Windows ' || json_extract(data,'$.os_release') || ' (' || json_extract(data,'$.os_build') || ')'", "app_open", true),
    gameLang: top("json_extract(data,'$.game_lang')", "app_open", true),
    language: top("json_extract(data,'$.lang')", "app_open", true),
    telegram: top("CASE json_extract(data,'$.telegram') WHEN 1 THEN 'yes' ELSE 'no' END", "app_open", true),
    versions: q(`SELECT app_version k, COUNT(DISTINCT install_id) n FROM lp_events WHERE ts >= ? GROUP BY k ORDER BY n DESC LIMIT 10`, since),
    countries: q(`SELECT country k, COUNT(DISTINCT install_id) n FROM lp_events WHERE ts >= ? GROUP BY k ORDER BY n DESC LIMIT 12`, since),
    consent: top("CASE json_extract(data,'$.value') WHEN 1 THEN 'yes' ELSE 'no' END", "consent"),
    recent: q(`SELECT ts, type, app_version v, country c, substr(install_id, 1, 8) who, data FROM lp_events
        ORDER BY ts DESC LIMIT 50`),
  });
  const k = r.kpi[0] || {};
  return {
    generated: now, days, since, tz: "UTC+7",
    kpi: {
      active_today: k.active_today || 0, active_7d: k.active_7d || 0, active_30d: k.active_30d || 0,
      active_period: k.active_period || 0, new_today: (r.newToday[0] || {}).n || 0,
      new_period: r.firsts.reduce((a, x) => a + x.n, 0), installs_all: k.installs_all || 0,
      sessions: k.sessions || 0, runs: k.runs || 0, crashes: k.crashes || 0, run_minutes: Math.round((k.run_s || 0) / 60),
      avg_use_minutes: k.closes ? Math.round((k.use_s || 0) / k.closes / 6) / 10 : 0, last_event: k.last_event || null,
    },
    daily: r.daily, new_by_day: r.firsts, hours: r.hours, features: r.features, totals: r.totals[0] || {},
    bosses: list(r.bosses), boss_config: list(r.bossConfig), recruited: list(r.recruited), targets: list(r.targets),
    items: list(r.items), viking_modes: list(r.vikingModes), crashes: list(r.crashes), stops: list(r.stops),
    templates: r.templates, pages: list(r.pages), games: list(r.games), monitors: list(r.monitors),
    windows: list(r.windows), game_lang: list(r.gameLang), language: list(r.language), telegram: list(r.telegram),
    versions: list(r.versions), countries: list(r.countries), consent: Object.fromEntries(list(r.consent)),
    recent: parse(r.recent),
  };
}

// ---------------------------------------------------------------- người dùng
async function users(env, days) {
  const since = vnDayStart(Date.now() / 1000, days - 1);
  const rows = await env.DB.prepare(`SELECT install_id id, MIN(ts) first_seen, MAX(ts) last_seen,
      COUNT(DISTINCT session) sessions, SUM(type = 'run_start') runs, SUM(type = 'crash') crashes,
      SUM(CASE WHEN type = 'run_end' THEN json_extract(data,'$.duration_s') END) run_s,
      SUM(CASE WHEN type = 'app_close' THEN json_extract(data,'$.duration_s') END) use_s,
      GROUP_CONCAT(DISTINCT CASE WHEN type = 'run_start' THEN json_extract(data,'$.feature') END) features,
      (SELECT app_version FROM lp_events x WHERE x.install_id = e.install_id ORDER BY ts DESC LIMIT 1) version,
      (SELECT country FROM lp_events x WHERE x.install_id = e.install_id ORDER BY ts DESC LIMIT 1) country,
      (SELECT json_extract(data,'$.game_lang') FROM lp_events x WHERE x.install_id = e.install_id AND type = 'app_open'
        ORDER BY ts DESC LIMIT 1) game_lang,
      (SELECT MIN(ts) FROM lp_events x WHERE x.install_id = e.install_id) installed
    FROM lp_events e WHERE ts >= ? GROUP BY install_id ORDER BY last_seen DESC LIMIT 1000`).bind(since).all();
  return { days, since, users: rows.results };
}

async function user(env, id) {
  const like = id.length === 32 ? id : id + "%";
  const ids = (await env.DB.prepare("SELECT DISTINCT install_id i FROM lp_events WHERE install_id LIKE ? LIMIT 5")
    .bind(like).all()).results.map((x) => x.i);
  if (ids.length !== 1) return { error: ids.length ? "ambiguous" : "not found", matches: ids.map((x) => x.slice(0, 8)) };
  const full = ids[0];
  const q = (sql) => env.DB.prepare(sql).bind(full);
  const r = await batch(env, {
    summary: q(`SELECT MIN(ts) first_seen, MAX(ts) last_seen, COUNT(DISTINCT session) sessions,
        SUM(type = 'run_start') runs, SUM(type = 'crash') crashes,
        SUM(CASE WHEN type = 'run_end' THEN json_extract(data,'$.duration_s') END) run_s,
        SUM(CASE WHEN type = 'app_close' THEN json_extract(data,'$.duration_s') END) use_s,
        (SELECT app_version FROM lp_events WHERE install_id = ?1 ORDER BY ts DESC LIMIT 1) version,
        (SELECT country FROM lp_events WHERE install_id = ?1 ORDER BY ts DESC LIMIT 1) country
        FROM lp_events WHERE install_id = ?1`),
    env: q(`SELECT ts, data FROM lp_events WHERE install_id = ? AND type = 'app_open' ORDER BY ts DESC LIMIT 1`),
    features: q(`SELECT json_extract(data,'$.feature') f, COUNT(*) runs, SUM(json_extract(data,'$.duration_s')) run_s,
        SUM(json_extract(data,'$.reason') = 'crash') crash, MAX(ts) last,
        SUM(json_extract(data,'$.metrics.sent')) sent, SUM(json_extract(data,'$.metrics.levels')) levels,
        SUM(json_extract(data,'$.metrics.joined')) joined, SUM(json_extract(data,'$.metrics.greets')) greets,
        SUM(json_extract(data,'$.metrics.refreshes')) refreshes, SUM(json_extract(data,'$.metrics.gems')) gems,
        SUM(json_array_length(data, '$.metrics.recruited')) recruited, SUM(json_extract(data,'$.metrics.buys')) buys,
        SUM(json_extract(data,'$.metrics.ok')) vip_ok, SUM(json_extract(data,'$.metrics.fail')) vip_fail,
        SUM(json_extract(data,'$.metrics.rounds')) rounds
        FROM lp_events WHERE install_id = ? AND type = 'run_end' GROUP BY f ORDER BY runs DESC`),
    daily: q(`SELECT date(ts + ${VN}, 'unixepoch') d, COUNT(DISTINCT session) sessions, SUM(type = 'run_start') runs,
        SUM(CASE WHEN type = 'run_end' THEN json_extract(data,'$.duration_s') END) run_s
        FROM lp_events WHERE install_id = ? GROUP BY d ORDER BY d DESC LIMIT 60`),
    templates: q(`SELECT json_extract(e.data,'$.feature') f, json_extract(m.value,'$.name') name, json_extract(m.value,'$.lang') lang,
        SUM(json_extract(m.value,'$.tries')) tries, SUM(json_extract(m.value,'$.hits')) hits, MAX(json_extract(m.value,'$.best')) best
        FROM lp_events e, json_each(e.data, '$.templates') m WHERE e.install_id = ? AND e.type = 'run_end'
        GROUP BY f, name, lang HAVING tries >= 3 ORDER BY (1.0 * hits / tries), tries DESC LIMIT 20`),
    events: q(`SELECT ts, type, app_version v, data FROM lp_events WHERE install_id = ? ORDER BY ts DESC LIMIT 300`),
  });
  return { id: full, short: full.slice(0, 8), summary: r.summary[0] || {}, env: parse(r.env)[0] || null,
           features: r.features, daily: r.daily, templates: r.templates, events: parse(r.events) };
}

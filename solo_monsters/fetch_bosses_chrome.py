"""
fetch_bosses_chrome.py
======================
Lấy danh sách boss (tên + tọa độ) từ tab https://evonai.app/dashboard
đang mở trong Chrome, thông qua Chrome DevTools Protocol (CDP).

YÊU CẦU: Chrome phải được mở với cổng remote debugging, ví dụ:
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" ^
        --remote-debugging-port=9222 --user-data-dir="%LOCALAPPDATA%\\EvonAIChrome"

    (Chrome 136+ KHÔNG cho phép remote debugging với profile mặc định,
     nên phải dùng --user-data-dir riêng. Đăng nhập evonai.app 1 lần trong
     profile này, lần sau sẽ được giữ lại.)

    Hoặc để script tự mở Chrome như trên:
        uv run python fetch_bosses_chrome.py --launch

Cách dùng (bot tự gọi fetch_bosses(), chạy tay khi cần):
    uv run python fetch_bosses_chrome.py                 # in boss + lưu boss_list.json
    uv run python fetch_bosses_chrome.py --no-save       # chỉ in, không lưu
    uv run python fetch_bosses_chrome.py --dump-html page.html  # lưu HTML gốc (debug)

boss_list.json lưu tên, level, tọa độ (bỏ tọa độ trùng, giữ thứ tự trên trang)
kèm giờ lấy để bot biết danh sách đã cũ chưa.
"""

import os
import re
import sys
import json
import time
import argparse
import subprocess
from html.parser import HTMLParser

import requests
from websockets.sync.client import connect

# Ép UTF-8 để in đúng tiếng Việt
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import boss_list
import config

DEFAULT_PORT = 9222
DASHBOARD_URL = "https://evonai.app/dashboard"
CHROME_PROFILE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "EvonAIChrome")
CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
]

COORD_RE = re.compile(r"X\s*:\s*(\d+)\s*Y\s*:\s*(\d+)", re.IGNORECASE)


# ============================
# KẾT NỐI CHROME (CDP)
# ============================
def list_tabs(port):
    resp = requests.get(f"http://127.0.0.1:{port}/json", timeout=3)
    resp.raise_for_status()
    return [t for t in resp.json() if t.get("type") == "page"]


def find_dashboard_tab(port, url_part="evonai.app/dashboard"):
    for tab in list_tabs(port):
        if url_part in tab.get("url", ""):
            return tab
    return None


def _cdp_call(ws, msg_id, method, params=None):
    """Gửi 1 lệnh CDP và đợi đúng phản hồi có id tương ứng."""
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv(timeout=15))
        if msg.get("id") == msg_id:
            break
    if "error" in msg:
        raise RuntimeError(f"CDP lỗi: {msg['error']}")
    return msg["result"]


def _evaluate(ws, msg_id, expression):
    result = _cdp_call(ws, msg_id, "Runtime.evaluate",
                       {"expression": expression, "returnByValue": True})
    if "exceptionDetails" in result:
        raise RuntimeError(f"Lỗi JS: {result['exceptionDetails']}")
    return result["result"].get("value")


# Danh sách boss (cập nhật realtime, KHÔNG cần tải lại trang) nằm ở tab
# "WORLD MAP" của trang dashboard. Nếu trang đang ở tab khác -> bấm "WORLD MAP".
# JS trả về số dòng boss; nếu chưa có thì bấm nút WORLD MAP (nếu thấy) và trả 0.
_SHOW_BOSS_LIST_JS = r"""(() => {
  if (document.readyState !== 'complete') return 0;
  const n = document.querySelectorAll('.bosslist-row').length;
  if (n) return n;
  const btn = [...document.querySelectorAll('button')]
      .find(b => b.innerText.trim().toUpperCase() === 'WORLD MAP');
  if (btn) btn.click();
  return 0;
})()"""


def get_tab_html(tab, wait_timeout=20):
    """
    Lấy toàn bộ HTML hiện tại (DOM đã render) của tab qua Runtime.evaluate.
    KHÔNG tải lại trang. Nếu chưa thấy danh sách boss thì bấm tab WORLD MAP
    rồi đợi tối đa wait_timeout giây cho tới khi danh sách hiện ra.
    """
    with connect(tab["webSocketDebuggerUrl"], max_size=None, open_timeout=5) as ws:
        msg_id = 1
        deadline = time.time() + wait_timeout
        while time.time() < deadline:
            msg_id += 1
            try:
                count = _evaluate(ws, msg_id, _SHOW_BOSS_LIST_JS)
            except RuntimeError:
                count = 0   # trang đang chuyển, thử lại
            if count:
                time.sleep(1)   # cho danh sách render nốt
                break
            time.sleep(1)
        msg_id += 1
        return _evaluate(ws, msg_id, "document.documentElement.outerHTML")


# Bộ lọc loại boss / level trên dashboard: mỗi dòng = 1 loại boss (tên trong
# span.truncate, vd "Bayard Knight<span>(255)</span>"), các nút level button.lvpip
# (chữ = level, data-on="true" = đang bật). Trang chỉ liệt kê boss của level đang bật.
# JS đọc trạng thái; apply=true -> bấm 1 nút level đang lệch so với `wanted`.
_FILTER_JS = r"""((wanted, apply) => {
  const state = {};
  let todo = null, mismatched = 0;
  for (const pip of document.querySelectorAll('button.lvpip')) {
    const row = pip.parentElement && pip.parentElement.parentElement;
    const label = row && row.querySelector('span.truncate');
    if (!label) continue;
    const name = (label.childNodes[0] ? label.childNodes[0].textContent : label.innerText).trim();
    const level = parseInt(pip.innerText.trim(), 10);
    const on = pip.dataset.on === 'true';
    state[name] = state[name] || [];
    if (on) state[name].push(level);
    if (wanted === null) continue;
    const want = (wanted[name] || []).includes(level);
    if (want !== on) { mismatched++; if (!todo) todo = pip; }
  }
  if (apply && todo) todo.click();
  return {state: state, mismatched: mismatched};
})(%s, %s)"""


def dashboard_filter(port=DEFAULT_PORT, wanted=None, apply=False, max_clicks=300):
    """
    Bộ lọc level trên dashboard. wanted = {loại boss: [level]}.
    apply=True -> bật đúng các level trong `wanted`, tắt level khác (bấm từng nút).
    Returns: (số lần bấm, trạng thái {loại: [level đang bật]}, số level còn lệch).
    """
    tab = find_dashboard_tab(port)
    if tab is None:
        raise RuntimeError(f"Không thấy tab nào mở {DASHBOARD_URL}")
    arg = json.dumps(wanted, ensure_ascii=False) if wanted is not None else "null"
    clicks = 0
    with connect(tab["webSocketDebuggerUrl"], max_size=None, open_timeout=5) as ws:
        for msg_id in range(2, max_clicks + 3):
            res = _evaluate(ws, msg_id, _FILTER_JS % (arg, "true" if apply else "false"))
            if not apply or not res["mismatched"] or clicks >= max_clicks:
                return clicks, res["state"], res["mismatched"]
            clicks += 1
            time.sleep(0.15)   # chờ trang cập nhật nút vừa bấm
    return clicks, res["state"], res["mismatched"]


def find_chrome():
    for p in CHROME_PATHS:
        if p and os.path.isfile(p):
            return p
    return None


def launch_chrome(port):
    chrome = find_chrome()
    if not chrome:
        raise FileNotFoundError("Không tìm thấy chrome.exe")
    subprocess.Popen([
        chrome,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={CHROME_PROFILE_DIR}",
        DASHBOARD_URL,
    ])
    # Đợi cổng debug sẵn sàng
    for _ in range(30):
        try:
            list_tabs(port)
            return
        except requests.RequestException:
            time.sleep(0.5)
    raise TimeoutError("Chrome không mở cổng remote debugging kịp")


# ============================
# PARSE HTML
# ============================
class BossListParser(HTMLParser):
    """
    Duyệt cấu trúc:
      <div class="bosslist-row">
        ... <span class="block truncate ...">Lv.7 Golden Goblin</span>
            <span class="coord block ...">X:391 Y:760</span> ...
      </div>
    """

    def __init__(self):
        super().__init__()
        self.bosses = []
        self._row = None          # boss đang đọc
        self._row_depth = 0       # độ sâu div bên trong row
        self._field = None        # "name" | "coord" | None

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        if tag == "div":
            if self._row is not None:
                self._row_depth += 1
            elif "bosslist-row" in classes:
                self._row = {"name": "", "coord": ""}
                self._row_depth = 0
        elif tag == "span" and self._row is not None:
            if "coord" in classes:
                self._field = "coord"
            elif "truncate" in classes:
                self._field = "name"

    def handle_endtag(self, tag):
        if tag == "span":
            self._field = None
        elif tag == "div" and self._row is not None:
            if self._row_depth > 0:
                self._row_depth -= 1
            else:
                self._finish_row()

    def handle_data(self, data):
        if self._row is not None and self._field:
            self._row[self._field] += data

    def _finish_row(self):
        m = COORD_RE.search(self._row["coord"])
        if m:
            self.bosses.append({
                "name": self._row["name"].strip(),
                "x": int(m.group(1)),
                "y": int(m.group(2)),
            })
        self._row = None
        self._field = None


def parse_bosses(html):
    parser = BossListParser()
    parser.feed(html)
    parser.close()
    return parser.bosses


def to_boss_list(raw_bosses):
    """[{name, x, y}] -> [boss_list.Boss] (tách level), bỏ tọa độ trùng, giữ thứ tự."""
    seen = set()
    out = []
    for b in raw_bosses:
        boss = boss_list.from_dashboard(b["name"], b["x"], b["y"])
        if boss.xy not in seen:
            seen.add(boss.xy)
            out.append(boss)
    return out


def fetch_bosses(port=DEFAULT_PORT, save=False):
    """
    Dùng cho bot: đọc toàn bộ danh sách boss đang hiện trên tab dashboard.

    Returns:
        list[boss_list.Boss] (có thể rỗng). save=True -> lưu boss_list.json.
    Raises:
        requests.RequestException / RuntimeError nếu không đọc được Chrome.
    """
    tab = find_dashboard_tab(port)
    if tab is None:
        raise RuntimeError(f"Không thấy tab nào mở {DASHBOARD_URL}")
    bosses = to_boss_list(parse_bosses(get_tab_html(tab)))
    if save and bosses:
        boss_list.save(bosses)
    return bosses


# ============================
# MAIN
# ============================
def main():
    ap = argparse.ArgumentParser(description="Lấy tọa độ boss từ evonai.app/dashboard trong Chrome")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="Cổng remote debugging của Chrome")
    ap.add_argument("--launch", action="store_true",
                    help="Tự mở Chrome (profile riêng) với remote debugging nếu chưa chạy")
    ap.add_argument("--dump-html", metavar="FILE", help="Lưu toàn bộ HTML của tab ra file (để debug)")
    ap.add_argument("--no-save", action="store_true",
                    help="Không lưu boss_list.json")
    args = ap.parse_args()

    try:
        tab = find_dashboard_tab(args.port)
    except requests.RequestException:
        if not args.launch:
            print(f"[LỖI] Không kết nối được Chrome ở cổng {args.port}.\n"
                  f"Hãy mở Chrome với --remote-debugging-port={args.port} "
                  f"--user-data-dir=<thư mục riêng>, hoặc chạy lại với --launch.",
                  file=sys.stderr)
            return 1
        print("Đang mở Chrome...", file=sys.stderr)
        launch_chrome(args.port)
        print("Chrome đã mở. Đăng nhập/đợi dashboard tải xong rồi chạy lại script.",
              file=sys.stderr)
        return 0

    if tab is None:
        print(f"[LỖI] Không thấy tab nào mở {DASHBOARD_URL}", file=sys.stderr)
        return 1

    html = get_tab_html(tab)

    if args.dump_html:
        with open(args.dump_html, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"Đã lưu HTML ({len(html)} ký tự) -> {args.dump_html}", file=sys.stderr)

    bosses = to_boss_list(parse_bosses(html))
    if not bosses:
        print("[CẢNH BÁO] Không tìm thấy boss nào trong trang.", file=sys.stderr)
        return 1

    for b in bosses:
        print(f"{b.label} X:{b.x} Y:{b.y}")
    print(f"Tổng: {len(bosses)} boss", file=sys.stderr)

    if not args.no_save:
        boss_list.save(bosses)
        print(f"Đã lưu {len(bosses)} boss -> {config.BOSS_LIST_FILE}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())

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

Cách dùng:
    uv run python fetch_bosses_chrome.py                 # in boss + ghi COORDINATES_LIST trong config.py
    uv run python fetch_bosses_chrome.py --no-config     # chỉ in, không sửa config.py
    uv run python fetch_bosses_chrome.py --save out.txt  # ghi thêm ra file text
    uv run python fetch_bosses_chrome.py --json          # in dạng JSON
    uv run python fetch_bosses_chrome.py --dump-html page.html  # lưu HTML gốc
    uv run python fetch_bosses_chrome.py --html page.html       # parse file HTML có sẵn (offline)

Mặc định script ghi đè danh sách COORDINATES_LIST trong config.py bằng tọa
độ (X, Y) lấy được (bỏ tọa độ trùng, giữ nguyên thứ tự trên trang).
File text (--save) có định dạng "Lv.7 Golden Goblin (xy: 391 760)" nên
coord_loader.py cũng đọc được trực tiếp.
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

DEFAULT_PORT = 9222
DASHBOARD_URL = "https://evonai.app/dashboard"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUTPUT = os.path.join(BASE_DIR, "bosses.txt")
CONFIG_FILE = os.path.join(BASE_DIR, "config.py")
CHROME_PROFILE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "EvonAIChrome")
CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
]

COORD_RE = re.compile(r"X\s*:\s*(\d+)\s*Y\s*:\s*(\d+)", re.IGNORECASE)
# Khối "COORDINATES_LIST = [ ... ]" trong config.py (từ đầu dòng tới dấu ] đóng ở đầu dòng)
CONFIG_LIST_RE = re.compile(r"^COORDINATES_LIST\s*=\s*\[.*?^\]", re.MULTILINE | re.DOTALL)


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


def get_tab_html(tab, reload=False, wait_timeout=20):
    """
    Lấy toàn bộ HTML hiện tại (DOM đã render) của tab qua Runtime.evaluate.
    reload=True: tải lại trang trước, rồi đợi tối đa wait_timeout giây cho tới
    khi danh sách boss (.bosslist-row) hiện ra.
    """
    with connect(tab["webSocketDebuggerUrl"], max_size=None, open_timeout=5) as ws:
        msg_id = 1
        if reload:
            _cdp_call(ws, msg_id, "Page.reload", {"ignoreCache": True})
            time.sleep(1)
            deadline = time.time() + wait_timeout
            while time.time() < deadline:
                msg_id += 1
                try:
                    count = _evaluate(
                        ws, msg_id,
                        "document.readyState === 'complete' ? "
                        "document.querySelectorAll('.bosslist-row').length : 0")
                except RuntimeError:
                    count = 0   # trang đang chuyển, thử lại
                if count:
                    time.sleep(1)   # cho danh sách render nốt
                    break
                time.sleep(0.5)
        msg_id += 1
        return _evaluate(ws, msg_id, "document.documentElement.outerHTML")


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


def format_lines(bosses):
    return [f"{b['name']} (xy: {b['x']} {b['y']})" for b in bosses]


def unique_coords(bosses):
    """Danh sách (x, y) không trùng, giữ nguyên thứ tự."""
    return list(dict.fromkeys((b["x"], b["y"]) for b in bosses))


def save_to_config(coords, config_path=CONFIG_FILE):
    """Ghi đè khối COORDINATES_LIST trong config.py bằng danh sách coords."""
    with open(config_path, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"   # giữ nguyên kiểu xuống dòng của file
    block = f"COORDINATES_LIST = [{nl}" + "".join(f"    ({x}, {y}),{nl}" for x, y in coords) + "]"
    new_text, n = CONFIG_LIST_RE.subn(lambda _: block, text, count=1)
    if n == 0:
        raise ValueError(f"Không tìm thấy COORDINATES_LIST trong {config_path}")
    with open(config_path, "w", encoding="utf-8", newline="") as f:
        f.write(new_text)


def fetch_new_coords(exclude=(), port=DEFAULT_PORT, reload=True, save_config=True):
    """
    Dùng cho bot: lấy danh sách boss mới từ tab dashboard, loại bỏ các tọa độ
    trong `exclude` (danh sách vừa săn xong), rồi ghi vào COORDINATES_LIST.

    Returns:
        list[(x, y)] tọa độ mới (có thể rỗng).
    Raises:
        requests.RequestException / RuntimeError nếu không đọc được Chrome.
    """
    tab = find_dashboard_tab(port)
    if tab is None:
        raise RuntimeError(f"Không thấy tab nào mở {DASHBOARD_URL}")
    bosses = parse_bosses(get_tab_html(tab, reload=reload))
    excluded = set(exclude)
    coords = [c for c in unique_coords(bosses) if c not in excluded]
    if coords and save_config:
        save_to_config(coords)
    return coords


# ============================
# MAIN
# ============================
def main():
    ap = argparse.ArgumentParser(description="Lấy tọa độ boss từ evonai.app/dashboard trong Chrome")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="Cổng remote debugging của Chrome")
    ap.add_argument("--launch", action="store_true",
                    help="Tự mở Chrome (profile riêng) với remote debugging nếu chưa chạy")
    ap.add_argument("--html", metavar="FILE", help="Parse file HTML có sẵn thay vì đọc từ Chrome")
    ap.add_argument("--dump-html", metavar="FILE", help="Lưu toàn bộ HTML của tab ra file")
    ap.add_argument("--save", nargs="?", const=DEFAULT_OUTPUT, metavar="FILE",
                    help=f"Ghi thêm danh sách boss ra file text (mặc định {os.path.basename(DEFAULT_OUTPUT)})")
    ap.add_argument("--no-config", action="store_true",
                    help="Không ghi COORDINATES_LIST vào config.py")
    ap.add_argument("--json", action="store_true", help="In kết quả dạng JSON")
    args = ap.parse_args()

    if args.html:
        with open(args.html, "r", encoding="utf-8") as f:
            html = f.read()
    else:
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

    bosses = parse_bosses(html)
    if not bosses:
        print("[CẢNH BÁO] Không tìm thấy boss nào trong trang.", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(bosses, ensure_ascii=False, indent=2))
    else:
        for line in format_lines(bosses):
            print(line)
    print(f"Tổng: {len(bosses)} boss", file=sys.stderr)

    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            f.write("Bosses\n" + "\n".join(format_lines(bosses)) + "\n")
        print(f"Đã ghi -> {args.save}", file=sys.stderr)

    if not args.no_config:
        coords = unique_coords(bosses)
        save_to_config(coords)
        print(f"Đã ghi {len(coords)} tọa độ vào COORDINATES_LIST -> {CONFIG_FILE}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())

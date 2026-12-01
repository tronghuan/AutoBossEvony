"""
boss_planner.py
===============
Phân cụm tọa độ boss (K-Means) và gợi ý điểm dịch chuyển thành.

  - Gom boss thành K cụm (1-6, mặc định config.PLAN_K); tâm cụm (làm tròn) là
    điểm đặt thành.
  - Cụm xếp từ đông boss nhất -> ít nhất; boss trong cụm xếp từ gần tâm -> xa.
  - Bot (evony_bot.py) dùng plan() để chọn cụm tốt nhất; chạy file này trực
    tiếp là công cụ dùng tay.

Chạy:
    uv run python boss_planner.py                       # cửa sổ (tkinter)
    uv run python boss_planner.py --cli                 # đọc Clipboard, in kết quả
    uv run python boss_planner.py --cli --file input.txt --k 3 --filter Phoenix
    uv run python boss_planner.py --cli --chrome --account "Tài khoản chính"   # lấy từ evonai.app
Kết quả được lưu vào output.txt (cạnh file này) và copy vào Clipboard.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from dataclasses import dataclass, field

import boss_list
import config

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

K_MIN, K_MAX = 1, 6
OUTPUT_FILE = os.path.join(config.BASE_DIR, "output.txt")


# ======================================================
# K-MEANS (chỉ dùng thư viện chuẩn)
# ======================================================
def _d2(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def _kmeans_once(points, k, rng, max_iter):
    # Khởi tạo k-means++: tâm sau ưu tiên điểm xa các tâm đã chọn
    centers = [rng.choice(points)]
    while len(centers) < k:
        weights = [min(_d2(p, c) for c in centers) for p in points]
        total = sum(weights)
        if total == 0:
            break
        r, acc = rng.random() * total, 0.0
        for p, w in zip(points, weights):
            acc += w
            if acc >= r:
                centers.append(p)
                break
        else:
            centers.append(points[-1])   # sai số làm tròn số thực
    labels = []
    for _ in range(max_iter):
        labels = [min(range(len(centers)), key=lambda i: _d2(p, centers[i])) for p in points]
        new = []
        for i, c in enumerate(centers):
            members = [p for p, lb in zip(points, labels) if lb == i]
            new.append((sum(p[0] for p in members) / len(members),
                        sum(p[1] for p in members) / len(members)) if members else c)
        if new == centers:
            break
        centers = new
    cost = sum(boss_list.distance(p, centers[lb]) for p, lb in zip(points, labels))
    return cost, centers, labels


def kmeans(points, k, n_init=30, max_iter=100, seed=0):
    """Chạy n_init lần, lấy kết quả có TỔNG khoảng cách Euclidean nhỏ nhất."""
    rng = random.Random(seed)
    k = max(1, min(k, len(set(points))))
    best = min((_kmeans_once(points, k, rng, max_iter) for _ in range(n_init)),
               key=lambda r: r[0])
    return best[1], best[2]


# ======================================================
# LẬP KẾ HOẠCH
# ======================================================
@dataclass
class Cluster:
    center: tuple
    members: list = field(default_factory=list)   # [(Boss, khoảng cách tới tâm)]

    @property
    def count(self):
        return len(self.members)

    @property
    def max_radius(self):
        return max((d for _, d in self.members), default=0)


def _clamp(v):
    return max(boss_list.MAP_MIN, min(boss_list.MAP_MAX, int(round(v))))


def plan(bosses, k=None):
    """Danh sách Boss -> các Cluster, cụm đông nhất đứng đầu."""
    if not bosses:
        return []
    k = config.PLAN_K if k is None else k
    centers, labels = kmeans([b.xy for b in bosses], max(K_MIN, min(K_MAX, k)))
    clusters = [Cluster((_clamp(c[0]), _clamp(c[1]))) for c in centers]
    for boss, lb in zip(bosses, labels):
        cl = clusters[lb]
        cl.members.append((boss, boss_list.distance(boss.xy, cl.center)))
    clusters = [c for c in clusters if c.members]
    for c in clusters:
        c.members.sort(key=lambda m: m[1])
    clusters.sort(key=lambda c: (-c.count, c.max_radius))
    return clusters


def filter_bosses(bosses, name_filter=None, account=None):
    """Lọc theo tên / loại boss (chứa chuỗi) và/hoặc chỉ giữ boss mà `account` đánh được."""
    out = bosses
    if name_filter:
        key = name_filter.lower()
        out = [b for b in out if key in b.name.lower() or key == b.category.lower()
               or key in boss_list.canonical_name(b.name).lower()]
    if account is not None:
        out = [b for b in out if account.can_hit(b)]
    return out


def format_report(clusters, details=True, account=None):
    total = sum(c.count for c in clusters)
    lines = [f"=== TỔNG QUAN: {total} BOSS | ĐỀ XUẤT {len(clusters)} ĐIỂM BAY ==="]
    for i, c in enumerate(clusters, 1):
        lines.append(f"{i}. Cụm #{i}: Đặt thành tại X:{c.center[0]} Y:{c.center[1]} "
                     f"({c.count} boss - Bán kính tối đa: {c.max_radius:.0f})")
    if not details:
        return "\n".join(lines)
    for i, c in enumerate(clusters, 1):
        lines += ["", "-" * 50,
                  f"[CỤM #{i}] TỌA ĐỘ ĐẶT THÀNH: X:{c.center[0]} Y:{c.center[1]} ({c.count} boss)"]
        for boss, d in c.members:
            armies = account.armies_for(boss) if account else []
            army = f" | Đạo {','.join(map(str, armies))}" if armies else ""
            lines.append(f"- X:{boss.x} Y:{boss.y} | Cách {d:.0f} | {boss.label}{army}")
    return "\n".join(lines)


# ======================================================
# CLIPBOARD / CHROME
# ======================================================
def read_clipboard():
    try:
        import win32clipboard
        win32clipboard.OpenClipboard()
        try:
            return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        try:
            return root.clipboard_get()
        except tkinter.TclError:
            return ""
        finally:
            root.destroy()


def write_clipboard(text):
    try:
        import win32clipboard
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False


def fetch_from_chrome():
    """Danh sách boss trên tab evonai.app/dashboard -> text, mỗi boss 1 dòng."""
    import fetch_bosses_chrome as fbc
    bosses = fbc.fetch_bosses(port=config.CHROME_DEBUG_PORT)
    return "\n".join(f"{b.label} X:{b.x} Y:{b.y}" for b in bosses)


def find_account(name):
    """Tài khoản tên `name` trong bot_settings.json, None nếu không có / name rỗng."""
    if not name:
        return None
    import accounts
    return next((a for a in accounts.load()[1] if a.name == name), None)


def run_plan(text, k, name_filter=None, account=None):
    """Text -> (báo cáo, danh sách boss đọc được). Lưu output.txt + copy Clipboard."""
    bosses = boss_list.parse_text(text)
    chosen = filter_bosses(bosses, name_filter, account)
    report = (format_report(plan(chosen, k), account=account) if chosen
              else "Không có boss nào phù hợp.")
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(report + "\n")
    write_clipboard(report)
    return report, bosses


# ======================================================
# GIAO DIỆN
# ======================================================
def run_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    import accounts

    ALL = "Tất cả"
    NO_ACCOUNT = "(mọi boss)"
    root = tk.Tk()
    root.title("Phân cụm boss Evony")
    root.geometry("1150x650")

    bar = ttk.Frame(root, padding=6)
    bar.pack(fill="x")
    k_var = tk.IntVar(value=config.PLAN_K)
    filter_var = tk.StringVar(value=ALL)
    account_var = tk.StringVar(value=NO_ACCOUNT)
    account_names = [a.name for a in accounts.load()[1]]
    status = tk.StringVar(value="Dán danh sách boss rồi bấm Phân cụm.")

    panes = ttk.PanedWindow(root, orient="horizontal")
    panes.pack(fill="both", expand=True, padx=6, pady=(0, 6))
    txt_in = scrolledtext.ScrolledText(panes, width=45, font=("Consolas", 10))
    txt_out = scrolledtext.ScrolledText(panes, font=("Consolas", 10))
    panes.add(txt_in, weight=1)
    panes.add(txt_out, weight=2)

    def update_filter_choices(bosses):
        names = sorted({b.name for b in bosses} | {b.category for b in bosses}, key=str.lower)
        combo["values"] = [ALL] + names
        if filter_var.get() not in combo["values"]:
            filter_var.set(ALL)

    def do_plan():
        name = filter_var.get()
        acc = account_var.get()
        report, bosses = run_plan(txt_in.get("1.0", "end"), k_var.get(),
                                  None if name == ALL else name,
                                  None if acc == NO_ACCOUNT else find_account(acc))
        update_filter_choices(bosses)
        txt_out.delete("1.0", "end")
        txt_out.insert("1.0", report)
        status.set(f"Đọc được {len(bosses)} boss. Đã lưu {OUTPUT_FILE} và copy vào Clipboard.")

    def set_input(text):
        txt_in.delete("1.0", "end")
        txt_in.insert("1.0", text)
        do_plan()

    def from_clipboard():
        set_input(read_clipboard() or "")

    def from_file():
        path = filedialog.askopenfilename(initialdir=config.BASE_DIR,
                                          filetypes=[("Text", "*.txt"), ("Tất cả", "*.*")])
        if path:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                set_input(f.read())

    def from_chrome():
        try:
            set_input(fetch_from_chrome())
        except Exception as e:
            messagebox.showerror("Không đọc được Chrome", str(e))

    ttk.Button(bar, text="Dán từ Clipboard", command=from_clipboard).pack(side="left")
    ttk.Button(bar, text="Mở file...", command=from_file).pack(side="left", padx=4)
    ttk.Button(bar, text="Lấy từ evonai.app", command=from_chrome).pack(side="left")
    ttk.Label(bar, text="  Số cụm K:").pack(side="left")
    ttk.Spinbox(bar, from_=K_MIN, to=K_MAX, width=3, textvariable=k_var).pack(side="left")
    ttk.Label(bar, text="  Loại boss:").pack(side="left")
    combo = ttk.Combobox(bar, textvariable=filter_var, values=[ALL], width=26)
    combo.pack(side="left")
    ttk.Label(bar, text="  Tài khoản:").pack(side="left")
    ttk.Combobox(bar, textvariable=account_var, values=[NO_ACCOUNT] + account_names,
                 width=18, state="readonly").pack(side="left")
    ttk.Button(bar, text="Phân cụm", command=do_plan).pack(side="left", padx=6)
    ttk.Label(root, textvariable=status, padding=(6, 0, 6, 6)).pack(fill="x")

    root.mainloop()


def main():
    ap = argparse.ArgumentParser(description="Phân cụm boss Evony, gợi ý điểm dịch chuyển thành")
    ap.add_argument("--cli", action="store_true", help="Chạy dòng lệnh thay vì mở cửa sổ")
    ap.add_argument("--file", help="Đọc danh sách từ file (mặc định: Clipboard)")
    ap.add_argument("--chrome", action="store_true", help="Lấy danh sách từ evonai.app trong Chrome")
    ap.add_argument("--k", type=int, default=config.PLAN_K, help=f"Số cụm {K_MIN}-{K_MAX}")
    ap.add_argument("--filter", help="Chỉ lấy boss có tên chứa chuỗi này / đúng loại này (vd Phoenix, Golem)")
    ap.add_argument("--account", help="Chỉ lấy boss mà tài khoản này (trong bot_settings.json) đánh được")
    args = ap.parse_args()
    if not args.cli:
        run_gui()
        return 0
    if args.chrome:
        text = fetch_from_chrome()
    elif args.file:
        with open(args.file, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    else:
        text = read_clipboard() or ""
    account = find_account(args.account)
    if args.account and account is None:
        print(f"Không có tài khoản '{args.account}' trong bot_settings.json", file=sys.stderr)
        return 1
    report, bosses = run_plan(text, args.k, args.filter, account)
    print(report)
    print(f"\n(Đọc được {len(bosses)} boss. Đã lưu {OUTPUT_FILE} và copy vào Clipboard.)",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

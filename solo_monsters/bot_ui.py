"""
bot_ui.py
=========
Giao diện cấu hình + chạy bot SOLO MONSTERS (nhiều tài khoản).

  Tab "Tài khoản & đạo quân": thêm/xóa tài khoản, chọn user Windows đang chạy game
      của tài khoản đó, vị trí thành, và cho MỖI ĐẠO QUÂN (1-4) chọn loại boss +
      level sẽ đánh (danh sách theo bộ lọc của evonai.app).
  Tab "Cài đặt": số cụm, khoảng cách không cần nhảy, bán kính "cùng khu"...
  Tab "Chạy bot": chọn số tài khoản / tài khoản nào sẽ chạy, Bắt đầu / Dừng /
      Xem kế hoạch, trạng thái từng tài khoản, log, và nút "Đã nhảy xong" khi bot
      chờ bạn dịch chuyển thành.

Cấu hình lưu ở bot_settings.json. Phím tắt khi đang chạy: F4 = dừng, F5 = đã nhảy xong.

Chạy:  uv run python bot_ui.py   (hoặc bấm đúp SOLO_MONSTERS_UI.bat)
"""

import copy
import getpass
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import types
from collections import Counter
from tkinter import messagebox, scrolledtext, ttk

import evony_bot   # import trước: đặt DPI awareness + logging
import accounts
import attack_stats
import boss_popup
import viking
import boss_catalog
import boss_list
import config
import window_locator

logger = logging.getLogger("bot_ui")

PIP_ON = "#7ed877"
LEVELS_PER_ROW = 12   # bảng chọn boss: loại có nhiều level hơn -> xuống dòng
STATS_PERIODS = ("Phiên chạy này", "Hôm nay", "7 ngày", "30 ngày", f"{attack_stats.KEEP_DAYS} ngày")
CATALOG_ORDER = {(cat, lv): i for i, (cat, lv) in
                 enumerate((c, l) for c, levels in boss_catalog.CATALOG for l in levels)}
WINDOW_WIDTH, WINDOW_HEIGHT = 1250, 950   # cao hơn màn hình -> tự thu cho vừa
MAX_LOG_LINES = 3000
STATUS_COLUMNS = [("acc", "Tài khoản", 130), ("win", "Cửa sổ game", 85), ("city", "Thành", 80),
                  ("cluster", "Cụm", 80), ("left", "Còn boss", 70), ("busy", "Đạo đang bận", 170),
                  ("status", "Trạng thái", 380)]
SETTING_FIELDS = [
    ("k", "Số cụm khi phân cụm (K)", 1, 6,
     "Boss của mỗi tài khoản được gom thành K cụm, tài khoản chọn 1 cụm để đặt thành."),
    ("jump_skip_distance", "Không cần nhảy nếu tâm cụm cách thành ≤ (ô)", 0, 600,
     "Thành đã gần cụm tốt nhất -> đánh luôn, không hỏi nhảy."),
    ("min_jump_bosses", "Chỉ hỏi nhảy khi cụm có ít nhất (boss)", 1, 50,
     "Cụm ít boss hơn -> không nhảy (đỡ tốn lượt dịch chuyển), đánh từ chỗ thành đang ở."),
    ("share_radius", "Bán kính 'cùng khu' giữa các tài khoản (ô)", 0, 1200,
     "Cụm có tài khoản khác trong bán kính này bị chia điểm -> tài khoản sau ưu tiên cụm khác."),
    ("max_age_minutes", "Danh sách boss cũ hơn (phút) -> lấy mới hoàn toàn", 10, 600,
     "Kiểm tra lúc bắt đầu chạy và trong khi chạy."),
    ("hunted_minutes", "Boss đã có tài khoản đi đánh -> bỏ qua trong (phút)", 5, 600,
     "Dùng chung mọi tài khoản để không đánh trùng boss."),
    ("max_march_seconds", "Bỏ qua boss nếu hành quân 1 chiều lâu hơn (giây)", 0, 7200,
     "Đọc ở nút Hành quân trước khi xuất quân. 0 = không giới hạn. Áp dụng cả khi có nhảy."),
]


class _QueueHandler(logging.Handler):
    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        try:
            self.q.put(self.format(record))
        except Exception:
            pass


class ScrollFrame(ttk.Frame):
    """Khung cuộn dọc (cho bảng chọn boss dài)."""

    def __init__(self, master):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 120), "units")


class App:
    def __init__(self, root):
        self.root = root
        self.settings, self.accounts = accounts.load()
        self.current = None          # tài khoản đang sửa
        self._loading = False        # đang nạp dữ liệu vào ô -> bỏ qua trace
        self.dirty = False
        self.bot = None
        self.bot_thread = None
        self.tool_thread = None            # luồng đưa zoom về mặc định
        self.tool_owner = None
        self.viking = None                 # viking.VikingBot đang chạy
        self.viking_thread = None
        self._users_cache = (0.0, set())   # (lúc quét, user Windows đang mở game)
        self.log_queue = queue.Queue()
        self.ui_queue = queue.Queue()
        self.stats = attack_stats.AttackStats()   # dùng chung với bot (bot ghi, UI đọc)
        self.session_start = None                 # lúc bấm Bắt đầu lần gần nhất
        self._stats_sig = None                    # vẽ lại bảng thống kê khi thứ này đổi

        handler = _QueueHandler(self.log_queue)
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))
        logging.getLogger().addHandler(handler)

        root.title("Solo Monsters - Evony")
        height = min(WINDOW_HEIGHT, root.winfo_screenheight() - 80)   # chừa thanh taskbar
        root.geometry(f"{WINDOW_WIDTH}x{height}+20+10")

        # Thanh nút dưới cùng xếp TRƯỚC khung tab -> cửa sổ thấp cỡ nào cũng không bị mất nút
        bottom = ttk.Frame(root, padding=(6, 0, 6, 6))
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Lưu cấu hình", command=self.save).pack(side="left")
        self.save_label = ttk.Label(bottom, text="")
        self.save_label.pack(side="left", padx=8)
        ttk.Button(bottom, text="⟳ Khởi động lại tool", command=self.restart).pack(side="right")

        self.nb = ttk.Notebook(root)
        self.nb.pack(fill="both", expand=True, padx=6, pady=6)
        self._build_accounts_tab()
        self._build_settings_tab()
        self._build_run_tab()
        self._build_viking_tab()

        self.refresh_account_list(select=0)
        self.scan_games(silent=True)
        evony_bot.watch_hotkeys({config.HOTKEY_NAME: self._hotkey_stop,
                                 config.JUMP_DONE_HOTKEY: self._hotkey_jump})
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(300, self._poll)

    # ======================================================
    # TAB TÀI KHOẢN & ĐẠO QUÂN
    # ======================================================
    def _build_accounts_tab(self):
        tab = ttk.Frame(self.nb, padding=6)
        self.nb.add(tab, text="Tài khoản & đạo quân")

        left = ttk.Frame(tab)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Tài khoản (thứ tự = thứ tự chạy)").pack(anchor="w")
        self.acc_list = tk.Listbox(left, width=26, height=20, exportselection=False)
        self.acc_list.pack(fill="y", expand=True)
        self.acc_list.bind("<<ListboxSelect>>", lambda e: self._on_select_account())
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=4)
        for text, cmd in [("Thêm", self.add_account), ("Nhân bản", self.duplicate_account),
                          ("Xóa", self.delete_account), ("▲", lambda: self.move_account(-1)),
                          ("▼", lambda: self.move_account(1))]:
            ttk.Button(btns, text=text, width=len(text) + 3 if len(text) > 1 else 3,
                       command=cmd).pack(side="left", padx=1)

        right = ttk.Frame(tab, padding=(10, 0, 0, 0))
        right.pack(side="left", fill="both", expand=True)

        row = ttk.Frame(right)
        row.pack(fill="x")
        self.name_var = tk.StringVar()
        self.user_var = tk.StringVar()
        self.enabled_var = tk.BooleanVar()
        ttk.Label(row, text="Tên:").pack(side="left")
        ttk.Entry(row, textvariable=self.name_var, width=22).pack(side="left", padx=(2, 12))
        ttk.Label(row, text="User Windows chạy game:").pack(side="left")
        self.user_combo = ttk.Combobox(row, textvariable=self.user_var, width=20)
        self.user_combo.pack(side="left", padx=2)
        ttk.Button(row, text="Quét game đang mở", command=self.scan_games).pack(side="left", padx=4)
        ttk.Checkbutton(row, text="Bật (cho chạy)", variable=self.enabled_var).pack(side="left", padx=8)

        row = ttk.Frame(right)
        row.pack(fill="x", pady=(6, 2))
        self.city_x = tk.StringVar()
        self.city_y = tk.StringVar()
        ttk.Label(row, text="Thành đang ở   X:").pack(side="left")
        ttk.Entry(row, textvariable=self.city_x, width=6).pack(side="left")
        ttk.Label(row, text=" Y:").pack(side="left")
        ttk.Entry(row, textvariable=self.city_y, width=6).pack(side="left")
        ttk.Label(row, text="  (để trống nếu chưa biết - bot tự cập nhật sau mỗi lần bạn nhảy)",
                  foreground="#666").pack(side="left")
        self.game_label = ttk.Label(right, text="", foreground="#666")
        self.game_label.pack(anchor="w")

        row = ttk.Frame(right)
        row.pack(fill="x", pady=(4, 6))
        self.folder_var = tk.StringVar()
        ttk.Label(row, text="Thư mục ảnh đạo quân (templates/...):").pack(side="left")
        self.folder_combo = ttk.Combobox(row, textvariable=self.folder_var, width=16,
                                         postcommand=self._refresh_folder_choices)
        self.folder_combo.pack(side="left", padx=4)
        self.folder_label = ttk.Label(row, text="", foreground="#666")
        self.folder_label.pack(side="left", padx=4)

        for var in (self.name_var, self.user_var, self.enabled_var, self.city_x, self.city_y,
                    self.folder_var):
            var.trace_add("write", lambda *_: self._on_account_field())

        self.army_nb = ttk.Notebook(right)
        self.army_nb.pack(fill="both", expand=True)
        self.level_vars = {}
        self.army_summary = {}
        self.power_vars = {}      # đạo -> StringVar lực chiến boss tối đa ("300M")
        self.power_labels = {}
        self.prio_vars = {}       # đạo -> BooleanVar "đánh theo thứ tự ưu tiên"
        self.prio_lists = {}      # đạo -> Listbox thứ tự ưu tiên
        self._prio_memory = {}    # (id tài khoản, đạo) -> thứ tự lúc tắt (bật lại thì dùng lại)
        for n in accounts.ARMY_NUMBERS:
            self._build_army_tab(n)

    def _build_army_tab(self, n):
        tab = ttk.Frame(self.army_nb, padding=4)
        self.army_nb.add(tab, text=f"Đạo {n}")
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Button(top, text="Bỏ chọn hết", command=lambda: self._clear_army(n)).pack(side="left")
        ttk.Label(top, text="   Lực chiến boss tối đa:").pack(side="left")
        var = tk.StringVar()
        self.power_vars[n] = var
        ttk.Entry(top, textvariable=var, width=8).pack(side="left", padx=2)
        self.power_labels[n] = ttk.Label(top, text="", width=12)
        self.power_labels[n].pack(side="left")
        var.trace_add("write", lambda *_: self._on_power(n))
        ttk.Label(top, text=f"  Đạo {n} = nút March{n}.png trên màn hình Hành quân. "
                            f"Bấm số level để chọn / bỏ. • = có ảnh nhãn để kiểm tra boss còn tồn tại.",
                  foreground="#666").pack(side="left")
        self.army_summary[n] = ttk.Label(tab, text="", wraplength=900)
        self.army_summary[n].pack(anchor="w", pady=4)

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        self._build_priority_panel(body, n).pack(side="right", fill="y", padx=(6, 0))
        sf = ScrollFrame(body)
        sf.pack(side="left", fill="both", expand=True)
        row = 0
        for cat, levels in boss_catalog.CATALOG:
            ttk.Label(sf.inner, text=cat, width=17).grid(row=row, column=0, sticky="w", pady=1)
            ttk.Button(sf.inner, text="Tất cả", width=6,
                       command=lambda c=cat: self._toggle_row(n, c)).grid(row=row, column=1, padx=4)
            for i, lv in enumerate(levels):
                var = tk.BooleanVar()
                key = (n, cat, lv)
                self.level_vars[key] = var
                var.trace_add("write", lambda *_, k=key: self._on_level(k))
                label = config.BOSS_LABELS.get((cat, lv))
                has_label = bool(label and boss_list.find_image_file(label))
                tk.Checkbutton(sf.inner, text=f"{lv}•" if has_label else str(lv), variable=var,
                               indicatoron=False, width=3, selectcolor=PIP_ON).grid(
                    row=row + i // LEVELS_PER_ROW, column=2 + i % LEVELS_PER_ROW, padx=1, pady=1)
            row += (len(levels) - 1) // LEVELS_PER_ROW + 1   # "Boss" 23 level -> 2 dòng

    def _build_priority_panel(self, parent, n):
        box = ttk.LabelFrame(parent, text="Thứ tự ưu tiên", padding=6)
        var = tk.BooleanVar()
        self.prio_vars[n] = var
        ttk.Checkbutton(box, text="Đánh theo thứ tự này", variable=var,
                        command=lambda: self._on_priority_toggle(n)).pack(anchor="w")
        ttk.Label(box, foreground="#666", justify="left", text=(
            "Bật: boss ở trên đánh trước, cùng hạng\n"
            "thì con gần trước.\n"
            "Tắt: boss gần trước.\n"
            "Xếp lại thứ tự = tự bật.")).pack(anchor="w", pady=(2, 4))
        frame = ttk.Frame(box)
        frame.pack(fill="both", expand=True)
        lb = tk.Listbox(frame, width=30, exportselection=False, activestyle="none")
        bar = ttk.Scrollbar(frame, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        self.prio_lists[n] = lb
        btns = ttk.Frame(box)
        btns.pack(fill="x", pady=(4, 0))
        for text, where in (("⤒ Đầu", "top"), ("▲", -1), ("▼", 1), ("⤓ Cuối", "bottom")):
            ttk.Button(btns, text=text, width=6 if len(text) > 1 else 3,
                       command=lambda w=where: self._move_priority(n, w)).pack(side="left", padx=1)
        return box

    def _refresh_priority(self, n, select=None):
        lb = self.prio_lists[n]
        lb.delete(0, "end")
        acc = self.current
        if acc is None:
            return
        on = acc.uses_priority(n)
        self.prio_vars[n].set(on)
        for i, (cat, lv) in enumerate(acc.priority_order(n)):
            lb.insert("end", f"{i + 1:>2}. {cat} Lv.{lv}" if on else f"     {cat} Lv.{lv}")
        lb.configure(foreground="black" if on else "#888")
        if select is not None and lb.size():
            lb.selection_set(select)
            lb.see(select)

    def _on_priority_toggle(self, n):
        acc = self.current
        if acc is None:
            return
        mem_key = (id(acc), n)
        if self.prio_vars[n].get():
            order = acc.priority_order(n)
            if not order:   # đạo chưa chọn boss nào
                self.prio_vars[n].set(False)
                return
            acc.priority[n] = self._prio_memory.pop(mem_key, None) or order
        else:
            self._prio_memory[mem_key] = acc.priority_order(n)
            acc.priority.pop(n, None)
        self._refresh_priority(n)
        self._update_army_summary(n)
        self._mark_dirty()

    def _move_priority(self, n, where):
        """where: 'top' / 'bottom' / -1 (lên 1) / +1 (xuống 1). Xếp lại = bật ưu tiên."""
        acc = self.current
        sel = self.prio_lists[n].curselection()
        if acc is None or not sel:
            return
        order = acc.priority_order(n)
        i = sel[0]
        item = order.pop(i)
        j = (0 if where == "top" else len(order) if where == "bottom"
             else max(0, min(len(order), i + where)))
        order.insert(j, item)
        acc.priority[n] = order
        self._prio_memory.pop((id(acc), n), None)
        self._refresh_priority(n, select=j)
        self._update_army_summary(n)
        self._mark_dirty()

    def refresh_account_list(self, select=None):
        self.acc_list.delete(0, "end")
        for acc in self.accounts:
            self.acc_list.insert("end", self._account_title(acc))
        if select is not None and self.accounts:
            select = max(0, min(select, len(self.accounts) - 1))
            self.acc_list.selection_clear(0, "end")
            self.acc_list.selection_set(select)
            self._on_select_account()
        self.refresh_run_accounts()
        self.count_var.set(str(sum(a.enabled for a in self.accounts)))

    @staticmethod
    def _account_title(acc):
        return f"{'' if acc.enabled else '(tắt) '}{acc.name}"

    def _selected_index(self):
        sel = self.acc_list.curselection()
        return sel[0] if sel else None

    def _on_select_account(self):
        i = self._selected_index()
        if i is None:
            return
        self.current = self.accounts[i]
        self._load_editor()

    def _load_editor(self):
        acc = self.current
        self._loading = True
        try:
            self.name_var.set(acc.name)
            self.user_var.set(acc.user or getpass.getuser())
            self.enabled_var.set(acc.enabled)
            self.folder_var.set(acc.image_folder)
            self._load_city()
            for (n, cat, lv), var in self.level_vars.items():
                var.set(lv in acc.armies.get(n, {}).get(cat, ()))
            for n, var in self.power_vars.items():
                var.set(acc.max_power.get(n, config.DEFAULT_MAX_POWER))
        finally:
            self._loading = False
        for n in self.power_vars:
            self._show_power(n)
        for n in accounts.ARMY_NUMBERS:
            self._update_army_summary(n)
            self._refresh_priority(n)
        self._update_game_label()
        self._update_folder_label()

    def _refresh_folder_choices(self):
        self.folder_combo["values"] = accounts.list_image_folders()

    def _update_folder_label(self):
        if self.current is None:
            return
        acc = self.current
        folder = acc.army_dir()
        if not folder:
            self.folder_label.configure(
                text="✗ chưa có thư mục -> không kiểm tra đạo quân đã về (để trống = dùng thư mục "
                     "trùng tên tài khoản)", foreground="#b03030")
            return
        parts = [f"Đạo {n} {'✓' if acc.army_state_images(n) else '✗'}" for n in accounts.ARMY_NUMBERS]
        missing = any(not acc.army_state_images(n) for n in accounts.ARMY_NUMBERS)
        self.folder_label.configure(
            text=f"dùng templates/{os.path.basename(folder)}: " + ", ".join(parts)
                 + (" (✗ = thiếu Ready.png / Waiting.png)" if missing else ""),
            foreground="#b36b00" if missing else "#2a7d2a")

    def _load_city(self):
        city = self.current.city if self.current else None
        was = self._loading
        self._loading = True
        self.city_x.set(str(city[0]) if city else "")
        self.city_y.set(str(city[1]) if city else "")
        self._loading = was

    def _on_account_field(self):
        if self._loading or self.current is None:
            return
        acc = self.current
        acc.name = self.name_var.get().strip() or "?"
        acc.user = self.user_var.get().strip()
        acc.enabled = self.enabled_var.get()
        acc.image_folder = self.folder_var.get().strip()
        self._update_folder_label()
        x, y = self.city_x.get().strip(), self.city_y.get().strip()
        if not x and not y:
            acc.city = None
        elif x.isdigit() and y.isdigit():
            acc.city = (int(x), int(y))
        i = self._selected_index()
        if i is not None:
            self.acc_list.delete(i)
            self.acc_list.insert(i, self._account_title(acc))
            self.acc_list.selection_set(i)
        self._update_game_label()
        self.refresh_run_accounts()
        self.count_var.set(str(sum(a.enabled for a in self.accounts)))
        self._mark_dirty()

    def _on_level(self, key):
        if self._loading or self.current is None:
            return
        n, cat, lv = key
        chosen = self.current.armies.setdefault(n, {})
        levels = chosen.setdefault(cat, set())
        if self.level_vars[key].get():
            levels.add(lv)
        else:
            levels.discard(lv)
        if not levels:
            del chosen[cat]
        self._update_army_summary(n)
        self._refresh_priority(n)
        self._mark_dirty()

    def _on_power(self, n):
        if self._loading or self.current is None:
            return
        text = self.power_vars[n].get().strip().upper()
        if boss_popup.parse_power(text) is not None:
            self.current.max_power[n] = text
            self._mark_dirty()
        self._show_power(n)

    def _show_power(self, n):
        value = boss_popup.parse_power(self.power_vars[n].get())
        if value is None:
            self.power_labels[n].configure(text="✗ vd 300M", foreground="#b03030")
        else:
            self.power_labels[n].configure(text=f"= {value:,.0f}".replace(",", "."),
                                           foreground="#666")

    def _toggle_row(self, n, cat):
        keys = [(n, cat, lv) for lv in boss_catalog.LEVELS[cat]]
        target = not all(self.level_vars[k].get() for k in keys)
        for k in keys:
            self.level_vars[k].set(target)

    def _clear_army(self, n):
        for (army, _cat, _lv), var in self.level_vars.items():
            if army == n and var.get():
                var.set(False)

    def _update_army_summary(self, n):
        if self.current is None:
            return
        count = sum(len(v) for v in self.current.armies.get(n, {}).values())
        self.army_nb.tab(n - 1, text=f"Đạo {n} ({count})" if count else f"Đạo {n}")
        self.army_summary[n].configure(
            text=f"Đạo {n} đánh: {self.current.army_summary(n)}"
                 + ("  (theo thứ tự ưu tiên)" if self.current.uses_priority(n) else ""))

    def scan_games(self, silent=False):
        try:
            users = window_locator.running_users()
        except Exception as e:
            if not silent:
                messagebox.showerror("Lỗi", f"Không đọc được danh sách game: {e}")
            return
        known = {a.windows_user for a in self.accounts}
        self.user_combo["values"] = sorted(set(users) | known, key=str.lower)
        self._users_cache = (time.time(), {u.lower() for u in users})
        self._update_game_label(users)
        self.refresh_run_accounts()
        if not users and not silent:
            messagebox.showinfo("Quét game", "Không thấy evony.exe nào đang chạy.")

    def _update_game_label(self, running=None):
        if self.current is None:
            return
        try:
            running = running if running is not None else window_locator.running_users()
        except Exception:
            running = []
        user = self.current.windows_user
        if user.lower() in {u.lower() for u in running}:
            self.game_label.configure(text=f"✓ Đang có game chạy dưới user '{user}'",
                                      foreground="#2a7d2a")
        else:
            self.game_label.configure(text=f"✗ Không thấy game chạy dưới user '{user}' "
                                           f"(mở bằng quick_launch rồi bấm Quét)",
                                      foreground="#b03030")

    def add_account(self):
        used = {a.windows_user.lower() for a in self.accounts}
        try:
            free = [u for u in window_locator.running_users() if u.lower() not in used]
        except Exception:
            free = []
        acc = accounts.Account(f"Tài khoản {len(self.accounts) + 1}", user=free[0] if free else "")
        self.accounts.append(acc)
        self._mark_dirty()
        self.refresh_account_list(select=len(self.accounts) - 1)

    def duplicate_account(self):
        if self.current is None:
            return
        acc = copy.deepcopy(self.current)
        acc.name += " (bản sao)"
        acc.user, acc.city, acc.image_folder = "", None, ""
        self.accounts.append(acc)
        self._mark_dirty()
        self.refresh_account_list(select=len(self.accounts) - 1)

    def delete_account(self):
        i = self._selected_index()
        if i is None:
            return
        if not messagebox.askyesno("Xóa tài khoản", f"Xóa '{self.accounts[i].name}'?"):
            return
        del self.accounts[i]
        self.current = None
        self._mark_dirty()
        self.refresh_account_list(select=i)

    def move_account(self, step):
        i = self._selected_index()
        if i is None or not 0 <= i + step < len(self.accounts):
            return
        self.accounts[i], self.accounts[i + step] = self.accounts[i + step], self.accounts[i]
        self._mark_dirty()
        self.refresh_account_list(select=i + step)

    # ======================================================
    # TAB CÀI ĐẶT
    # ======================================================
    def _build_settings_tab(self):
        tab = ttk.Frame(self.nb, padding=12)
        self.nb.add(tab, text="Cài đặt")
        self.setting_vars = {}
        for r, (name, label, lo, hi, hint) in enumerate(SETTING_FIELDS):
            var = tk.StringVar(value=str(getattr(self.settings, name)))
            self.setting_vars[name] = var
            ttk.Label(tab, text=label).grid(row=2 * r, column=0, sticky="w", pady=(8, 0))
            ttk.Spinbox(tab, from_=lo, to=hi, textvariable=var, width=8).grid(
                row=2 * r, column=1, sticky="w", padx=8, pady=(8, 0))
            ttk.Label(tab, text=hint, foreground="#666").grid(row=2 * r + 1, column=0,
                                                              columnspan=2, sticky="w")
            var.trace_add("write", lambda *_, n=name, a=lo, b=hi: self._on_setting(n, a, b))
        ttk.Label(tab, foreground="#666", justify="left", text=(
            "\nThay đổi ở đây và ở bảng chọn boss có hiệu lực ngay cả khi bot đang chạy.\n"
            "Ảnh nhãn boss (vòng số level + tên trên bản đồ) để kiểm tra boss còn tồn tại: chụp, đặt\n"
            "vào templates/, rồi khai báo (loại, level) -> tên file trong BOSS_LABELS của config.py.\n"
            "Level có ảnh nhãn hiện dấu • trong bảng chọn boss. Chưa có ảnh -> bot không kiểm tra,\n"
            "click thẳng vào giữa màn hình.")
        ).grid(row=2 * len(SETTING_FIELDS), column=0, columnspan=2, sticky="w")

    def _on_setting(self, name, lo, hi):
        text = self.setting_vars[name].get().strip()
        if text.isdigit() and lo <= int(text) <= hi:
            setattr(self.settings, name, int(text))
            self._mark_dirty()

    # ======================================================
    # TAB CHẠY BOT
    # ======================================================
    def _build_run_tab(self):
        tab = ttk.Frame(self.nb, padding=6)
        self.nb.add(tab, text="Chạy bot")
        self.run_tab = tab

        top = ttk.Frame(tab)
        top.pack(fill="x")
        self.start_btn = ttk.Button(top, text="▶ Bắt đầu", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(top, text="■ Dừng", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=4)
        self.preview_btn = ttk.Button(top, text="Xem kế hoạch (không click)", command=self.preview)
        self.preview_btn.pack(side="left", padx=4)
        self.zoom_btn = ttk.Button(top, text="Đưa zoom về mặc định (M)", command=self.reset_zoom)
        self.zoom_btn.pack(side="left", padx=4)
        ttk.Label(top, foreground="#666", text=(
            f"   {config.HOTKEY_NAME} = dừng bot, {config.JUMP_DONE_HOTKEY} = đã nhảy xong. "
            "Kéo chuột vào góc màn hình chính cũng dừng.")).pack(side="left")

        pick = ttk.LabelFrame(tab, text="Tài khoản sẽ chạy (áp dụng khi bấm Bắt đầu)", padding=6)
        pick.pack(fill="x", pady=(6, 0))
        row = ttk.Frame(pick)
        row.pack(fill="x")
        ttk.Label(row, text="Số tài khoản:").pack(side="left")
        self.count_var = tk.StringVar(value=str(sum(a.enabled for a in self.accounts)))
        ttk.Spinbox(row, from_=0, to=99, width=4, textvariable=self.count_var).pack(side="left", padx=4)
        self.pick_buttons = [
            ttk.Button(row, text="Chọn N tài khoản đầu (ưu tiên đang mở game)",
                       command=self.pick_first_n),
            ttk.Button(row, text="Chọn tất cả", command=lambda: self._set_all_enabled(True)),
            ttk.Button(row, text="Bỏ hết", command=lambda: self._set_all_enabled(False)),
        ]
        for b in self.pick_buttons:
            b.pack(side="left", padx=2)
        self.pick_summary = ttk.Label(row, text="")
        self.pick_summary.pack(side="left", padx=10)
        self.pick_list = ttk.Frame(pick)
        self.pick_list.pack(fill="x", pady=(4, 0))
        self.pick_checks = []
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self._on_tab_changed())

        mode = ttk.LabelFrame(tab, text="Chế độ (đổi được cả khi bot đang chạy)", padding=6)
        mode.pack(fill="x", pady=(6, 0))
        self.no_jump_var = tk.BooleanVar(value=self.settings.no_jump)
        ttk.Checkbutton(mode, text="Không nhảy thành - đánh boss từ vị trí thành hiện tại",
                        variable=self.no_jump_var, command=self._on_no_jump).pack(side="left")
        self.mode_hint = ttk.Label(mode, foreground="#666", text="")
        self.mode_hint.pack(side="left", padx=8)
        self._update_mode_hint()

        jump = ttk.LabelFrame(tab, text="Dịch chuyển thành", padding=6)
        jump.pack(fill="x", pady=6)
        self.jump_label = tk.Label(jump, text="Không có yêu cầu.", font=("Segoe UI", 12, "bold"),
                                   anchor="w")
        self.jump_label.pack(side="left", fill="x", expand=True)
        self.jump_no_btn = ttk.Button(jump, text="Không nhảy, đánh từ chỗ cũ",
                                      command=lambda: self._answer_jump(False), state="disabled")
        self.jump_no_btn.pack(side="right")
        self.jump_yes_btn = ttk.Button(jump, text=f"Đã nhảy xong ({config.JUMP_DONE_HOTKEY})",
                                       command=lambda: self._answer_jump(True), state="disabled")
        self.jump_yes_btn.pack(side="right", padx=4)

        self.tree = ttk.Treeview(tab, columns=[c for c, _, _ in STATUS_COLUMNS],
                                 show="headings", height=6)
        for col, text, width in STATUS_COLUMNS:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor="w")
        self.tree.pack(fill="x")

        # Log bên trái, thống kê bên phải (kéo vạch giữa để đổi độ rộng)
        paned = ttk.PanedWindow(tab, orient="horizontal")
        paned.pack(fill="both", expand=True, pady=(6, 0))
        log_frame = ttk.Frame(paned)
        self.log_text = scrolledtext.ScrolledText(log_frame, font=("Consolas", 9), state="disabled")
        self.log_text.pack(fill="both", expand=True)
        paned.add(log_frame, weight=3)
        paned.add(self._build_stats_panel(paned), weight=2)
        self.log_text.tag_configure("warn", foreground="#b36b00")
        self.log_text.tag_configure("err", foreground="#c00000")

    # ======================================================
    # TAB SOLO VIKING
    # ======================================================
    def _build_viking_tab(self):
        tab = ttk.Frame(self.nb, padding=6)
        self.nb.add(tab, text="Viking")
        self.viking_tab = tab
        top = ttk.Frame(tab)
        top.pack(fill="x")
        self.vk_start_btn = ttk.Button(top, text="▶ Bắt đầu solo Viking", command=self.start_viking)
        self.vk_start_btn.pack(side="left")
        self.vk_stop_btn = ttk.Button(top, text="■ Dừng", command=self.stop_viking, state="disabled")
        self.vk_stop_btn.pack(side="left", padx=4)
        ttk.Label(top, text="   Ảnh màn hình (templates/Vikings/...):").pack(side="left")
        displays = viking.list_displays()
        if self.settings.viking_display not in displays:
            self.settings.viking_display = displays[0] if displays else ""
        self.vk_display = tk.StringVar(value=self.settings.viking_display)
        self.vk_display_cb = ttk.Combobox(top, textvariable=self.vk_display, values=displays,
                                          state="readonly", width=16,
                                          postcommand=lambda: self.vk_display_cb.configure(
                                              values=viking.list_displays()))
        self.vk_display_cb.pack(side="left", padx=4)
        self.vk_display_label = ttk.Label(top, text="")
        self.vk_display_label.pack(side="left")
        self.vk_display.trace_add("write", lambda *_: self._on_viking_display())
        top = ttk.Frame(tab)
        top.pack(fill="x", pady=(4, 0))
        ttk.Label(top, foreground="#666", text=(
            f"   {config.HOTKEY_NAME} = dừng. Chọn sẵn chế độ (Hard/Hell) TRONG GAME cho khớp - "
            "bot không tự đổi chế độ.")).pack(side="left")
        ttk.Label(tab, foreground="#666", justify="left", text=(
            "Mỗi lượt: Triệu hồi -> bấm con Viking -> Tấn công -> Tấn công (thể lực) -> March1 -> "
            f"Hành quân, rồi {config.VIKING_RECHECK}s sau tìm lại nút Triệu hồi.\n"
            "Bot không đọc level trong game: mỗi lần Hành quân = xong 1 level, 'Level đánh tiếp' tự "
            "tăng 1 và được lưu. Đánh xong 'Level tối đa' -> tài khoản đó dừng (tránh quân bị thương).\n"
            "Lỗi giữa chừng (không thấy nút / bấm không được) -> tài khoản đó DỪNG, giữ nguyên màn hình "
            "để bạn tự xử lý (nút Triệu hồi sẽ không hiện lại)."
        )).pack(anchor="w", pady=(6, 4))
        self.vk_grid = ttk.LabelFrame(tab, text="Tài khoản", padding=6)
        self.vk_grid.pack(fill="x")
        self.vk_rows = {}
        self._update_viking_display_label()
        self.vk_log = scrolledtext.ScrolledText(tab, font=("Consolas", 9), state="disabled", height=12)
        self.vk_log.pack(fill="both", expand=True, pady=(6, 0))
        self.vk_log.tag_configure("warn", foreground="#b36b00")
        self.vk_log.tag_configure("err", foreground="#c00000")
        self._refresh_viking_rows()

    def _refresh_viking_rows(self):
        """Vẽ lại bảng tài khoản của tab Viking (khi danh sách tài khoản đổi)."""
        for w in self.vk_grid.winfo_children():
            w.destroy()
        self.vk_rows = {}
        for c, text in enumerate(("Chạy", "Tài khoản", "Chế độ", "Level đánh tiếp", "Level tối đa",
                                  "Còn", "Trạng thái")):
            ttk.Label(self.vk_grid, text=text, font=("Segoe UI", 9, "bold")).grid(
                row=0, column=c, sticky="w", padx=4)
        modes = [m.capitalize() for m in accounts.VIKING_MODES]
        for i, acc in enumerate(self.accounts, start=1):
            v = acc.viking
            row = types.SimpleNamespace(
                on=tk.BooleanVar(value=v["on"]), mode=tk.StringVar(value=v["mode"].capitalize()),
                nxt=tk.StringVar(value=str(acc.viking_levels[0])),
                mx=tk.StringVar(value=str(acc.viking_levels[1])), loading=False)
            row.on_cb = ttk.Checkbutton(self.vk_grid, variable=row.on)
            row.on_cb.grid(row=i, column=0, padx=4)
            ttk.Label(self.vk_grid, text=acc.name, width=16).grid(row=i, column=1, sticky="w", padx=4)
            row.mode_cb = ttk.Combobox(self.vk_grid, textvariable=row.mode, values=modes,
                                       state="readonly", width=7)
            row.mode_cb.grid(row=i, column=2, padx=4)
            row.nxt_sb = ttk.Spinbox(self.vk_grid, from_=1, to=accounts.VIKING_MAX_LEVEL,
                                     textvariable=row.nxt, width=5)
            row.nxt_sb.grid(row=i, column=3, padx=4, sticky="w")
            row.mx_sb = ttk.Spinbox(self.vk_grid, from_=1, to=accounts.VIKING_MAX_LEVEL,
                                    textvariable=row.mx, width=5)
            row.mx_sb.grid(row=i, column=4, padx=4, sticky="w")
            row.left = ttk.Label(self.vk_grid, text="", width=10)
            row.left.grid(row=i, column=5, sticky="w", padx=4)
            row.status = ttk.Label(self.vk_grid, text="", foreground="#666")
            row.status.grid(row=i, column=6, sticky="w", padx=4)
            row.on.trace_add("write", lambda *_, a=acc, r=row: self._on_viking_field(a, r, "on"))
            row.mode.trace_add("write", lambda *_, a=acc, r=row: self._on_viking_field(a, r, "mode"))
            for var in (row.nxt, row.mx):
                var.trace_add("write", lambda *_, a=acc, r=row: self._on_viking_field(a, r, "levels"))
            self.vk_rows[acc.name] = (acc, row)
            self._update_viking_left(acc, row)
        self._update_buttons()

    def _on_viking_field(self, acc, row, what):
        if row.loading:
            return
        v = acc.viking
        if what == "on":
            v["on"] = row.on.get()
        elif what == "mode":
            v["mode"] = row.mode.get().lower()
            self._load_viking_levels(acc, row)   # mỗi chế độ có level riêng
        else:
            a, b = row.nxt.get().strip(), row.mx.get().strip()
            if not (a.isdigit() and b.isdigit()):
                return
            lv = acc.viking_levels
            lv[0] = max(1, min(accounts.VIKING_MAX_LEVEL + 1, int(a)))
            lv[1] = max(1, min(accounts.VIKING_MAX_LEVEL, int(b)))
        self._update_viking_left(acc, row)
        self._mark_dirty()

    def _load_viking_levels(self, acc, row):
        row.loading = True
        row.nxt.set(str(acc.viking_levels[0]))
        row.mx.set(str(acc.viking_levels[1]))
        row.loading = False

    @staticmethod
    def _update_viking_left(acc, row):
        left = acc.viking_left()
        row.left.configure(text=f"{left} level" if left else "xong",
                           foreground="#2a7d2a" if left else "#999")

    def _viking_running(self):
        return self.viking_thread is not None and self.viking_thread.is_alive()

    def _on_viking_display(self):
        if self.vk_display.get() != self.settings.viking_display:
            self.settings.viking_display = self.vk_display.get()
            self._mark_dirty()
        self._update_viking_display_label()

    def _update_viking_display_label(self):
        display = self.settings.viking_display
        if not display:
            self.vk_display_label.configure(text="✗ chưa có thư mục ảnh nào", foreground="#b03030")
            return
        missing = viking.missing_images(display)
        ready = os.path.isfile(os.path.join(config.VIKING_DIR, display, "March1", "Ready.png"))
        if missing:
            self.vk_display_label.configure(text=f"✗ thiếu {', '.join(missing)}", foreground="#b03030")
        else:
            self.vk_display_label.configure(
                text="✓ đủ ảnh" + (", có March1/Ready+Waiting" if ready else
                                   " (Ready/Waiting lấy từ thư mục của tài khoản)"),
                foreground="#2a7d2a")

    def start_viking(self):
        if self._bot_running() or self._tool_running() or self._viking_running():
            return
        chosen = [a for a in self.accounts if a.viking["on"]]
        if not chosen:
            messagebox.showerror("Chưa chọn tài khoản", "Hãy tick 'Chạy' cho ít nhất 1 tài khoản.")
            return
        missing = viking.missing_images(self.settings.viking_display)
        if missing:
            messagebox.showerror("Thiếu ảnh", f"Thư mục templates/Vikings/{self.settings.viking_display} "
                                              f"thiếu: {', '.join(missing)}")
            return
        bad = [a.name for a in chosen if a.viking_levels[0] > a.viking_levels[1]]
        if bad and not messagebox.askyesno(
                "Đã tới level tối đa", f"{', '.join(bad)} đã đánh tới level tối đa nên sẽ không đánh. "
                                       f"Vẫn chạy các tài khoản còn lại?"):
            return
        self.save()
        self.viking = viking.VikingBot(self.accounts, on_change=lambda: self.ui_queue.put("viking"),
                                       display=self.settings.viking_display)

        def _run(bot):
            try:
                bot.run()
            except Exception as e:
                logger.warning(f"Solo Viking dừng: {type(e).__name__}: {e}")
            finally:
                self.ui_queue.put("viking_stopped")

        self.viking_thread = threading.Thread(target=_run, args=(self.viking,), daemon=True)
        self.viking_thread.start()
        self._update_buttons()

    def stop_viking(self):
        if self.viking:
            logger.warning("Đang dừng solo Viking...")
            self.viking.stop()

    def _update_viking_status(self):
        """Đọc level / trạng thái bot Viking vừa cập nhật lên bảng."""
        rows = {name: (nxt, mx, status) for name, _m, nxt, mx, status in
                (self.viking.snapshot() if self.viking else [])}
        for name, (acc, row) in self.vk_rows.items():
            if name in rows:
                self._load_viking_levels(acc, row)
                self._update_viking_left(acc, row)
                row.status.configure(text=rows[name][2])

    # -------------------- thống kê boss đã đánh --------------------
    def _build_stats_panel(self, parent):
        box = ttk.LabelFrame(parent, text="Boss đã đánh (số lần bấm Hành quân)", padding=4)
        row = ttk.Frame(box)
        row.pack(fill="x")
        ttk.Label(row, text="Thời gian:").pack(side="left")
        self.stats_period = tk.StringVar(value="Hôm nay")
        cb = ttk.Combobox(row, textvariable=self.stats_period, values=STATS_PERIODS,
                          state="readonly", width=14)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._refresh_stats())
        self.stats_zero = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="Hiện level đã chọn mà chưa đánh", variable=self.stats_zero,
                        command=self._refresh_stats).pack(side="left", padx=6)

        frame = ttk.Frame(box)
        frame.pack(fill="both", expand=True, pady=(4, 0))
        tree = ttk.Treeview(frame, columns=("count", "armies", "last"), show="tree headings")
        for col, text, width, anchor in (("#0", "Tài khoản / boss", 165, "w"),
                                         ("count", "Số con", 50, "e"),
                                         ("armies", "Theo đạo", 175, "w"),
                                         ("last", "Lần cuối", 80, "w")):
            tree.heading(col, text=text, anchor=anchor)
            tree.column(col, width=width, minwidth=40, anchor=anchor, stretch=col == "#0")
        tree.tag_configure("acc", font=("Segoe UI", 9, "bold"))
        tree.tag_configure("zero", foreground="#999")
        bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        self.stats_tree = tree
        self.stats_note = ttk.Label(box, foreground="#666", text="")
        self.stats_note.pack(anchor="w", pady=(2, 0))
        return box

    def _stats_since(self):
        """Mốc thời gian (epoch) theo lựa chọn; None = chưa có phiên chạy."""
        period, now = self.stats_period.get(), time.time()
        if period == "Phiên chạy này":
            return self.session_start
        if period == "Hôm nay":
            lt = time.localtime(now)
            return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        return now - int(period.split()[0]) * 86400

    @staticmethod
    def _fmt_time(t):
        if not t:
            return ""
        same_day = time.strftime("%Y%m%d", time.localtime(t)) == time.strftime("%Y%m%d")
        return time.strftime("%H:%M" if same_day else "%d/%m %H:%M", time.localtime(t))

    @staticmethod
    def _fmt_armies(counter):
        return " ".join(f"Đ{a}:{n}" for a, n in sorted(counter.items()))

    def _refresh_stats(self, force=True):
        """Vẽ lại bảng thống kê (force=False: chỉ khi số liệu / lựa chọn / boss đã chọn đổi)."""
        since = self._stats_since()
        chosen = tuple((a.name, tuple(k for n in accounts.ARMY_NUMBERS for k in a.chosen_keys(n)))
                       for a in self.accounts)
        sig = (self.stats.version, self.stats_period.get(), self.stats_zero.get(),
               self.session_start, time.strftime("%Y%m%d%H"), chosen)   # giờ đổi -> mốc "Hôm nay"... đổi
        if not force and sig == self._stats_sig:
            return
        self._stats_sig = sig
        tree = self.stats_tree
        was_open = {tree.item(i, "text"): tree.item(i, "open") for i in tree.get_children()}
        top = tree.yview()[0]
        tree.delete(*tree.get_children())
        if since is None:
            self.stats_note.configure(text="Chưa bấm Bắt đầu từ lúc mở tool.")
            return
        data = self.stats.summary(since)
        names = [a.name for a in self.accounts] + sorted(n for n in data if n not in
                                                         {a.name for a in self.accounts})
        by_name = {a.name: a for a in self.accounts}
        grand = 0
        for name in names:
            entries = data.get(name, {})
            keys = set(entries)
            acc = by_name.get(name)
            if acc and self.stats_zero.get():
                keys |= {k for n in accounts.ARMY_NUMBERS for k in acc.chosen_keys(n)}
            if not keys:
                continue
            total = sum(e.count for e in entries.values())
            grand += total
            armies = sum((e.armies for e in entries.values()), Counter())
            last = max((e.last for e in entries.values()), default=0)
            parent = tree.insert("", "end", text=name, open=was_open.get(name, True), tags=("acc",),
                                 values=(total, self._fmt_armies(armies), self._fmt_time(last)))
            for cat, lv in sorted(keys, key=lambda k: (CATALOG_ORDER.get(k, 10 ** 6), str(k))):
                e = entries.get((cat, lv))
                text = (f"Lv.{lv} {e.name}" if e and cat == boss_catalog.BOSS_CATEGORY
                        else f"{cat} Lv.{lv}")
                tree.insert(parent, "end", text=text, tags=() if e else ("zero",),
                            values=(e.count, self._fmt_armies(e.armies), self._fmt_time(e.last))
                            if e else (0, "", ""))
        tree.yview_moveto(top)
        note = f"Tổng {grand} lần đánh."
        if self.stats.imported:
            note += f" (Lần đầu: đã nhập {self.stats.imported} lần đánh từ log cũ.)"
        self.stats_note.configure(text=note)

    # -------------------- chọn tài khoản sẽ chạy --------------------
    def _running_users_lower(self, force=False):
        """User Windows đang mở game (chữ thường), nhớ 3 giây cho đỡ quét liên tục."""
        now = time.time()
        if force or now - self._users_cache[0] > 3:
            try:
                users = {u.lower() for u in window_locator.running_users()}
            except Exception:
                users = set()
            self._users_cache = (now, users)
        return self._users_cache[1]

    def refresh_run_accounts(self):
        """Dựng lại danh sách ô chọn tài khoản ở tab Chạy bot."""
        for w in self.pick_list.winfo_children():
            w.destroy()
        self.pick_checks = []
        running = self._running_users_lower()
        for i, acc in enumerate(self.accounts):
            var = tk.BooleanVar(value=acc.enabled)
            game = "đang mở game" if acc.windows_user.lower() in running else "CHƯA mở game"
            cb = ttk.Checkbutton(self.pick_list, text=f"{acc.name} ({game})", variable=var,
                                 command=lambda a=acc, v=var: self._set_enabled(a, v.get()))
            cb.grid(row=i // 4, column=i % 4, sticky="w", padx=(0, 18), pady=1)
            cb.var = var
            self.pick_checks.append(cb)
        self._update_pick_summary()
        self._update_buttons()

    def _update_pick_summary(self):
        running = self._running_users_lower()
        chosen = [a for a in self.accounts if a.enabled]
        missing = sum(1 for a in chosen if a.windows_user.lower() not in running)
        text = f"Sẽ chạy {len(chosen)}/{len(self.accounts)} tài khoản"
        if missing:
            text += f" - {missing} tài khoản chưa mở game"
        self.pick_summary.configure(text=text, foreground="#b03030" if missing or not chosen
                                    else "#2a7d2a")

    def _set_enabled(self, acc, value):
        acc.enabled = value
        if acc is self.current:
            self._loading = True
            self.enabled_var.set(value)
            self._loading = False
        self._refresh_titles()
        self.count_var.set(str(sum(a.enabled for a in self.accounts)))
        self._update_pick_summary()
        self._mark_dirty()

    def _set_all_enabled(self, value):
        for acc in self.accounts:
            acc.enabled = value
        self._after_bulk_pick()

    def pick_first_n(self):
        """Bật N tài khoản đầu danh sách, ưu tiên tài khoản đang mở game; tắt các tài khoản khác."""
        text = self.count_var.get().strip()
        if not text.isdigit():
            messagebox.showerror("Số tài khoản", "Nhập số tài khoản cần chạy (0, 1, 2...).")
            return
        n = int(text)
        running = self._running_users_lower(force=True)
        order = ([a for a in self.accounts if a.windows_user.lower() in running]
                 + [a for a in self.accounts if a.windows_user.lower() not in running])
        chosen = {id(a) for a in order[:n]}
        for acc in self.accounts:
            acc.enabled = id(acc) in chosen
        self._after_bulk_pick()
        n_running = sum(1 for a in self.accounts if a.windows_user.lower() in running)
        if n > len(self.accounts):
            messagebox.showwarning("Số tài khoản", f"Chỉ có {len(self.accounts)} tài khoản - "
                                                   f"thêm tài khoản ở tab 'Tài khoản & đạo quân'.")
        elif n > n_running:
            messagebox.showwarning("Chưa đủ game", f"Chỉ {n_running} tài khoản đang mở game. "
                                                   f"{n - n_running} tài khoản còn lại chưa mở game "
                                                   f"(bot sẽ chờ tới khi thấy game).")

    def _after_bulk_pick(self):
        if self.current is not None:
            self._loading = True
            self.enabled_var.set(self.current.enabled)
            self._loading = False
        self._refresh_titles()
        self.refresh_run_accounts()
        self.count_var.set(str(sum(a.enabled for a in self.accounts)))
        self._mark_dirty()

    def _refresh_titles(self):
        """Cập nhật chữ '(tắt)' trong danh sách tài khoản, giữ nguyên dòng đang chọn."""
        sel = self._selected_index()
        for i, acc in enumerate(self.accounts):
            self.acc_list.delete(i)
            self.acc_list.insert(i, self._account_title(acc))
        if sel is not None:
            self.acc_list.selection_set(sel)

    def _on_tab_changed(self):
        if self.nb.select() == str(self.run_tab):
            self._running_users_lower(force=True)
            self.refresh_run_accounts()
            self._update_mode_hint()
        elif self.nb.select() == str(self.viking_tab) and not self._viking_running():
            self._refresh_viking_rows()   # danh sách tài khoản có thể vừa đổi

    def _on_no_jump(self):
        self.settings.no_jump = bool(self.no_jump_var.get())
        self._mark_dirty()
        self._update_mode_hint()

    def _update_mode_hint(self):
        limit = self.settings.max_march_seconds
        far = (f"Hành quân 1 chiều > {limit}s -> bỏ qua" if limit else
               "Không giới hạn thời gian hành quân") + " (tab Cài đặt)."
        if self.settings.no_jump:
            text = ("Có tọa độ thành (tab Tài khoản) -> đánh boss gần trước; "
                    "để trống -> theo thứ tự danh sách. " + far)
        else:
            text = "Chọn cụm boss, bot hỏi bạn nhảy thành khi cần. " + far
        self.mode_hint.configure(text=text)

    def _bot_running(self):
        return self.bot_thread is not None and self.bot_thread.is_alive()

    def _check_before_run(self):
        enabled = [a for a in self.accounts if a.enabled]
        if not enabled:
            messagebox.showerror("Chưa chọn tài khoản",
                                 "Hãy chọn ít nhất 1 tài khoản trong khung 'Tài khoản sẽ chạy'.")
            return False
        running = self._running_users_lower(force=True)
        missing = [a.name for a in enabled if a.windows_user.lower() not in running]
        if missing and not messagebox.askyesno(
                "Chưa mở game", f"Chưa thấy game của: {', '.join(missing)}.\n"
                                f"Bot sẽ bỏ qua các tài khoản này và tìm lại mỗi "
                                f"{config.ACCOUNT_RETRY_SECONDS}s. Vẫn chạy?"):
            return False
        users = [a.windows_user.lower() for a in enabled]
        dup = sorted({u for u in users if users.count(u) > 1})
        if dup:
            messagebox.showerror("Trùng user Windows",
                                 f"Nhiều tài khoản cùng user Windows: {', '.join(dup)}.\n"
                                 f"Mỗi tài khoản phải chạy game dưới 1 user khác nhau.")
            return False
        empty = [a.name for a in enabled if not any(a.armies.get(n) for n in accounts.ARMY_NUMBERS)]
        if empty and not messagebox.askyesno(
                "Chưa chọn boss", f"Chưa chọn boss cho đạo quân nào của: {', '.join(empty)}.\n"
                                  f"Các tài khoản này sẽ không đánh gì. Vẫn chạy?"):
            return False
        return True

    def start(self):
        if self._bot_running() or self._viking_running() or not self._check_before_run():
            return
        self.save()
        self.session_start = time.time()
        self.bot = evony_bot.MultiBot(self.settings, self.accounts,
                                      on_change=lambda: self.ui_queue.put("city"), stats=self.stats)
        self.bot_thread = threading.Thread(target=self._run_bot, args=(self.bot,), daemon=True)
        self.bot_thread.start()
        self.nb.select(self.run_tab)
        self._update_buttons()

    def _run_bot(self, bot):
        try:
            bot.run()
        except Exception as e:   # FailSafeException khi kéo chuột vào góc màn hình...
            logger.warning(f"Bot dừng: {type(e).__name__}: {e}")
        finally:
            self.ui_queue.put("stopped")

    def stop(self):
        if self.bot:
            logger.warning("Đang dừng bot...")
            self.bot.stop()

    def preview(self):
        if self._bot_running():
            messagebox.showinfo("Đang chạy", "Bot đang chạy - xem log bên dưới.")
            return
        self.save()
        bot = evony_bot.MultiBot(self.settings, self.accounts, stats=self.stats)
        self.preview_btn.configure(state="disabled")

        def _run():
            try:
                bot.preview()
            except Exception as e:
                logger.exception(f"Lỗi khi lập kế hoạch: {e}")
            finally:
                self.ui_queue.put("preview_done")

        threading.Thread(target=_run, daemon=True).start()
        self.nb.select(self.run_tab)

    def _tool_running(self):
        return self.tool_thread is not None and self.tool_thread.is_alive()

    def reset_zoom(self):
        """Đưa zoom bản đồ về mặc định cho các tài khoản đang chọn (M vào thành, M ra bản đồ)."""
        if self._bot_running() or self._tool_running() or self._viking_running():
            return
        if not any(a.enabled for a in self.accounts):
            messagebox.showerror("Chưa chọn tài khoản", "Hãy chọn ít nhất 1 tài khoản.")
            return
        self.tool_owner = types.SimpleNamespace(running=True)
        owner = self.tool_owner

        def _run():
            try:
                evony_bot.reset_zoom_accounts(self.accounts, owner)
            except Exception as e:
                logger.exception(f"Lỗi khi đưa zoom về mặc định: {e}")
            finally:
                self.ui_queue.put("tool_done")

        self.tool_thread = threading.Thread(target=_run, daemon=True)
        self.tool_thread.start()
        self.nb.select(self.run_tab)
        self._update_buttons()

    def _answer_jump(self, jumped):
        if self.bot:
            self.bot.answer_jump(jumped)

    # Phím tắt chạy ở luồng khác -> chỉ gọi hàm an toàn luồng của bot, không đụng Tk
    def _hotkey_stop(self):
        if self.bot and self.bot.running:
            self.bot.stop()
        if self.viking and self.viking.running:
            self.viking.stop()
        if self.tool_owner is not None:
            self.tool_owner.running = False

    def _hotkey_jump(self):
        if self.bot and self.bot.jump_request:
            self.bot.answer_jump(True)

    def _update_buttons(self):
        running = self._bot_running()
        vk_running = self._viking_running()
        busy = running or self._tool_running() or vk_running   # cùng dùng chuột thật -> 1 việc 1 lúc
        self.vk_start_btn.configure(state="disabled" if busy else "normal")
        self.vk_stop_btn.configure(state="normal" if vk_running else "disabled")
        vk_flag = ["disabled"] if vk_running else ["!disabled"]
        self.vk_display_cb.state(["disabled"] if vk_running else ["!disabled", "readonly"])
        for _acc, row in self.vk_rows.values():
            for w in (row.on_cb, row.nxt_sb, row.mx_sb):
                w.state(vk_flag)
            row.mode_cb.state(["disabled"] if vk_running else ["!disabled", "readonly"])
        self.start_btn.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.zoom_btn.configure(state="disabled" if busy else "normal")
        # Đang chạy thì không đổi được danh sách tài khoản (bot đã nhận danh sách lúc Bắt đầu)
        flag = ["disabled"] if running else ["!disabled"]
        for w in self.pick_buttons + self.pick_checks:
            w.state(flag)

    # ======================================================
    # CHUNG
    # ======================================================
    def _mark_dirty(self):
        self.dirty = True
        self.save_label.configure(text="* Có thay đổi chưa lưu", foreground="#b36b00")

    def save(self):
        try:
            accounts.save(self.settings, self.accounts)
        except Exception as e:
            messagebox.showerror("Không lưu được", str(e))
            return
        self.dirty = False
        self.save_label.configure(text=f"Đã lưu {config.SETTINGS_FILE}", foreground="#2a7d2a")

    def _append_log(self, lines):
        self._write_log(self.log_text, lines)
        # Tab Viking: dòng của bot Viking, hoặc mọi dòng khi đang chạy Viking (vd "Tìm thấy image")
        vk = lines if self._viking_running() else [l for l in lines if "Viking" in l or "VIKING" in l]
        if vk:
            self._write_log(self.vk_log, vk)

    @staticmethod
    def _write_log(widget, lines):
        widget.configure(state="normal")
        for line in lines:
            tag = "err" if "[ERROR]" in line else "warn" if "[WARNING]" in line else ""
            widget.insert("end", line + "\n", tag)
        extra = int(widget.index("end-1c").split(".")[0]) - MAX_LOG_LINES
        if extra > 0:
            widget.delete("1.0", f"{extra}.0")
        widget.configure(state="disabled")
        widget.see("end")

    def _poll(self):
        lines = []
        while not self.log_queue.empty():
            lines.append(self.log_queue.get_nowait())
        if lines:
            self._append_log(lines)

        while not self.ui_queue.empty():
            event = self.ui_queue.get_nowait()
            if event == "city":           # bot cập nhật vị trí thành sau khi bạn nhảy
                self.save()
                self._load_city()
            elif event == "preview_done":
                self.preview_btn.configure(state="normal")
            elif event == "viking":         # bot Viking vừa xong 1 level -> lưu level mới
                self.save()
            elif event == "viking_stopped":
                self._update_viking_status()
        if self._viking_running():
            self._update_viking_status()
        self._update_buttons()
        self._refresh_stats(force=False)

        if self.bot is not None:
            rows = self.bot.snapshot()
            items = self.tree.get_children()
            if len(items) != len(rows):
                self.tree.delete(*items)
                items = [self.tree.insert("", "end") for _ in rows]
            for item, row in zip(items, rows):
                self.tree.item(item, values=row)
            req = self.bot.jump_request
            if req:
                self.jump_label.configure(
                    text=f"[{req['account']}] Hãy dịch chuyển thành tới  X:{req['x']}  Y:{req['y']}"
                         f"  ({req['count']} boss) - mọi tài khoản đang tạm dừng",
                    fg="#c00000")
            else:
                self.jump_label.configure(text="Không có yêu cầu.", fg="black")
            state = "normal" if req else "disabled"
            self.jump_yes_btn.configure(state=state)
            self.jump_no_btn.configure(state=state)
        self.root.after(500, self._poll)

    def restart(self):
        """Lưu cấu hình, dừng bot (nếu đang chạy), mở lại tool để nạp code mới."""
        if self._bot_running() or self._tool_running() or self._viking_running():
            if not messagebox.askyesno("Khởi động lại", "Bot đang chạy. Dừng bot và khởi động lại tool?"):
                return
            if self.bot:
                self.bot.stop()
            if self.viking:
                self.viking.stop()
            if self.tool_owner is not None:
                self.tool_owner.running = False
            for t in (self.bot_thread, self.tool_thread, self.viking_thread):
                if t is not None:
                    t.join(timeout=10)
        self.save()
        venv_python = os.path.join(os.path.dirname(config.BASE_DIR), ".venv", "Scripts", "python.exe")
        python = venv_python if os.path.isfile(venv_python) else sys.executable
        try:
            subprocess.Popen([python, os.path.abspath(__file__)], cwd=config.BASE_DIR,
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        except Exception as e:
            messagebox.showerror("Không khởi động lại được", str(e))
            return
        logger.info("Đang khởi động lại tool...")
        self.root.destroy()

    def on_close(self):
        if self._bot_running() or self._viking_running():
            if not messagebox.askyesno("Thoát", "Bot đang chạy. Dừng bot và thoát?"):
                return
            if self.bot:
                self.bot.stop()
            if self.viking:
                self.viking.stop()
        if self.dirty:
            answer = messagebox.askyesnocancel("Thoát", "Lưu cấu hình trước khi thoát?")
            if answer is None:
                return
            if answer:
                self.save()
        self.root.destroy()


def main():
    log_path = evony_bot.add_file_log()
    root = tk.Tk()
    App(root)
    logger.info(f"Ghi log vào {log_path}")
    root.mainloop()


if __name__ == "__main__":
    main()

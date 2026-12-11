"""
app.py
======
Giao diện Quay Tướng Evony (CustomTkinter). Chạy:
    .venv\\Scripts\\python.exe quay-tuong\\app.py
Bản đóng gói: QuayTuong.exe (xem build.bat).
"""

import engine  # import đầu tiên: đặt DPI awareness trước khi tạo cửa sổ

import logging
import os
import queue
import shutil
import sys
import threading
import time
import tkinter.messagebox as mb
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image

import config_store as cs
import endpoints
import notifier
import remote
from app_remote import RemoteMixin
from i18n import LANGUAGES, get_language, set_language, tr

log = logging.getLogger("quay_tuong")

GREEN = "#16a34a"
GREEN_HOVER = "#15803d"
RED = "#dc2626"
RED_HOVER = "#b91c1c"
GOLD = "#d97706"
C_RECRUIT = "#22c55e"
C_FOUND = "#eab308"
C_SKIP = "#9ca3af"
C_WARN = "#f97316"
C_ERR = "#ef4444"

ACTION_COLOR = {"recruit": C_RECRUIT, "found": C_FOUND, "skip": C_SKIP, "skip_noconfirm": C_SKIP,
                "done_skip": C_SKIP}


def setup_logging():
    cs.ensure_dirs()
    root = logging.getLogger("quay_tuong")
    root.setLevel(logging.INFO)
    fh = logging.FileHandler(os.path.join(cs.LOG_DIR, "quay_tuong.log"), encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    root.addHandler(fh)
    if sys.stderr is not None:
        root.addHandler(logging.StreamHandler())


def _log_thread_exception(args):
    log.error("Lỗi luồng nền", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))


threading.excepthook = _log_thread_exception


def fmt_duration(sec):
    sec = int(sec)
    return f"{sec // 3600:d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


class App(RemoteMixin, ctk.CTk):
    def __init__(self):
        super().__init__()
        setup_logging()
        self.settings = cs.load_settings()
        self.st = cs.load_state()
        set_language(self.settings["language"])
        ctk.set_appearance_mode(self.settings["appearance"])
        ctk.set_default_color_theme("blue")

        self.events = queue.Queue()
        self.notifier = notifier.Notifier(self.settings)
        self.engine = None
        self.thread = None
        self.stats = {"refreshes": 0, "gems": 0, "skipped": 0, "elapsed": 0.0, "per": 0.0}
        self.status = ("status_idle", {})
        self.banner = None          # (khóa chữ, tham số, màu)
        self.logs = []              # [(level, key, text)]
        self.current_tab = None
        self._shown_running = False
        self.init_remote()

        try:
            self.iconbitmap(os.path.join(cs.BUNDLE_DIR, "assets", "icon.ico"))
        except Exception:
            pass
        self.geometry("1320x880")
        self.minsize(1100, 720)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.build()
        self.after(100, self.poll)
        self.start_remote()

    # ======================================================================= khung chính
    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def font(self, size=14, bold=False):
        return ctk.CTkFont(size=size, weight="bold" if bold else "normal")

    def build(self):
        if hasattr(self, "tabs"):
            self.current_tab = self.tabs.get()
        for w in self.winfo_children():
            w.destroy()
        self.title(tr("app_title"))

        head = ctk.CTkFrame(self, corner_radius=0, fg_color=("gray85", "gray14"))
        head.pack(fill="x")
        ctk.CTkLabel(head, text="⚔  " + tr("app_title"), font=self.font(22, True)).pack(side="left", padx=18, pady=10)
        self.build_header_extras(head)
        self.lang_btn = ctk.CTkSegmentedButton(head, values=list(LANGUAGES.values()), command=self.on_language)
        self.lang_btn.set(LANGUAGES[get_language()])
        self.lang_btn.pack(side="right", padx=(6, 18))
        ctk.CTkLabel(head, text=tr("language")).pack(side="right")
        modes = {tr("appearance_dark"): "dark", tr("appearance_light"): "light"}
        self.mode_btn = ctk.CTkSegmentedButton(head, values=list(modes), command=lambda v: self.on_appearance(modes[v]))
        self.mode_btn.set(tr("appearance_dark") if self.settings["appearance"] == "dark" else tr("appearance_light"))
        self.mode_btn.pack(side="right", padx=(6, 18))
        ctk.CTkLabel(head, text=tr("appearance")).pack(side="right")

        self.tabs = ctk.CTkTabview(self, segmented_button_font=self.font(15, True))
        self.tabs.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        names = self.tab_names()
        for n in names:
            self.tabs.add(n)
        self.build_run(self.tabs.tab(names[0]))
        self.build_targets(self.tabs.tab(names[1]))
        self.build_settings(self.tabs.tab(names[2]))
        self.build_telegram(self.tabs.tab(names[3]))
        self.build_donate(self.tabs.tab(names[4]))
        if self.current_tab is not None:
            idx = self.tab_index
            self.tabs.set(names[idx] if idx < len(names) else names[0])

    @staticmethod
    def tab_names():
        return [tr("tab_run"), tr("tab_targets"), tr("tab_settings"), tr("tab_telegram"), tr("tab_donate")]

    @property
    def tab_index(self):
        return getattr(self, "_tab_index", 0)

    def on_language(self, value):
        self._tab_index = self.tab_names().index(self.tabs.get())
        lang = next(k for k, v in LANGUAGES.items() if v == value)
        self.settings["language"] = lang
        set_language(lang)
        self.track("language", lang=lang)
        cs.save_settings(self.settings)
        self.build()

    def on_appearance(self, mode):
        self.settings["appearance"] = mode
        ctk.set_appearance_mode(mode)
        cs.save_settings(self.settings)

    # ======================================================================= tab Chạy
    def build_run(self, tab):
        tab.grid_columnconfigure(1, weight=1)
        tab.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(tab, width=330)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        left.grid_propagate(False)
        left.grid_columnconfigure((0, 1), weight=1)

        self.start_btn = ctk.CTkButton(left, height=64, font=self.font(22, True), command=self.on_start_stop)
        self.start_btn.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(14, 8))
        ctk.CTkButton(left, text=tr("btn_check"), command=self.on_check, fg_color="gray40",
                      hover_color="gray30").grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=4)
        ctk.CTkButton(left, text=tr("btn_open_logs"), command=lambda: os.startfile(cs.LOG_DIR), fg_color="gray40",
                      hover_color="gray30").grid(row=2, column=0, columnspan=2, sticky="ew", padx=14, pady=4)
        self.keys_lbl = ctk.CTkLabel(left, text="", text_color=C_SKIP)
        self.keys_lbl.grid(row=3, column=0, columnspan=2, pady=(2, 6))
        self.status_lbl = ctk.CTkLabel(left, text="", wraplength=290, justify="left", font=self.font(15, True),
                                       anchor="w")
        self.status_lbl.grid(row=4, column=0, columnspan=2, sticky="ew", padx=14, pady=(4, 10))

        self.stat_vals = {}
        cards = [("refreshes", "stat_refresh"), ("gems", "stat_gems"), ("per", "stat_speed"),
                 ("skipped", "stat_skipped"), ("elapsed", "stat_elapsed")]
        for i, (k, label) in enumerate(cards):
            card = ctk.CTkFrame(left, fg_color=("gray80", "gray20"))
            card.grid(row=5 + i // 2, column=i % 2, sticky="nsew", padx=(14 if i % 2 == 0 else 5, 5 if i % 2 == 0 else 14),
                      pady=5)
            ctk.CTkLabel(card, text=tr(label), text_color=C_SKIP, font=self.font(12)).pack(pady=(8, 0))
            v = ctk.CTkLabel(card, text="0", font=self.font(24, True))
            v.pack(pady=(0, 8))
            self.stat_vals[k] = v
        self.build_ad(left, row=8, column=0, columnspan=2, sticky="ew", padx=14, pady=(12, 6))

        right = ctk.CTkFrame(tab, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        self.banner_frame = ctk.CTkFrame(right, corner_radius=10)
        self.banner_lbl = ctk.CTkLabel(self.banner_frame, text="", font=self.font(22, True), text_color="white")
        self.banner_lbl.pack(side="left", padx=18, pady=12, fill="x", expand=True)
        ctk.CTkButton(self.banner_frame, text="✕", width=36, fg_color="transparent", hover_color=("gray70", "gray30"),
                      text_color="white", command=self.hide_banner).pack(side="right", padx=8)

        self.progress_frame = ctk.CTkFrame(right)
        self.progress_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        bottom = ctk.CTkFrame(right, fg_color="transparent")
        bottom.grid(row=2, column=0, sticky="nsew")
        bottom.grid_columnconfigure((0, 1), weight=1, uniform="b")
        bottom.grid_rowconfigure(1, weight=1)

        hist_head = ctk.CTkFrame(bottom, fg_color="transparent")
        hist_head.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ctk.CTkLabel(hist_head, text=tr("history_title"), font=self.font(16, True)).pack(side="left")
        ctk.CTkButton(hist_head, text=tr("history_clear"), width=90, height=26, fg_color="gray40",
                      hover_color="gray30", command=self.on_clear_history).pack(side="right")
        self.only_recruit = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(hist_head, text=tr("history_only_recruit"), variable=self.only_recruit,
                        command=self.render_history, checkbox_width=20, checkbox_height=20).pack(side="right", padx=8)
        self.hist_box = ctk.CTkTextbox(bottom, font=ctk.CTkFont(family="Consolas", size=14), wrap="none")
        self.hist_box.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        ctk.CTkLabel(bottom, text=tr("history_click_hint"), text_color=C_SKIP, font=self.font(11)).grid(
            row=2, column=0, sticky="w")

        ctk.CTkLabel(bottom, text=tr("log_title"), font=self.font(16, True)).grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.log_box = ctk.CTkTextbox(bottom, font=ctk.CTkFont(family="Consolas", size=12), wrap="word")
        self.log_box.grid(row=1, column=1, rowspan=2, sticky="nsew", padx=(6, 0))
        for box in (self.hist_box, self.log_box):
            for tag, color in (("recruit", C_RECRUIT), ("found", C_FOUND), ("skip", C_SKIP), ("warn", C_WARN),
                               ("err", C_ERR), ("time", C_SKIP)):
                box.tag_config(tag, foreground=color)
        self.hist_box.tag_config("recruit_bg", background="#14532d", foreground="#bbf7d0")
        self.hist_box.tag_config("found_bg", background="#713f12", foreground="#fef08a")

        self.refresh_run_view()
        self.render_progress()
        self.render_history()
        self.render_logs()

    def refresh_run_view(self):
        self._shown_running = self.running
        if self.running:
            self.start_btn.configure(text=tr("btn_stop"), fg_color=RED, hover_color=RED_HOVER)
        else:
            self.start_btn.configure(text=tr("btn_start"), fg_color=GREEN, hover_color=GREEN_HOVER)
        self.keys_lbl.configure(text=tr("stop_keys_hint", keys=" / ".join(self.settings["stop_keys"]) or "—"))
        key, args = self.status
        self.status_lbl.configure(text=tr(key, **args))
        if self.banner:
            key, args, color = self.banner
            self.banner_lbl.configure(text=tr(key, **args))
            self.banner_frame.configure(fg_color=color)
            self.banner_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        else:
            self.banner_frame.grid_forget()
        self.render_stats()

    def render_stats(self):
        s = self.stats
        if self.running and self.engine:
            s["elapsed"] = time.time() - self.engine.t0
        self.stat_vals["refreshes"].configure(text=f"{s['refreshes']:,}")
        self.stat_vals["gems"].configure(text=f"{s['gems']:,}")
        self.stat_vals["per"].configure(text=f"{s['per']:.2f}")
        self.stat_vals["skipped"].configure(text=f"{s['skipped']:,}")
        self.stat_vals["elapsed"].configure(text=fmt_duration(s["elapsed"]))

    def render_progress(self):
        f = self.progress_frame
        for w in f.winfo_children():
            w.destroy()
        f.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(f, text=tr("progress_title"), font=self.font(16, True)).grid(
            row=0, column=0, columnspan=4, sticky="w", padx=14, pady=(10, 4))
        targets = [t for t in self.settings["targets"] if str(t.get("name", "")).strip()]
        if not targets:
            ctk.CTkLabel(f, text=tr("progress_none"), text_color=C_SKIP).grid(row=1, column=0, padx=14, pady=(0, 12))
            return
        got = self.st["recruited"]
        for i, t in enumerate(targets, start=1):
            name, need = t["name"].strip(), int(t.get("need", 1))
            n = got.get(name, 0)
            done = n >= need
            ctk.CTkLabel(f, text=name, font=self.font(18, True), anchor="w", width=220).grid(
                row=i, column=0, sticky="w", padx=14, pady=6)
            ctk.CTkLabel(f, text=f"{n} / {need}", font=self.font(26, True),
                         text_color=C_RECRUIT if done else ("gray10", "gray95"), width=110).grid(row=i, column=1, padx=6)
            bar = ctk.CTkProgressBar(f, height=18, progress_color=C_RECRUIT if done else None)
            bar.grid(row=i, column=2, sticky="ew", padx=10)
            bar.set(min(1.0, n / need) if need else 1.0)
            ctk.CTkLabel(f, text=tr("target_done") if done else "", text_color=C_RECRUIT, font=self.font(16, True),
                         width=80).grid(row=i, column=3, padx=(4, 14))
        ctk.CTkLabel(f, text="").grid(row=len(targets) + 1, column=0, pady=1)

    def render_history(self):
        box = self.hist_box
        box.configure(state="normal")
        box.delete("1.0", "end")
        for tag in box.tag_names():
            if tag.startswith("shot"):
                box.tag_delete(tag)
        items = list(reversed(self.st["history"]))
        if self.only_recruit.get():
            items = [h for h in items if h["action"] in ("recruit", "found")]
        if not items:
            box.insert("end", tr("history_empty"), "skip")
        for i, h in enumerate(items[:300]):
            action = h["action"]
            hl = "recruit_bg" if action == "recruit" else "found_bg" if action == "found" else None
            line = f" {h['t'][5:16]}  {h['name'][:22]:<22} {tr('action_' + action)}"
            if h.get("shot"):
                line += "  🖼"
            tags = [hl or "skip"]
            if h.get("shot"):
                stag = f"shot{i}"
                tags.append(stag)
                box.tag_bind(stag, "<Button-1>", lambda e, p=h["shot"]: self.open_file(p))
                box.tag_bind(stag, "<Enter>", lambda e: box.configure(cursor="hand2"))
                box.tag_bind(stag, "<Leave>", lambda e: box.configure(cursor=""))
            box.insert("end", line + "\n", tuple(tags))
        box.configure(state="disabled")

    def render_logs(self):
        box = self.log_box
        box.configure(state="normal")
        box.delete("1.0", "end")
        for level, key, text in self.logs[-600:]:
            self._insert_log(level, key, text)
        box.see("end")
        box.configure(state="disabled")

    def _insert_log(self, level, key, text, stamp=None):
        tag = None
        if key in ("log_recruited",):
            tag = "recruit"
        elif key in ("log_target",):
            tag = "found"
        elif key in ("log_skip", "log_historic", "log_done_skip"):
            tag = "skip"
        elif level >= logging.ERROR:
            tag = "err"
        elif level >= logging.WARNING:
            tag = "warn"
        self.log_box.insert("end", text + "\n", (tag,) if tag else ())

    def add_log(self, level, key, text):
        text = f"{time.strftime('%H:%M:%S')}  {text}"
        self.logs.append((level, key, text))
        if len(self.logs) > 2000:
            self.logs = self.logs[-1000:]
        box = self.log_box
        box.configure(state="normal")
        self._insert_log(level, key, text)
        if int(box.index("end-1c").split(".")[0]) > 800:
            box.delete("1.0", "200.0")
        box.see("end")
        box.configure(state="disabled")

    def show_banner(self, key, args, color):
        self.banner = (key, args, color)
        self.refresh_run_view()

    def hide_banner(self):
        self.banner = None
        self.refresh_run_view()

    def open_file(self, path):
        if path and os.path.exists(path):
            os.startfile(path)

    def on_clear_history(self):
        if mb.askyesno(tr("app_title"), tr("history_clear_confirm")):
            self.st["history"] = []
            cs.save_state(self.st)
            self.render_history()

    # ======================================================================= chạy / dừng
    def on_start_stop(self):
        if self.running:
            self.engine.request_stop("stop_user")
            return
        why = self.blocked_reason()
        if why:
            mb.showwarning(tr("app_title"), why)
            up = self.remote.update_info()
            if up and up["force"]:
                self.open_update_dialog()
            return
        s = self.settings
        self.track("run_start", targets=s["targets"], auto_buy=s["auto_buy"], burst=s["burst"],
                   click_gap=s["click_gap"], gem_limit=s["gem_limit"], scale_setting=s.get("scale", 0),
                   stop_keys=s["stop_keys"], sound=s["sound"]["enabled"], telegram=s["telegram"]["enabled"],
                   extra_templates={k: len(v) for k, v in s["templates"].items() if v},
                   recruited=self.st["recruited"])
        self.banner = None
        self.stats = {"refreshes": 0, "gems": 0, "skipped": 0, "elapsed": 0.0, "per": 0.0}
        self.engine = engine.Engine(self.settings, self.st, emit=lambda k, d: self.events.put((k, d)))
        self.thread = threading.Thread(target=self.engine.run, daemon=True)
        self.thread.start()
        self.status = ("status_starting", {})
        self.refresh_run_view()

    def poll(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                self.handle_event(kind, data)
        except queue.Empty:
            pass
        if self.running:
            self.render_stats()
        elif self._shown_running:
            self.refresh_run_view()          # luồng bot đã kết thúc -> trả nút về BẮT ĐẦU
        self.after(150, self.poll)

    def handle_event(self, kind, data):
        if kind == "status":
            self.status = (data["key"], data["args"])
            self.status_lbl.configure(text=tr(data["key"], **data["args"]),
                                      text_color=("gray10", "gray95"))
        elif kind == "stats":
            self.stats.update(data)
            self.render_stats()
        elif kind == "remote":
            self.handle_remote_update(data)
        elif kind == "log":
            self.add_log(data["level"], data.get("key", ""), data["text"])
        elif kind == "historic":
            self.track("historic", name=data["name"], action=data["action"])
            self.render_history()
        elif kind == "recruited":
            self.track("recruited", name=data["name"], count=data["count"], need=data["need"])
            self.notifier.on_event(kind, data)
            self.show_banner("banner_recruited", data, GREEN)
            self.render_progress()
            self.render_history()
        elif kind == "found":
            self.track("found", name=data["name"])
            self.notifier.on_event(kind, data)
            self.show_banner("banner_found", data, GOLD)
            self.render_history()
        elif kind == "stopped":
            self.track("run_end", reason=data["reason_key"], kind=data["kind"], refreshes=data["refreshes"],
                       gems=data["gems"], skipped=data["skipped"], duration_s=round(self.stats.get("elapsed", 0)),
                       per=round(self.stats.get("per", 0), 3), scale=data.get("scale"), window=data.get("window"))
            self.notifier.on_event(kind, data)
            self.status = ("status_stopped", {"reason": data["reason"]})
            self.after(50, self._after_stop, data)

    def _after_stop(self, data):
        if self.thread is not None:
            self.thread.join(timeout=2)
        self.refresh_run_view()
        color = C_ERR if data["kind"] == "error" else C_RECRUIT if data["kind"] == "done" else ("gray10", "gray95")
        self.status_lbl.configure(text_color=color)
        if data["reason_key"] == "stop_all_done":
            self.show_banner("stop_all_done", {}, GREEN)
        self.render_progress()
        self.render_targets_counts()

    # ======================================================================= kiểm tra màn hình
    def on_check(self):
        self.track("feature", name="check_screen")
        if self.running:
            mb.showinfo(tr("app_title"), tr("running_locked"))
            return

        def work():
            try:
                eng = engine.Engine(self.settings, self.st)
                img, lines = eng.check()
                self.after(0, self.show_check, img, lines, None)
            except engine.Stop as e:
                self.after(0, self.show_check, None, [], tr(e.reason_key, shot=e.shot, **e.params))
            except Exception as e:
                log.exception("check")
                self.after(0, self.show_check, None, [], f"{type(e).__name__}: {e}")
            finally:
                self.after(0, self.lift)

        self.status_lbl.configure(text=tr("status_checking"))
        threading.Thread(target=work, daemon=True).start()

    def show_check(self, img, lines, error):
        self.status_lbl.configure(text=tr(self.status[0], **self.status[1]))
        win = ctk.CTkToplevel(self)
        win.title(tr("check_title"))
        win.geometry("1000x900")
        win.after(200, win.lift)
        if error:
            ctk.CTkLabel(win, text=error, text_color=C_ERR, wraplength=900, font=self.font(15, True),
                         justify="left").pack(padx=20, pady=20)
        else:
            import cv2
            rgb = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
            scale = min(940 / rgb.width, 640 / rgb.height, 1.0)
            size = (int(rgb.width * scale), int(rgb.height * scale))
            ctk.CTkLabel(win, text="", image=ctk.CTkImage(rgb, size=size)).pack(padx=10, pady=10)
            for i, line in enumerate(lines):
                ctk.CTkLabel(win, text=line, anchor="w", font=self.font(14, i == len(lines) - 1),
                             text_color=C_RECRUIT if i == len(lines) - 1 else None).pack(fill="x", padx=20)
            ctk.CTkLabel(win, text=tr("chk_legend"), text_color=C_SKIP, wraplength=940, justify="left").pack(
                fill="x", padx=20, pady=(8, 4))
        ctk.CTkButton(win, text=tr("close"), command=win.destroy).pack(pady=10)

    # ======================================================================= tab Tướng cần tuyển
    def build_targets(self, tab):
        ctk.CTkLabel(tab, text=tr("targets_hint"), justify="left", anchor="w", wraplength=1100).pack(
            fill="x", padx=12, pady=(8, 6))
        sw = ctk.CTkFrame(tab, fg_color="transparent")
        sw.pack(fill="x", padx=12)
        self.auto_buy_var = ctk.BooleanVar(value=self.settings["auto_buy"])
        ctk.CTkSwitch(sw, text=tr("auto_buy"), variable=self.auto_buy_var, font=self.font(14, True)).pack(anchor="w")
        ctk.CTkLabel(sw, text=tr("auto_buy_hint"), text_color=C_SKIP).pack(anchor="w", padx=50)

        head = ctk.CTkFrame(tab, fg_color="transparent")
        head.pack(fill="x", padx=12, pady=(14, 0))
        for text, w in ((tr("col_name"), 330), (tr("col_need"), 110), (tr("col_recruited"), 110)):
            ctk.CTkLabel(head, text=text, width=w, anchor="w", font=self.font(14, True)).pack(side="left", padx=6)

        self.target_list = ctk.CTkScrollableFrame(tab, height=360)
        self.target_list.pack(fill="both", expand=True, padx=12, pady=4)
        self.target_rows = []
        for t in self.settings["targets"]:
            self.add_target_row(t.get("name", ""), t.get("need", 1))

        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=10)
        ctk.CTkButton(bar, text=tr("btn_add_target"), command=lambda: self.add_target_row("", 1)).pack(side="left")
        ctk.CTkButton(bar, text=tr("save"), fg_color=GREEN, hover_color=GREEN_HOVER, width=140,
                      command=self.save_targets).pack(side="right")
        self.targets_msg = ctk.CTkLabel(bar, text="", text_color=C_RECRUIT)
        self.targets_msg.pack(side="right", padx=12)

    def add_target_row(self, name, need):
        row = ctk.CTkFrame(self.target_list, fg_color="transparent")
        row.pack(fill="x", pady=3)
        e_name = ctk.CTkEntry(row, width=330, font=self.font(15))
        e_name.insert(0, name)
        e_name.pack(side="left", padx=6)
        e_need = ctk.CTkEntry(row, width=110, font=self.font(15), justify="center")
        e_need.insert(0, str(need))
        e_need.pack(side="left", padx=6)
        e_got = ctk.CTkEntry(row, width=110, font=self.font(15), justify="center")
        e_got.insert(0, str(self.st["recruited"].get(str(name).strip(), 0)))
        e_got.pack(side="left", padx=6)
        item = {"row": row, "name": e_name, "need": e_need, "got": e_got}
        ctk.CTkButton(row, text=tr("btn_delete"), width=70, fg_color=RED, hover_color=RED_HOVER,
                      command=lambda: self.remove_target_row(item)).pack(side="left", padx=6)
        self.target_rows.append(item)

    def remove_target_row(self, item):
        item["row"].destroy()
        self.target_rows.remove(item)

    def render_targets_counts(self):
        for item in getattr(self, "target_rows", []):
            name = item["name"].get().strip()
            if name:
                item["got"].delete(0, "end")
                item["got"].insert(0, str(self.st["recruited"].get(name, 0)))

    def save_targets(self):
        targets, recruited = [], {}
        for item in self.target_rows:
            name = item["name"].get().strip()
            if not name:
                continue
            try:
                need = int(item["need"].get())
                got = int(item["got"].get() or 0)
                if need < 1 or got < 0:
                    raise ValueError
            except ValueError:
                mb.showerror(tr("app_title"), tr("invalid_number", field=name))
                return
            targets.append({"name": name, "need": need})
            recruited[name] = got
        self.settings["targets"][:] = targets
        self.settings["auto_buy"] = self.auto_buy_var.get()
        self.st["recruited"].update(recruited)
        cs.save_settings(self.settings)
        cs.save_state(self.st)
        self.targets_msg.configure(text=tr("saved"))
        self.after(2500, lambda: self.targets_msg.winfo_exists() and self.targets_msg.configure(text=""))
        self.render_progress()

    # ======================================================================= tab Cài đặt
    def build_settings(self, tab):
        bar = ctk.CTkFrame(tab, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=(4, 0))
        ctk.CTkButton(bar, text=tr("save"), fg_color=GREEN, hover_color=GREEN_HOVER, width=140,
                      command=self.save_settings).pack(side="right")
        ctk.CTkButton(bar, text=tr("btn_defaults"), fg_color="gray40", hover_color="gray30",
                      command=self.restore_defaults).pack(side="right", padx=8)
        self.settings_msg = ctk.CTkLabel(bar, text="", text_color=C_RECRUIT)
        self.settings_msg.pack(side="right", padx=8)

        body = ctk.CTkScrollableFrame(tab)
        body.pack(fill="both", expand=True, padx=12, pady=8)
        body.grid_columnconfigure((0, 1), weight=1, uniform="s")
        self.fields = []   # (đường dẫn trong settings, widget/var, kiểu, khóa nhãn)

        def section(title, row, col, colspan=1):
            f = ctk.CTkFrame(body)
            f.grid(row=row, column=col, columnspan=colspan, sticky="nsew", padx=6, pady=6)
            ctk.CTkLabel(f, text=title, font=self.font(17, True)).pack(anchor="w", padx=14, pady=(10, 6))
            return f

        def entry(parent, key, path, typ):
            r = ctk.CTkFrame(parent, fg_color="transparent")
            r.pack(fill="x", padx=14, pady=3)
            ctk.CTkLabel(r, text=tr(key), anchor="w").pack(side="left")
            e = ctk.CTkEntry(r, width=110, justify="center")
            e.insert(0, str(self.get_path(path)))
            e.pack(side="right")
            self.fields.append((path, e, typ, key))

        def slider(parent, key, path):
            r = ctk.CTkFrame(parent, fg_color="transparent")
            r.pack(fill="x", padx=14, pady=3)
            ctk.CTkLabel(r, text=tr(key), anchor="w", width=250).pack(side="left")
            var = ctk.DoubleVar(value=float(self.get_path(path)))
            val = ctk.CTkLabel(r, text=f"{var.get():.2f}", width=46)
            val.pack(side="right")
            ctk.CTkSlider(r, from_=0.5, to=0.99, number_of_steps=49, variable=var,
                          command=lambda v, l=val: l.configure(text=f"{v:.2f}")).pack(side="right", fill="x",
                                                                                         expand=True, padx=6)
            self.fields.append((path, var, float, key))

        def switch(parent, key, path):
            var = ctk.BooleanVar(value=bool(self.get_path(path)))
            ctk.CTkSwitch(parent, text=tr(key), variable=var).pack(anchor="w", padx=14, pady=4)
            self.fields.append((path, var, bool, key))

        s = section(tr("sec_speed"), 0, 0)
        entry(s, "burst", ("burst",), int)
        entry(s, "click_gap", ("click_gap",), float)
        entry(s, "after_burst", ("after_burst",), float)
        entry(s, "after_confirm", ("after_confirm",), float)
        entry(s, "confirm_wait", ("confirm_wait",), float)
        ctk.CTkLabel(s, text="").pack()

        s = section(tr("sec_gems"), 0, 1)
        entry(s, "gem_per_refresh", ("gem_per_refresh",), int)
        entry(s, "gem_limit", ("gem_limit",), int)
        ctk.CTkLabel(s, text=tr("sec_keys"), font=self.font(15, True)).pack(anchor="w", padx=14, pady=(14, 2))
        keys = ctk.CTkFrame(s, fg_color="transparent")
        keys.pack(fill="x", padx=14, pady=(0, 10))
        self.key_vars = {}
        for i, k in enumerate(cs.STOP_KEY_CHOICES):
            v = ctk.BooleanVar(value=k in self.settings["stop_keys"])
            ctk.CTkCheckBox(keys, text=k, variable=v, width=64, checkbox_width=20, checkbox_height=20).grid(
                row=i // 6, column=i % 6, sticky="w", pady=2)
            self.key_vars[k] = v

        s = section(tr("sec_detect"), 1, 0)
        for k in ("refresh", "his_icon", "confirm", "recruit", "name"):
            slider(s, f"th_{k}", ("thresholds", k))
        entry(s, "name_width", ("name_width",), int)
        entry(s, "scale", ("scale",), float)
        r = ctk.CTkFrame(s, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(3, 12))
        ctk.CTkLabel(r, text=tr("process_name"), anchor="w").pack(side="left")
        e = ctk.CTkEntry(r, width=160)
        e.insert(0, self.settings["process_name"])
        e.pack(side="right")
        self.fields.append((("process_name",), e, str, "process_name"))

        s = section(tr("sec_sound"), 1, 1)
        switch(s, "sound_enabled", ("sound", "enabled"))
        switch(s, "sound_on_recruit", ("sound", "on_recruit"))
        switch(s, "sound_on_stop", ("sound", "on_stop"))
        b = ctk.CTkFrame(s, fg_color="transparent")
        b.pack(fill="x", padx=14, pady=(6, 12))
        ctk.CTkButton(b, text=tr("btn_test_recruit_sound"), fg_color="gray40", hover_color="gray30",
                      command=lambda: notifier.play("recruit")).pack(side="left")
        ctk.CTkButton(b, text=tr("btn_test_stop_sound"), fg_color="gray40", hover_color="gray30",
                      command=lambda: notifier.play("stop")).pack(side="left", padx=8)

        self.build_privacy(section(tr("sec_privacy"), 2, 0, colspan=2))
        self.tpl_section = section(tr("sec_templates"), 3, 0, colspan=2)
        self.render_templates()

    def render_templates(self):
        s = self.tpl_section
        for w in list(s.winfo_children())[1:]:
            w.destroy()
        ctk.CTkLabel(s, text=tr("tpl_hint"), text_color=C_SKIP, wraplength=1100, justify="left").pack(
            anchor="w", padx=14, pady=(0, 6))
        for key in cs.TEMPLATE_FILES:
            r = ctk.CTkFrame(s, fg_color=("gray82", "gray22"))
            r.pack(fill="x", padx=14, pady=4)
            ctk.CTkLabel(r, text=tr(f"tpl_{key}"), width=230, anchor="w", font=self.font(14, True)).pack(
                side="left", padx=10, pady=8)
            paths = [cs.default_template(key)] + list(self.settings["templates"].get(key, []))
            for i, p in enumerate(paths):
                cell = ctk.CTkFrame(r, fg_color="transparent")
                cell.pack(side="left", padx=6, pady=6)
                try:
                    im = Image.open(p)
                    sc = min(150 / im.width, 56 / im.height, 1.0)
                    img = ctk.CTkImage(im, size=(max(1, int(im.width * sc)), max(1, int(im.height * sc))))
                    ctk.CTkLabel(cell, text="", image=img).pack()
                except Exception:
                    ctk.CTkLabel(cell, text="⚠ " + os.path.basename(p), text_color=C_ERR).pack()
                if i == 0:
                    ctk.CTkLabel(cell, text=tr("tpl_default"), text_color=C_SKIP, font=self.font(11)).pack()
                else:
                    ctk.CTkButton(cell, text="✕", width=28, height=20, fg_color=RED, hover_color=RED_HOVER,
                                  command=lambda k=key, p=p: self.remove_template(k, p)).pack()
            ctk.CTkButton(r, text=tr("btn_add_image"), width=110,
                          command=lambda k=key: self.add_template(k)).pack(side="right", padx=10)

    def add_template(self, key):
        self.track("feature", name="add_template", key=key)
        files = filedialog.askopenfilenames(parent=self, filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp")])
        if not files:
            return
        cs.ensure_dirs()
        lst = self.settings["templates"].setdefault(key, [])
        for f in files:
            dst = os.path.join(cs.USER_TPL_DIR, f"{key}_{time.strftime('%Y%m%d_%H%M%S')}_{os.path.basename(f)}")
            shutil.copyfile(f, dst)
            lst.append(dst)
        cs.save_settings(self.settings)
        self.render_templates()

    def remove_template(self, key, path):
        if not mb.askyesno(tr("app_title"), tr("tpl_remove")):
            return
        lst = self.settings["templates"].get(key, [])
        if path in lst:
            lst.remove(path)
        cs.save_settings(self.settings)
        self.render_templates()

    def get_path(self, path):
        v = self.settings
        for p in path:
            v = v[p]
        return v

    def set_path(self, path, value):
        v = self.settings
        for p in path[:-1]:
            v = v[p]
        v[path[-1]] = value

    def save_settings(self):
        values = []
        for path, w, typ, key in self.fields:
            raw = w.get()
            try:
                if typ is bool:
                    val = bool(raw)
                elif typ is str:
                    val = str(raw).strip()
                    if not val:
                        raise ValueError
                elif typ is float and isinstance(w, ctk.DoubleVar):
                    val = round(float(raw), 2)
                else:
                    val = typ(str(raw).replace(",", "."))
                    if val < 0:
                        raise ValueError
            except (ValueError, TypeError):
                mb.showerror(tr("app_title"), tr("invalid_number", field=tr(key)))
                return
            values.append((path, val))
        for path, val in values:
            self.set_path(path, val)
        self.settings["stop_keys"] = [k for k, v in self.key_vars.items() if v.get()]
        cs.save_settings(self.settings)
        self.settings_msg.configure(text=tr("saved"))
        self.after(2500, lambda: self.settings_msg.winfo_exists() and self.settings_msg.configure(text=""))
        self.refresh_run_view()

    def restore_defaults(self):
        if self.running:
            mb.showinfo(tr("app_title"), tr("running_locked"))
            return
        if not mb.askyesno(tr("app_title"), tr("confirm_defaults")):
            return
        keep = {k: self.settings[k] for k in ("targets", "auto_buy", "telegram", "language", "appearance", "templates")}
        fresh = cs.default_settings()
        fresh.update(keep)
        self.settings.clear()
        self.settings.update(fresh)
        cs.save_settings(self.settings)
        self._tab_index = 2
        self.build()

    # ======================================================================= tab Telegram
    def build_telegram(self, tab):
        tg = self.settings["telegram"]
        f = ctk.CTkFrame(tab)
        f.pack(fill="both", expand=True, padx=12, pady=8)
        f.grid_columnconfigure(1, weight=1)

        self.tg_enabled = ctk.BooleanVar(value=tg["enabled"])
        ctk.CTkSwitch(f, text=tr("tg_enabled"), variable=self.tg_enabled, font=self.font(16, True)).grid(
            row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(14, 10))

        ctk.CTkLabel(f, text=tr("tg_token"), font=self.font(14, True)).grid(row=1, column=0, sticky="w", padx=16, pady=6)
        self.tg_token = ctk.CTkEntry(f, show="•", font=self.font(14))
        self.tg_token.insert(0, tg["token"])
        self.tg_token.grid(row=1, column=1, sticky="ew", pady=6)
        self.tg_show = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(f, text=tr("tg_show"), variable=self.tg_show, checkbox_width=20, checkbox_height=20,
                        command=lambda: self.tg_token.configure(show="" if self.tg_show.get() else "•")).grid(
            row=1, column=2, padx=12)

        ctk.CTkLabel(f, text=tr("tg_chat_id"), font=self.font(14, True)).grid(row=2, column=0, sticky="w", padx=16, pady=6)
        self.tg_chat = ctk.CTkEntry(f, font=self.font(14))
        self.tg_chat.insert(0, tg["chat_id"])
        self.tg_chat.grid(row=2, column=1, sticky="ew", pady=6)
        ctk.CTkButton(f, text=tr("tg_get_chat"), command=self.tg_detect).grid(row=2, column=2, padx=12)

        ctk.CTkLabel(f, text=tr("tg_events"), font=self.font(14, True)).grid(row=3, column=0, sticky="nw", padx=16,
                                                                             pady=(14, 4))
        ev = ctk.CTkFrame(f, fg_color="transparent")
        ev.grid(row=3, column=1, columnspan=2, sticky="w", pady=(14, 4))
        self.tg_flags = {}
        for k in ("on_recruit", "on_found", "on_stop", "send_photo"):
            v = ctk.BooleanVar(value=tg.get(k, True))
            ctk.CTkCheckBox(ev, text=tr(f"tg_{k}"), variable=v).pack(anchor="w", pady=3)
            self.tg_flags[k] = v

        b = ctk.CTkFrame(f, fg_color="transparent")
        b.grid(row=4, column=0, columnspan=3, sticky="ew", padx=16, pady=12)
        ctk.CTkButton(b, text=tr("tg_test"), command=self.tg_test).pack(side="left")
        ctk.CTkButton(b, text=tr("save"), fg_color=GREEN, hover_color=GREEN_HOVER, width=140,
                      command=self.save_telegram).pack(side="right")
        self.tg_msg = ctk.CTkLabel(b, text="", wraplength=700, justify="left")
        self.tg_msg.pack(side="left", padx=14)

        ctk.CTkLabel(f, text=tr("tg_guide"), justify="left", anchor="w", text_color=C_SKIP, wraplength=1000).grid(
            row=5, column=0, columnspan=3, sticky="w", padx=16, pady=(10, 16))

    def _tg_async(self, fn, done):
        def work():
            try:
                res = fn()
                self.after(0, done, res, None)
            except Exception as e:
                self.after(0, done, None, e)
        threading.Thread(target=work, daemon=True).start()

    def tg_detect(self):
        token = self.tg_token.get().strip()
        if not token:
            self.tg_msg.configure(text=tr("tg_need_token"), text_color=C_WARN)
            return

        def done(res, err):
            if err:
                self.tg_msg.configure(text=tr("tg_fail", err=err), text_color=C_ERR)
            elif not res:
                self.tg_msg.configure(text=tr("tg_chat_none"), text_color=C_WARN)
            else:
                self.tg_chat.delete(0, "end")
                self.tg_chat.insert(0, res[0])
                self.tg_msg.configure(text=tr("tg_chat_found", chat=res[1]), text_color=C_RECRUIT)

        self._tg_async(lambda: notifier.tg_detect_chat(token), done)

    def tg_test(self):
        self.track("feature", name="telegram_test")
        token, chat = self.tg_token.get().strip(), self.tg_chat.get().strip()
        if not token:
            self.tg_msg.configure(text=tr("tg_need_token"), text_color=C_WARN)
            return

        def done(res, err):
            if err:
                self.tg_msg.configure(text=tr("tg_fail", err=err), text_color=C_ERR)
            else:
                self.tg_msg.configure(text=tr("tg_ok"), text_color=C_RECRUIT)

        self._tg_async(lambda: notifier.tg_send(token, chat, tr("tg_test_msg")), done)

    def save_telegram(self):
        tg = self.settings["telegram"]
        tg["enabled"] = self.tg_enabled.get()
        tg["token"] = self.tg_token.get().strip()
        tg["chat_id"] = self.tg_chat.get().strip()
        for k, v in self.tg_flags.items():
            tg[k] = v.get()
        cs.save_settings(self.settings)
        self.tg_msg.configure(text=tr("saved"), text_color=C_RECRUIT)

    # ======================================================================= đóng
    def on_close(self):
        if self.running:
            self.engine.request_stop("stop_user")
            self.thread.join(timeout=3)
        self.tele.app_close()
        t = threading.Thread(target=lambda: self.tele.flush(timeout=3), daemon=True)
        t.start()
        t.join(timeout=4)
        self.destroy()


def selftest():
    """QuayTuong.exe --selftest: kiểm tra gói (ảnh mẫu + OCR), ghi kết quả vào logs/selftest.txt."""
    cs.ensure_dirs()
    lines = [f"version: {endpoints.APP_VERSION}"]
    for key in cs.TEMPLATE_FILES:
        img = engine.read_image(cs.default_template(key))
        lines.append(f"{key}: {'OK ' + str(img.shape) if img is not None else 'MISSING'}")
    try:
        text = engine.ocr_text(engine.read_image(cs.default_template("his_plate"))[:, 45:])
        lines.append(f"ocr: {text!r}")
    except Exception as e:
        lines.append(f"ocr: ERROR {type(e).__name__}: {e}")
    try:
        import base64
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        k = Ed25519PrivateKey.generate()
        pub = base64.b64encode(k.public_key().public_bytes(serialization.Encoding.Raw,
                                                           serialization.PublicFormat.Raw)).decode()
        p = {"x": "thử"}
        doc = {"payload": p, "sig": base64.b64encode(k.sign(remote.canonical(p))).decode()}
        bad = {"payload": {"x": "khác"}, "sig": doc["sig"]}
        ok = remote.verify(doc, pub) == p and remote.verify(bad, pub) is None
        lines.append(f"signature: {'OK' if ok else 'FAIL'}")
    except Exception as e:
        lines.append(f"signature: ERROR {type(e).__name__}: {e}")
    lines.append(f"remote: config_urls={sum(1 for u in endpoints.CONFIG_URLS if u)} "
                 f"public_key={'yes' if endpoints.CONFIG_PUBLIC_KEY else 'no'} "
                 f"telemetry={'yes' if endpoints.TELEMETRY_URL else 'no'}")
    with open(os.path.join(cs.LOG_DIR, "selftest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    if "--apply-update" in sys.argv:          # bản mới đang thay thế bản cũ (xem updater.py)
        import updater
        updater.apply_main(sys.argv)
        return
    if "--selftest" in sys.argv:
        selftest()
        return
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()

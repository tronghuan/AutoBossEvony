"""
quick_launch_ui.py
==================
Giao diện (Tkinter) để bật/tắt game Evony mà không phải gõ lệnh mỗi lần.

Mỗi user có các nút, bấm là CHẠY LỆNH NGAY cho user đó:
    - "BẬT"   -> uv run quick_launch.py --users <n>   (mở game cho user đó)
    - "TẮT"   -> uv run quick_launch.py --off <n>     (tắt game của user đó)
    - "FORCE" -> tắt rồi bật lại: --off <n> --users <n>

Quy tắc:
    - Nếu user ĐANG chạy game thì nút "BẬT" bị vô hiệu (không cho bật trùng).
      Muốn bật lại thì dùng "FORCE" (tắt trước rồi bật lại).
    - Nếu user KHÔNG chạy game thì nút "TẮT" bị vô hiệu.

Nút "TẮT TẤT CẢ" -> uv run quick_launch.py --off all

Chạy bằng:
    uv run python quick_launch_ui.py
hoặc bấm đúp file: EVONY_LAUNCH_UI.bat
"""

import os
import json
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

from evony_processes import (is_user_running, running_usernames, user_label)

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
QUICK_LAUNCH = os.path.join(PROJECT_DIR, "quick_launch.py")
NOTES_FILE = os.path.join(PROJECT_DIR, "user_notes.json")

# Bot tự tham gia rally (chạy dài hạn, trong thư mục join_rallies)
JOIN_RALLIES_DIR = os.path.join(PROJECT_DIR, "join_rallies")
JOIN_RALLIES_SCRIPT = os.path.join(JOIN_RALLIES_DIR, "join_rallies.py")

# Danh sách user mặc định: 0..15 và 99 (0 = user chính)
DEFAULT_USERS = list(range(0, 5)) + [99]
DEFAULT_DELAY = 3.0

COLOR_ON = "#198754"
COLOR_OFF = "#dc3545"
COLOR_FORCE = "#fd7e14"
COLOR_STATUS_ON = "#146c43"     # nền nhãn khi user đang chạy
COLOR_STATUS_OFF = "#6c757d"    # nền nhãn khi user đang tắt
COLOR_RALLY = "#0d6efd"         # nút bật auto rally
COLOR_RALLY_ON = "#0a58ca"
COLOR_NOTE = "#6f42c1"          # nút ghi chú
COLOR_NOTE_ON = "#5a32a3"


class QuickLaunchUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Evony - Quick Launch  (Bật / Tắt user)")
        self.root.geometry("1000x720")
        self.root.minsize(880, 560)

        self.user_numbers = list(DEFAULT_USERS)
        # mỗi user: dict gồm frame, lbl_status, on_btn, off_btn, force_btn
        self.row_widgets = {}

        self.proc = None            # subprocess đang chạy (bật/tắt game)
        self.output_queue = queue.Queue()

        # Bot auto join rally (tiến trình riêng, chạy dài hạn)
        self.rally_proc = None
        self.rally_queue = queue.Queue()

        # Ghi chú tiến độ từng user: {"5": "đã đập trứng...", ...}
        self.notes = self._load_notes()

        self._build_ui()
        self._render_user_rows()
        self._poll_output()
        self._poll_rally_output()
        self._refresh_status()      # cập nhật trạng thái ban đầu

    # ------------------------------------------------------------------ UI ---
    def _build_ui(self):
        top = ttk.LabelFrame(
            self.root, text="Bấm BẬT / TẮT / FORCE để chạy ngay cho user đó")
        top.pack(fill="x", padx=10, pady=(10, 6))

        add_bar = ttk.Frame(top)
        add_bar.pack(fill="x", padx=8, pady=(4, 6))
        ttk.Label(add_bar, text="Danh sách user:").pack(side="left")
        self.users_entry = ttk.Entry(add_bar, width=40)
        self.users_entry.insert(0, ",".join(map(str, self.user_numbers)))
        self.users_entry.pack(side="left", padx=6)
        ttk.Button(add_bar, text="Áp dụng",
                   command=self._apply_user_list).pack(side="left")
        ttk.Label(add_bar, text="(vd: 0,1-3,6)", foreground="#666").pack(
            side="left", padx=8)

        # khung cuộn chứa các hàng user (vì có thể rất nhiều user)
        container = ttk.Frame(top)
        container.pack(fill="x", padx=8, pady=(0, 8))

        self.canvas = tk.Canvas(container, height=300, highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient="vertical",
                                  command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.rows_frame = ttk.Frame(self.canvas)
        self.canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        self.rows_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(
                scrollregion=self.canvas.bbox("all")))

        # --- tùy chọn delay ---
        opts = ttk.Frame(self.root)
        opts.pack(fill="x", padx=10, pady=(0, 6))
        ttk.Label(opts, text="Delay giữa các lần mở (giây):").pack(side="left")
        self.delay_var = tk.StringVar(value=str(DEFAULT_DELAY))
        ttk.Entry(opts, textvariable=self.delay_var, width=6).pack(
            side="left", padx=6)

        # --- Auto Join Rally ---
        rally_frame = ttk.LabelFrame(
            self.root, text="Auto Join Rally  (tự tham gia Chiến Tranh Quái Vật)")
        rally_frame.pack(fill="x", padx=10, pady=(0, 6))

        rally_bar = tk.Frame(rally_frame)
        rally_bar.pack(fill="x", padx=8, pady=6)

        self.svs_var = tk.BooleanVar(value=False)
        self.svs_check = tk.Checkbutton(
            rally_bar, text="Chế độ SvS (--svs)", variable=self.svs_var,
            onvalue=True, offvalue=False)
        self.svs_check.pack(side="left", padx=(0, 10))

        self.rally_start_btn = tk.Button(
            rally_bar, text="▶  Bật Auto Rally", width=16,
            bg=COLOR_RALLY, fg="#ffffff", activebackground=COLOR_RALLY_ON,
            activeforeground="#ffffff", command=self._start_rally)
        self.rally_start_btn.pack(side="left", padx=2)

        self.rally_stop_btn = tk.Button(
            rally_bar, text="■  Tắt Auto Rally", width=16,
            bg=COLOR_OFF, fg="#ffffff", activebackground="#b02a37",
            activeforeground="#ffffff", command=self._stop_rally,
            state="disabled")
        self.rally_stop_btn.pack(side="left", padx=2)

        self.rally_status = tk.Label(
            rally_bar, text="● Đang tắt", bg=COLOR_STATUS_OFF, fg="#ffffff",
            padx=8)
        self.rally_status.pack(side="left", padx=10)

        ttk.Label(
            rally_frame,
            text='Lưu ý: bot chờ nhấn F4 trong game để bắt đầu; bấm "Tắt Auto Rally" '
                 "để dừng hẳn tiến trình.",
            foreground="#666").pack(fill="x", padx=8, pady=(0, 6), anchor="w")

        # --- nút hành động chung ---
        btns = ttk.Frame(self.root)
        btns.pack(fill="x", padx=10, pady=(0, 6))

        self.stop_btn = ttk.Button(btns, text="■  Dừng", command=self._stop,
                                   state="disabled")
        self.stop_btn.pack(side="left", padx=0)

        ttk.Button(btns, text="↻  Làm mới trạng thái",
                   command=self._refresh_status).pack(side="left", padx=8)

        self.turn_off_all_btn = tk.Button(
            btns, text="✖  TẮT TẤT CẢ", command=self._turn_off_all,
            bg=COLOR_OFF, fg="#ffffff", activebackground="#b02a37",
            activeforeground="#ffffff", relief="raised", padx=10)
        self.turn_off_all_btn.pack(side="right")

        # --- log output ---
        log_frame = ttk.LabelFrame(self.root, text="Nhật ký (log)")
        log_frame.pack(fill="both", expand=True, padx=10, pady=(6, 10))

        self.log_box = scrolledtext.ScrolledText(
            log_frame, height=10, wrap="word", state="disabled",
            font=("Consolas", 9), background="#1e1e1e",
            foreground="#d4d4d4", insertbackground="#d4d4d4")
        self.log_box.pack(fill="both", expand=True, padx=4, pady=4)

    def _render_user_rows(self):
        """Vẽ lại danh sách hàng user dựa trên self.user_numbers."""
        for child in self.rows_frame.winfo_children():
            child.destroy()
        self.row_widgets.clear()

        for n in self.user_numbers:
            frame = ttk.Frame(self.rows_frame)
            frame.pack(fill="x", pady=1)

            lbl_name = ttk.Label(frame, text=user_label(n), width=16)
            lbl_name.pack(side="left")

            lbl_status = tk.Label(frame, text="?", width=10,
                                  bg=COLOR_STATUS_OFF, fg="#ffffff")
            lbl_status.pack(side="left", padx=(0, 6))

            on_btn = tk.Button(frame, text="BẬT", width=8,
                               bg=COLOR_ON, fg="#ffffff",
                               activebackground="#146c43",
                               activeforeground="#ffffff",
                               command=lambda n=n: self._launch(n, "on"))
            on_btn.pack(side="left", padx=2)
            off_btn = tk.Button(frame, text="TẮT", width=8,
                                bg=COLOR_OFF, fg="#ffffff",
                                activebackground="#b02a37",
                                activeforeground="#ffffff",
                                command=lambda n=n: self._launch(n, "off"))
            off_btn.pack(side="left", padx=2)
            force_btn = tk.Button(frame, text="FORCE", width=9,
                                  bg=COLOR_FORCE, fg="#ffffff",
                                  activebackground="#e8590c",
                                  activeforeground="#ffffff",
                                  command=lambda n=n: self._launch(n, "force"))
            force_btn.pack(side="left", padx=2)

            note_btn = tk.Button(frame, text="📝 Ghi chú", width=10,
                                 bg=COLOR_NOTE, fg="#ffffff",
                                 activebackground=COLOR_NOTE_ON,
                                 activeforeground="#ffffff",
                                 command=lambda n=n: self._edit_note(n))
            note_btn.pack(side="left", padx=2)

            note_text = self.notes.get(str(n), "")
            note_label = tk.Label(frame, text=self._note_preview(note_text),
                                  anchor="w", fg="#333" if note_text else "#999")
            note_label.pack(side="left", padx=(4, 0), fill="x", expand=True)

            self.row_widgets[n] = {
                "frame": frame, "lbl_status": lbl_status,
                "on_btn": on_btn, "off_btn": off_btn, "force_btn": force_btn,
                "note_btn": note_btn, "note_label": note_label,
            }

        self._refresh_status()

    # ---------------------------------------------------------- helpers -----
    def _parse_user_text(self, text):
        """Giống parse_user_numbers trong quick_launch.py."""
        numbers = []
        for part in text.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                a, b = (int(x) for x in part.split("-", 1))
                if a > b or a < 0:
                    raise ValueError
                numbers.extend(range(a, b + 1))
            else:
                v = int(part)
                if v < 0:
                    raise ValueError
                numbers.append(v)
        if not numbers:
            raise ValueError("Danh sách rỗng")
        return list(dict.fromkeys(numbers))

    def _apply_user_list(self):
        try:
            nums = self._parse_user_text(self.users_entry.get())
        except ValueError:
            messagebox.showerror(
                "Sai định dạng",
                "Danh sách user không hợp lệ.\n"
                "Dùng dạng: 0, 5, 1-3 hoặc 0,1-3,6")
            return
        self.user_numbers = nums
        self._render_user_rows()

    def _refresh_status(self):
        """Cập nhật màu trạng thái + trạng thái nút dựa trên process thực tế."""
        try:
            running = running_usernames()
        except Exception as e:
            # Không đọc được process (thiếu quyền?) -> để trạng thái '?'
            running = None
            self._log(f"Không đọc được danh sách process: {e}")

        for n, w in self.row_widgets.items():
            if running is None:
                is_on = False
                status_unknown = True
            else:
                is_on = is_user_running(n, running)
                status_unknown = False

            if status_unknown:
                w["lbl_status"].configure(text="?", bg=COLOR_STATUS_OFF)
            elif is_on:
                w["lbl_status"].configure(text="Đang chạy", bg=COLOR_STATUS_ON)
            else:
                w["lbl_status"].configure(text="Đang tắt", bg=COLOR_STATUS_OFF)

            self._update_buttons(n, is_on, enabled=(self.proc is None))

    def _update_buttons(self, n, is_on, enabled):
        """Bật/tắt nút theo trạng thái: đang chạy thì khóa BẬT, đang tắt khóa TẮT."""
        w = self.row_widgets[n]
        if not enabled:
            # đang có lệnh chạy -> khóa toàn bộ nút
            for key in ("on_btn", "off_btn", "force_btn"):
                w[key].configure(state="disabled")
            return

        w["on_btn"].configure(state="disabled" if is_on else "normal")
        w["off_btn"].configure(state="normal" if is_on else "disabled")
        # FORCE luôn dùng được (nó tự tắt rồi bật lại)
        w["force_btn"].configure(state="normal")

    # ----------------------------------------------------------- run logic ---
    def _launch(self, n, mode):
        """mode: 'on' -> --users; 'off' -> --off; 'force' -> --off rồi --users."""
        if self.proc is not None:
            messagebox.showinfo("Đang chạy",
                                "Một lệnh đang chạy, hãy chờ hoặc bấm Dừng.")
            return

        # Chặn bật lại user đang chạy (trừ FORCE)
        if mode == "on" and is_user_running(n):
            messagebox.showwarning(
                "Đã chạy",
                f"{user_label(n)} đang chạy game rồi.\n"
                "Dùng nút FORCE nếu muốn tắt rồi bật lại.")
            self._refresh_status()
            return

        cmd = [sys.executable, QUICK_LAUNCH]
        try:
            delay = float(self.delay_var.get())
            if delay != DEFAULT_DELAY:
                cmd += ["--delay", str(delay)]
        except ValueError:
            pass

        if mode == "on":
            cmd += ["--users", str(n)]
            title = f"BẬT {user_label(n)}"
        elif mode == "off":
            cmd += ["--off", str(n)]
            title = f"TẮT {user_label(n)}"
        else:  # force
            cmd += ["--off", str(n), "--users", str(n)]
            title = f"FORCE (tắt rồi bật) {user_label(n)}"

        self._start_command(cmd, title)

    def _turn_off_all(self):
        """Tắt mọi game Evony đang chạy (tương đương: --off all)."""
        if self.proc is not None:
            messagebox.showinfo("Đang chạy",
                                "Một lệnh đang chạy, hãy chờ hoặc bấm Dừng.")
            return
        if not messagebox.askyesno(
                "Tắt tất cả",
                "Tắt TẤT CẢ game Evony đang chạy của mọi user?"):
            return
        cmd = [sys.executable, QUICK_LAUNCH, "--off", "all"]
        self._start_command(cmd, "TẮT TẤT CẢ")

    def _start_command(self, cmd, title=""):
        """Chạy lệnh quick_launch.py và stream log ra UI."""
        self._log("=" * 60)
        if title:
            self._log(f"# {title}")
        self._log("> " + " ".join(cmd))
        self._log("=" * 60)

        self.stop_btn.configure(state="normal")
        self.turn_off_all_btn.configure(state="disabled")
        self._set_all_rows_enabled(False)

        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"

        try:
            self.proc = subprocess.Popen(
                cmd, cwd=PROJECT_DIR, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1, env=env)
        except Exception as e:
            self._log(f"LỖI khởi chạy: {e}")
            self.proc = None
            self.stop_btn.configure(state="disabled")
            self.turn_off_all_btn.configure(state="normal")
            self._refresh_status()
            return

        threading.Thread(target=self._reader, args=(self.proc,),
                         daemon=True).start()

    def _set_all_rows_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        for n, w in self.row_widgets.items():
            for key in ("on_btn", "off_btn", "force_btn"):
                w[key].configure(state=state)
        if enabled:
            self._refresh_status()

    def _reader(self, proc):
        for line in iter(proc.stdout.readline, ""):
            self.output_queue.put(line.rstrip("\n"))
        proc.stdout.close()
        code = proc.wait()
        self.output_queue.put(f"__DONE__{code}")

    def _poll_output(self):
        try:
            while True:
                line = self.output_queue.get_nowait()
                if line.startswith("__DONE__"):
                    code = line[len("__DONE__"):]
                    self._log(f"--- Kết thúc (mã thoát {code}) ---")
                    self.proc = None
                    self.stop_btn.configure(state="disabled")
                    self.turn_off_all_btn.configure(state="normal")
                    # cập nhật lại trạng thái sau khi lệnh xong
                    self.root.after(500, self._refresh_status)
                else:
                    self._log(line)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_output)

    def _stop(self):
        if self.proc is None:
            return
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                capture_output=True)
            self._log("--- Đã yêu cầu dừng ---")
        except Exception as e:
            self._log(f"Không dừng được: {e}")

    # --------------------------------------------------- auto join rally -----
    def _start_rally(self):
        """Khởi động bot tự tham gia rally (chạy nền, dài hạn)."""
        if self.rally_proc is not None:
            messagebox.showinfo("Đang chạy", "Bot auto rally đang chạy rồi.")
            return
        if not os.path.isfile(JOIN_RALLIES_SCRIPT):
            messagebox.showerror(
                "Thiếu script",
                f"Không tìm thấy {JOIN_RALLIES_SCRIPT}")
            return

        svs = self.svs_var.get()
        cmd = [sys.executable, "join_rallies.py"]
        if svs:
            cmd.append("--svs")

        self._log("=" * 60)
        self._log(f"# BẬT AUTO RALLY{' (SvS)' if svs else ''}")
        self._log("> " + " ".join(cmd) + "   [cwd=join_rallies]")
        self._log("=" * 60)
        self._log("Chờ: mở màn 'Chiến Tranh Quái Vật' ở các cửa sổ game rồi nhấn F4.")

        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"

        try:
            self.rally_proc = subprocess.Popen(
                cmd, cwd=JOIN_RALLIES_DIR, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1, env=env)
        except Exception as e:
            self._log(f"LỖI khởi chạy auto rally: {e}")
            self.rally_proc = None
            return

        self.rally_start_btn.configure(state="disabled")
        self.rally_stop_btn.configure(state="normal")
        self.svs_check.configure(state="disabled")
        self.rally_status.configure(text="● Đang chạy", bg=COLOR_STATUS_ON)

        threading.Thread(target=self._rally_reader, args=(self.rally_proc,),
                         daemon=True).start()

    def _stop_rally(self):
        """Dừng bot auto rally: kill cả cây tiến trình (python + con)."""
        if self.rally_proc is None:
            return
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(self.rally_proc.pid)],
                capture_output=True)
            self._log("--- Đã yêu cầu DỪNG auto rally ---")
        except Exception as e:
            self._log(f"Không dừng được auto rally: {e}")

    def _rally_reader(self, proc):
        for line in iter(proc.stdout.readline, ""):
            self.rally_queue.put(line.rstrip("\n"))
        proc.stdout.close()
        code = proc.wait()
        self.rally_queue.put(f"__RALLY_DONE__{code}")

    def _poll_rally_output(self):
        try:
            while True:
                line = self.rally_queue.get_nowait()
                if line.startswith("__RALLY_DONE__"):
                    code = line[len("__RALLY_DONE__"):]
                    self._log(f"--- Auto rally kết thúc (mã thoát {code}) ---")
                    self.rally_proc = None
                    self.rally_start_btn.configure(state="normal")
                    self.rally_stop_btn.configure(state="disabled")
                    self.svs_check.configure(state="normal")
                    self.rally_status.configure(
                        text="● Đang tắt", bg=COLOR_STATUS_OFF)
                else:
                    self._log("[rally] " + line)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_rally_output)

    # ----------------------------------------------------------- ghi chú -----
    def _load_notes(self):
        """Đọc ghi chú từ user_notes.json. Lỗi/không có -> dict rỗng."""
        try:
            with open(NOTES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return {str(k): str(v) for k, v in data.items()}
        except FileNotFoundError:
            pass
        except Exception as e:
            print(f"Không đọc được ghi chú: {e}")
        return {}

    def _save_notes(self):
        """Ghi self.notes ra user_notes.json (UTF-8, giữ tiếng Việt)."""
        try:
            with open(NOTES_FILE, "w", encoding="utf-8") as f:
                json.dump(self.notes, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self._log(f"LỖI lưu ghi chú: {e}")

    def _note_preview(self, text, max_len=40):
        """Rút gọn ghi chú thành 1 dòng để hiển thị trên hàng."""
        text = (text or "").replace("\n", " | ").strip()
        if not text:
            return "(chưa có ghi chú)"
        return text if len(text) <= max_len else text[:max_len - 1] + "…"

    def _refresh_note_label(self, n):
        """Cập nhật nhãn tóm tắt ghi chú của 1 user."""
        w = self.row_widgets.get(n)
        if not w:
            return
        text = self.notes.get(str(n), "")
        w["note_label"].configure(
            text=self._note_preview(text),
            fg="#333" if text else "#999")

    def _edit_note(self, n):
        """Mở hộp thoại sửa ghi chú cho user n; lưu khi bấm OK."""
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Ghi chú - {user_label(n)}")
        dialog.geometry("480x320")
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(
            dialog,
            text="Ghi lại tiến độ (mỗi dòng 1 việc), ví dụ:\n"
                 "  - Đã làm event Cạnh Tranh Đế Vương\n"
                 "  - Đã đập trứng 1 lần\n"
                 "  - Viking đến level 32",
            justify="left", foreground="#555").pack(
            fill="x", padx=10, pady=(10, 4), anchor="w")

        text_box = scrolledtext.ScrolledText(
            dialog, height=10, wrap="word", font=("Consolas", 10))
        text_box.pack(fill="both", expand=True, padx=10, pady=4)
        text_box.insert("1.0", self.notes.get(str(n), ""))
        text_box.focus_set()

        def on_ok():
            value = text_box.get("1.0", "end").rstrip("\n").strip()
            if value:
                self.notes[str(n)] = value
            else:
                self.notes.pop(str(n), None)
            self._save_notes()
            self._refresh_note_label(n)
            dialog.destroy()

        def on_clear():
            text_box.delete("1.0", "end")

        btn_bar = ttk.Frame(dialog)
        btn_bar.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(btn_bar, text="Lưu", command=on_ok).pack(side="right")
        ttk.Button(btn_bar, text="Hủy",
                   command=dialog.destroy).pack(side="right", padx=6)
        ttk.Button(btn_bar, text="Xóa nội dung",
                   command=on_clear).pack(side="left")

        dialog.bind("<Escape>", lambda e: dialog.destroy())

    def _log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("clam")
    except tk.TclError:
        pass
    QuickLaunchUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()

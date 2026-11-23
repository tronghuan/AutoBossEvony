# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "cryptography>=42",
#     "playwright>=1.45",
# ]
# ///
"""
Email Manager - quản lý & tự động đăng nhập nhiều tài khoản email
(Gmail, Outlook/Hotmail, Yahoo) bằng tên gợi nhớ.

CHẠY BẰNG uv (tự cài thư viện theo khối "/// script" ở đầu file):
    uv run email_manager.py

CHẠY BẰNG pip:
    pip install cryptography playwright
    python email_manager.py

Trình duyệt: dùng Chrome/Edge có sẵn trên máy; nếu không có thì tự tải Chromium
của Playwright ở lần đăng nhập đầu tiên.

Gmail: mỗi tài khoản có hồ sơ trình duyệt riêng (thư mục profiles/<id>) nên chỉ cần
đăng nhập 1 lần; các lần sau mở thẳng hộp thư cho tới khi Google bắt đăng nhập lại.
Hãy đóng cửa sổ trình duyệt bằng tay (không thoát app trước) để phiên được lưu.

DỮ LIỆU:
    - Windows : %APPDATA%\\EmailManager\\accounts.enc + secret.key (ẩn)
    - Khác    : ~/.email_manager/accounts.enc + secret.key
    accounts.enc được mã hóa bằng Fernet (AES-128-CBC + HMAC-SHA256).
    MẤT secret.key = MẤT toàn bộ dữ liệu -> hãy sao lưu file này ở nơi an toàn.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import queue
import time
import uuid
from pathlib import Path

import tkinter as tk
from tkinter import ttk, messagebox

try:
    from cryptography.fernet import Fernet, InvalidToken
except ImportError:
    _root = tk.Tk()
    _root.withdraw()
    messagebox.showerror(
        "Thiếu thư viện",
        "Chưa cài 'cryptography'.\n\nChạy lệnh:\n    pip install cryptography playwright",
    )
    sys.exit(1)


APP_NAME = "Email Manager"
LOGIN_TIMEOUT_MS = 30_000  # thời gian chờ tối đa cho mỗi ô nhập xuất hiện

PROVIDERS = {
    "google": {
        "label": "Gmail",
        "url": "https://accounts.google.com/ServiceLogin?service=mail&continue=https%3A%2F%2Fmail.google.com%2Fmail%2F",
        # Có inbox_url -> dùng hồ sơ trình duyệt lưu trên đĩa, lần sau vào thẳng hộp thư
        "inbox_url": "https://mail.google.com/mail/u/0/",
        "inbox_re": r"^https://mail\.google\.com/mail/",
        "email_input": 'input[type="email"], #identifierId',
        "email_next": "#identifierNext button, #identifierNext",
        "password_input": 'input[name="Passwd"], input[type="password"]',
        "password_next": "#passwordNext button, #passwordNext",
    },
    "microsoft": {
        "label": "Outlook",
        "url": "https://login.live.com/",
        "email_input": 'input[name="loginfmt"], input[type="email"]',
        "email_next": '#idSIButton9, button[type="submit"]',
        "password_input": 'input[name="passwd"], input[type="password"]',
        "password_next": '#idSIButton9, button[type="submit"]',
    },
    "yahoo": {
        "label": "Yahoo",
        "url": "https://login.yahoo.com/",
        "email_input": '#username, input[name="username"], #login-username',
        "email_next": 'button[name="signin"], #login-signin',
        "password_input": 'input[name="password"], #login-passwd, input[type="password"]',
        "password_next": 'button[name="verifyPassword"], button[type="submit"], #login-signin',
    },
}

DOMAIN_MAP = {
    "google": ("gmail.com", "googlemail.com"),
    "microsoft": ("outlook.", "hotmail.", "live.", "msn.com", "passport.com"),
    "yahoo": ("yahoo.", "ymail.com", "rocketmail.com"),
}

PROVIDER_CHOICES = ["Tự động nhận diện"] + [p["label"] for p in PROVIDERS.values()]

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def detect_provider(email):
    """Trả về key trong PROVIDERS dựa vào đuôi email, hoặc None nếu không nhận ra."""
    domain = email.rsplit("@", 1)[-1].lower().strip()
    for key, patterns in DOMAIN_MAP.items():
        for pat in patterns:
            # "outlook." khớp outlook.com, outlook.com.vn...; "gmail.com" phải khớp chính xác
            if (pat.endswith(".") and domain.startswith(pat)) or domain == pat:
                return key
    return None


def resolve_provider(account):
    return account.get("provider") or detect_provider(account["email"])


# ---------------------------------------------------------------------------
# Lưu trữ mã hóa
# ---------------------------------------------------------------------------

def get_data_dir():
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home()))
        return base / "EmailManager"
    return Path.home() / ".email_manager"


def _hide_file(path):
    """Đặt thuộc tính ẩn (Windows) / quyền chỉ chủ sở hữu đọc (Unix)."""
    try:
        if os.name == "nt":
            import ctypes
            FILE_ATTRIBUTE_HIDDEN = 0x02
            ctypes.windll.kernel32.SetFileAttributesW(str(path), FILE_ATTRIBUTE_HIDDEN)
        else:
            os.chmod(path, 0o600)
    except Exception:
        pass  # không ẩn được cũng không sao, chỉ là lớp phụ


class AccountStore:
    """Đọc/ghi danh sách tài khoản, toàn bộ nội dung file được mã hóa bằng Fernet."""

    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.key_path = self.data_dir / "secret.key"
        self.data_path = self.data_dir / "accounts.enc"
        self.fernet = Fernet(self._load_or_create_key())
        self.accounts = []
        self.load_warning = None  # thông báo cho GUI nếu file dữ liệu có vấn đề

    def _load_or_create_key(self):
        if self.key_path.exists():
            key = self.key_path.read_bytes().strip()
            Fernet(key)  # ném lỗi ngay nếu key hỏng
            return key
        key = Fernet.generate_key()
        with open(self.key_path, "wb") as f:
            f.write(key)
        _hide_file(self.key_path)
        return key

    def load(self):
        self.accounts = []
        if not self.data_path.exists() or self.data_path.stat().st_size == 0:
            return self.accounts
        try:
            raw = self.fernet.decrypt(self.data_path.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, list):
                raise ValueError("định dạng dữ liệu không hợp lệ")
            self.accounts = [a for a in data if isinstance(a, dict) and "email" in a]
        except (InvalidToken, ValueError, UnicodeDecodeError) as e:
            # Không ghi đè dữ liệu cũ: đổi tên để người dùng còn cơ hội khôi phục
            backup = self.data_path.with_name(
                f"accounts.enc.broken-{time.strftime('%Y%m%d-%H%M%S')}"
            )
            try:
                self.data_path.rename(backup)
                where = f"Đã sao lưu file cũ thành:\n{backup}"
            except OSError:
                where = "Không thể sao lưu file cũ."
            reason = "sai khóa secret.key" if isinstance(e, InvalidToken) else str(e)
            self.load_warning = f"Không đọc được accounts.enc ({reason}).\n{where}"
        return self.accounts

    def save(self):
        payload = json.dumps(self.accounts, ensure_ascii=False).encode("utf-8")
        token = self.fernet.encrypt(payload)
        tmp = self.data_path.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            f.write(token)
        os.replace(tmp, self.data_path)  # ghi nguyên tử, không để file dở dang

    def add(self, alias, email, password, provider):
        self.accounts.append({
            "id": uuid.uuid4().hex,
            "alias": alias,
            "email": email,
            "password": password,
            "provider": provider,  # None = tự nhận diện theo đuôi email
        })
        self.save()

    def profile_dir(self, account_id):
        """Hồ sơ trình duyệt riêng của tài khoản (cookie/phiên đăng nhập)."""
        return self.data_dir / "profiles" / account_id

    def remove(self, account_id):
        self.accounts = [a for a in self.accounts if a["id"] != account_id]
        self.save()
        shutil.rmtree(self.profile_dir(account_id), ignore_errors=True)

    def get(self, account_id):
        return next((a for a in self.accounts if a["id"] == account_id), None)


# ---------------------------------------------------------------------------
# Tự động hóa trình duyệt
# ---------------------------------------------------------------------------

def _open_context(p, report, profile_dir=None):
    """Mở trình duyệt, ưu tiên Chrome/Edge đã cài trên máy (ít bị Google chặn hơn),
    sau đó Chromium của Playwright. Có profile_dir -> hồ sơ lưu trên đĩa, giữ cookie/phiên
    đăng nhập giữa các lần mở; không có -> phiên tạm, đóng là mất."""
    common = dict(
        headless=False,
        args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
        ignore_default_args=["--enable-automation"],
    )

    def launch(channel):
        opts = dict(common, channel=channel) if channel else common
        if profile_dir:
            return p.chromium.launch_persistent_context(str(profile_dir), no_viewport=True, **opts)
        return p.chromium.launch(**opts).new_context(no_viewport=True)

    last_error = None
    for channel in ("chrome", "msedge", None):
        try:
            return launch(channel)
        except Exception as e:
            last_error = e

    # Không có trình duyệt nào -> tự tải Chromium của Playwright rồi thử lại
    report("Không tìm thấy Chrome/Edge, đang tải Chromium (~150MB, chỉ lần đầu)...")
    try:
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                       check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return launch(None)
    except Exception as e:
        last_error = e
    raise RuntimeError(
        "Không mở được trình duyệt. Hãy chạy: playwright install chromium\n\n"
        f"Chi tiết: {last_error}"
    )


def _visible(sel):
    # Google có sẵn ô password ẩn (hiddenPassword) -> chỉ lấy phần tử đang hiển thị
    return f"{sel} >> visible=true"


def _fill_and_submit(page, input_sel, button_sel, value):
    field = page.locator(_visible(input_sel)).first
    field.wait_for(timeout=LOGIN_TIMEOUT_MS)
    field.click()
    field.fill(value)
    button = page.locator(_visible(button_sel)).first
    try:
        if button.count():
            button.click()
            return
    except Exception:
        pass
    field.press("Enter")


def _is_logged_in(page, cfg, timeout_s=20):
    """Mở hộp thư bằng phiên đã lưu. True nếu vào được hộp thư, False nếu bị đưa về trang đăng nhập."""
    page.goto(cfg["inbox_url"], wait_until="domcontentloaded", timeout=60_000)
    login_fields = page.locator(_visible(f"{cfg['email_input']}, {cfg['password_input']}"))
    stable = 0
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        page.wait_for_timeout(1000)
        if re.match(cfg["inbox_re"], page.url):
            # Google có thể chuyển qua accounts.google.com rồi quay lại -> chờ URL đứng yên
            stable += 1
            if stable >= 2:
                return True
        else:
            stable = 0
            if login_fields.count():
                return False
    return False


def _fill_login(page, cfg, account, report, name):
    page.locator(_visible(f"{cfg['email_input']}, {cfg['password_input']}")).first.wait_for(
        timeout=LOGIN_TIMEOUT_MS)
    # Phiên cũ hết hạn: Google có thể nhớ email và hỏi thẳng mật khẩu
    if page.locator(_visible(cfg["email_input"])).count():
        report(f"[{name}] Đang điền email...")
        _fill_and_submit(page, cfg["email_input"], cfg["email_next"], account["email"])

    report(f"[{name}] Đang điền mật khẩu...")
    _fill_and_submit(page, cfg["password_input"], cfg["password_next"], account["password"])


def run_login(account, report, profile_dir):
    """Chạy trong thread riêng. report(msg) gửi trạng thái về GUI; luôn kết thúc bằng DONE:<id>."""
    try:
        _run_login(account, report, profile_dir)
    finally:
        report(f"DONE:{account['id']}")


def _run_login(account, report, profile_dir):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        report("ERROR:Chưa cài Playwright.\n\nChạy lệnh:\n    pip install playwright\n    playwright install chromium")
        return

    name = account["alias"]
    provider_key = resolve_provider(account)
    if provider_key not in PROVIDERS:
        report(f"ERROR:Không nhận diện được nhà cung cấp cho {account['email']}.\n"
               "Hãy xóa và thêm lại tài khoản, chọn nhà cung cấp thủ công.")
        return
    cfg = PROVIDERS[provider_key]
    keep_session = "inbox_url" in cfg

    try:
        with sync_playwright() as p:
            context = _open_context(p, report, profile_dir if keep_session else None)
            closed = threading.Event()
            context.on("close", lambda _: closed.set())
            page = context.pages[0] if context.pages else context.new_page()

            try:
                report(f"[{name}] Đang mở {cfg['label']}...")
                if keep_session and _is_logged_in(page, cfg):
                    report(f"[{name}] Đã đăng nhập sẵn (dùng phiên đã lưu).")
                else:
                    page.goto(cfg["url"], wait_until="domcontentloaded", timeout=60_000)
                    _fill_login(page, cfg, account, report, name)
                    report(f"[{name}] Đã điền xong. Hãy hoàn tất xác thực 2 bước (nếu có) trên trình duyệt.")
            except Exception as e:
                # Không đóng trình duyệt: trang có thể đang hiện captcha / chọn cách đăng nhập khác
                short = str(e).splitlines()[0] if str(e) else type(e).__name__
                report(f"[{name}] Không tự điền tiếp được ({short}). Hãy thao tác thủ công trên trình duyệt.")

            # Giữ trình duyệt mở cho tới khi người dùng đóng cửa sổ.
            # Đóng bằng tay để Chrome kịp ghi cookie -> lần sau không phải đăng nhập lại.
            browser = context.browser
            while not closed.is_set() and context.pages and (browser is None or browser.is_connected()):
                try:
                    context.pages[0].wait_for_timeout(500)
                except Exception:
                    time.sleep(0.2)  # tab vừa bị đóng trong lúc chờ -> kiểm tra lại

            try:
                context.close()
                if browser:
                    browser.close()
            except Exception:
                pass
            report(f"[{name}] Đã đóng trình duyệt.")
    except Exception as e:
        report(f"ERROR:[{name}] Lỗi khi đăng nhập:\n{e}")


# ---------------------------------------------------------------------------
# Giao diện
# ---------------------------------------------------------------------------

class AddAccountDialog(tk.Toplevel):
    def __init__(self, parent, existing_emails):
        super().__init__(parent)
        self.title("Thêm tài khoản mới")
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        self.existing_emails = {e.lower() for e in existing_emails}

        frm = ttk.Frame(self, padding=16)
        frm.grid(sticky="nsew")

        self.alias_var = tk.StringVar()
        self.email_var = tk.StringVar()
        self.pass_var = tk.StringVar()
        self.provider_var = tk.StringVar(value=PROVIDER_CHOICES[0])
        self.show_var = tk.BooleanVar(value=False)

        ttk.Label(frm, text="Tên gợi nhớ:").grid(row=0, column=0, sticky="w", pady=4)
        alias_entry = ttk.Entry(frm, textvariable=self.alias_var, width=36)
        alias_entry.grid(row=0, column=1, pady=4)

        ttk.Label(frm, text="Địa chỉ Email:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=self.email_var, width=36).grid(row=1, column=1, pady=4)

        ttk.Label(frm, text="Mật khẩu:").grid(row=2, column=0, sticky="w", pady=4)
        self.pass_entry = ttk.Entry(frm, textvariable=self.pass_var, width=36, show="•")
        self.pass_entry.grid(row=2, column=1, pady=4)

        ttk.Checkbutton(frm, text="Hiện mật khẩu", variable=self.show_var,
                        command=self._toggle_password).grid(row=3, column=1, sticky="w")

        ttk.Label(frm, text="Nhà cung cấp:").grid(row=4, column=0, sticky="w", pady=4)
        ttk.Combobox(frm, textvariable=self.provider_var, values=PROVIDER_CHOICES,
                     state="readonly", width=33).grid(row=4, column=1, pady=4)

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, pady=(12, 0), sticky="e")
        ttk.Button(btns, text="Lưu", command=self._on_ok).pack(side="left", padx=4)
        ttk.Button(btns, text="Hủy", command=self.destroy).pack(side="left")

        self.bind("<Return>", lambda e: self._on_ok())
        self.bind("<Escape>", lambda e: self.destroy())

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

        self.grab_set()
        alias_entry.focus_set()

    def _toggle_password(self):
        self.pass_entry.configure(show="" if self.show_var.get() else "•")

    def _on_ok(self):
        alias = self.alias_var.get().strip()
        email = self.email_var.get().strip()
        password = self.pass_var.get()

        if not alias or not email or not password:
            messagebox.showwarning("Thiếu thông tin", "Vui lòng nhập đủ tên gợi nhớ, email và mật khẩu.", parent=self)
            return
        if not EMAIL_RE.match(email):
            messagebox.showwarning("Email không hợp lệ", f"'{email}' không phải địa chỉ email hợp lệ.", parent=self)
            return
        if email.lower() in self.existing_emails:
            messagebox.showwarning("Trùng tài khoản", f"Email {email} đã có trong danh sách.", parent=self)
            return

        choice = self.provider_var.get()
        provider = next((k for k, v in PROVIDERS.items() if v["label"] == choice), None)
        if provider is None and detect_provider(email) is None:
            messagebox.showwarning(
                "Không nhận diện được",
                "Không nhận diện được nhà cung cấp từ đuôi email.\n"
                "Vui lòng chọn nhà cung cấp thủ công (ví dụ Gmail cho Google Workspace).",
                parent=self,
            )
            return

        self.result = (alias, email, password, provider)
        self.destroy()


class EmailManagerApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("620x400")
        self.root.minsize(480, 300)
        self.events = queue.Queue()
        self.running = set()  # id các tài khoản đang mở trình duyệt

        try:
            self.store = AccountStore(get_data_dir())
            self.store.load()
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Không khởi tạo được kho dữ liệu:\n{e}")
            root.destroy()
            return

        self._build_ui()
        self.refresh_list()

        if self.store.load_warning:
            messagebox.showwarning(APP_NAME, self.store.load_warning)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(200, self._poll_events)

    def on_close(self):
        if self.running and not messagebox.askyesno(
            APP_NAME,
            f"Đang có {len(self.running)} trình duyệt mở. Thoát ứng dụng sẽ đóng luôn trình duyệt "
            "và phiên đăng nhập vừa tạo có thể chưa kịp lưu.\n\nVẫn thoát?",
        ):
            return
        self.root.destroy()

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill="both", expand=True)

        ttk.Label(main, text="Danh sách tài khoản (nhấp đúp để đăng nhập):").pack(anchor="w")

        list_frame = ttk.Frame(main)
        list_frame.pack(fill="both", expand=True, pady=(4, 8))

        self.tree = ttk.Treeview(list_frame, columns=("account", "provider"),
                                 show="headings", selectmode="browse")
        self.tree.heading("account", text="Tên gợi nhớ - Email")
        self.tree.heading("provider", text="Nhà cung cấp")
        self.tree.column("account", width=420)
        self.tree.column("provider", width=120, anchor="center")
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.login_selected())
        self.tree.bind("<Delete>", lambda e: self.delete_selected())

        btns = ttk.Frame(main)
        btns.pack(fill="x")
        ttk.Button(btns, text="Thêm tài khoản mới", command=self.add_account).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Đăng nhập ngay", command=self.login_selected).pack(side="left", padx=6)
        ttk.Button(btns, text="Xóa tài khoản", command=self.delete_selected).pack(side="left", padx=6)

        self.status_var = tk.StringVar(value=f"Dữ liệu: {self.store.data_path}")
        ttk.Label(self.root, textvariable=self.status_var, relief="sunken",
                  anchor="w", padding=(6, 2)).pack(side="bottom", fill="x")

    def refresh_list(self):
        self.tree.delete(*self.tree.get_children())
        for acc in sorted(self.store.accounts, key=lambda a: a["alias"].lower()):
            key = resolve_provider(acc)
            label = PROVIDERS[key]["label"] if key in PROVIDERS else "?"
            self.tree.insert("", "end", iid=acc["id"],
                             values=(f"{acc['alias']} - {acc['email']}", label))

    def _selected_account(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(APP_NAME, "Vui lòng chọn một tài khoản trong danh sách.")
            return None
        return self.store.get(sel[0])

    def add_account(self):
        dlg = AddAccountDialog(self.root, [a["email"] for a in self.store.accounts])
        self.root.wait_window(dlg)
        if not dlg.result:
            return
        try:
            self.store.add(*dlg.result)
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Không lưu được tài khoản:\n{e}")
            self.store.load()
        self.refresh_list()
        self.status_var.set(f"Đã thêm tài khoản '{dlg.result[0]}'.")

    def delete_selected(self):
        acc = self._selected_account()
        if not acc:
            return
        if acc["id"] in self.running:
            messagebox.showinfo(APP_NAME, "Hãy đóng trình duyệt của tài khoản này trước khi xóa.")
            return
        if not messagebox.askyesno(APP_NAME, f"Xóa tài khoản '{acc['alias']} - {acc['email']}'?\n"
                                             "Phiên đăng nhập đã lưu cũng sẽ bị xóa."):
            return
        try:
            self.store.remove(acc["id"])
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Không xóa được tài khoản:\n{e}")
            self.store.load()
        self.refresh_list()
        self.status_var.set(f"Đã xóa tài khoản '{acc['alias']}'.")

    def login_selected(self):
        acc = self._selected_account()
        if not acc:
            return
        if acc["id"] in self.running:
            messagebox.showinfo(APP_NAME, f"Trình duyệt của '{acc['alias']}' đang mở rồi.")
            return
        self.running.add(acc["id"])
        threading.Thread(target=run_login, daemon=True,
                         args=(dict(acc), self.events.put, self.store.profile_dir(acc["id"]))).start()
        self.status_var.set(f"[{acc['alias']}] Đang khởi động trình duyệt...")

    def _poll_events(self):
        # Thread đăng nhập không được chạm vào tkinter -> gửi trạng thái qua queue
        try:
            while True:
                msg = self.events.get_nowait()
                if msg.startswith("DONE:"):
                    self.running.discard(msg[len("DONE:"):])
                elif msg.startswith("ERROR:"):
                    text = msg[len("ERROR:"):]
                    self.status_var.set(text.splitlines()[0])
                    messagebox.showerror(APP_NAME, text)
                else:
                    self.status_var.set(msg)
        except queue.Empty:
            pass
        self.root.after(200, self._poll_events)


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista" if os.name == "nt" else "clam")
    except tk.TclError:
        pass
    EmailManagerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

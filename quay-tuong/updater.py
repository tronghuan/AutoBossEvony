"""
updater.py
==========
Tự cập nhật app (bản đóng gói QuayTuong.exe).

Luồng:
  1. BẢN CŨ  prepare():  kiểm tra quyền ghi + dung lượng -> tải gói zip -> so SHA-256 / kích thước
                         (lấy từ file cấu hình ĐÃ KÝ, nên không ai tráo được gói) -> giải nén vào _update/new.
  2. BẢN CŨ  launch_apply(): chạy _update/new/QuayTuong.exe --apply-update ... rồi tự thoát.
  3. BẢN MỚI apply() (chạy từ _update/new, cửa sổ nhỏ báo tiến trình):
       chờ bản cũ thoát -> cất exe + _internal cũ vào _update/old -> chép bản mới vào
       -> KIỂM TRA 1: chạy "QuayTuong.exe --selftest" (đúng phiên bản, đủ ảnh mẫu, OCR, chữ ký)
       -> KIỂM TRA 2: mở app thật, chờ app báo đã khởi động xong (file started_ok.json)
       Lỗi ở bất kỳ bước nào -> khôi phục bản cũ và mở lại bản cũ.
  4. Kết quả ghi vào update_status.json; app đọc khi mở để báo thành công, hoặc báo thất bại
     kèm link hướng dẫn cập nhật thủ công.

Dữ liệu người dùng (settings.json, state.json, my_templates, logs...) không bị đụng tới.
"""

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import requests

import config_store as cs
import endpoints

EXE_NAME = "QuayTuong.exe"
PAYLOAD = (EXE_NAME, "_internal")          # những thứ được thay khi cập nhật
STATUS_NAME = "update_status.json"
SELFTEST_TIMEOUT = 180
START_TIMEOUT = 120


class UpdateError(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason            # khoá i18n "upd_err_..."
        self.detail = str(detail)


def update_dir(app_dir=None):
    return os.path.join(app_dir or cs.APP_DIR, "_update")


def status_path(app_dir=None):
    return os.path.join(app_dir or cs.APP_DIR, STATUS_NAME)


def marker_path(app_dir=None):
    return os.path.join(update_dir(app_dir), "started_ok.json")


def _log(app_dir, msg):
    try:
        os.makedirs(os.path.join(app_dir, "logs"), exist_ok=True)
        with open(os.path.join(app_dir, "logs", "update.log"), "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")
    except OSError:
        pass


def _url_ok(url):
    u = str(url or "")
    return u.startswith("https://") or u.startswith(("http://127.0.0.1", "http://localhost"))


def unsupported_reason(info):
    """Khoá lý do không tự cập nhật được, hoặc None nếu được."""
    if not getattr(sys, "frozen", False):
        return "upd_err_not_frozen"
    if not info or not _url_ok(info.get("package_url")) or not info.get("package_sha256"):
        return "upd_err_no_package"
    return None


# =============================================================================== BẢN CŨ
def _check_writable(app_dir):
    d = update_dir(app_dir)
    try:
        os.makedirs(d, exist_ok=True)
        test = os.path.join(d, ".write_test")
        with open(test, "w") as f:
            f.write("ok")
        os.remove(test)
        # thư mục app cũng phải đổi tên được file (bước thay thế)
        probe = os.path.join(app_dir, ".write_test")
        with open(probe, "w") as f:
            f.write("ok")
        os.replace(probe, probe + "2")
        os.remove(probe + "2")
    except OSError as e:
        raise UpdateError("upd_err_no_write", app_dir) from e


def _rmtree(path, tries=10):
    for i in range(tries):
        if not os.path.exists(path):
            return
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            return
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(0.5)


def _retry(fn, tries=20, delay=0.5):
    """Lặp lại khi file đang bị khoá tạm (phần mềm diệt virus, Windows Search...)."""
    for i in range(tries):
        try:
            return fn()
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(delay)


def prepare(info, progress=None, cancelled=None, app_dir=None):
    """Tải + kiểm tra + giải nén gói. Trả về thư mục chứa QuayTuong.exe mới."""
    app_dir = app_dir or cs.APP_DIR
    progress = progress or (lambda done, total: None)
    cancelled = cancelled or (lambda: False)
    url = info["package_url"]
    want_sha = str(info["package_sha256"]).lower()
    want_size = int(info.get("package_size") or 0)

    _check_writable(app_dir)
    need = (want_size or 300 * 2 ** 20) * 4
    if shutil.disk_usage(app_dir).free < need:
        raise UpdateError("upd_err_disk", f"{need // 2 ** 20} MB")

    d = update_dir(app_dir)
    zip_path = os.path.join(d, "package.zip")
    new_dir = os.path.join(d, "new")
    for p in (zip_path, new_dir, os.path.join(d, "old"), marker_path(app_dir)):
        _rmtree(p)

    _log(app_dir, f"tải {url}")
    sha = hashlib.sha256()
    done = 0
    try:
        with requests.get(url, stream=True, timeout=30,
                          headers={"User-Agent": f"QuayTuong/{endpoints.APP_VERSION}"}) as r:
            r.raise_for_status()
            total = want_size or int(r.headers.get("content-length") or 0)
            with open(zip_path, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    if cancelled():
                        raise UpdateError("upd_err_cancelled")
                    f.write(chunk)
                    sha.update(chunk)
                    done += len(chunk)
                    if want_size and done > want_size:
                        raise UpdateError("upd_err_checksum", "size")
                    progress(done, total)
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError("upd_err_download", e) from e

    if (want_size and done != want_size) or sha.hexdigest() != want_sha:
        _log(app_dir, f"sai checksum: {sha.hexdigest()} / {done} bytes")
        raise UpdateError("upd_err_checksum", sha.hexdigest()[:12])

    try:
        with zipfile.ZipFile(zip_path) as z:
            root = os.path.realpath(new_dir)
            for m in z.infolist():
                dest = os.path.realpath(os.path.join(new_dir, m.filename))
                if dest != root and not dest.startswith(root + os.sep):
                    raise UpdateError("upd_err_bad_package", m.filename)
            z.extractall(new_dir)
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError("upd_err_bad_package", e) from e
    _rmtree(zip_path)

    src = find_payload(new_dir)
    if not src:
        raise UpdateError("upd_err_bad_package", "QuayTuong.exe/_internal")
    _log(app_dir, f"đã giải nén bản mới vào {src}")
    return src


def find_payload(folder):
    """Thư mục chứa QuayTuong.exe + _internal (gói có thể có 1 thư mục bọc ngoài)."""
    cands = [folder] + [os.path.join(folder, n) for n in os.listdir(folder)
                        if os.path.isdir(os.path.join(folder, n))]
    for c in cands:
        if os.path.isfile(os.path.join(c, EXE_NAME)) and os.path.isdir(os.path.join(c, "_internal")):
            return c
    return None


def launch_apply(new_root, to_version, guide_url="", download_url="", app_dir=None):
    """Mở bản mới (ở thư mục tạm) để nó tự thay thế bản cũ. Bản cũ phải thoát ngay sau đó."""
    app_dir = app_dir or cs.APP_DIR
    args = [os.path.join(new_root, EXE_NAME), "--apply-update", app_dir, str(os.getpid()),
            endpoints.APP_VERSION, to_version, guide_url or "", download_url or ""]
    _log(app_dir, f"chạy trình cập nhật: {args[0]}")
    subprocess.Popen(args, cwd=new_root, close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


# =============================================================================== BẢN MỚI (trình cập nhật)
def _wait_pid(pid, timeout):
    """True nếu tiến trình pid đã thoát trong thời hạn."""
    SYNCHRONIZE = 0x00100000
    h = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not h:
        return True                     # không còn tiến trình
    try:
        return ctypes.windll.kernel32.WaitForSingleObject(h, int(timeout * 1000)) == 0
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def write_status(app_dir, **data):
    data["time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(status_path(app_dir), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def read_status(app_dir=None):
    try:
        with open(status_path(app_dir), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def clear_status(app_dir=None):
    try:
        os.remove(status_path(app_dir))
    except OSError:
        pass


def selftest_ok(app_dir, version):
    """Chạy selftest của exe đã cài; trả về (ok, chi tiết)."""
    exe = os.path.join(app_dir, EXE_NAME)
    out = os.path.join(app_dir, "logs", "selftest.txt")
    _rmtree(out)
    try:
        p = subprocess.run([exe, "--selftest"], cwd=app_dir, timeout=SELFTEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, "timeout"
    except OSError as e:
        return False, str(e)
    try:
        with open(out, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False, f"exit {p.returncode}, no selftest.txt"
    bad = [ln for ln in text.splitlines() if any(w in ln for w in ("MISSING", "ERROR", "FAIL"))]
    if f"version: {version}" not in text:
        bad.insert(0, "version")
    return (not bad and p.returncode == 0), "; ".join(bad)[:300] or f"exit {p.returncode}"


class Applier:
    """Các bước thay thế bản cũ (chạy trong bản mới). say(text) báo tiến trình."""

    def __init__(self, app_dir, old_pid, from_v, to_v, guide_url="", download_url="", say=None):
        self.app_dir, self.old_pid = app_dir, old_pid
        self.from_v, self.to_v = from_v, to_v
        self.guide_url, self.download_url = guide_url, download_url
        self.say = say or (lambda key, **kw: None)
        self.src = os.path.dirname(os.path.abspath(sys.executable))
        self.old_dir = os.path.join(update_dir(app_dir), "old")
        self.backed_up = []
        self.result = None

    def log(self, msg):
        _log(self.app_dir, msg)

    def run(self):
        try:
            self._run()
            write_status(self.app_dir, status="ok", **{"from": self.from_v, "to": self.to_v})
            self.result = ("ok", "")
            self.log(f"cập nhật {self.from_v} -> {self.to_v}: THÀNH CÔNG")
        except UpdateError as e:
            self.log(f"lỗi {e.reason}: {e.detail}")
            restored = self._rollback()
            write_status(self.app_dir, status="failed", reason=e.reason, detail=e.detail,
                         rolled_back=restored, guide_url=self.guide_url, download_url=self.download_url,
                         **{"from": self.from_v, "to": self.to_v})
            self.result = ("failed", e.reason, e.detail, restored)
            if restored:
                self._start_old()
        return self.result

    def _run(self):
        self.say("upd_step_wait")
        if not _wait_pid(self.old_pid, 60):
            raise UpdateError("upd_err_old_running")
        time.sleep(0.5)

        self.say("upd_step_backup")
        _rmtree(self.old_dir)
        os.makedirs(self.old_dir)
        try:
            for name in PAYLOAD:
                cur = os.path.join(self.app_dir, name)
                if os.path.exists(cur):
                    _retry(lambda c=cur, n=name: os.replace(c, os.path.join(self.old_dir, n)))
                    self.backed_up.append(name)
        except OSError as e:
            raise UpdateError("upd_err_replace", e) from e

        self.say("upd_step_copy")
        try:
            _retry(lambda: shutil.copytree(os.path.join(self.src, "_internal"),
                                           os.path.join(self.app_dir, "_internal"), dirs_exist_ok=True), tries=5)
            _retry(lambda: shutil.copy2(os.path.join(self.src, EXE_NAME), os.path.join(self.app_dir, EXE_NAME)))
        except OSError as e:
            raise UpdateError("upd_err_replace", e) from e

        self.say("upd_step_verify")
        ok, detail = selftest_ok(self.app_dir, self.to_v)
        self.log(f"selftest: {'OK' if ok else 'LỖI'} {detail}")
        if not ok:
            raise UpdateError("upd_err_selftest", detail)

        self.say("upd_step_start")
        mk = marker_path(self.app_dir)
        _rmtree(mk)
        try:
            proc = subprocess.Popen([os.path.join(self.app_dir, EXE_NAME), "--post-update"], cwd=self.app_dir,
                                    close_fds=True, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        except OSError as e:
            raise UpdateError("upd_err_start", e) from e
        t0 = time.time()
        while time.time() - t0 < START_TIMEOUT:
            if os.path.exists(mk):
                try:
                    with open(mk, encoding="utf-8") as f:
                        v = json.load(f).get("version")
                except (OSError, ValueError):
                    v = None
                if v != self.to_v:
                    proc.kill()
                    raise UpdateError("upd_err_version", v)
                return
            if proc.poll() is not None:
                raise UpdateError("upd_err_start", f"exit {proc.returncode}")
            time.sleep(0.5)
        proc.kill()
        raise UpdateError("upd_err_start", "timeout")

    def _rollback(self):
        """Đưa bản cũ trở lại. True nếu thành công."""
        if not self.backed_up:
            return True                  # chưa đụng tới bản cũ
        self.say("upd_step_rollback")
        try:
            for name in PAYLOAD:
                cur = os.path.join(self.app_dir, name)
                if name in self.backed_up and os.path.exists(cur):
                    _retry(lambda c=cur: _rmtree(c), tries=5)
            for name in self.backed_up:
                _retry(lambda n=name: os.replace(os.path.join(self.old_dir, n), os.path.join(self.app_dir, n)))
            self.log("đã khôi phục bản cũ")
            return True
        except OSError as e:
            self.log(f"KHÔNG khôi phục được bản cũ: {e}")
            return False

    def _start_old(self):
        exe = os.path.join(self.app_dir, EXE_NAME)
        try:
            subprocess.Popen([exe], cwd=self.app_dir, close_fds=True,
                             creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        except OSError as e:
            self.log(f"không mở lại được bản cũ: {e}")


def apply_main(argv):
    """QuayTuong.exe --apply-update <app_dir> <pid> <from> <to> [guide_url] [download_url]"""
    import tkinter as tk
    import webbrowser

    from i18n import set_language, tr

    i = argv.index("--apply-update")
    args = argv[i + 1:] + ["", ""]
    app_dir, pid, from_v, to_v, guide_url, download_url = args[:6]
    try:
        with open(os.path.join(app_dir, "settings.json"), encoding="utf-8") as f:
            set_language(json.load(f).get("language", "vi"))
    except (OSError, ValueError):
        pass

    root = tk.Tk()
    root.title(tr("app_title"))
    root.geometry("460x170")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    head = tk.Label(root, text=tr("upd_applying", v=to_v), font=("Segoe UI", 12, "bold"))
    head.pack(pady=(18, 8))
    msg = tk.Label(root, text="…", font=("Segoe UI", 10), wraplength=420, justify="center")
    msg.pack(padx=12)
    btns = tk.Frame(root)
    btns.pack(pady=12)

    def say(key, **kw):
        root.after(0, lambda: msg.configure(text=tr(key, **kw)))

    ap = Applier(app_dir, pid, from_v, to_v, guide_url, download_url, say=say)

    def finished():
        res = ap.result
        if res[0] == "ok" or res[3]:     # thành công, hoặc đã khôi phục + mở lại bản cũ (bản cũ sẽ báo lỗi)
            root.destroy()
            return
        # khôi phục thất bại: không còn app nào để báo -> báo ngay tại đây
        head.configure(text=tr("upd_failed_title"), fg="#dc2626")
        msg.configure(text=tr("upd_rollback_failed", dir=app_dir))
        root.geometry("520x220")
        url = guide_url or download_url
        if url:
            tk.Button(btns, text=tr("upd_open_guide"), command=lambda: webbrowser.open(url)).pack(side="left", padx=6)
        tk.Button(btns, text=tr("close"), command=root.destroy).pack(side="left", padx=6)

    def work():
        ap.run()
        root.after(0, finished)

    threading.Thread(target=work, daemon=True).start()
    root.mainloop()

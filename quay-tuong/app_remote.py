"""
app_remote.py
=============
Phần giao diện cho cấu hình từ xa + thống kê: quảng cáo, popup, tab Ủng hộ, thông báo cập nhật,
khoá khẩn cấp, hộp xin đồng ý thống kê, mục Quyền riêng tư trong Cài đặt.
Dùng như mixin của App (app.py).
"""

import json
import logging
import os
import random
import shutil
import sys
import threading
import time
import tkinter.messagebox as mb
import webbrowser

import customtkinter as ctk
from PIL import Image

import config_store as cs
import endpoints
import remote
import telemetry
import updater
from i18n import T, tr

log = logging.getLogger("quay_tuong")

C_MUTED = "#9ca3af"
C_OK = "#22c55e"
ORANGE = "#ea580c"
ORANGE_HOVER = "#c2410c"
AD_ROTATE_MS = 30_000


def open_url(url):
    if url and str(url).startswith(("https://", "http://")):
        webbrowser.open(url)


def remote_tr_raw(key):
    v = T.get(key)
    return " ".join(v) if v else ""


def load_ctk_image(path, max_w, max_h):
    try:
        im = Image.open(path)
        im.load()
        sc = min(max_w / im.width, max_h / im.height, 1.0)
        return ctk.CTkImage(im, size=(max(1, int(im.width * sc)), max(1, int(im.height * sc))))
    except Exception:
        return None


class RemoteMixin:
    # ======================================================================= khởi tạo
    def init_remote(self):
        self.remote = remote.Remote(on_update=lambda p: self.events.put(("remote", p)))
        self.tele = telemetry.Telemetry(self.settings)
        self.remote.apply_defaults(self.settings)
        self._ad_index = 0
        self._ad_job = None
        self._popup_open = False

    def start_remote(self):
        if self.settings.get("telemetry") is None and endpoints.TELEMETRY_URL:
            self.after(800, self.ask_consent)
        self.tele.app_open()
        self.tele.start()
        self.remote.start()
        self.after(1500, self.show_pending_popups)
        self.after(1200, self.check_update_result)

    def track(self, event, **data):
        try:
            self.tele.track(event, **data)
        except Exception:
            log.debug("track", exc_info=True)

    def handle_remote_update(self, payload):
        n = self.remote.apply_defaults(self.settings)
        if n:
            log.info(f"Áp {n} cài đặt mặc định từ xa")
        self.refresh_update_notice()
        self.render_ad()
        self.render_donate()
        self.show_pending_popups()

    # ======================================================================= chặn chạy
    def blocked_reason(self):
        """Lý do không cho chạy (khoá khẩn cấp / bắt buộc cập nhật) hoặc None."""
        ks = self.remote.kill_switch()
        if ks:
            return ks
        up = self.remote.update_info()
        if up and up["force"]:
            return tr("update_forced", v=up["latest"])
        return None

    # ======================================================================= header: phiên bản + cập nhật
    def build_header_extras(self, head):
        ctk.CTkLabel(head, text=f"v{endpoints.APP_VERSION}", text_color=C_MUTED).pack(side="left", padx=(0, 12))
        self.update_btn = ctk.CTkButton(head, text="", fg_color=ORANGE, hover_color=ORANGE_HOVER, height=28)
        self.refresh_update_notice()

    def refresh_update_notice(self):
        btn = getattr(self, "update_btn", None)
        if btn is None or not btn.winfo_exists():
            return
        up = self.remote.update_info()
        if not up:
            btn.pack_forget()
            return
        btn.configure(text=tr("update_available", v=up["latest"]), command=self.open_update_dialog)
        btn.pack(side="left", padx=6)

    def on_update_click(self, *_):       # tên cũ
        self.open_update_dialog()

    # ======================================================================= tự cập nhật
    def open_update_dialog(self):
        up = self.remote.update_info()
        if not up:
            return
        if getattr(self, "_upd_win", None) is not None and self._upd_win.winfo_exists():
            self._upd_win.focus()
            return
        self.track("update_click", latest=up["latest"])
        win = self._upd_win = ctk.CTkToplevel(self)
        win.title(tr("app_title"))
        win.geometry("740x400")
        win.resizable(False, False)
        win.transient(self)
        win.after(100, win.lift)
        ctk.CTkLabel(win, text=tr("update_available", v=up["latest"]), font=self.font(20, True)).pack(pady=(18, 4))
        ctk.CTkLabel(win, text=tr("upd_current", v=endpoints.APP_VERSION), text_color=C_MUTED).pack()
        notes = ctk.CTkTextbox(win, height=120, wrap="word")
        notes.pack(fill="x", padx=24, pady=10)
        notes.insert("1.0", up["notes"] or "—")
        notes.configure(state="disabled")
        self._upd_msg = ctk.CTkLabel(win, text="", wraplength=680)
        self._upd_msg.pack()
        self._upd_bar = ctk.CTkProgressBar(win)
        self._upd_bar.set(0)
        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(side="bottom", pady=16)
        self._upd_btns = btns
        why = updater.unsupported_reason(up)
        if why is None:
            ctk.CTkButton(btns, text=tr("upd_auto"), fg_color=C_OK, hover_color="#16a34a", font=self.font(15, True),
                          command=lambda: self.start_auto_update(up)).pack(side="left", padx=6)
        else:
            self._upd_msg.configure(text=tr(why), text_color=C_MUTED)
        if up["download_url"]:
            ctk.CTkButton(btns, text=tr("upd_manual"),
                          command=lambda: (self.track("update_manual", latest=up["latest"]),
                                           open_url(up["download_url"]))).pack(side="left", padx=6)
        if up["guide_url"] and up["guide_url"] != up["download_url"]:
            ctk.CTkButton(btns, text=tr("upd_open_guide"), fg_color="gray40",
                          command=lambda: open_url(up["guide_url"])).pack(side="left", padx=6)
        if not up["force"]:
            ctk.CTkButton(btns, text=tr("upd_later"), fg_color="gray40", command=win.destroy).pack(side="left", padx=6)

    def start_auto_update(self, up):
        if self.running:
            mb.showwarning(tr("app_title"), tr("upd_stop_bot_first"), parent=self._upd_win)
            return
        for w in self._upd_btns.winfo_children():
            w.configure(state="disabled")
        self._upd_bar.pack(fill="x", padx=30, pady=6)
        self._upd_msg.configure(text=tr("upd_downloading", done=0, total="?"), text_color=("gray10", "gray90"))
        self.track("update_start", latest=up["latest"])
        self._upd_cancel = False

        def progress(done, total):
            self.after(0, lambda: self._upd_progress(done, total))

        def work():
            try:
                src = updater.prepare(up, progress, lambda: self._upd_cancel)
                self.after(0, lambda: self._upd_handoff(src, up))
            except updater.UpdateError as e:
                self.after(0, lambda e=e: self.show_update_failed(e.reason, e.detail, up))
            except Exception as e:      # lỗi không lường trước
                self.after(0, lambda e=e: self.show_update_failed("upd_err_download", repr(e), up))
        threading.Thread(target=work, daemon=True).start()

    def _upd_progress(self, done, total):
        if not self._upd_bar.winfo_exists():
            return
        mb_ = 2 ** 20
        self._upd_bar.set(done / total if total else 0)
        self._upd_msg.configure(text=tr("upd_downloading", done=f"{done / mb_:.0f}",
                                        total=f"{total / mb_:.0f}" if total else "?"))

    def _upd_handoff(self, src, up):
        self._upd_msg.configure(text=tr("upd_restarting"))
        self.update()
        try:
            updater.launch_apply(src, up["latest"], up["guide_url"], up["download_url"])
        except OSError as e:
            self.show_update_failed("upd_err_start", e, up)
            return
        self.after(800, self.on_close)

    def show_update_failed(self, reason, detail="", up=None, rolled_back=True):
        """Báo cập nhật tự động thất bại + hướng dẫn cập nhật thủ công."""
        up = up or {}
        self.track("update_failed", reason=reason, detail=str(detail)[:200], latest=up.get("latest") or up.get("to"))
        win = getattr(self, "_upd_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()
        win = self._upd_win = ctk.CTkToplevel(self)
        win.title(tr("app_title"))
        win.geometry("680x340")
        win.transient(self)
        win.after(100, win.lift)
        ctk.CTkLabel(win, text=tr("upd_failed_title"), font=self.font(20, True), text_color="#dc2626").pack(pady=(18, 6))
        body = tr(reason, detail=detail, dir=cs.APP_DIR, v=up.get("latest") or up.get("to") or "")
        if detail and "{detail}" not in remote_tr_raw(reason):
            body += f"\n({str(detail)[:160]})"
        body += "\n\n" + (tr("upd_rolled_back") if rolled_back else "") + tr("upd_manual_hint")
        ctk.CTkLabel(win, text=body, wraplength=550, justify="left").pack(padx=20, pady=6)
        guide = up.get("guide_url") or up.get("download_url")
        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(side="bottom", pady=16)
        if guide:
            ctk.CTkButton(btns, text=tr("upd_open_guide"), fg_color=ORANGE, hover_color=ORANGE_HOVER,
                          font=self.font(15, True), command=lambda: open_url(guide)).pack(side="left", padx=6)
        if up.get("download_url") and up.get("download_url") != guide:
            ctk.CTkButton(btns, text=tr("upd_manual"), command=lambda: open_url(up["download_url"])).pack(side="left", padx=6)
        ctk.CTkButton(btns, text=tr("close"), fg_color="gray40", command=win.destroy).pack(side="left", padx=6)
        log.warning(f"Cập nhật tự động thất bại: {reason} {detail}")

    # --- sau khi cập nhật (app vừa được mở lại)
    def check_update_result(self, waited=0):
        post = "--post-update" in sys.argv
        if post and waited == 0:
            try:                        # báo cho trình cập nhật: bản mới đã khởi động được
                os.makedirs(updater.update_dir(), exist_ok=True)
                with open(updater.marker_path(), "w", encoding="utf-8") as f:
                    json.dump({"version": endpoints.APP_VERSION, "pid": os.getpid()}, f)
            except OSError:
                log.exception("marker")
        st = updater.read_status()
        if st is None:
            if post and waited < 60:    # trình cập nhật còn đang ghi kết quả
                self.after(1000, lambda: self.check_update_result(waited + 1))
            elif os.path.isdir(updater.update_dir()):
                self._cleanup_update_dir()
            return
        updater.clear_status()
        if st.get("status") == "ok" and st.get("to") == endpoints.APP_VERSION:
            self.track("update_ok", **{"from": st.get("from"), "to": st.get("to")})
            mb.showinfo(tr("app_title"), tr("upd_success", v=st.get("to"), old=st.get("from")))
        elif st.get("status") == "ok":
            self.show_update_failed("upd_err_version", st.get("to"), dict(st, to=st.get("to")))
        else:
            self.show_update_failed(st.get("reason", "upd_err_start"), st.get("detail", ""), st,
                                    rolled_back=bool(st.get("rolled_back", True)))
        self._cleanup_update_dir()

    def _cleanup_update_dir(self):
        def work():
            time.sleep(20)              # chờ trình cập nhật thoát hẳn
            shutil.rmtree(updater.update_dir(), ignore_errors=True)
        threading.Thread(target=work, daemon=True).start()

    # ======================================================================= quảng cáo
    def build_ad(self, parent, **grid):
        self.ad_frame = ctk.CTkFrame(parent, fg_color=("gray80", "gray20"), corner_radius=8)
        self.ad_grid = grid
        self.render_ad()

    def render_ad(self):
        frame = getattr(self, "ad_frame", None)
        if frame is None or not frame.winfo_exists():
            return
        if self._ad_job:
            self.after_cancel(self._ad_job)
            self._ad_job = None
        for w in frame.winfo_children():
            w.destroy()
        ads = self.remote.ads()
        if not ads:
            frame.grid_forget()
            return
        weights = [max(1, int(a.get("weight", 1))) for a in ads]
        ad = ads[self._ad_index % len(ads)] if len(ads) > 1 and self._ad_index else random.choices(ads, weights)[0]
        self._ad_index += 1
        frame.grid(**self.ad_grid)
        ctk.CTkLabel(frame, text=tr("ad_label"), text_color=C_MUTED, font=self.font(10)).pack(anchor="ne", padx=8)
        img_lbl = ctk.CTkLabel(frame, text="")      # chỉ hiện khi ảnh tải xong
        txt = remote.text(ad.get("text"))
        lbl = ctk.CTkLabel(frame, text=txt, wraplength=270, justify="center", font=self.font(13, True),
                           cursor="hand2" if ad.get("url") else "")
        lbl.pack(padx=8, pady=(2, 8))

        def click(_=None, ad=ad):
            self.track("ad_click", ad=ad.get("id", ""))
            open_url(ad.get("url"))

        for w in (frame, lbl, img_lbl):
            w.bind("<Button-1>", click)
        if ad.get("image"):
            def load(url=ad["image"]):
                path = remote.image_path(url)
                if path:
                    self.after(0, lambda: show_img(path))
            def show_img(path):
                img = load_ctk_image(path, 280, 140)
                if img and img_lbl.winfo_exists() and lbl.winfo_exists():
                    img_lbl.configure(image=img)
                    img_lbl.pack(padx=8, before=lbl)
            threading.Thread(target=load, daemon=True).start()
        self.track("ad_view", ad=ad.get("id", ""))
        if len(ads) > 1:
            self._ad_job = self.after(AD_ROTATE_MS, self.render_ad)

    # ======================================================================= popup
    def show_pending_popups(self):
        if self._popup_open:
            return
        seen = self.st.setdefault("seen_popups", [])
        for p in self.remote.popups():
            once = p.get("show", "once") == "once"
            shown_now = p["id"] in getattr(self, "_shown_session", set())
            if (once and p["id"] in seen) or shown_now:
                continue
            self._shown_session = getattr(self, "_shown_session", set()) | {p["id"]}
            if once:
                seen.append(p["id"])
                cs.save_state(self.st)
            self.show_popup(p)
            return

    def show_popup(self, p):
        self._popup_open = True
        self.track("popup_view", popup=p["id"])
        win = ctk.CTkToplevel(self)
        win.title(remote.text(p.get("title"), tr("app_title")))
        win.geometry("560x520")
        win.after(200, win.lift)

        def close():
            self._popup_open = False
            win.destroy()
            self.after(500, self.show_pending_popups)

        win.protocol("WM_DELETE_WINDOW", close)
        ctk.CTkLabel(win, text=remote.text(p.get("title")), font=self.font(20, True), wraplength=500).pack(
            padx=20, pady=(18, 8))
        img_lbl = ctk.CTkLabel(win, text="")
        img_lbl.pack(padx=20)
        if p.get("image"):
            def load(url=p["image"]):
                path = remote.image_path(url)
                if path:
                    self.after(0, lambda: img_lbl.winfo_exists() and img_lbl.configure(
                        image=load_ctk_image(path, 500, 260)))
            threading.Thread(target=load, daemon=True).start()
        ctk.CTkLabel(win, text=remote.text(p.get("text")), wraplength=500, justify="left", font=self.font(14)).pack(
            padx=20, pady=10, fill="x")
        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(pady=(4, 16))
        btn = p.get("button") or {}
        if btn.get("url"):
            def go():
                self.track("popup_click", popup=p["id"])
                open_url(btn["url"])
                close()
            ctk.CTkButton(bar, text=remote.text(btn.get("text"), "OK"), command=go).pack(side="left", padx=6)
        ctk.CTkButton(bar, text=tr("close"), fg_color="gray40", hover_color="gray30", command=close).pack(
            side="left", padx=6)

    # ======================================================================= tab Ủng hộ
    def build_donate(self, tab):
        self.donate_tab = tab
        self.render_donate()

    def render_donate(self):
        tab = getattr(self, "donate_tab", None)
        if tab is None or not tab.winfo_exists():
            return
        for w in tab.winfo_children():
            w.destroy()
        d = self.remote.donate()
        msg = remote.text(d.get("message"))
        ctk.CTkLabel(tab, text=msg or tr("donate_intro"), wraplength=1100, justify="center",
                     font=self.font(16, True)).pack(padx=20, pady=(14, 10))
        cards = ctk.CTkFrame(tab, fg_color="transparent")
        cards.pack(fill="both", expand=True, padx=10)
        shown = 0
        bank, momo, paypal = d.get("bank") or {}, d.get("momo") or {}, d.get("paypal") or {}
        if bank.get("account_number"):
            self._donate_card(cards, "🏦  " + (bank.get("bank_name") or tr("donate_bank")),
                              [(tr("account_number"), bank.get("account_number")),
                               (tr("account_name"), bank.get("account_name")),
                               (tr("transfer_note"), remote.text(bank.get("note")))],
                              bank.get("qr_image"), "bank")
            shown += 1
        if momo.get("phone"):
            self._donate_card(cards, "📱  MoMo",
                              [(tr("phone"), momo.get("phone")), (tr("account_name"), momo.get("account_name"))],
                              momo.get("qr_image"), "momo")
            shown += 1
        if paypal.get("email") or paypal.get("url"):
            self._donate_card(cards, "💳  PayPal",
                              [("Email", paypal.get("email")), ("Link", paypal.get("url"))],
                              paypal.get("qr_image"), "paypal", link=paypal.get("url"))
            shown += 1
        if not shown:
            ctk.CTkLabel(cards, text=tr("donate_empty"), text_color=C_MUTED).pack(pady=40)

    def _donate_card(self, parent, title, rows, qr_url, kind, link=None):
        card = ctk.CTkFrame(parent)
        card.pack(side="left", fill="both", expand=True, padx=8, pady=6)
        ctk.CTkLabel(card, text=title, font=self.font(18, True)).pack(pady=(14, 6))
        anchor = ctk.CTkFrame(card, fg_color="transparent", height=1)
        anchor.pack()
        if qr_url:
            def show_qr(path):
                img = load_ctk_image(path, 260, 260)
                if img and anchor.winfo_exists():
                    ctk.CTkLabel(card, text="", image=img).pack(pady=4, after=anchor)

            def load(url=qr_url):
                path = remote.image_path(url)
                if path:
                    self.after(0, lambda: show_qr(path))
            threading.Thread(target=load, daemon=True).start()
        for label, value in rows:
            if not value:
                continue
            r = ctk.CTkFrame(card, fg_color="transparent")
            r.pack(fill="x", padx=14, pady=3)
            ctk.CTkLabel(r, text=label, text_color=C_MUTED, anchor="w").pack(anchor="w")
            line = ctk.CTkFrame(r, fg_color="transparent")
            line.pack(fill="x")
            ctk.CTkLabel(line, text=value, font=self.font(15, True), anchor="w", wraplength=260,
                         justify="left").pack(side="left")
            ctk.CTkButton(line, text=tr("copy"), width=60, height=24,
                          command=lambda v=value: self._copy(v, kind)).pack(side="right")
        if link:
            ctk.CTkButton(card, text=tr("donate_open_paypal"),
                          command=lambda: (self.track("donate_click", kind=kind), open_url(link))).pack(pady=10)
        ctk.CTkLabel(card, text="").pack(pady=2)

    def _copy(self, value, kind):
        self.clipboard_clear()
        self.clipboard_append(value)
        self.track("donate_copy", kind=kind)
        self.status_lbl.configure(text=tr("copied", value=value))

    # ======================================================================= quyền riêng tư
    def ask_consent(self):
        win = ctk.CTkToplevel(self)
        win.title(tr("consent_title"))
        win.geometry("620x420")
        win.after(200, win.lift)
        win.grab_set()

        def answer(ok):
            self.settings["telemetry"] = ok
            cs.save_settings(self.settings)
            if ok:
                self.tele.app_open()
            self.track("consent", value=ok)
            win.grab_release()
            win.destroy()
            if hasattr(self, "telemetry_var"):
                self.telemetry_var.set(ok)

        win.protocol("WM_DELETE_WINDOW", lambda: answer(False))
        ctk.CTkLabel(win, text=tr("consent_title"), font=self.font(19, True)).pack(padx=20, pady=(18, 8))
        ctk.CTkLabel(win, text=tr("consent_text"), wraplength=570, justify="left").pack(padx=20, pady=6, fill="x")
        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(pady=16)
        ctk.CTkButton(bar, text=tr("consent_yes"), fg_color="#16a34a", hover_color="#15803d",
                      command=lambda: answer(True)).pack(side="left", padx=8)
        ctk.CTkButton(bar, text=tr("consent_no"), fg_color="gray40", hover_color="gray30",
                      command=lambda: answer(False)).pack(side="left", padx=8)

    def build_privacy(self, section):
        self.telemetry_var = ctk.BooleanVar(value=self.settings.get("telemetry") is True)

        def toggle():
            on = self.telemetry_var.get()
            self.settings["telemetry"] = on
            cs.save_settings(self.settings)
            if not on:
                self.tele.forget_queue()
            else:
                self.tele.app_open()

        ctk.CTkSwitch(section, text=tr("telemetry_switch"), variable=self.telemetry_var, command=toggle).pack(
            anchor="w", padx=14, pady=4)
        hint = tr("consent_text") if endpoints.TELEMETRY_URL else tr("telemetry_off_build")
        ctk.CTkLabel(section, text=hint, text_color=C_MUTED, wraplength=520, justify="left").pack(
            anchor="w", padx=14, pady=(0, 12))

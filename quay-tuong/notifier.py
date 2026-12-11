"""
notifier.py
===========
Âm thanh (winsound) + thông báo Telegram. Mọi thứ chạy ở luồng nền để không làm chậm bot.
"""

import logging
import os
import threading
import time
import winsound

import requests

from i18n import tr

log = logging.getLogger("quay_tuong")
API = "https://api.telegram.org/bot{token}/{method}"


# ----------------------------------------------------------------------------- âm thanh
def _play(notes):
    for freq, ms in notes:
        if freq:
            winsound.Beep(freq, ms)
        else:
            time.sleep(ms / 1000)


RECRUIT_TUNE = [(784, 120), (988, 120), (1175, 120), (1568, 350), (0, 120)] * 2
STOP_TUNE = [(660, 250), (0, 80), (440, 450)]


def play(kind):
    tune = RECRUIT_TUNE if kind == "recruit" else STOP_TUNE
    threading.Thread(target=_play, args=(tune,), daemon=True).start()


# ----------------------------------------------------------------------------- Telegram
def tg_call(token, method, data=None, files=None, timeout=15):
    r = requests.post(API.format(token=token.strip(), method=method), data=data, files=files, timeout=timeout)
    try:
        js = r.json()
    except ValueError:
        raise RuntimeError(f"HTTP {r.status_code}")
    if not js.get("ok"):
        raise RuntimeError(js.get("description") or f"HTTP {r.status_code}")
    return js["result"]


def tg_send(token, chat_id, text, photo=None):
    if photo and os.path.exists(photo):
        with open(photo, "rb") as f:
            return tg_call(token, "sendPhoto", {"chat_id": chat_id, "caption": text[:1000]}, {"photo": f}, timeout=60)
    return tg_call(token, "sendMessage", {"chat_id": chat_id, "text": text})


def tg_detect_chat(token):
    """Chat gần nhất đã nhắn cho bot: (chat_id, mô tả) hoặc None."""
    updates = tg_call(token, "getUpdates", {"timeout": 0})
    for upd in reversed(updates):
        msg = upd.get("message") or upd.get("channel_post") or upd.get("my_chat_member") or {}
        chat = msg.get("chat")
        if chat:
            title = chat.get("title") or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")])) \
                or chat.get("username") or ""
            return str(chat["id"]), f"{title} ({chat['id']})"
    return None


class Notifier:
    """Nhận sự kiện của engine, phát âm thanh / gửi Telegram theo cài đặt."""

    def __init__(self, settings):
        self.settings = settings

    def _tg(self, flag, text, photo=None):
        tg = self.settings["telegram"]
        if not (tg.get("enabled") and tg.get(flag) and tg.get("token") and tg.get("chat_id")):
            return
        photo = photo if tg.get("send_photo") else None

        def _send():
            try:
                tg_send(tg["token"], tg["chat_id"], text, photo)
            except Exception as e:
                log.warning(f"Telegram: {e}")

        threading.Thread(target=_send, daemon=True).start()

    def _sound(self, flag, kind):
        snd = self.settings["sound"]
        if snd.get("enabled") and snd.get(flag):
            play(kind)

    def on_event(self, kind, data):
        if kind == "recruited":
            self._sound("on_recruit", "recruit")
            self._tg("on_recruit", tr("tg_msg_recruit", **data), data.get("shot"))
        elif kind == "found":
            self._sound("on_recruit", "recruit")
            self._tg("on_found", tr("tg_msg_found", **data), data.get("shot"))
        elif kind == "stopped":
            if data.get("reason_key") == "stop_found_manual":   # đã báo ở sự kiện "found"
                return
            self._sound("on_stop", "stop")
            self._tg("on_stop", tr("tg_msg_stop", **data), data.get("shot"))

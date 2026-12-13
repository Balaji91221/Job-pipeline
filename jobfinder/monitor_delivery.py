"""One personal Telegram attempt. The monitor owns reservations and retry timing."""

from contextlib import suppress
from dataclasses import dataclass
from http.client import HTTPSConnection
import json
import re

from . import config, connector_vault, notify, provider_setup_service


@dataclass(frozen=True)
class Delivery:
    status: str
    retry_after: int = 0


def _seconds(value):
    raw = str(value).strip()
    return int(raw) if re.fullmatch(r"[0-9]{1,10}", raw) else 0


def _receipt(response):
    refused = 400 <= response.status < 500
    if not refused and response.status != 200:
        return Delivery("uncertain")
    wait = _seconds(response.getheader("Retry-After"))
    try:
        data = json.loads(response.read(64 * 1024))
    except Exception:
        # A known 4xx still indicates refusal if its error body cannot be read.
        return Delivery("deferred", wait) if refused else Delivery("uncertain")
    if not isinstance(data, dict):
        data = {}
    code = data.get("error_code")
    if refused or (data.get("ok") is False and type(code) is int and 400 <= code < 500):
        params = data.get("parameters")
        if isinstance(params, dict):
            wait = max(wait, _seconds(params.get("retry_after")))
        return Delivery("deferred", wait)
    if data.get("ok") is True:
        return Delivery("accepted")
    return Delivery("uncertain")


def deliver(text: str) -> Delivery:
    """Never return private configuration, request paths, provider text or exceptions."""
    if not isinstance(text, str) or not text.strip():
        return Delivery("deferred")
    try:
        with connector_vault.snapshot("telegram_alerts"):
            token = config.env("TELEGRAM_BOT_TOKEN").strip()
            chat = config.env("TELEGRAM_CHAT_ID").strip()
            provider_setup_service.validate("telegram_alerts", {"token": token, "chat_id": chat})
    except Exception:
        return Delivery("deferred")

    # Direct HTTPS does not follow redirects or log the token-bearing path.
    conn = None
    try:
        try:
            conn = HTTPSConnection("api.telegram.org", timeout=notify.TIMEOUT)
            conn.set_debuglevel(0)
            conn.connect()
        except TimeoutError:
            return Delivery("deferred")
        payload = {"chat_id": chat, "text": text[:notify.TELEGRAM_LIMIT],
                   "disable_web_page_preview": True}
        conn.request("POST", f"/bot{token}/sendMessage", body=json.dumps(payload).encode(),
                     headers={"Content-Type": "application/json"})
        return _receipt(conn.getresponse())
    except Exception:
        # A missing acknowledgement after transmission cannot safely be retried.
        return Delivery("uncertain")
    finally:
        if conn is not None:
            with suppress(OSError):
                conn.close()


def chat_id():
    """Identify the operator's private bot conversation by a fresh one-time phrase."""
    import secrets

    with connector_vault.snapshot("telegram_alerts"):
        token = config.env("TELEGRAM_BOT_TOKEN").strip()
    if not re.fullmatch(provider_setup_service.BOT, token):
        raise ValueError("Set TELEGRAM_BOT_TOKEN for a dedicated personal bot in .env first.")
    phrase = "roletrail-" + secrets.token_hex(8)
    print("Send this one-time phrase to your own bot in a private Telegram chat.")
    print(phrase)
    try:
        input("Press Enter after sending to look up that private chat. ")
    except EOFError:
        raise ValueError("Run chat-id from an interactive terminal.") from None
    # No offset, no acknowledgement, no webhook changes and no storage of updates.
    conn = None
    try:
        conn = HTTPSConnection("api.telegram.org", timeout=notify.TIMEOUT)
        conn.set_debuglevel(0)
        conn.request("GET", f"/bot{token}/getUpdates?limit=100&timeout=0")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError
        payload = json.loads(response.read(1024 * 1024))
        if payload.get("ok") is not True:
            raise RuntimeError
        matches = set()
        for update in payload["result"]:
            msg = update.get("message", {})
            chat = msg.get("chat", {})
            cid = chat.get("id")
            if (msg.get("text") == phrase and chat.get("type") == "private"
                    and type(cid) is int and 0 < cid < 10**20 and msg.get("from", {}).get("id") == cid):
                matches.add(cid)
    except Exception:
        raise ValueError("Lookup failed. Check the bot token, connection and webhook settings.") from None
    finally:
        if conn is not None:
            with suppress(OSError):
                conn.close()
    if len(matches) != 1:
        raise ValueError("No unique private chat matched. Use a new dedicated bot and try again.")
    return matches.pop()

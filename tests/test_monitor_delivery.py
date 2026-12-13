"""Offline personal Telegram transport tests. No provider credentials or traffic."""

import json
from unittest.mock import Mock

import pytest

from jobfinder import connector_vault, monitor_delivery as transport, notify
from jobfinder.monitor_delivery import Delivery

TOKEN = "12345:synthetic_token"
CHAT = "45678"


@pytest.fixture
def telegram(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    client = Mock()
    monkeypatch.setattr(transport, "HTTPSConnection", client)
    response = client.return_value.getresponse.return_value
    response.status = 200
    response.getheader.return_value = None
    response.read.return_value = b'{"ok":true}'
    return client, response


def test_single_private_alert_with_vault_precedence(telegram):
    client, _ = telegram
    private = {"TELEGRAM_BOT_TOKEN": "123:another_fake_bot", "TELEGRAM_CHAT_ID": "999"}
    with connector_vault.using("telegram_alerts", private):
        assert transport.deliver("x" * 5000) == Delivery("accepted")
    client.assert_called_once_with("api.telegram.org", timeout=notify.TIMEOUT)
    conn = client.return_value
    conn.request.assert_called_once()
    args, kwargs = conn.request.call_args
    assert args == ("POST", "/bot123:another_fake_bot/sendMessage")
    assert json.loads(kwargs["body"]) == {"chat_id": "999", "text": "x" * notify.TELEGRAM_LIMIT,
                                         "disable_web_page_preview": True}
    conn.close.assert_called_once()


@pytest.mark.parametrize("token,chat", [("", CHAT), (TOKEN, ""), (TOKEN, "-987"), ("bad/path", CHAT)])
def test_missing_or_nonprivate_settings_defer_without_network(telegram, monkeypatch, token, chat):
    client, _ = telegram
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", chat)
    assert transport.deliver("alert") == Delivery("deferred")
    client.assert_not_called()


@pytest.mark.parametrize("status,header,body,delay", [
    (429, "11", b'{"parameters":{"retry_after":42}}', 42),
    (429, "80", b'{"parameters":{"retry_after":42}}', 80),
    (429, "10", b"not JSON", 10),
    (403, None, b'{"ok":false}', 0),
    (400, "-10", b'{"parameters":{"retry_after":true}}', 0),
    (200, None, b'{"ok":false,"error_code":429,"parameters":{"retry_after":55}}', 55),
])
def test_refusals_preserve_longer_wait_without_retry(telegram, status, header, body, delay):
    client, response = telegram
    response.status = status
    response.getheader.return_value = header
    response.read.return_value = body
    assert transport.deliver("alert") == Delivery("deferred", delay)
    client.return_value.request.assert_called_once()


@pytest.mark.parametrize("status,body", [
    (302, b'{"ok":true}'), (500, b'{"ok":true}'), (503, b'{"ok":false}'),
    (200, b'{"ok":false,"error_code":500}'), (200, b'{"ok":"true"}'),
    (200, b"[]"), (200, b"broken JSON"), (204, b""),
])
def test_unknown_receipt_or_redirect_cannot_trigger_resend(telegram, status, body):
    client, response = telegram
    response.status = status
    response.read.return_value = body
    assert transport.deliver("alert") == Delivery("uncertain")
    client.assert_called_once()
    client.return_value.request.assert_called_once()


@pytest.mark.parametrize("phase,error,status", [
    ("connect", TimeoutError, "deferred"),
    ("connect", ConnectionError, "uncertain"),
    ("request", TimeoutError, "uncertain"),
    ("getresponse", ConnectionError, "uncertain"),
    ("read", TimeoutError, "uncertain"),
])
def test_redacted_network_errors(telegram, caplog, capsys, phase, error, status):
    client, response = telegram
    operation = response.read if phase == "read" else getattr(client.return_value, phase)
    operation.side_effect = error(f"/bot{TOKEN}/sendMessage private alert")
    outcome = transport.deliver("private alert")
    assert outcome == Delivery(status)
    output = repr(outcome) + caplog.text + str(capsys.readouterr())
    assert TOKEN not in output and "private alert" not in output
    client.return_value.close.assert_called_once()


def test_private_chat_pairing_uses_only_current_phrase(telegram, monkeypatch, capsys):
    from jobfinder import monitor

    client, response = telegram
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr("secrets.token_hex", lambda _: "fresh")
    records = [
        {"text": "unrelated", "chat": {"id": 99991, "type": "private"}, "from": {"id": 99991}},
        {"text": "roletrail-fresh", "chat": {"id": 99992, "type": "group"}, "from": {"id": 99992}},
        {"text": "roletrail-fresh", "chat": {"id": 99993, "type": "private"}, "from": {"id": 99994}},
        {"text": "roletrail-fresh", "chat": {"id": 23456, "type": "private"}, "from": {"id": 23456}},
    ]
    response.read.return_value = json.dumps({"ok": True, "result": [{"message": m} for m in records]}).encode()
    assert monitor.main(["chat-id"]) == 0
    output = capsys.readouterr().out
    assert "TELEGRAM_CHAT_ID=23456" in output and "9999" not in output and TOKEN not in output
    client.return_value.request.assert_called_once_with("GET", f"/bot{TOKEN}/getUpdates?limit=100&timeout=0")
    client.return_value.close.assert_called_once()


@pytest.mark.parametrize("status,body", [(302, b""), (200, b'{"ok":true,"result":[]}'), (200, b'{}')])
def test_pairing_error_discloses_no_provider_data(telegram, monkeypatch, capsys, status, body):
    from jobfinder import monitor

    client, response = telegram
    monkeypatch.setattr("builtins.input", lambda _: "")
    response.status = status
    response.read.return_value = body
    assert monitor.main(["chat-id"]) == 1
    out = capsys.readouterr().out
    assert TOKEN not in out and "TELEGRAM_CHAT_ID=" not in out
    client.return_value.request.assert_called_once()

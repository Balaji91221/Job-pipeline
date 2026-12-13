"""The local dashboard reads status only, with no worker or outside requests."""

import sys
from types import ModuleType

from fastapi.testclient import TestClient
import pytest

from jobfinder.web import app
from tests.test_home_dashboard import chromium as chromium


NOW = 1704067200  # 01 Jan 2024 05:30 IST
LOCAL = "http://127.0.0.1:8765"


@pytest.fixture
def local(monkeypatch):
    monkeypatch.delenv("JF_HOSTED", raising=False)
    return TestClient(app, base_url=LOCAL, client=("127.0.0.1", 50000))


@pytest.fixture
def monitor(monkeypatch):
    # These screens should stay testable without the optional crawler stack.
    module = ModuleType("jobfinder.monitor")
    module.status_report = lambda: pytest.fail("Read local monitor data")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return module


@pytest.fixture
def report(monitor):
    snapshot = {
        "state": "running", "checked_at": NOW, "heartbeat": NOW - 5,
        "delivery": "telegram", "prepare": True,
        "sources": [{
            "board": "ashby:sample", "company": "Sample & Co", "last_ok": NOW - 120,
            "next_poll": NOW + 780, "interval_seconds": 900, "failures": 0, "last_error": "",
            "live": 20, "pending": 1, "sent": 5, "uncertain": 0,
        }],
        "recent": [{
            "title": "Engineer <L2>", "company": "Sample & Co", "location": "India",
            "url": "https://jobs.ashbyhq.com/sample/123", "first_seen": NOW - 120,
            "published": NOW - 420, "state": "sent", "accepted_at": NOW - 118,
            "live": 1, "catalog_id": "sample-123", "draft_ready": True,
        }],
    }
    monitor.status_report = lambda: snapshot
    return snapshot


def test_monitor_is_linked_read_only_and_distinguishes_publication(local, report):
    assert 'href="/monitor"' in local.get("/collection").text
    result = local.get("/monitor")
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    for expected in (
        'href="/collection"', 'data-screen="monitor"', "Running", "Every 15 min",
        "01 Jan, 05:30:00", "IST", "Last successful check", "Next poll", "01 Jan, 05:43:00",
        "1 pending · 5 sent", "First detected", "01 Jan, 05:28:00", "Published",
        "01 Jan, 05:23:00", "Sent to Telegram", "01 Jan, 05:28:02", "Engineer &lt;L2&gt;", "Sample &amp; Co",
        'href="https://jobs.ashbyhq.com/sample/123"', "Résumé preparation</dt><dd>On",
    ):
        assert expected in result.text
    assert local.post("/monitor").status_code == 405


def test_live_actions_use_the_right_local_page_and_safe_urls(local, report):
    role = report["recent"][0]
    role.update(catalog_id='job/42?x="&more', url="https://jobs.example/view?a=1&b=2")
    body = local.get("/monitor").text
    assert 'href="/resume?job=job%2F42%3Fx%3D%22%26more">Review draft' in body
    assert 'href="https://jobs.example/view?a=1&amp;b=2"' in body
    assert "Employer posting" in body and "Review match" not in body
    role.update(draft_ready=False, catalog_id="sample-123")
    body = local.get("/monitor").text
    assert 'href="/jobs?job=sample-123">Review match' in body and "Review draft" not in body
    role.pop("catalog_id")
    body = local.get("/monitor").text
    assert "Employer posting" in body and "Review match" not in body


def test_closed_postings_hide_actions_even_with_draft(local, report):
    report["recent"][0].update(live=0)
    body = local.get("/monitor").text
    assert "No longer listed" in body
    assert "Review draft" not in body and "Employer posting" not in body
    assert "jobs.ashbyhq.com" not in body and "sample-123" not in body


def test_monitor_reports_failures_and_unknown_dates_without_trusting_job_html(local, report):
    report["sources"][0].update(
        next_poll=NOW - 1800, last_error="Rate limit <429>", failures=2, uncertain=1,
    )
    report["recent"][0].update(
        url="javascript:alert(1)", location='<img src="bad">', published=None, state="uncertain",
    )
    body = local.get("/monitor").text
    assert "Overdue" in body and "2 failed checks · Rate limit &lt;429&gt;" in body
    assert "1 unconfirmed" in body and "Check Telegram" in body
    assert "Published</small>Unknown" in body
    assert "javascript:alert" not in body and '<img src="bad">' not in body


@pytest.mark.parametrize(("state", "label", "poll"), [
    ("stopped", "Stopped", "Paused"), ("stale", "Heartbeat overdue", "Unconfirmed"),
])
def test_inactive_worker_does_not_promise_next_poll(local, report, state, label, poll):
    report.update(state=state, prepare=False, delivery="preview")
    body = local.get("/monitor").text
    assert label in body and "Preview only" in body and "Résumé preparation</dt><dd>Off" in body
    assert f"Next poll</small>{poll}" in body and "01 Jan, 05:43:00" not in body


def test_not_started_presents_local_commands(local, report):
    report.update(state="not_started", sources=[], recent=[], heartbeat=None)
    body = local.get("/monitor").text
    assert "Not started" in body and "No board checks" in body and "None yet" in body
    assert "Awaiting first run" in body
    assert "<details open>" in body
    for command in ("check", "test-alert", "run"):
        assert f"python -m jobfinder.monitor {command}" in body


def test_inaccessible_status_does_not_expose_driver_error(local, monitor):
    def failed():
        raise OSError("fixture-secret")

    monitor.status_report = failed
    result = local.get("/monitor")
    assert result.status_code == 503
    assert "fixture-secret" not in result.text


def test_monitor_rejects_remote_peers_and_hosted_workspace_before_reading(monkeypatch, monitor):
    monkeypatch.delenv("JF_HOSTED", raising=False)
    remote = TestClient(app, base_url=LOCAL, client=("203.0.113.1", 50000))
    assert remote.get("/monitor").status_code == 403
    origin = "https://roletrail.example"
    for name, value in {
        "JF_HOSTED": "1", "JF_AUTH_MODE": "vercel", "VERCEL": "1",
        "JF_VERCEL_PROTECTION": "all", "JF_ALLOWED_ORIGINS": origin,
        "TURSO_DATABASE_URL": "libsql://fixture.invalid", "TURSO_AUTH_TOKEN": "fixture-only",
    }.items():
        monkeypatch.setenv(name, value)
    hosted = TestClient(app, base_url=origin)
    assert hosted.get("/monitor").status_code == 404
    schedules = hosted.get("/collection")
    assert schedules.status_code == 200 and 'href="/monitor"' not in schedules.text


def test_monitor_browser_fit_and_refresh(local, report, chromium):
    playwright = pytest.importorskip("playwright.sync_api")
    report["sources"][0].update(
        board="greenhouse:" + "a" * 60, next_poll=NOW - 60, uncertain=1,
        failures=1, last_error="The request timed out.",
    )
    original = local.get("/monitor").text
    report.update(state="stale")
    changed = local.get("/monitor").text
    page_html = original
    unexpected, errors = [], []

    def serve(route):
        if route.request.url == LOCAL + "/monitor" and route.request.method == "GET":
            route.fulfill(status=200, content_type="text/html", body=page_html)
        elif route.request.url.startswith(LOCAL + "/") and route.request.resource_type == "font":
            route.fulfill(status=204)
        else:
            unexpected.append(route.request.url)
            route.abort()

    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, args=["--disable-gpu"])
        page = browser.new_page()
        page.route("**/*", serve)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(LOCAL + "/monitor")
        assert page.get_by_role("link", name="Review draft").get_attribute("href") == "/resume?job=sample-123"
        assert page.get_by_role("link", name="Employer posting").get_attribute("target") == "_blank"
        page.locator("main summary").click()
        for width in (375, 1366, 320):
            page.set_viewport_size({"width": width, "height": 840})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator("main").evaluate(
                "root => [...root.querySelectorAll('*')].every(e => !e.clientWidth || e.scrollWidth <= e.clientWidth + 1)"
            )
            # Keep the confirmation timestamp separate from the alert label on narrow screens.
            assert page.locator("li small").filter(has_text="Confirmed").evaluate(
                "e => getComputedStyle(e).display === 'block'"
            )
        auto = page.get_by_label("Refresh status every 30 seconds")
        auto.uncheck()
        page_html = changed
        auto.check()
        playwright.expect(page.locator("#snapshot .state")).to_have_text("Heartbeat overdue")
        assert page.locator("main details").is_visible() and page.locator("main details").evaluate("e => e.open")
        assert not unexpected and not errors
        browser.close()

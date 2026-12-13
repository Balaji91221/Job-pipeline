"""The inbox projects existing records. All contact changes are explicit and private."""

from datetime import date
import sqlite3

from fastapi.testclient import TestClient
import pytest

from jobfinder import collection, config, leads, outreach, store, tracker, workbench
from jobfinder.web import app
from tests.test_agent_screen import agent_workspace as agent_workspace
from tests.test_home_dashboard import chromium as chromium

BASE = "http://127.0.0.1:8765"
HEADERS = {"Origin": BASE, "X-RoleTrail": "local"}
CONTACT = "/api/relationships"
PERSON = dict(company="Example Co", name="Recruiter", title="Talent", stage="Saved")


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("JF_HOSTED", raising=False)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "isolated.db")
    # Priority data belongs to a separate local DB, never touch a developer's copy.
    from jobfinder import monitor_state
    monkeypatch.setattr(monitor_state, "status_report", lambda: dict(sources=[], recent=[]))
    with TestClient(app, base_url=BASE, headers=HEADERS, client=("127.0.0.1", 50123)) as cli:
        yield cli


def test_empty_and_private(client):
    for page in ("inbox", "relationships"):
        result = client.get("/" + page)
        assert result.status_code == 200 and 'data-screen="' + page + '"' in result.text
        assert "/* SCRIPT */" not in result.text
        assert result.headers["cache-control"] == "no-store"
    assert client.get("/api/inbox").json()["items"] == []
    assert client.get(CONTACT).json() == {"companies": []}
    remote = TestClient(app, base_url=BASE, headers=HEADERS, client=("192.0.2.9", 50123))
    assert remote.get(CONTACT).status_code == remote.post(CONTACT, json=PERSON).status_code == 403
    for headers in ({"Origin": "null"}, {"X-RoleTrail": "remote"}):
        assert client.post(CONTACT, json=PERSON, headers=headers).status_code == 403
    for invalid in (dict(due="2027-02-30"), dict(name="  "), dict(profile="javascript:alert(1)"),
                    dict(profile="https://www.linkedin.com@example.invalid/in/name/"),
                    dict(other="private")):
        result = client.post(CONTACT, json=PERSON | invalid | {"note": "secret note"})
        assert result.status_code == 422 and "secret note" not in result.text
    assert client.post(CONTACT, json=PERSON | {"note": "a"*14000}).status_code == 413
    assert client.get(CONTACT).json()["companies"] == []


def test_contact_history_optimistic_lock_and_removal(client):
    profile = "https://in.linkedin.com/in/recruiter-2?trk=personal"
    cid = client.post(CONTACT, json=PERSON | dict(profile=profile, note="private")).json()["id"]
    key = f"{CONTACT}/{cid}"
    data = client.get(CONTACT).json()["companies"][0]
    assert data["people"][0]["profile"] == "https://www.linkedin.com/in/recruiter-2/"
    update = PERSON | dict(version=1, stage="Reply received", due="2001-10-01", note="talked")
    assert client.post(key, json=update).is_success
    assert client.post(key, json=update).status_code == 409
    assert client.delete(key + "?version=1").status_code == 409
    result = client.get("/api/inbox")
    assert "private" not in result.text and "talked" not in result.text
    assert {r["group"] for r in result.json()["items"]} == {"Follow-ups", "Replies"}
    person = client.get(CONTACT).json()["companies"][0]["people"][0]
    assert [event["note"] for event in person["history"]] == ["talked", "private"]
    assert client.post(key, json=update | dict(version=2, stage="Closed")).is_success
    assert client.get("/api/inbox").json()["items"] == []
    assert client.delete(key + "?version=3").is_success
    with store.session() as conn:
        for name in ("relationship_contacts", "relationship_history"):
            assert not conn.execute(f"SELECT * FROM {name}").fetchall()


def test_existing_tracker_outreach_research_and_failures(client):
    with store.session() as conn:
        tracker.prepare(conn)
        workbench.prepare(conn)
        conn.executescript(collection.SCHEMA)
        conn.execute("""INSERT INTO collection_schedules
          (source,enabled,interval_minutes,value,last_state,finished)
          VALUES('gmail',1,15,'private label','partial',1735892000)""")
        conn.execute("""INSERT INTO workbench_runs(started,finished,scan_state,failures)
          VALUES('2025-01-01','2025-01-01','failed',1)""")
        company = "EXAMPLE   co"
        app_id = store.record_application(conn, company=company, role="Systems", outcome="interview",
                                          response_kind="human", first_response_at=store.now())
        conn.execute("INSERT INTO tracker_details(app,follow_up) VALUES(?,?)", (app_id, "2001-01-01"))
        store.record_application(conn, company=company, role="Backend", outcome="applied",
                                 response_kind="silence", first_response_at=store.now())
        log = outreach.record(conn, company=company, role="AI", channel="HR email")
        outreach.update(conn, log, "Sent by me", date(2001, 1, 1))
        outreach.update(conn, log, "Replied")
        leads.add_signal(conn, kind="social", title="Post", url="https://x.com/i/web/status/123")
    assert client.post(CONTACT, json=PERSON).is_success
    result = client.get("/api/inbox")
    assert "private label" not in result.text
    rows = result.json()["items"]
    assert sorted(item["group"] for item in rows) == [
        "Follow-ups", "Interviews", "Issues", "Issues", "Leads", "Replies"]
    assert sum(item["href"] == f"/tracker?id={app_id}" for item in rows) == 2
    assert next(item for item in rows if item["group"] == "Replies")["source"] == "Outreach"
    groups = client.get(CONTACT).json()["companies"]
    assert len(groups) == 1
    assert groups[0]["applications"] == 2 and groups[0]["outreach"] == 1
    assert len(groups[0]["people"]) == 1
    item = next(r for r in rows if r.get("signal"))
    assert client.post(f"/api/research/review/{item['signal']}").is_success
    assert all(i["group"] != "Leads" for i in client.get("/api/inbox").json()["items"])


def test_priority_overlap_and_degraded_state(client, monkeypatch):
    from jobfinder import monitor_state
    link = "https://x.com/i/web/status/123"
    row = dict(company="Example", title="AI", url=link, state="ready", live=1,
               catalog_id="job/4", first_seen=1700000000)
    with store.session() as conn:
        leads.add_signal(conn, kind="social", title="Post", url=link)
    monkeypatch.setattr(monitor_state, "status_report", lambda: dict(
        sources=[], recent=[row, row, row | {"state": "duplicate"}]))
    items = client.get("/api/inbox").json()["items"]
    assert len(items) == 1 and items[0]["href"] == "/jobs?job=job%2F4"

    def fail():
        raise sqlite3.OperationalError("private path")

    monkeypatch.setattr(monitor_state, "status_report", fail)
    result = client.get("/api/inbox").json()
    assert result["warning"] and "private path" not in result["warning"]
    assert result["items"][0]["group"] == "Leads"


def test_monitor_updates_supersede_alert_without_disclosing_raw_changes(client, monkeypatch):
    from jobfinder import monitor_state
    row = dict(company="Example", title="AI", url="https://example.test/open", state="sent",
               live=1, first_seen=1700000000)
    event = row | dict(status="local", detected=1700000400, kind="edited",
                       detail={"description": ["private", "revised"]})
    monkeypatch.setattr(monitor_state, "status_report", lambda: dict(
        sources=[], recent=[row], changes=[event, event | {"status": "superseded"}]))
    items = client.get("/api/inbox").json()["items"]
    assert len(items) == 1 and items[0]["detail"] == "Edited · description"
    assert "private" not in str(items)
    event["status"] = "uncertain"
    assert client.get("/api/inbox").json()["items"][0]["group"] == "Issues"


def test_refused_and_uncertain_delivery_are_distinct_from_rejection_and_reply(client):
    from jobfinder import application_email
    with store.session() as conn:
        tracker.prepare(conn)
        app_id = store.record_application(conn, company="Example", role="AI")
        conn.execute(application_email._SCHEMA)
        conn.execute("INSERT INTO tracker_files VALUES('fixture',?)", (b"disabled",))
        conn.execute("""INSERT INTO application_email_receipts VALUES
            (?, 'uncertain', 'private', 'id', ?, 'private@example.invalid',
             'example.test', 1, 'fixture', 'resume.pdf')""", (app_id, store.now()))
        log = outreach.record(conn, company="Example", role="Software", channel="HR email")
        outreach._email_receipts(conn)
        conn.execute("""INSERT INTO outreach_smtp_attempts VALUES ('unsent','t',?,'refused',?)""",
                     (log, store.now()))
    issues = client.get("/api/inbox").json()["items"]
    assert {i["group"] for i in issues} == {"Issues"}
    assert {i["detail"] for i in issues} == {"Delivery refused", "Delivery uncertain · verify first"}
    assert "private" not in str(issues)
    with store.session() as conn:
        conn.execute("UPDATE application_email_receipts SET state='accepted'")
        conn.execute("""INSERT INTO outreach_smtp_attempts VALUES ('sent','t2',?,'accepted',?)""",
                     (log, store.now()))
    assert client.get("/api/inbox").json()["items"] == []


def test_inbox_public_links_and_relationships_in_browser(chromium, agent_workspace, monkeypatch):
    from jobfinder import monitor_state
    monkeypatch.setattr(monitor_state, "status_report", lambda: dict(sources=[], recent=[]))
    browser_api = pytest.importorskip("playwright.sync_api")
    origin, posting = agent_workspace
    with browser_api.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        try:
            page = browser.new_page(viewport={"width": 375, "height": 790})
            page.set_default_timeout(5000)
            collected = []
            page.on("request", lambda r: collected.append(r.post_data) if r.url.endswith("/api/intake/preview") else None)
            page.goto(origin + "/inbox")
            page.locator("#wi-list[aria-busy=false]").wait_for()
            assert page.evaluate("""() => [...document.querySelectorAll('#wi-tabs button')]
                .every(el => el.scrollWidth <= el.clientWidth + 1)""")
            page.locator("#wi-add").click()
            page.locator("#wi-body select").select_option("whatsapp")
            page.locator("#wi-body textarea").fill(
                "secret text https://x.com/company/status/4321?ref=secret https://t.me/+secret "
                "https://t.me/jobsinblr/123 https://www.linkedin.com/jobs/view/123456/ "
                "https://www.instagram.com/reel/job12345/ https://secret.invalid/private")
            page.get_by_text("Preview links", exact=True).click()
            preview = page.locator("#wi-preview input")
            browser_api.expect(preview).to_have_count(4)
            assert len(collected) == 1 and "secret" not in collected[0]
            preview.first.check()
            page.get_by_text("Save selected leads", exact=True).click()
            browser_api.expect(page.locator("button.wi-row")).to_have_count(1)
            page.locator("button.wi-row").press("Enter")
            page.get_by_text("Mark reviewed", exact=True).click()
            browser_api.expect(page.locator("button.wi-row")).to_have_count(0)
            page.goto(origin + "/relationships")
            page.locator("#wi-add").click()
            page.locator("#wi-body [name=name]").fill("Example Recruiter")
            page.locator("#wi-body [name=company]").fill(posting.company)
            page.locator("#wi-body [name=note]").fill("<b>Private note</b>")
            page.get_by_text("Save contact", exact=True).click()
            page.locator("button.wi-row").click()
            browser_api.expect(page.get_by_text("<b>Private note</b>")).to_be_visible()
            page.keyboard.press("Escape")
            assert not page.locator("#wi-detail").is_visible()
            assert page.evaluate("document.body.scrollWidth<=innerWidth")
        finally:
            browser.close()


def test_palette_search_only_returns_owner_navigation_metadata(client):
    url = "/api/workspace/search"
    cid = client.post(CONTACT, json=PERSON | {"note": "private note"}).json()["id"]
    with store.session() as conn:
        aid = store.record_application(conn, role="SDE", company="Example Co", subject="private email")
    response = client.get(url, params={"q": "examPLE"})
    assert response.json()["records"] == [
        {"title": "SDE", "info": "Application · Example Co", "url": f"/tracker?id={aid}"},
        {"title": "Recruiter", "info": "Contact · Example Co", "url": f"/relationships?contact={cid}"},
    ]
    assert response.headers["cache-control"] == "no-store"
    for term in ["private", " ", "%_", "a" * 151]:
        assert client.get(url, params={"q": term}).json()["records"] == []
    remote = TestClient(app, base_url=BASE, client=("192.0.2.9", 50123))
    assert remote.get(url, params={"q": "Example"}).status_code == 403

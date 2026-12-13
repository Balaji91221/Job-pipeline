"""Local Level 3/4 boundary tests. All delivery calls terminate in memory."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jobfinder import (application_email, approvals, catalog, config, mail_digest, monitor_changes,
                       resume_workspace, store, tracker, watch)
from jobfinder.discover.base import JobPosting
from jobfinder.profile import Profile

ORIGIN = {"Origin": "http://localhost", "X-RoleTrail": "local"}
SMTP = mail_digest.Settings("smtp.example.test", 465, "implicit", "owner@example.test", "synthetic", "fixture")
INVITE = "Send your résumé to careers@example.test."
MASTER = "Anya Example\nanya@example.test\n- Delivered Python APIs."


@pytest.fixture()
def owner(tmp_path, monkeypatch):
    monkeypatch.delenv("JF_HOSTED", raising=False)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "local.db")
    monkeypatch.setattr(watch, "STATE", tmp_path / "priority-watch.db")
    monkeypatch.setenv("JF_APPLICATION_SMTP_ENABLED", "true")
    monkeypatch.setattr(config, "ELIGIBILITY", {})
    monkeypatch.setattr(mail_digest.Settings, "load", lambda: SMTP)
    messages = []
    monkeypatch.setattr(mail_digest, "send_to_mailbox", lambda settings, message, recipient: messages.append(message))
    profile = Profile(target_titles=["Software Engineer"], locations=["Bengaluru"],
                      skills=["Python"], years_experience_start="2019-01-01")
    monkeypatch.setattr(catalog, "load_profile", lambda: profile)
    app = FastAPI()
    app.include_router(approvals.router)
    app.include_router(application_email.router)
    client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 45000))

    def post(action, **payload):
        return client.post("/api/approvals/" + action, headers=ORIGIN, json=payload)

    def enable(cap=1):
        post("enable", daily_cap=cap, confirmed=True, sender=SMTP.owner).raise_for_status()

    def prepare(ident=21, invite=INVITE, approve=True):
        description = f"Build Python APIs. Minimum 1 year of experience. {invite}"
        posting = JobPosting("greenhouse:example", "Example Inc", "Software Engineer", "Bengaluru",
                             f"https://boards.greenhouse.io/example/jobs/{ident}",
                             description=description, board_posting_id=str(ident))
        with store.session() as conn:
            job_id, _ = store.upsert_job(conn, posting)
            store.set_eligibility(conn, job_id, "eligible", [])
        key = posting.fingerprint
        version = resume_workspace._prepare(resume_workspace.Prepare(job=key, master=MASTER, jd=description))
        if approve:
            resume_workspace._approve(version["id"], True)
        return key

    def packet(key):
        response = client.post("/api/application-email/preview", json={"job": key}, headers=ORIGIN)
        response.raise_for_status()
        return {"job": key, "preview_id": response.json()["preview_id"], "confirmed": True}

    def queue(key):
        response = post("authorize", **packet(key))
        assert response.status_code == 200, response.text
        return response.json()["id"]

    return SimpleNamespace(client=client, post=post, prepare=prepare, profile=profile, messages=messages, packet=packet,
                           enable=enable, queue=queue, read=lambda: client.get("/api/approvals").json())


def test_review_before_consent_and_separate_policy(owner, monkeypatch):
    assert not owner.read()["review"]
    key = owner.prepare()
    state = owner.read()
    assert not state["enabled"] and state["review"][0]["ready"]
    assert approvals.worker_tick()["state"] == "off"
    payload = owner.packet(key)
    assert owner.post("authorize", **payload).status_code == 409
    assert owner.post("enable", daily_cap=2, sender=SMTP.owner, confirmed=False).status_code == 409
    assert owner.post("enable", daily_cap=21, sender=SMTP.owner, confirmed=True).status_code == 422
    assert owner.client.post("/api/approvals/enable", json={
        "daily_cap": 1, "sender": SMTP.owner, "confirmed": True
    }).status_code == 403
    owner.enable()
    assert owner.read()["checked_at"] is None
    assert approvals.worker_tick()["state"] == "idle"
    assert owner.read()["checked_at"]
    assert owner.post("authorize", **(payload | {"confirmed": False})).status_code == 422
    assert owner.post("authorize", **(payload | {"preview_id": "f"*64})).status_code == 409
    owner.queue(key)
    assert owner.post("authorize", **payload).status_code == 409
    monkeypatch.setenv("JF_HOSTED", "true")
    assert approvals.worker_tick()["state"] == "off"
    assert owner.client.get("/api/approvals").status_code == 403
    assert not owner.messages


def test_hold_stop_and_reenable_never_revive_old_consent(owner):
    key = owner.prepare()
    owner.enable()
    ident = owner.queue(key)
    assert owner.post("hold", id=ident).status_code == 200
    assert approvals.worker_tick()["state"] == "idle"
    owner.queue(key)
    assert owner.post("stop").json()["cancelled"] == 1
    owner.enable()
    assert approvals.worker_tick()["state"] == "idle"
    assert owner.read()["review"][0]["hold"] and not owner.messages


def test_daily_cap_survives_toggle_and_snapshot_retains_exact_email(owner):
    owner.enable()
    first, second = owner.prepare(), owner.prepare(22)
    owner.queue(first)
    owner.queue(second)
    accepted = approvals.worker_tick()
    assert accepted["state"] == "accepted"
    assert approvals.worker_tick()["state"] == "blocked"
    state = owner.read()
    assert state["used"] == 1 and len(state["queued"]) == 1
    [item] = state["history"]
    [email] = owner.messages
    assert item["state"] == "accepted" and item["subject"] == email["Subject"]
    assert item["recipient"] == email["To"] and item["sender"] == email["From"]
    assert item["body"] == email.get_body().get_content().rstrip("\n")
    binary = owner.client.get(f"/api/approvals/{item['id']}/attachment")
    assert binary.content == next(email.iter_attachments()).get_payload(decode=True)
    assert owner.client.get(f"/api/approvals/{state['queued'][0]['id']}/attachment").status_code == 404
    assert item["message_id"] == email["Message-ID"] and item["app"] == accepted["app"]
    with tracker.session() as conn:
        result = tracker.row(conn, accepted["app"])
        assert result["resume_sha256"] == item["sha"] and result["job_url"] == item["posting"]
    owner.post("stop").raise_for_status()
    owner.enable()
    owner.queue(second)
    assert approvals.worker_tick()["state"] == "blocked"
    assert len(owner.messages) == 1


@pytest.mark.parametrize("change", ["profile", "new_draft", "inactive", "sender", "unknown", "instructions",
                                    "expired", "stale", "receipt", "manual"])
def test_changes_before_dispatch_return_to_review(owner, monkeypatch, change):
    owner.enable()
    key = owner.prepare()
    owner.queue(key)
    old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    if change == "profile":
        owner.profile.target_titles = ["Data Scientist"]
    elif change == "sender":
        monkeypatch.setenv("JF_APPLICATION_SMTP_ENABLED", "false")
    elif change == "new_draft":
        resume_workspace._prepare(resume_workspace.Prepare(job=key, base_id=1, master=MASTER + "\nEducation", jd=INVITE))
    else:
        with tracker.session(write=True) as conn:
            if change == "inactive":
                conn.execute("UPDATE jobs SET status='closed'")
            elif change == "unknown":
                conn.execute("UPDATE jobs SET eligibility='needs_eyeball'")
            elif change == "instructions":
                conn.execute("UPDATE jobs SET description='Apply only through our portal.'")
            elif change == "expired":
                conn.execute("UPDATE approval_queue SET authorized=?", (old,))
            elif change == "stale":
                conn.execute("UPDATE jobs SET last_seen=?", (old,))
            elif change == "receipt":
                conn.execute("UPDATE jobs SET status='applied'")
            elif change == "manual":
                store.record_application(conn, job_id=1, company="Example Inc", role="Software Engineer")
                conn.execute("UPDATE applications SET outcome='applied'")
    assert approvals.worker_tick()["state"] == "blocked"
    assert approvals.worker_tick()["state"] == "idle"
    assert not owner.messages
    with store.session() as conn:
        assert conn.execute("SELECT reason FROM approval_queue WHERE state='held'").fetchone()[0]
        if change != "manual":
            assert not conn.execute("SELECT 1 FROM applications").fetchone()


def _watch_event(when, kind="edited", board="greenhouse:example", ident="id:21"):
    with closing(sqlite3.connect(watch.STATE)) as db, db:
        watch._init(db)
        monitor_changes.init(db)
        db.execute("""INSERT INTO monitor_events(board,ident,detected,kind,title,url,status)
                      VALUES(?,?,?,?,'Software Engineer',?,'local')""",
                   (board, ident, int(when.timestamp()), kind, "https://boards.greenhouse.io/example/jobs/21"))


@pytest.mark.parametrize("kind", ["edited", "no longer listed", "deadline passed", "relisted"])
def test_confirmed_monitor_change_blocks_level_four_before_reservation(owner, kind):
    owner.enable()
    key = owner.prepare()
    owner.queue(key)
    assert not watch.STATE.exists()
    # The employer was re-observed after a change. An existing authorization
    # still belongs to the earlier posting, even if the email hashes match.
    now = datetime.now(timezone.utc)
    with tracker.session(write=True) as conn:
        conn.execute("UPDATE approval_queue SET authorized=?", ((now - timedelta(minutes=2)).isoformat(),))
    _watch_event(now - timedelta(minutes=1), kind)
    before = watch.STATE.read_bytes()
    assert approvals.worker_tick()["state"] == "blocked"
    assert approvals.worker_tick()["state"] == "idle"
    assert not owner.messages and owner.read()["used"] == 0
    with store.session() as conn:
        assert not conn.execute("SELECT 1 FROM applications").fetchone()
        assert "monitor" in conn.execute("SELECT reason FROM approval_queue WHERE state='held'").fetchone()[0]
    assert watch.STATE.read_bytes() == before
    owner.queue(key)


def test_monitor_url_identity_and_same_second_change_require_refresh(owner):
    owner.enable()
    key = owner.prepare()
    with store.session() as conn:
        seen = datetime.fromisoformat(conn.execute("SELECT last_seen FROM jobs").fetchone()[0])
    _watch_event(seen, ident="url:https://boards.greenhouse.io/example/jobs/21?gh_src=source")
    assert not owner.read()["review"][0]["ready"]
    response = owner.post("authorize", **owner.packet(key))
    assert response.status_code == 409 and "monitor" in response.json()["detail"]
    assert approvals.worker_tick()["state"] == "idle" and not owner.messages


def test_distinct_and_old_monitor_events_and_one_missed_poll_do_not_block(owner):
    owner.enable()
    key = owner.prepare()
    now = datetime.now(timezone.utc)
    _watch_event(now - timedelta(minutes=1))
    _watch_event(now, board="greenhouse:elsewhere")
    _watch_event(now, ident="id:22")  # Even an identical title and URL are weaker than a native ID.
    with closing(sqlite3.connect(watch.STATE)) as db, db:
        db.execute("INSERT INTO priority_posts(board,ident,live) VALUES('greenhouse:example','id:21',0)")
        db.execute("INSERT INTO monitor_history(board,ident,missing) VALUES('greenhouse:example','id:21',1)")
    owner.queue(key)
    assert approvals.worker_tick()["state"] == "accepted" and len(owner.messages) == 1


def test_unreadable_monitor_history_holds_queued_packet(owner):
    owner.enable()
    owner.queue(owner.prepare())
    watch.STATE.write_bytes(b"invalid sqlite file")
    assert approvals.worker_tick()["state"] == "blocked" and not owner.messages
    assert "monitor history" in owner.read()["review"][0]["hold"]


@pytest.mark.parametrize(("problem", "expected"), [(mail_digest.DefinitelyUnsent, "refused"), (OSError, "uncertain")])
def test_no_automatic_replay_on_any_delivery_outcome(owner, monkeypatch, problem, expected):
    key = owner.prepare()
    owner.enable()
    payload = owner.packet(key)
    owner.queue(key)

    def fail(settings, message, recipient):
        owner.messages.append(message)
        raise problem()

    monkeypatch.setattr(mail_digest, "send_to_mailbox", fail)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: approvals.worker_tick(), range(2)))
    assert any(result["state"] == expected for result in results)
    assert owner.post("authorize", **payload).status_code == 409
    assert approvals.worker_tick()["state"] == "idle"
    assert len(owner.messages) == 1 and owner.read()["history"][0]["state"] == expected


def test_level_three_manual_and_unapproved_drafts(owner):
    owner.prepare(invite="Only apply through our careers portal.")
    owner.prepare(22, approve=False)
    queue = owner.read()["review"]
    assert len(queue) == 2 and not any(row["ready"] for row in queue)
    assert any("email instructions" in row["message"] for row in queue)
    assert any(not row["approved"] for row in queue)
    owner.enable()
    assert approvals.worker_tick()["state"] == "idle" and not owner.messages


def test_revocation_between_selection_and_reservation_is_final(owner, monkeypatch):
    key = owner.prepare()
    owner.enable()
    original = owner.queue(key)
    deliver = application_email._deliver

    def intervening_change(payload, **kwargs):
        owner.post("hold", id=original).raise_for_status()
        # The new decision cannot be consumed by the still-running older worker.
        assert owner.queue(key) != original
        return deliver(payload, **kwargs)

    monkeypatch.setattr(application_email, "_deliver", intervening_change)
    assert approvals.worker_tick()["state"] == "blocked"
    assert len(owner.read()["queued"]) == 1 and not owner.messages
    with store.session() as conn:
        assert not conn.execute("SELECT 1 FROM applications").fetchone()
    monkeypatch.setattr(application_email, "_deliver", deliver)
    assert approvals.worker_tick()["state"] == "accepted" and len(owner.messages) == 1


def test_manual_retry_of_refusal_preserves_automated_receipt(owner, monkeypatch):
    key = owner.prepare()
    owner.enable()
    payload = owner.packet(key)
    owner.queue(key)

    def refuse(settings, message, recipient):
        raise mail_digest.DefinitelyUnsent()

    with monkeypatch.context() as temporary:
        temporary.setattr(mail_digest, "send_to_mailbox", refuse)
        assert approvals.worker_tick()["state"] == "refused"
    initial = owner.read()["history"][0]["message_id"]
    manual = owner.client.post("/api/application-email/send", headers=ORIGIN, json=payload)
    assert manual.json()["status"] == "accepted" and manual.json()["message_id"] != initial
    [snapshot] = owner.read()["history"]
    assert snapshot["state"] == "refused" and snapshot["message_id"] == initial

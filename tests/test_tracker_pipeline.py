"""Submission evidence stays private. Board moves preserve the ledger's truth rules."""
import io
import json
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jobfinder import config, connector_vault, tracker, tracker_web

HEADERS = {"X-RoleTrail": "tracker"}
SENT = {"at": "2025-01-01T04:30:00Z", "channel": "careers_page", "source": "none"}
VALUES = [["Notice period", "three business weeks"], ["Experience", "Python\nSQL<script>"]]
ANSWER = {"answers": json.dumps(VALUES), "consent": "yes"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "pipeline.db")
    app = FastAPI()
    app.include_router(tracker_web.router)
    with tracker.session(write=True) as conn:
        for i, name in enumerate(("Alpha", "Beta")):
            tracker.add_external(conn, name, "Backend", f"https://example.org/opening/{i}")
    with TestClient(app, headers=HEADERS, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as client:
        yield client


def test_answer_ledger_is_bound_to_one_application_and_never_in_bulk_reads(client):
    path = "/api/tracker/1"
    pdf = b"%PDF-1.4\nfixture"
    client.post(path + "/sent", data={**SENT, **ANSWER, "source": "upload", "receipt": "REF-22"},
                files={"pdf": ("submitted.pdf", pdf, "application/pdf")}).raise_for_status()
    with tracker.session() as conn:
        row = tracker.row(conn, 1)
        assert row["receipt"] == "REF-22" and row["job_url"] == "https://example.org/opening/0"
        raw = conn.execute("SELECT content FROM tracker_answers WHERE app=1").fetchone()[0]
        assert b"three business weeks" not in raw and b"Notice period" not in raw
        assert "three business weeks" not in str(tracker.history(conn, 1))
    assert client.get(path + "/resume").content == pdf
    for url in ("/tracker", "/tracker?id=1", "/tracker?layout=board", "/api/tracker/export.csv"):
        assert "three business weeks" not in client.get(url).text
    with ZipFile(io.BytesIO(client.get("/api/tracker/export.xlsx").content)) as workbook:
        assert all(b"three business weeks" not in workbook.read(part) for part in workbook.namelist())
    assert client.get(path + "/answers/show").status_code == 405
    assert client.post(path + "/answers/show", headers={"Host": "example.org"}).status_code == 403
    denied = {"X-RoleTrail": ""}
    assert client.post(path + "/answers/show", headers=denied).status_code == 403
    assert client.post("/api/tracker/2/answers/show").status_code == 404
    result = client.post(path + "/answers/show")
    assert result.headers["cache-control"] == "no-store"
    assert result.json()["answers"] == VALUES
    assert client.post(path + "/answers", data=ANSWER).status_code == 400
    assert client.post(path + "/answers/remove").status_code == 400
    assert client.post(path + "/answers/remove", data={"confirm": "remove"}).is_success
    assert client.post(path + "/answers/show").status_code == 404
    assert client.get(path + "/resume").content == pdf


@pytest.mark.parametrize("data", [
    {"answers": json.dumps(VALUES)},
    {"answers": "null", "consent": "yes"},
    {"answers": "bogus", "consent": "yes"},
    {"answers": '[["A"]]', "consent": "yes"},
    {"answers": '[["Salary", ""]]', "consent": "yes"},
    *[{"answers": json.dumps([[key, value]]), "consent": "yes"}
      for key, value in [("Password", "secret"), ("API_Key", "secret"), ("Disability status", "none"),
                         ("Aadhaar", "private"), ("Gender", "private"), ("Experience", "sk-privatefixture123")]],
])
def test_rejected_answers_rollback_submission_and_pdf(client, data):
    result = client.post("/api/tracker/1/sent", data={**SENT, **data, "source": "upload"},
                         files={"pdf": ("test.pdf", b"%PDF-1.4\nfixture", "application/pdf")})
    assert result.status_code == 400
    assert "secret" not in result.text
    with tracker.session() as conn:
        assert tracker.row(conn, 1)["outcome"] == "prepared"
        assert conn.execute("SELECT count(*) FROM tracker_answers").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM tracker_files").fetchone()[0] == 0


def test_opt_in_after_confirmation_and_lockout_if_key_unavailable(client, monkeypatch):
    assert client.post("/api/tracker/1/answers", data=ANSWER).status_code == 400
    client.post("/api/tracker/1/sent", data=SENT).raise_for_status()
    client.post("/api/tracker/1/answers", data=ANSWER).raise_for_status()
    if connector_vault.os.name == "posix":
        monkeypatch.setattr(connector_vault, "directory", lambda: config.DB_PATH.parent / "new-user")
        response = client.post("/api/tracker/1/answers/show")
        assert response.status_code == 400 and "three business weeks" not in response.text


def test_pipeline_views_and_stale_moves(client):
    def move(expected, stage):
        return client.post("/api/tracker/1/action", data={"kind": "stage", "value": stage, "expected": expected})

    assert move("prepared", "applied").status_code == 400
    client.post("/api/tracker/1/sent", data=SENT).raise_for_status()
    assert move("applied", "interview").is_success
    assert move("applied", "offer").status_code == 400
    assert move("interview", "prepared").status_code == 400
    board = client.get("/tracker?layout=board&stage=interview").text
    assert 'data-app="1"' in board and 'data-app="2"' not in board and 'data-move' in board
    table = client.get("/tracker?sort=company&desc=1").text
    assert 'aria-sort="descending"' in table and table.index("Beta") < table.index("Alpha")
    assert "Alpha" in client.get("/tracker?view=sent").text
    assert "Alpha" not in client.get("/tracker?view=draft").text
    assert "No applications in this view" in client.get("/tracker?view=replies").text

"""Daily Telegram delivery with offline source notes and real SQLite receipts."""

import json
import re

import pytest

import jf
from jobfinder import config, connections, notify, store

STAMP = "2025-01-01T00:00:00+00:00"


@pytest.fixture
def daily(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "jobs.db")
    messages = []
    monkeypatch.setattr(notify, "configured", lambda cfg: True)
    monkeypatch.setattr(notify, "send", lambda text, cfg: messages.append(text) or True)

    def run(*notes, send=True):
        monkeypatch.setattr(jf, "run_sources", lambda *_: ([], notes or ["ashby:demo: 0 posting(s)"]))
        args = ["daily", "--no-classify", "--no-fetch-jds"]
        return jf.main(args + (["--send"] if send else []))

    return run, messages


def seed(count, bucket="eligible", start=1, stamp=STAMP):
    with store.session() as conn:
        conn.executemany("""
            INSERT INTO jobs(fingerprint,source,company,title,location,url,first_seen,
                             last_seen,eligibility,assessed_at)
            VALUES(?, 'demo', ?, 'Software Engineer II', 'Bengaluru', ?, ?, ?, ?, ?)
        """, ((f"demo-{i}", f"Demo{i}", f"https://example.test/jobs/{i}", stamp, stamp,
               bucket, stamp) for i in range(start, start + count)))


def test_failed_sources_hold_delivery_and_preserve_backlog(daily, tmp_path, capsys):
    run, messages = daily
    seed(1)
    assert run("ashby:example failed: 429", "greenhouse:demo failed: timeout") == 1
    assert "boards were quiet" not in capsys.readouterr().out
    assert not messages and not (tmp_path / jf.DAILY_STATE).exists()
    assert "send=held" in (tmp_path / jf.DAILY_LOG).read_text(encoding="utf-8")
    assert run() == 0
    assert "Demo1" in messages[0]


def test_partial_scan_warns_even_if_no_new_results(daily):
    run, messages = daily
    notes = ("ashby:demo: 0 posting(s)", "greenhouse:demo failed: network error")
    assert run(*notes) == 1
    assert "Partial coverage" in messages[-1]
    assert "boards were quiet" not in messages[-1]
    seed(1)
    assert run(*notes) == 1
    assert "Partial coverage" in messages[-1] and "Demo1" in messages[-1]
    assert run() == 0
    assert "Demo1" not in messages[-1]


def test_truncation_preserves_every_unshown_assessment(daily):
    run, messages = daily
    seed(100)
    seed(305, bucket="needs_eyeball", start=101)
    assert run(send=False) == 0 and not messages
    for _ in range(15):
        assert run() == 0
        assert len(messages[-1]) <= notify.TELEGRAM_LIMIT
        if "0 match you, 0 need your look" in messages[-1]:
            break
    assert "more" in messages[0] and "305 need your look" in messages[0]
    delivered = [int(i) for text in messages for i in re.findall(r"Demo(\d+)", text)]
    assert sorted(delivered) == list(range(1, 406))


def test_legacy_cutoff_is_frozen_and_late_writes_stay_visible(daily, tmp_path, monkeypatch):
    run, messages = daily
    (tmp_path / jf.DAILY_STATE).write_text(json.dumps({"last_delivered": STAMP}), encoding="utf-8")
    seed(1)
    seed(1, start=2, stamp="2025-01-02T00:00:00+00:00")

    def late_commit(text, cfg):
        messages.append(text)
        seed(1, start=3, stamp="2025-01-02T00:00:00+00:00")
        return True

    with monkeypatch.context() as m:
        m.setattr(notify, "send", late_commit)
        assert run() == 0
    assert "Demo1" not in messages[0] and "Demo2" in messages[0]
    assert run() == 0
    assert "Demo3" in messages[1] and "Demo2" not in messages[1]
    with store.session() as conn:
        store.set_eligibility(conn, 2, "needs_eyeball", [])
    assert run() == 0
    assert "Demo2" in messages[2] and "1 need your look" in messages[2]


def test_same_database_allows_only_one_sender(daily):
    run, messages = daily
    seed(1)
    with connections._run_lock(config.DB_PATH, "telegram-daily"):
        assert run() == 1
    assert not messages
    assert run() == 0
    assert "Demo1" in messages[0]


def test_oversized_posting_cannot_starve_the_queue(daily):
    run, messages = daily
    seed(2)
    with store.session() as conn:
        conn.execute("UPDATE jobs SET url=? WHERE id=1", ("https://example.test/" + "a" * 5000,))
    assert run() == 0
    assert "see job #1" in messages[0] and "Demo2" in messages[0]
    assert run() == 0
    assert "0 match you" in messages[1]

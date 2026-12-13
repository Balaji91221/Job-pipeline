"""Description fingerprints are part of observation, independent of Studio capture."""
from contextlib import closing

import pytest

from jobfinder import config, monitor, monitor_delivery, monitor_state as state, watch
from tests.test_monitor import SRC, deliver, posting, sample

T = 1_760_000_000


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.delenv("JF_HOSTED", raising=False)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "jobs.db")
    monkeypatch.setattr(watch, "STATE", tmp_path / "watch.db")
    monkeypatch.setattr(monitor_delivery, "deliver", lambda _: pytest.fail("unexpected delivery"))
    with closing(state.connect()) as conn:
        state.start(conn, monitor.Settings((SRC,), "telegram", False, change_alerts=True), T)
        yield conn


def test_description_edit_without_studio_is_durable_and_notified_after_original(db, monkeypatch):
    messages = []

    def accept(text):
        messages.append(text)
        return monitor_delivery.Delivery("accepted")

    monkeypatch.setattr(monitor_delivery, "deliver", accept)
    original = dict(posting(1, T + 60), content="<p>Build Python services.</p>")
    urls = []

    def check(offset, *jobs):
        def fetch(source, raw):
            def get(url):
                urls.append(url)
                return {"jobs": list(jobs)}
            return watch.snapshot(source.board, get=get, capture=raw)

        result = monitor.poll(SRC, False, fetch=fetch, clock=lambda: T + offset, notify=True)
        assert not result.failed and result.raw is None

    check(0)
    check(60, original)
    assert deliver(db, T + 60) == "accepted"
    check(120, dict(original, content="  Build PYTHON   services. "))
    check(180, dict(original, content="<p>&nbsp;</p>"))
    check(240, dict(original, content=None))
    assert not monitor.status_report()["changes"]
    check(300, dict(original, content="Build Go services."))
    [event] = monitor.status_report()["changes"]
    assert event["kind"] == "edited" and event["status"] == "pending"
    assert set(event["detail"]) == {"description"}
    old, new = event["detail"]["description"]
    assert old != new and len(old) == len(new) == 64
    assert deliver(db, T + 300) == "accepted"
    assert len(messages) == 2 and "Job description changed." in messages[-1]
    assert len(urls) == 6 and all("content=true" in url for url in urls)
    assert "services." not in "\n".join(db.iterdump())
    assert not config.DB_PATH.exists()


def test_existing_unknown_digest_and_toggling_capture_do_not_emit_false_edits(db):
    original = posting(2, T)
    monitor.poll(SRC, False, fetch=sample(original), clock=lambda: T)
    # Older workers recorded no hash when the owner disabled preparation.
    with db:
        db.execute("UPDATE monitor_history SET digest=NULL")
    for n, prepare in enumerate([False, True, False], start=1):
        when = T + n * 60
        state.start(db, monitor.Settings((SRC,), "preview", prepare), when)
        result = monitor.poll(SRC, prepare, fetch=sample(original), clock=lambda: when)
        assert not result.failed and bool(result.raw) == prepare
        assert not monitor.status_report()["changes"]
    changed = dict(original, content="Maintain a search service.")
    monitor.poll(SRC, False, fetch=sample(changed), clock=lambda: T + 240)
    [event] = monitor.status_report()["changes"]
    assert event["status"] == "local" and set(event["detail"]) == {"description"}
    assert deliver(db, T + 240) is None


def test_worker_with_capture_disabled_never_queues_studio_work(db, monkeypatch):
    monkeypatch.setattr(monitor, "_fetch", sample(posting(1, T)))
    monkeypatch.setattr(monitor, "prepare_observation", lambda *_: pytest.fail("unexpected Studio work"))
    assert monitor.run(monitor.Settings((SRC,), "preview", False), once=True) == 0
    assert db.execute("SELECT length(digest) FROM monitor_history").fetchone()[0] == 64
    assert not config.DB_PATH.exists()

"""The heartbeat, feed ages and alert confirmations answer different questions."""

import pytest

from tests.test_monitor_ui import NOW, local as local, monitor as monitor, report as report


def test_feed_ages_are_per_board_and_independent_of_process_or_latest_failure(local, report):
    base = report["sources"][0]
    report["sources"] = [
        dict(base, interval_seconds=60, last_ok=NOW - 120, failures=1),
        dict(base, interval_seconds=60, last_ok=NOW - 121),
        dict(base, interval_seconds=180, last_ok=NOW - 121),
        dict(base, last_ok=None),
        dict(base, last_ok=NOW + 60),
    ]
    html = local.get("/monitor").text
    assert "Running" in html
    assert "2 of 5 within window · 1 late · 1 no success yet · 1 check clock · 1 latest check failed" in html
    for label in ("Late", "Check clock", "Within window", "No success yet"):
        assert f">{label}</small>" in html
    report["state"] = "stopped"
    html = local.get("/monitor").text
    assert "Stopped" in html and "2 of 5 within window" in html and "Paused" in html


def test_no_coverage_is_not_a_metric(local, report):
    report.update(state="not_started", sources=[], recent=[], heartbeat=None)
    html = local.get("/monitor").text
    assert "Feed freshness" not in html and "No board checks recorded yet" in html


def test_intervals_have_distinct_origins_and_keep_zero(local, report):
    html = local.get("/monitor").text
    assert "5m after publication" in html and "2s to confirmation" in html
    report["recent"][0].update(published=NOW - 3781, accepted_at=NOW - 120)
    html = local.get("/monitor").text
    assert "1h 1m 1s after publication" in html and "0s to confirmation" in html


@pytest.mark.parametrize(("published", "accepted", "state"), [
    (None, None, "sent"), (NOW, NOW - 121, "sent"), (None, NOW, "uncertain"), (None, NOW, "ready"),
])
def test_avoid_misleading_durations(local, report, published, accepted, state):
    report["recent"][0].update(published=published, accepted_at=accepted, state=state)
    html = local.get("/monitor").text
    assert "after publication" not in html and "to confirmation" not in html

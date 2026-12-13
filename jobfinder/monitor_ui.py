"""Read-only view of the separate priority monitor on this computer."""

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from .hosted_access import is_hosted, require_owner
from .market import public_link
from .workspace_ui import THEME_HEAD, workspace

router = APIRouter()
_UI = Path(__file__).with_name("ui")
_IST = timezone(timedelta(hours=5, minutes=30))
_WORKER = {
    "running": ("ready", "Running", ""),
    "stale": ("needs_setup", "Heartbeat overdue", "Check the monitor terminal. Board checks may have stopped."),
    "stopped": ("", "Stopped", "Restart the monitor to resume board checks."),
    "not_started": ("", "Not started", "Use the startup commands below to begin monitoring."),
}
_ALERTS = {
    "ready": "Pending", "undated": "Pending · Undated", "sent": "Sent to Telegram",
    "uncertain": "Check Telegram", "duplicate": "Duplicate", "held": "Held",
}


def _time(stamp, missing="—"):
    if stamp is None:
        return missing
    local = datetime.fromtimestamp(stamp, _IST)
    return f'<time datetime="{local.isoformat()}">{local:%d %b, %H:%M:%S}</time>'


def _board(row, now, state):
    interval = row["interval_seconds"]
    cadence = f"{interval // 60} min" if interval % 60 == 0 else f"{interval} sec"
    due = row["next_poll"]
    if state != "running":
        poll = "Unconfirmed" if state == "stale" else "Paused"
    elif due is not None and due <= now:
        poll = _time(due)
        poll = f'<span class="warning">Overdue</span> · {poll}' if now > due else "Due now"
    else:
        poll = _time(due, "Waiting")

    notes = []
    if row["failures"] or row["last_error"]:
        count = row["failures"]
        error = escape(row["last_error"] or "Check failed")
        notes.append(f'{count} failed check{"s" if count != 1 else ""} · {error}' if count else error)
    if row["uncertain"]:
        notes.append(f'{row["uncertain"]} unconfirmed · Check your Telegram chat before retrying.')
    warnings = "".join(f'<p class="warning">{note}</p>' for note in notes)
    return f"""<li>
        <div><h3>{escape(row["company"])}</h3><small>{escape(row["board"])} · <span class="cadence">Every {cadence}</span></small></div>
        <div><small>Last successful check</small>{_time(row["last_ok"], "Never")}</div>
        <div><small>Next poll</small>{poll}</div>
        <div><small>{row["live"]} live listings</small>{row["pending"]} pending · {row["sent"]} sent</div>
        {warnings}</li>"""


def _actions(row):
    if row.get("live") != 1:
        return "No longer listed" if row.get("live") == 0 else "Availability unknown"
    actions = []
    if row.get("catalog_id"):
        job = quote(row["catalog_id"], safe="")
        page, label = ("resume", "Review draft") if row.get("draft_ready") else ("jobs", "Review match")
        actions.append(f'<a class="action review" href="/{page}?job={job}">{label}</a>')
    link = public_link(row["url"])
    if link.startswith("https://"):
        actions.append(f'<a class="action" href="{escape(link)}" target="_blank" rel="noopener noreferrer">Employer posting</a>')
    return "".join(actions) or "Posting link unavailable"


def _job(row):
    title = escape(row["title"])
    company = " · ".join(escape(text) for text in (row["company"], row["location"]) if text)
    alert = _ALERTS.get(row["state"], "Unknown")
    if row["state"] == "sent" and row.get("accepted_at") is not None:
        alert += f'<small>Confirmed {_time(row["accepted_at"])}</small>'
    tone = "warning" if row["state"] == "uncertain" else ""
    return f"""<li>
        <div><h3>{title}</h3><small>{company}</small></div>
        <div><small>First detected</small>{_time(row["first_seen"])}</div>
        <div><small>Published</small>{_time(row["published"], "Unknown")}</div>
        <div class="{tone}"><small>Alert</small>{alert}</div>
        <div class="job-actions" role="group" aria-label="{title} · {company}">{_actions(row)}</div></li>"""


def _snapshot(report):
    state = report["state"]
    tone, label, message = _WORKER[state]
    delivery = "Telegram" if report["delivery"] == "telegram" else "Preview only"
    drafts = "On" if report["prepare"] else "Off"
    if report["prepare"] and report.get("master_available") is False:
        drafts = "Jobs only · Add a master"
    if state == "not_started":
        # The empty database has defaults, not a record of the user's settings.
        delivery = drafts = "Awaiting first run"
    boards = "".join(_board(row, report["checked_at"], state) for row in report["sources"])
    jobs = "".join(_job(row) for row in report["recent"])
    return f"""
    <div class="line">
      <div class="state {tone}">{label}</div>
      <small>Snapshot at {_time(report["checked_at"])} IST</small>
    </div>
    {f'<p class="warning">{message}</p>' if message else ''}
    <dl>
      <div><dt>Last heartbeat</dt><dd>{_time(report["heartbeat"], "None yet")}</dd></div>
      <div><dt>Delivery mode</dt><dd>{delivery}</dd></div>
      <div><dt>Résumé preparation</dt><dd>{drafts}</dd></div>
    </dl>
    <section>
      <div class="line"><h2>Employer boards</h2><a href="#matches">Jump to recent matches</a></div>
      <p>All times are in India Standard Time. Refreshing this page only reads local status.</p>
      <ul>{boards or "<li>No board checks recorded yet.</li>"}</ul>
    </section>
    <section>
      <h2 id="matches" tabindex="-1">Recent matches</h2>
      <p>Detection happens when a poll finds the role. The employer may publish it earlier or omit the date.</p>
      <ul>{jobs or "<li>No new matches yet. The first check sets a silent baseline.</li>"}</ul>
    </section>"""


@router.get("/monitor", response_class=HTMLResponse, include_in_schema=False)
def monitor_screen(request: Request):
    if is_hosted():
        raise HTTPException(404, "The priority monitor is local only.")
    require_owner(request)
    try:
        from .monitor import status_report

        report = status_report()
    except Exception:
        # Avoid exposing local paths, request URLs or credentials in driver errors.
        raise HTTPException(503, "Monitor status is unavailable. Check the local process.") from None
    page = workspace((_UI / "monitor.html").read_text(encoding="utf-8"), "collection")
    page = page.replace("<!-- THEME -->", THEME_HEAD)
    if report["state"] == "not_started":
        page = page.replace("<details>", "<details open>", 1)
    for marker, asset in (("/* SHARED */", "connections.css"), ("/* STYLE */", "monitor.css"),
                          ("/* LOGIC */", "monitor.js")):
        page = page.replace(marker, (_UI / asset).read_text(encoding="utf-8"))
    return page.replace("<!-- SNAPSHOT -->", _snapshot(report))

"""Coverage for the layered catalog views, using an isolated store and real browser."""
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from jobfinder import catalog, config, market, store
from jobfinder.discover.base import JobPosting
from jobfinder.profile import Profile
from jobfinder.web import app
from tests.test_home_dashboard import chromium as chromium


@pytest.fixture
def jobs(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "openings.db")
    monkeypatch.setattr(catalog, "load_profile", lambda: Profile(
        target_titles=["Backend Engineer", "Software Engineer"], skills=["Python"],
        locations=["India"], years_experience_start="2024-01-01", custom_search=True,
    ))
    monkeypatch.setattr(market, "load_evidence", lambda: {
        "companies": {
            market._name("Blue"): [{"kind": "fortune500", "edition": 2025,
                                    "source_url": "https://example.org/blue"}],
            market._name("Gold"): [{"kind": "startup", "as_of": "2025-10-01",
                                    "source_url": "https://example.org/gold"}],
        },
    })
    rows = [
        ("Gold", "Backend Engineer", "Bengaluru, India", "2026-01-01T03:15:00+05:30"),
        ("Blue", "Software Engineer", "India", "2026-01-01T01:00:00Z"),
        ("Rose", "Agentic AI Engineer", "Remote - United States", None),
        ("Peach", "AI Engineer", "Remote - India", None),
    ]
    postings = [
        JobPosting("ashby:fixture", company, role, location, f"https://jobs.ashbyhq.com/fixture/{i}",
                   "Requirements: 1+ years of experience with Python.", posted_at=posted or "")
        for i, (company, role, location, posted) in enumerate(rows)
    ]
    with store.session() as conn:
        store.save_market_catalog(conn, postings, personal_fingerprints=set())
    with TestClient(app, base_url="http://localhost") as client:
        yield client


def test_saved_view_facets_and_verified_company_filters(jobs):
    for preset, names in [
        ("backend", {"Gold"}), ("sde", {"Blue"}), ("startups", {"Gold"}),
        ("enterprise", {"Blue"}), ("international_remote", {"Rose"}), ("ai", {"Rose", "Peach"}),
    ]:
        result = jobs.get("/api/catalog/jobs", params={"view": "all", "preset": preset}).json()
        assert {job["company"] for job in result["jobs"]} == names
        assert sum(option["count"] for option in result["facets"]["location"]) == len(names)
        if preset == "enterprise":
            detail = jobs.get("/api/catalog/jobs/" + result["jobs"][0]["id"]).json()["job"]
            assert detail["market_evidence"] == [
                {"label": "Fortune 500 · 2025", "url": "https://example.org/blue"},
            ]
    assert jobs.get("/api/catalog/jobs?preset=unknown").status_code == 422


def test_dates_direction_and_profile_assessment(jobs):
    for direction, expected in [("asc", ["Gold", "Blue"]), ("desc", ["Blue", "Gold"])]:
        data = jobs.get("/api/catalog/jobs", params={
            "view": "all", "sort": "posted", "direction": direction, "limit": 2, "explain": True,
        }).json()
        assert [row["company"] for row in data["jobs"]] == expected
        assert all(row["profile_fit"] in {"matches", "review"} for row in data["jobs"])
        assert all(row["match_reasons"] and "_assessment" not in row for row in data["jobs"])
    assert jobs.get("/api/catalog/jobs?direction=sideways").status_code == 422
    off_target = jobs.get("/api/catalog/jobs?view=all&preset=ai&explain=true").json()["jobs"]
    assert all(row["profile_fit"] == "outside" for row in off_target)


@pytest.fixture
def catalog_page(jobs, chromium):
    pw = pytest.importorskip("playwright.sync_api")
    errors = []
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(5000)

            def serve(route):
                target = urlsplit(route.request.url)
                if target.netloc != "localhost":
                    return route.abort()
                result = jobs.get(route.request.url)
                route.fulfill(status=result.status_code, body=result.content,
                              content_type=result.headers.get("content-type", "application/octet-stream"))

            page.route("**/*", serve)
            yield page, pw.expect
            assert not errors
        finally:
            browser.close()


def test_saved_view_roundtrip_and_keyboard(catalog_page):
    page, expect = catalog_page
    page.goto("http://localhost/jobs?view=all")
    expect(page.locator("#cards article")).to_have_count(4)
    page.locator('[data-order="company"]').click()
    expect(page.locator(".col-company").first).to_contain_text("Blue")
    page.locator('[data-order="company"]').click()
    expect(page.locator(".col-company").first).to_contain_text("Rose")
    page.locator('[data-preset="ai"]').click()
    expect(page.locator("#cards article")).to_have_count(2)
    page.locator("#columns summary").click()
    page.locator('[data-column="source"]').check()
    page.locator('[data-column="posted"]').uncheck()
    page.locator('[data-key="source"][data-move="-1"]').click()
    page.keyboard.press("Escape")
    assert not page.locator("#columns").evaluate("node => node.open")
    page.locator("#view-toggle").click()
    page.locator("#view-name").fill("Hiring <AI>")
    page.keyboard.press("Enter")
    expect(page.locator("#view-toggle")).to_contain_text("Hiring <AI>")
    page.goto("http://localhost/jobs?view=all")
    expect(page.locator(".col-source")).to_have_count(4)
    assert not page.locator(".col-posted").count()
    assert page.locator(".col-source + .col-detected").count() == 4
    page.locator("#view-toggle").click()
    page.locator("[data-open-view]").click()
    expect(page.locator("#cards article")).to_have_count(2)
    page.locator("#cards h3 a").first.click()
    expect(page.locator("#detail h1")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#cards h3 a").first).to_be_focused()
    page.locator("#view-toggle").click()
    page.locator("[data-delete-view]").click()
    page.locator("[data-confirm]").click()
    expect(page.locator("#my-views")).to_be_empty()


def test_catalog_failure_retry_and_idle_refresh(catalog_page, jobs):
    page, expect = catalog_page
    pending = []
    page.clock.install()
    page.route("**/api/catalog/jobs?*", lambda route: pending.append(route), times=1)
    page.goto("http://localhost/jobs?view=all")
    expect(page.locator("#cards")).to_contain_text("Loading jobs")
    page.wait_for_function("document.querySelector('#cards').getAttribute('aria-busy') === 'true'")
    pending[0].fulfill(status=503, body="{}")
    expect(page.locator("#cards")).to_contain_text("Jobs couldn’t load")
    page.locator("[data-retry]").click()
    expect(page.locator("#cards article")).to_have_count(4)
    page.locator("#query").focus()
    with store.session() as conn:
        store.upsert_job(conn, JobPosting("lever:fixture", "Cyan", "SDE I", "India",
                                         "https://jobs.lever.co/fixture/5"))
    page.clock.fast_forward(61000)
    expect(page.locator("#query")).to_be_focused()
    expect(page.locator("#cards article")).to_have_count(4)
    page.locator("#query").blur()
    page.clock.fast_forward(61000)
    expect(page.locator("#cards article")).to_have_count(5)
    target = jobs.get("/api/catalog/jobs?view=all&q=Cyan").json()["jobs"][0]
    page.goto("http://localhost/jobs?view=all&q=Cyan&job=" + target["id"])
    expect(page.locator("#detail h1")).to_have_text("SDE I")
    page.keyboard.press("Escape")
    expect(page.locator("#cards h3 a")).to_be_focused()
    expect(page.locator("#query")).to_have_value("Cyan")

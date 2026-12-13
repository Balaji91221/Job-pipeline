"""Offline checks for publisher identity, upgrade safety and default role targeting."""
from dataclasses import replace
import json

import pytest

from jobfinder import eligibility, profile, store, watch
from jobfinder.discover import JobPosting, ats_boards, dedupe, unstop
from jobfinder.discover.base import posting_url_alias


def _unstop(monkeypatch, records):
    common = {"title": "Software Engineer I", "organisation": {"name": "Example"},
              "locations": ["Bengaluru"]}
    payload = {"data": {"data": [{**common, **record} for record in records]}}
    monkeypatch.setattr(unstop, "fetch", lambda _: json.dumps(payload))
    return unstop.search("software engineer")


def test_unstop_ids_separate_identical_roles_and_survive_repeated_queries(monkeypatch):
    a, b, repeat = _unstop(monkeypatch, [
        {"id": 12, "seo_url": "/jobs/swe-example-12"},
        {"id": 13, "seo_url": "/jobs/swe-example-13"},
        {"id": "12", "seo_url": "/jobs/renamed-example-12", "details": "More detail"},
    ])
    assert a.legacy_fingerprint == b.legacy_fingerprint
    assert a.board_posting_id == "12" and a.req_id == ""
    assert a.fingerprint.startswith("unstop:")
    assert dedupe([a, b, repeat]) == [repeat, b]
    assert replace(a, url=b.url).fingerprint != b.fingerprint
    employer = replace(a, source="greenhouse:example")
    assert employer.fingerprint != a.fingerprint
    assert replace(a, url="https://boards.greenhouse.io/example/jobs/12").fingerprint == employer.fingerprint


def test_unstop_urls_work_without_ids_and_ignore_tracking(monkeypatch):
    a, b, short, c, tracked, d = _unstop(monkeypatch, [
        {"public_url": "jobs/software-engineer-example-1758843"},
        {"public_url": "jobs/software-engineer-example-1758844"},
        {"short_url": "https://unstop.com/j/1758843"},
        {"seo_url": "/jobs/example-role-a"},
        {"seo_url": "/jobs/example-role-a?utm_source=mail"},
        {"seo_url": "/jobs/example-role-b"},
    ])
    assert a.fingerprint == short.fingerprint
    assert c.fingerprint == tracked.fingerprint
    assert len(dedupe([a, b, short, c, tracked, d])) == 4
    for url in ("", "https://unstop.com/jobs", "https://example.com/jobs/foo-1758843"):
        assert replace(a, url=url).fingerprint == a.legacy_fingerprint


def test_unstop_replay_keeps_legacy_application_and_bookmark(tmp_path, monkeypatch):
    a, b = _unstop(monkeypatch, [
        {"id": 12, "seo_url": "/jobs/swe-example-12"},
        {"id": 13, "seo_url": "/jobs/swe-example-13"},
    ])
    with store.session(tmp_path / "jobs.db") as db:
        key = a.legacy_fingerprint
        original = db.execute("""
            INSERT INTO jobs(fingerprint,identity_url,source,company,title,location,url,first_seen,last_seen)
            VALUES (?,?,?,?,?,?,?,'2026-01-01','2026-01-02')""",
            (key, posting_url_alias(a.url), a.source, a.company, a.title, a.location, a.url)
        ).lastrowid
        db.execute("INSERT INTO catalog_bookmarks VALUES (?,?)", (key, "2026-01-01"))
        app = store.record_application(db, job_id=original, company=a.company, role=a.title)
        new, fresh = store.upsert_job(db, b)
        assert fresh and new != original
        assert store.upsert_job(db, a) == (original, False)
        assert store.upsert_job(db, replace(b, title="Renamed")) == (new, False)
        store.save_market_catalog(db, [a, b], personal_fingerprints={key, b.fingerprint})
        assert db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM market_catalog JOIN jobs USING(fingerprint)").fetchone()[0] == 2
        assert db.execute("SELECT job_id FROM applications WHERE id=?", (app,)).fetchone()[0] == original
        assert db.execute("""SELECT first_seen FROM jobs JOIN catalog_bookmarks
                             ON catalog_id=fingerprint WHERE id=?""", (original,)).fetchone()[0] == "2026-01-01"


@pytest.mark.parametrize("title", [
    "SDE I", "Engineer I, Software Development", "Engineer II – Software Development",
    "Developer – Back End", "Engineer – Backend", "Platform Engineer",
    "Forward Deployed Engineer", "AI Platform Engineer", "AI Agents Engineer",
    "AI Agents Developer", "GenAI Developer", "AI/ML Developer", "AI Research Scientist",
])
def test_default_titles_match_both_watch_and_gate(title):
    rules = profile.Profile(target_titles=profile.DEFAULT_TARGET_TITLES,
                            avoid_titles=profile.DEFAULT_AVOID_TITLES,
                            locations=profile.DEFAULT_LOCATIONS)
    job = JobPosting("unstop", "Example", title, "Bengaluru", description="0-2 years of experience.")
    assert watch._target(title, rules)
    assert eligibility.assess(job, rules, {}).bucket == "eligible"


@pytest.mark.parametrize("title", [
    "Platform Engineer - QA", "SDET, AI Platform Engineer", "Test Automation Platform Engineer",
    "AI Sales Manager", "AI Agents Product Manager", "Senior Platform Engineer",
])
def test_aliases_do_not_override_exclusions_or_custom_preferences(title):
    assert not watch._target(title, {"target_titles": profile.DEFAULT_TARGET_TITLES})
    assert not watch._target("Platform Engineer", {"target_titles": ["Backend Developer"]})


def test_lever_required_list_overrides_new_grad_intro_and_retains_closing_text():
    row = {
        "text": "Software Engineer I", "categories": {"location": "Bengaluru"},
        "descriptionPlain": "Build Python services. New grads welcome.",
        "lists": [
            {"text": "Preferred skills", "content": "<li>10 years of experience.</li>"},
            {"text": "Required experience", "content": "<li>Minimum 8 years of experience.</li>"},
        ],
        "additionalPlain": "Work from our Bengaluru office.",
        "additional": "<p>Work from our Bengaluru office.</p>",
    }
    [job] = ats_boards.lever("demo", get_json=lambda _: [row])
    assert not job.description_is_summary
    assert "Required experience" in job.description and "<li>" not in job.description
    assert job.description.count("Bengaluru office") == 1
    candidate = profile.Profile(target_titles=["Software Engineer"], locations=["Bengaluru"],
                                years_experience_start="2025-01-01")
    verdict = eligibility.assess(job, candidate, {}, today="2026-12-12")
    assert verdict.required_min_years == 8
    assert verdict.bucket == "rejected"


def test_lever_html_only_additional_can_supply_the_mandatory_floor():
    [job] = ats_boards.lever("demo", get_json=lambda _: [{
        "description": "<p>New grads welcome.</p>",
        "additional": "<p>Minimum 5 years of experience.</p>",
    }])
    assert eligibility.extract_min_years(job.description) == (5, False)
    assert "<p>" not in job.description


@pytest.mark.parametrize("lists", [{"text": "Required"}, ["Unexpected"], [{"text": "Required"}]])
def test_lever_malformed_list_blocks_automatic_preparation(lists):
    [job] = ats_boards.lever("demo", get_json=lambda _: [{
        "descriptionPlain": "New grads welcome.", "lists": lists,
    }])
    assert job.description_is_summary


def test_truncated_descriptions_require_review_across_priority_boards():
    intro = "New grads welcome. " + "x" * 11_980
    end = "Minimum 8 years of experience."
    jobs = [
        *ats_boards.lever("demo", get_json=lambda _: [{"descriptionPlain": intro, "additional": end}]),
        *ats_boards.greenhouse("demo", get_json=lambda _: {"jobs": [{"content": intro + end}]}),
        *ats_boards.ashby("demo", get_json=lambda _: {"jobs": [{"descriptionPlain": intro + end}]}),
    ]
    assert len(jobs) == 3
    assert all(job.description_is_summary and len(job.description) == 12_000 for job in jobs)

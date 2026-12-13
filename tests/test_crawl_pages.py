"""Local HTML and HTTP fixtures. Extra integration tests run with requirements-crawler.txt."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from importlib.util import find_spec
import json
from pathlib import Path
import socket

import httpx
import pytest

from jobfinder import config, watch
from jobfinder.discover import crawl_pages as pages

EXAMPLE = Path(__file__).parents[1] / "examples" / "crawl-pages.example.json"
PAGE = pages.Page("demo", "Demo", "https://jobs.example.org/openings", ".role", "h2", "a")
IP = "93.184.216.34"
EXTRAS = pytest.mark.skipif(not (find_spec("crawl4ai") and find_spec("protego")),
                            reason="install requirements-crawler.txt for real CSS and robots fixtures")


def test_configuration_is_opt_in_and_local(tmp_path, monkeypatch):
    assert pages.load_pages(tmp_path / "missing.json") == {}
    [key] = pages.load_pages(EXAMPLE)
    assert key == "page:mozilla"
    data = json.loads(EXAMPLE.read_text())
    del data["pages"][0]["interval_minutes"]
    path = tmp_path / "pages.json"
    path.write_text(json.dumps(data))
    assert pages.load_pages(path)[key].interval_minutes == 30
    data["pages"].append(dict(data["pages"][0], slug="other"))
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        pages.load_pages(path)
    monkeypatch.setattr(config, "hosted", lambda: True)
    with pytest.raises(ValueError):
        pages.load_pages(EXAMPLE)
    with pytest.raises(watch.WatchError):
        pages.snapshot(PAGE)


@pytest.mark.parametrize("edits", [
    {"interval_minutes": 14}, {"interval_minutes": True}, {"row": ""},
    {"link": {"type": "computed"}}, {"slug": "../jobs"}, {"script": "ignore"},
    {"url": "http://jobs.example.org/"}, {"url": "https://127.0.0.1/"},
    {"url": "https://[::1]/"}, {"url": "https://user@example.org/"},
    {"url": "https://jobs.example.org:8888/"}, {"url": "https://jobs.local/"},
    {"url": "https://careers.linkedin.com/jobs"}, {"url": "https://localhost/"},
])
def test_untrusted_targets_and_schema_are_refused(tmp_path, edits):
    path = tmp_path / "pages.json"
    source = json.loads(EXAMPLE.read_text())["pages"][0]
    path.write_text(json.dumps({"pages": [{**source, **edits}]}))
    with pytest.raises(ValueError):
        pages.load_pages(path)


@pytest.mark.parametrize("other", ["10.1.2.3", "127.0.0.1", "169.254.169.254", "224.0.0.1",
                                    "100.64.0.1", "::1", "::ffff:127.0.0.1", "fd00::1"])
def test_any_non_public_dns_answer_rejects_entire_target(monkeypatch, other):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_k: [
        (None, None, None, None, (ip, 443)) for ip in (IP, other)])
    with pytest.raises(watch.WatchError):
        pages._resolve("jobs.example.org")


def _http(monkeypatch, response):
    calls = []
    client = httpx.AsyncClient

    def reply(req):
        calls.append(req)
        status, headers, data = response(req)
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(data))

    def open_client(**kwargs):
        assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
        return client(transport=httpx.MockTransport(reply), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", open_client)
    return calls


def test_fixed_address_tls_host_and_rate_limit(monkeypatch):
    calls = _http(monkeypatch, lambda _: (429, {"Retry-After": "1800"}, b""))
    with pytest.raises(watch.Limited) as exc:
        asyncio.run(pages._get(PAGE.url, IP))
    assert exc.value.retry_after == "1800"
    [request] = calls
    assert request.url.host == IP and request.url.path == "/openings"
    assert request.headers["host"] == request.extensions["sni_hostname"] == "jobs.example.org"
    assert "cookie" not in request.headers and "authorization" not in request.headers


@pytest.mark.parametrize("status,headers,body", [
    (302, {"Location": "https://example.org/other"}, b""),
    (200, {"Content-Type": "application/json"}, b"{}"),
    (200, {"Content-Type": "text/html", "Content-Encoding": "gzip"}, b""),
    (200, {"Content-Type": "text/html"}, b"oversize"),
    (206, {"Content-Type": "text/html"}, b"short"),
])
def test_transport_rejects_unsafe_or_incomplete_responses(monkeypatch, status, headers, body):
    calls = _http(monkeypatch, lambda _: (status, headers, body))
    monkeypatch.setattr(pages, "_MAX_HTML", 6)
    with pytest.raises(watch.WatchError):
        asyncio.run(pages._get(PAGE.url, IP))
    assert len(calls) == 1


def test_dated_rows_have_distinct_ids_and_never_claim_a_full_description():
    page = replace(PAGE, posted=".posted", deadline=".deadline", description=".details", id=".id")
    row = {"title": "Software Engineer", "posted": "2026-12-12T12:00:00+05:30",
           "deadline": "2027-01-01T00:00:00Z", "description": "New grads welcome."}
    rows = [{**row, "link": f"/vacancy/{i}", "id": str(i)} for i in [10, 11]]
    results, captures = pages._snapshot(page, rows)
    assert set(results) == {"id:10", "id:11"}
    assert results["id:10"][3] == watch._time("2026-12-12T06:30:00Z")
    assert len({p.fingerprint for p in captures.values()}) == 2
    assert all(p.source == "page:demo" and p.description_is_summary for p in captures.values())
    rows[0]["posted"] = "2026-12-12"
    assert pages._snapshot(page, rows)[0]["id:10"][3] is None


@pytest.mark.parametrize("rows", [
    [], [{}], [{"title": "Developer", "link": "https://somewhere.example.org/job/1"}],
    [{"title": "Developer", "link": "/careers"}],
    [{"title": "Developer", "link": "/openings"}],
    [{"title": "Developer", "link": "javascript:foo"}],
    [{"title": "Developer", "link": "/job/1"}, {"title": "Other", "link": "/job/1?utm_source=a"}],
    [{"title": "Developer", "link": f"/job/{i}"} for i in range(301)],
])
def test_invalid_page_does_not_publish_partial_capture(monkeypatch, rows):
    async def fetch(*args):
        return "<html></html>"

    monkeypatch.setattr(pages, "check_dependencies", lambda: None)
    monkeypatch.setattr(pages, "_resolve", lambda host: IP)
    monkeypatch.setattr(pages, "_fetch", fetch)
    monkeypatch.setattr(pages, "_extract", lambda *_: rows)
    capture = {"prior": "untouched"}
    with pytest.raises(watch.WatchError):
        pages.snapshot(PAGE, capture=capture)
    assert capture == {"prior": "untouched"}


@EXTRAS
def test_real_extractor_with_mozilla_template_and_robots(monkeypatch):
    page = pages.load_pages(EXAMPLE)["page:mozilla"]
    listing = b"""
    <html><body><table id="listings-positions"><tr class="position">
      <td class="title"><a href="/en-US/careers/position/123/">Software <span>Engineer</span> I</a></td>
      <td class="location">Bengaluru, India</td></tr></table></body></html>"""
    policy = b"User-agent: *\nAllow: /\nCrawl-delay: 2"
    calls = _http(monkeypatch, lambda req: (
        (200, {"Content-Type": "text/plain"}, policy) if req.url.path == "/robots.txt"
        else (200, {"Content-Type": "text/html; charset=UTF-8"}, listing)))
    pauses = []

    async def sleep(t):
        pauses.append(t)

    monkeypatch.setattr(pages, "_resolve", lambda host: IP)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    capture = {}
    result = pages.snapshot(page, capture=capture)
    [key] = result
    assert capture[key].title == "Software Engineer I"
    assert result[key] == ("Software Engineer I", "Bengaluru, India",
                           "https://www.mozilla.org/en-US/careers/position/123/", None, None)
    assert [req.url.path for req in calls] == ["/robots.txt", "/en-US/careers/listings/"]
    assert pauses == [2]


@EXTRAS
def test_disallow_stops_before_fetching_jobs(monkeypatch):
    calls = _http(monkeypatch, lambda _: (
        200, {"Content-Type": "text/plain"}, b"User-agent: *\nDisallow: /*openings$"))
    with pytest.raises(watch.WatchError, match="disallows"):
        asyncio.run(pages._fetch(PAGE, IP))
    assert [req.url.path for req in calls] == ["/robots.txt"]


@EXTRAS
@pytest.mark.parametrize("extra", ["<div class='role'></div>", "<a rel='next' href='/page2'>More</a>"])
def test_missing_fields_and_pagination_reject_entire_snapshot(extra):
    body = "<div class='role'><h2>Developer</h2><a href='/role/1'>Apply</a></div>" + extra
    with pytest.raises(watch.WatchError):
        pages._snapshot(PAGE, pages._extract(PAGE, body))

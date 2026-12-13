"""Exercise the same saved version, metadata and extraction path used for approved exports."""
import io

import pytest
from pypdf import PdfReader

from jobfinder import resume_workspace, store
from tests.test_home_dashboard import chromium as chromium
from tests.test_resume_workspace import BASE, JD, MASTER, approve, prepare, studio as studio


def test_keywords_and_pdf_text_match_approved_file_and_omit_hidden_claims(studio):
    client, job = studio
    master = "Zoë Vale\n- Built Python APIs and SQL reports.\n- Maintained PostgreSQL."
    version = prepare(client, job, master=master, jd=JD + " Python, SQL and Kubernetes.").json()
    assert version["choices"] == [{"line": 2, "included": True}, {"line": 3, "included": False}]
    assert version["pdf_keywords"] == ["Python", "SQL"]
    assert version["missing"] == ["Kubernetes"]
    root = f"{BASE}/{version['id']}"
    assert client.get(root + "/download/pdf").status_code == 409
    approved = approve(client, version["id"]).json()
    pdf = client.get(root + "/download/pdf").content
    assert client.get(root + "/download/pdf").content == pdf
    reader = PdfReader(io.BytesIO(pdf))
    assert reader.metadata["/Keywords"] == ", ".join(approved["pdf_keywords"]) == "Python, SQL"
    assert reader.pages[0].extract_text() == approved["pdf_text"] == version["pdf_text"]
    assert approved["pdf_text"].split() == version["draft"].split()
    assert "Kubernetes" not in approved["pdf_text"]

    # Once the only line supporting the JD terms is removed, the new version
    # has no tags. Its approval must never alter the older snapshot.
    edited = prepare(client, job, base_id=version["id"], master=master, draft="Zoë Vale\n- Maintained PostgreSQL.").json()
    assert edited["pdf_keywords"] == []
    assert not edited["approved_at"]
    approve(client, edited["id"]).raise_for_status()
    current = client.get(f"{BASE}/{edited['id']}/download/pdf")
    assert not PdfReader(io.BytesIO(current.content)).metadata.get("/Keywords")
    assert client.get(root + "/download/pdf").content == pdf


def test_legacy_approvals_stay_byte_identical_until_new_version(studio):
    client, job = studio
    version = prepare(client, job).json()
    approve(client, version["id"]).raise_for_status()
    with store.session() as conn:
        conn.execute("UPDATE resume_versions SET source_json = json_remove(source_json, '$.pdf_keywords')")
    rows, problem = resume_workspace._layout(version["draft"])
    assert not problem
    prior = resume_workspace._pdf(rows)
    root = f"{BASE}/{version['id']}"
    snapshot = client.get(root).json()
    assert snapshot["legacy_pdf"] and snapshot["pdf_keywords"] == []
    assert client.get(root + "/download/pdf").content == prior
    new = prepare(client, job, base_id=version["id"]).json()
    assert new["id"] != version["id"] and not new["approved_at"] and not new["legacy_pdf"]
    assert new["pdf_keywords"] == ["Python"]
    assert client.get(root + "/download/pdf").content == prior


def test_inconsistent_metadata_blocks_pdf_and_preserves_text(studio, monkeypatch):
    client, job = studio
    version = prepare(client, job).json()
    approve(client, version["id"]).raise_for_status()
    add_metadata = resume_workspace.PdfWriter.add_metadata

    def tampered(writer, info):
        if "/Keywords" in info:
            info = {**info, "/Keywords": "Python, SQL"}
        return add_metadata(writer, info)

    monkeypatch.setattr(resume_workspace.PdfWriter, "add_metadata", tampered)
    root = f"{BASE}/{version['id']}"
    review = client.get(root).json()
    assert review["pdf_problem"] and not review["pdf_text"] and not review["pdf_keywords"]
    assert client.get(root + "/download/pdf").status_code == 422
    assert client.get(root + "/download/txt").content == version["draft"].encode()


def test_unicode_readback_fallback_never_claims_embedded_terms(studio):
    client, job = studio
    master = "Ananya राव\n- Built Python APIs."
    version = prepare(client, job, master=master).json()
    assert version["after_count"] == 1 and version["pdf_problem"]
    assert not version["pdf_text"] and not version["pdf_keywords"]
    assert "pdf_keywords" not in version["source"]
    approve(client, version["id"]).raise_for_status()
    assert client.get(f"{BASE}/{version['id']}/download/txt").content == master.encode()


def test_choices_follow_the_original_employer_and_duplicate_lines(studio):
    client, job = studio
    master = MASTER + "\nAnother employer\n- Built Python APIs."
    draft = master.replace("- Built Python APIs.\n", "", 1)
    version = prepare(client, job, master=master, draft=draft).json()
    assert version["choices"] == [
        {"line": 5, "included": False}, {"line": 6, "included": True}, {"line": 8, "included": True},
    ]
    assert version["evidence"]["Python"] == 7


def test_browser_picker_editing_readback_and_history(studio, chromium):
    browser_api = pytest.importorskip("playwright.sync_api")
    expect = browser_api.expect
    client, _ = studio
    unexpected, errors = [], []

    def serve(route):
        req = route.request
        if not req.url.startswith("http://localhost/"):
            unexpected.append(req.url)
            route.abort()
            return
        headers = {k: v for k, v in req.headers.items()
                   if k.lower() not in {"content-length", "host", "accept-encoding"}}
        response = client.request(req.method, req.url, content=req.post_data_buffer, headers=headers)
        route.fulfill(status=response.status_code, content_type=response.headers.get("content-type"),
                      body=response.content)

    with browser_api.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, args=["--disable-gpu"])
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.route("**/*", serve)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto("http://localhost/resume")
        page.locator("#saved-only").check()
        expect(page.locator("#picker-message")).to_contain_text("No jobs match")
        page.locator("#saved-only").uncheck()
        page.locator(".job-choice a").click()
        page.fill("#master", MASTER)
        page.click("#prepare")
        expect(page.locator("#pdf-keywords")).to_have_text("Python")
        for width in (320, 820, 1440):
            page.set_viewport_size({"width": width, "height": 920})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#evidence button").focus()
        page.keyboard.press("Enter")
        assert "Python" in page.locator("#draft").evaluate(
            "e => e.value.slice(e.selectionStart, e.selectionEnd)")
        page.click("#read-mode")
        expect(page.locator("#readback")).to_contain_text("Zoë Vale")
        page.click("#select-mode")
        page.locator("#bullets input").first.uncheck()
        expect(page.locator("#checks")).to_be_hidden()
        expect(page.locator("#read-mode")).to_be_disabled()
        expect(page.locator("#approve")).to_be_disabled()
        page.keyboard.press("Control+s")
        expect(page.locator("#score")).to_have_text("0 / 2")
        expect(page.locator("#pdf-keywords")).to_have_text("No shared keywords.")
        page.check("#reviewed")
        page.click("#approve")
        expect(page.locator("#downloads")).to_be_visible()
        page.locator("#history .record button").last.click()
        expect(page.locator("#archive-keywords")).to_have_text("Python")
        expect(page.locator("#archive-downloads a")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(page.locator("#archive")).to_be_hidden()
        page.goto("http://localhost/resume")
        page.select_option("#status", "Approved")
        expect(page.locator("#recent .record")).to_have_count(1)
        page.fill("#search", "missing")
        expect(page.locator("#recent .record")).to_have_count(0)
        assert not unexpected and not errors
        browser.close()

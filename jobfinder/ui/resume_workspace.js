(function () {
  "use strict";
  const el = id => document.getElementById(id);
  const state = JSON.parse(el("initial").textContent);
  const job = state.job;
  const date = value => new Date(value).toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});
  const versions = "/api/resume/versions";
  const editHint = el("draft-hint").textContent;
  const splitLines = text => text.split(/[\n\u2028\u2029]/u);
  let version = state.latest;
  let mode = "edit";
  let busy = false;
  let noticeTimer;

  function node(tag, text, style = "") {
    const item = document.createElement(tag);
    item.className = style;
    item.textContent = text;
    return item;
  }
  function link(href, label, style = "") {
    const item = node("a", label, style);
    item.href = href;
    return item;
  }
  function notice(text = "", error = false) {
    el("notice").textContent = text;
    el("notice").className = text ? ("notice" + (error ? " error" : "")) : "";
    if (typeof window !== "undefined") {
      window.clearTimeout(noticeTimer);
      if (text && !error && !busy) noticeTimer = window.setTimeout(() => notice(), 4000);
    }
  }
  async function request(path, payload) {
    const config = payload === undefined ? {} : {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-RoleTrail": "local"},
      body: JSON.stringify(payload)
    };
    const response = await fetch(path, config);
    if (!response.ok) {
      let detail;
      try { detail = (await response.json()).detail; } catch (_) { /* Response may be empty. */ }
      throw new Error(typeof detail === "string" && detail || "Request failed. Your text is still in the editor.");
    }
    return response.json();
  }
  function pdfStatus(item) {
    return item.pdf_problem || "One A4 page. Every word was recovered in reading order.";
  }
  function pdfKeywords(item) {
    if (item.pdf_problem) return "PDF unavailable for this version.";
    if (item.legacy_pdf) return "No keywords were added to this older version.";
    return item.pdf_keywords.join(", ") || "No shared keywords.";
  }
  function addDownloads(container, item) {
    if (!item.approved_at) return;
    const base = versions + "/" + item.id + "/download/";
    if (!item.pdf_problem) container.append(link(base + "pdf", "Download PDF", "action"));
    container.append(link(base + "txt", "Download text", "secondary"));
  }
  function inspect(entry) {
    const button = node("button", "View version " + entry.id, "link");
    button.type = "button";
    button.addEventListener("click", async () => {
      button.disabled = true;
      const title = button.textContent;
      button.textContent = "Loading…";
      try {
        const data = await request(versions + "/" + entry.id);
        el("archive-title").textContent = (data.approved_at ? "Approved" : "Draft") + " · version " + entry.id;
        el("archive-source").textContent = [data.source.company, data.source.title, date(data.created_at)].join(" · ");
        el("archive-draft").textContent = data.draft;
        el("archive-jd").textContent = data.jd;
        el("archive-master").textContent = data.master;
        el("archive-pdf").textContent = pdfStatus(data);
        el("archive-keywords").textContent = pdfKeywords(data);
        el("archive-downloads").replaceChildren();
        addDownloads(el("archive-downloads"), data);
        const archive = el("archive");
        archive.querySelectorAll("details").forEach(detail => { detail.open = false; });
        archive.showModal();
        archive.scrollTop = 0;
      } catch (error) { notice(error.message, true); }
      finally { button.disabled = false; button.textContent = title; }
    });
    return button;
  }
  function record(entry, recent) {
    const row = node("div", "", "record");
    const actions = node("div", "", "group");
    const badge = entry.approved_at ? node("span", "Approved", "state approved") : node("span", "Draft", "state");
    actions.append(inspect(entry));
    if (recent) {
      const studio = "/resume?" + new URLSearchParams({job: entry.job_key});
      const title = node("div", "");
      title.append(node("strong", entry.source.title), node("p", entry.source.company, "muted"));
      actions.append(link(studio, "Open studio", "secondary"));
      row.append(title, badge, node("span", date(entry.created_at), "muted"), actions);
    } else {
      const label = entry.approved_at ? "Approved " + date(entry.approved_at) : "Draft";
      row.append(node("span", "Version " + entry.id, "token"), node("span", date(entry.created_at), "muted"),
        node("span", label, badge.className), actions);
    }
    return row;
  }
  function renderRecent() {
    const query = el("search").value.trim().toLocaleLowerCase();
    const status = el("status").value;
    const visible = state.recent.filter(entry =>
      (!status || status === (entry.approved_at ? "Approved" : "Draft")) &&
      [entry.source.title, entry.source.company].join(" ").toLocaleLowerCase().includes(query)
    );
    el("recent-count").textContent = visible.length + " of " + state.recent.length;
    el("recent").replaceChildren(...visible.map(entry => record(entry, true)));
    if (!visible.length) el("recent").append(node("p", "No versions match these filters.", "muted"));
  }
  function setupPicker() {
    const picker = el("job-picker");
    const results = el("picker-results");
    let latest = 0;
    let offset = 0;
    let submitted = "";
    const limit = 6;
    async function search(start = 0) {
      const requestId = ++latest;
      submitted = el("job-query").value.trim();
      const params = new URLSearchParams({
        q: submitted, saved: el("saved-only").checked, limit, offset: start, view: "all",
        sort: submitted ? "relevance" : "newest"
      });
      el("picker-message").textContent = "Loading jobs…";
      el("picker-pager").hidden = true;
      results.replaceChildren();
      try {
        const page = await request("/api/catalog/jobs?" + params);
        if (latest !== requestId) return;
        offset = start;
        if (!page.jobs.length) {
          el("picker-message").textContent = submitted || el("saved-only").checked
            ? "No jobs match your search. Try a different term or include all jobs."
            : "There are no jobs to prepare yet. Open All jobs to check your sources.";
          return;
        }
        el("picker-message").textContent = "";
        for (const vacancy of page.jobs) {
          const row = node("div", "", "spread job-choice");
          const title = node("div", "");
          const details = [vacancy.company, vacancy.location, vacancy.status_label].filter(Boolean).join(" · ");
          title.append(node("strong", vacancy.title), node("p", details, "muted"));
          const open = link("/resume?" + new URLSearchParams({job: vacancy.id}), "Open studio", "secondary");
          open.setAttribute("aria-label", "Open studio for " + vacancy.title + " at " + vacancy.company);
          row.append(title, open);
          results.append(row);
        }
        el("picker-count").textContent = (start + 1) + "–" + (start + page.jobs.length) + " of " + page.total;
        el("picker-pager").hidden = page.total <= limit;
        el("previous").disabled = !start;
        el("next").disabled = start + page.jobs.length >= page.total;
      } catch (_) {
        if (latest === requestId) el("picker-message").textContent = "Couldn’t load jobs. Select Search to try again.";
      }
    }
    function togglePicker() {
      picker.hidden = !picker.hidden;
      el("choose-job").setAttribute("aria-expanded", String(!picker.hidden));
      if (!picker.hidden) {
        if (state.recent.length) el("job-query").focus();
        search();
      }
    }
    el("choose-job").addEventListener("click", togglePicker);
    el("job-search").addEventListener("submit", event => { event.preventDefault(); search(); });
    el("saved-only").addEventListener("change", () => search());
    el("job-query").addEventListener("input", () => {
      if (!el("job-query").value && submitted) search();
    });
    const move = delta => search(el("job-query").value.trim() === submitted ? offset + delta : 0);
    el("previous").addEventListener("click", () => move(-limit));
    el("next").addEventListener("click", () => move(limit));
    if (!state.recent.length) togglePicker();
  }
  if (!job) {
    el("hub").hidden = false;
    el("choose-job").hidden = !state.recent.length;
    el("context").textContent = state.recent.length ? "Browse up to 30 recent versions or open a job to continue editing."
      : "Choose a job to tailor your master résumé, review matching terms and check the PDF.";
    setupPicker();
    el("recent-versions").hidden = !state.recent.length;
    if (state.recent.length) {
      el("search").addEventListener("input", renderRecent);
      el("status").addEventListener("change", renderRecent);
      renderRecent();
    }
    return;
  }

  el("studio").hidden = false;
  el("heading").textContent = job.title;
  el("context").textContent = [job.company, job.location, job.req_id].filter(Boolean).join(" · ");
  el("trail-title").textContent = version ? "Review" : "Prepare";
  el("jd").value = state.default_jd;
  if (job.description_is_summary) el("jd-hint").textContent = "This capture contains a summary. Paste the complete employer description to check more terms.";
  let alternateJD = state.default_jd;
  let showingCurrent = false;
  const stale = () => state.posting_changed && version?.id === state.latest.id;
  const inputsChanged = () => !!version && (el("master").value !== version.master || el("jd").value !== version.jd);
  const draftChanged = () => !!version && el("draft").value !== version.draft;
  el("swap-jd").hidden = !state.default_jd || state.default_jd === state.latest?.jd;
  el("jd-choice").textContent = !state.default_jd ? "Paste the full current description below."
    : el("swap-jd").hidden ? "The description is unchanged. Review the other posting details."
    : "Showing your previous description. Switching preserves edits in this tab until you save.";
  el("swap-jd").addEventListener("click", () => {
    if (busy || !stale()) return;
    const jd = el("jd");
    [jd.value, alternateJD] = [alternateJD, jd.value];
    showingCurrent = !showingCurrent;
    el("swap-jd").textContent = showingCurrent ? "Restore my description" : "Load current job description";
    el("jd-choice").textContent = showingCurrent ? "Showing the current posting. You can restore your edits before saving."
      : "Your previous description is back. You can switch again before saving.";
    jd.focus();
    controls();
  });

  function selectMode(next) {
    mode = next;
    for (const id of ["edit", "select", "read"]) {
      el(id + "-mode").setAttribute?.("aria-pressed", String(mode === id));
    }
    el("draft").hidden = mode !== "edit";
    el("bullets").hidden = mode !== "select";
    el("readback").hidden = mode !== "read";
    el("draft-hint").textContent = mode === "select" ? "Choose whole bullets. Changes use the master’s wording, order and spacing."
      : mode === "read" ? "Text extracted from the one-page PDF, in reading order." : editHint;
  }

  // Use the same set of optional lines the server validates. Duplicate bullets stay
  // attached to their own section, even when their wording is identical.
  function buildChoices() {
    const lines = splitLines(version.master);
    const selected = new Map(version.choices.map(choice => [choice.line, choice.included]));
    const list = el("bullets");
    list.replaceChildren();
    let previousLine = 0;
    for (const choice of version.choices) {
      if (previousLine + 1 < choice.line) {
        const context = lines.slice(previousLine, choice.line - 1).filter(text => text.trim()).pop();
        if (context) list.append(node("h3", context));
      }
      previousLine = choice.line;
      const label = node("label", "", "choice");
      const input = node("input", "");
      input.type = "checkbox";
      input.checked = choice.included;
      input.addEventListener("change", () => {
        selected.set(choice.line, input.checked);
        const reverted = version.choices.every(item => selected.get(item.line) === item.included);
        el("draft").value = reverted ? version.draft : lines.filter((_, index) => selected.get(index + 1) !== false).join("\n").trim();
        controls();
      });
      const line = node("small", "L" + choice.line);
      line.title = "Master line " + choice.line;
      label.append(input, line, lines[choice.line - 1].trim().replace(/^\S+\s+/u, ""));
      list.append(label);
    }
  }

  function highlightLine(number) {
    selectMode("edit");
    const draft = el("draft");
    const lines = splitLines(draft.value);
    const start = lines.slice(0, number - 1).reduce((sum, value) => sum + value.length + 1, 0);
    draft.focus();
    draft.setSelectionRange(start, start + lines[number - 1].length);
    draft.scrollIntoView({block: "nearest"});
  }

  function checks(item) {
    const total = item.terms.length;
    el("score").textContent = total ? item.after_count + " / " + total : "";
    el("meter").hidden = !total;
    if (el("matched").style) el("matched").style.width = (item.after || 0) + "%";
    el("comparison").textContent = total ? "Master " + item.before_count + "/" + total + " · Each recognized term counts once."
      : "No recognized skill terms in this description.";
    const list = el("evidence");
    list.replaceChildren();
    for (const [term, line] of Object.entries(item.evidence)) {
      const row = node("li", "");
      const target = node(line ? "button" : "span", term);
      if (line) {
        target.type = "button";
        target.append(node("small", "L" + line));
        target.setAttribute?.("aria-label", term + ", go to line " + line);
        target.addEventListener("click", () => highlightLine(line));
      }
      row.append(target);
      list.append(row);
    }
    if (!item.after_count) list.append(node("li", total ? "No matching terms." : "—", "muted"));
    el("missing").textContent = item.missing.join(", ") || (total ? "None." : "—");
    el("layout").textContent = pdfStatus(item);
    el("layout").className = item.pdf_problem ? "hint problem" : "hint";
    el("keyword-block").hidden = !!item.pdf_problem;
    el("pdf-keywords").textContent = pdfKeywords(item);
    el("readback").textContent = item.pdf_text;
  }

  function controls() {
    const sourceEdits = inputsChanged();
    const draftEdits = draftChanged();
    const changed = sourceEdits || draftEdits;
    const approved = !!version?.approved_at;
    if (changed || stale()) el("reviewed").checked = false;
    el("posting-change").hidden = !stale();
    el("swap-jd").disabled = busy;
    for (const id of ["master", "jd", "draft"]) el(id).readOnly = busy;
    el("reuse").hidden = !state.has_master || !!el("master").value.trim();
    el("reuse").disabled = busy;
    el("prepare").disabled = busy || !el("master").value.trim() || !el("jd").value.trim();
    el("save").disabled = busy || !draftEdits || sourceEdits || !el("draft").value.trim();
    el("undo").hidden = !draftEdits;
    el("undo").disabled = busy;
    el("reviewed").disabled = busy || stale() || changed || !version || approved;
    el("approve").disabled = el("reviewed").disabled || !el("reviewed").checked;
    el("approve").hidden = el("check-label").hidden = approved && !changed;
    el("downloads").hidden = !approved || changed || stale();
    if (!version) return;
    el("version").textContent = (stale() ? "Previous posting" : changed ? "Editing" : approved ? "Approved" : "Draft") + " · v" + version.id;
    el("version").className = approved && !changed && !stale() ? "approved" : "";
    el("source-state").textContent = sourceEdits ? "Unsaved changes" : stale() ? "Posting changed" : "Master résumé and job description";
    el("read-mode").disabled = busy || changed || !!version.pdf_problem;
    el("select-mode").hidden = !version.choices.length;
    el("select-mode").disabled = busy || sourceEdits || (draftEdits && mode !== "select");
    el("edit-mode").disabled = busy;
    if (mode === "select") el("bullets").querySelectorAll("input").forEach(input => { input.disabled = busy; });
    if (sourceEdits && mode !== "edit") selectMode("edit");
    const count = version.draft.split(/\s+/).length;
    el("draft-state").textContent = draftEdits ? "Unsaved edits" : count + (count === 1 ? " word" : " words");
    el("score").hidden = el("checks").hidden = changed;
    el("pending").hidden = !changed;
    el("pending").textContent = sourceEdits ? "Prepare a new draft to check your updated sources."
      : "Save your edits to refresh the term counts, PDF text and keywords.";
  }
  function show(next) {
    version = next;
    el("trail-title").textContent = "Review";
    el("review").hidden = el("version").hidden = el("to-history").hidden = false;
    el("source-section").open = !!stale();
    el("master").value = next.master;
    el("jd").value = next.jd;
    el("draft").value = next.draft;
    el("reviewed").checked = !stale() && !!next.approved_at;
    el("prepare").textContent = "Prepare new draft";
    selectMode("edit");
    checks(next);
    const downloads = el("downloads");
    downloads.replaceChildren();
    if (next.approved_at && !stale()) {
      addDownloads(downloads, next);
      downloads.append(link("/autofill?" + new URLSearchParams({job:job.catalog_id}), "Prepare application autofill", "secondary"));
      downloads.append(link("/tracker?" + new URLSearchParams({catalog_key:job.catalog_id}), "Open application tracker", "secondary"));
    }
    state.history = [next, ...state.history.filter(entry => entry.id !== next.id)];
    el("history-section").hidden = false;
    el("history").replaceChildren(...state.history.map(entry => record(entry, false)));
    controls();
  }
  async function perform(message, fn) {
    if (busy) return;
    busy = true;
    controls();
    notice(message);
    let result;
    try { result = await fn(); }
    catch (error) { notice(error.message || "The workspace could not be reached.", true); }
    finally { busy = false; controls(); }
    if (result) notice(result);
  }
  function save(suggest) {
    if (suggest && draftChanged() && !window.confirm("Preparing a new draft will replace unsaved draft edits. Continue?")) return;
    perform("Saving and checking the PDF…", async () => {
      const item = await request(versions, {
        job: job.catalog_id, base_id: version ? version.id : null,
        master: el("master").value, jd: el("jd").value, draft: suggest ? null : el("draft").value,
      });
      show(item);
      el("review").scrollIntoView({block: "nearest"});
      return "Version " + item.id + " saved.";
    });
  }
  el("select-mode").addEventListener("click", () => {
    if (mode === "select") return;
    buildChoices();
    selectMode("select");
  });
  el("read-mode").addEventListener("click", () => selectMode("read"));
  el("edit-mode").addEventListener("click", () => { selectMode("edit"); controls(); el("draft").focus(); });
  el("prepare").addEventListener("click", () => save(true));
  el("save").addEventListener("click", () => save(false));
  el("undo").addEventListener("click", () => {
    el("draft").value = version.draft;
    selectMode("edit");
    controls();
    notice("Draft reset to version " + version.id + ".");
  });
  el("approve").addEventListener("click", () => perform("Approving this version…", async () => {
    show(await request(versions + "/" + version.id + "/approve", {reviewed: true}));
    el("downloads").scrollIntoView({block: "nearest"});
    return "Version " + version.id + " approved. Downloads are ready.";
  }));
  el("reuse").addEventListener("click", () => perform("Loading your master…", async () => {
    el("master").value = (await request("/api/resume/master")).master;
    return "Master loaded. Check the facts before preparing the draft.";
  }));
  for (const id of ["master", "jd", "draft", "reviewed"]) el(id).addEventListener("input", () => {
    controls();
    notice();
  });
  if (typeof window !== "undefined") {
    window.addEventListener("beforeunload", event => {
      const pending = version ? inputsChanged() || draftChanged() : el("master").value || el("jd").value !== state.default_jd;
      if (pending) { event.preventDefault(); event.returnValue = ""; }
    });
    el("resume-main").addEventListener("keydown", event => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s" || el("archive").open) return;
      event.preventDefault();
      if (!el("save").disabled) save(false);
      else if ((!version || inputsChanged()) && !el("prepare").disabled) save(true);
    });
  }
  if (version) show(version);
  controls();
})();

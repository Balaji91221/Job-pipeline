(() => {
  const updates = document.getElementById('updates');
  const enabled = updates.querySelector('input');
  const notice = document.getElementById('notice');
  const snapshot = document.getElementById('snapshot');
  updates.hidden = false;

  // Keep keyboard focus on job links, even when a new listing arrives.
  const paused = () => document.querySelector('#coverage-dialog').open || document.hidden || !enabled.checked || snapshot.contains(document.activeElement);
  let pending = false;
  async function refresh() {
    if (paused() || pending) return;
    pending = true;
    try {
      const response = await fetch('/monitor', {cache: 'no-store', redirect: 'error'});
      if (!response.ok) throw Error();
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const next = page.getElementById('snapshot');
      if (!next) throw Error();
      if (paused()) return;
      snapshot.replaceChildren(...next.childNodes);
      notice.textContent = '';
    } catch {
      notice.textContent = 'Refresh failed. The last snapshot is still shown.';
    } finally {
      pending = false;
    }
  }
  setInterval(refresh, 30000);
  document.addEventListener('visibilitychange', refresh);
  enabled.addEventListener('change', refresh);
})();

(() => {
  const dialog = document.querySelector('#coverage-dialog');
  const form = document.querySelector('#coverage-form');
  const load = document.querySelector('#load-settings');
  const list = form.querySelector('.board-list');
  const search = form.querySelector('#find-board');
  const selectedOnly = form.querySelector('#selected-only');
  const add = form.querySelector('#select-boards');
  const submit = form.querySelector('button[type=submit]');
  const issue = form.querySelector('#config-error');
  const saved = document.querySelector('#saved');
  const path = '/api/monitor/settings';
  let config, rows, request;

  function render() {
    const term = search.value.trim().toLowerCase();
    let selected = 0, visible = 0, available = 0;
    for (const row of rows) {
      const on = row.check.checked;
      row.field.disabled = !on;
      row.item.hidden = (selectedOnly.checked && !on) || !row.name.includes(term);
      if (on) selected++;
      if (!row.item.hidden) {
        visible++;
        if (!on) available++;
      }
    }
    form.querySelector('#selection-count').textContent = selected + ' of ' + rows.length + ' boards' +
      (config.pages ? ' · ' + config.pages + ' approved pages' : '');
    form.querySelector('#board-empty').hidden = visible > 0;
    form.querySelector('#scope-note').textContent = form.elements.scope.value === 'profile'
      ? 'Uses saved early-career title preferences, with India matches first.'
      : 'Looks for technical titles in Bengaluru, Bangalore or BLR. Check requirements before applying.';
    form.querySelector('#delivery-note').textContent = form.elements.delivery.value === 'preview'
      ? 'Preview records changes locally. Enabling Telegram later can release pending new matches from the last day.'
      : 'Only the configured private chat receives alerts. Ambiguous sends wait for your review.';
    add.disabled = !available;
    submit.disabled = selected + config.pages < 1 || selected + config.pages > 120;
  }

  function rowFor([key, company]) {
    const item = document.createElement('div');
    const label = document.createElement('label');
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.checked = key in config.boards;
    const text = document.createElement('span');
    text.textContent = company;
    const identifier = document.createElement('small');
    identifier.textContent = key;
    text.append(identifier);
    label.append(check, text);
    const field = document.createElement('input');
    field.type = 'number';
    field.min = '1';
    field.max = '1440';
    field.required = true;
    field.value = config.boards[key] || 15;
    field.setAttribute('aria-label', company + ' interval in minutes');
    item.append(label, field, 'min');
    list.append(item);
    return { name: (company + ' ' + key).toLowerCase(), key, item, check, field };
  }

  document.querySelector('#close-coverage').onclick = () => dialog.close();
  dialog.addEventListener('close', () => request?.abort());
  document.querySelector('#coverage').onclick = async () => {
    request = new AbortController();
    const controller = request;
    issue.textContent = '';
    form.hidden = true;
    search.value = '';
    selectedOnly.checked = false;
    load.textContent = 'Loading your board selection…';
    dialog.showModal();
    try {
      const response = await fetch(path, {cache:'no-store', redirect:'error', signal:controller.signal});
      if (!response.ok) throw Error();
      const options = await response.json();
      if (!dialog.open || controller.signal.aborted) return;
      config = options;
      for (const key of ['scope', 'delivery']) form.elements[key].value = config[key];
      for (const key of ['prepare', 'change_alerts']) form.elements[key].checked = config[key];
      list.replaceChildren();
      rows = Object.entries(config.registry).sort((a,b) =>
        Number(b[0] in config.boards) - Number(a[0] in config.boards) || a[1].localeCompare(b[1])).map(rowFor);
      form.hidden = false;
      load.textContent = '';
      render();
      search.focus({preventScroll:true});
    } catch {
      if (!controller.signal.aborted) load.textContent = 'Could not load coverage. Check private/monitor.json and approved career pages.';
    }
  };

  search.onkeydown = event => {
    if (event.key === 'Enter') event.preventDefault();
  };
  form.addEventListener('input', render);
  add.onclick = () => {
    for (const row of rows) if (!row.item.hidden) row.check.checked = true;
    render();
  };
  form.addEventListener('invalid', () => {
    search.value = '';
    selectedOnly.checked = false;
    render();
  }, true);
  form.onsubmit = async event => {
    event.preventDefault();
    const boards = Object.fromEntries(rows.filter(r => r.check.checked).map(r => [r.key, r.field.valueAsNumber]));
    const selection = {boards, revision:config.revision, scope:form.elements.scope.value,
      delivery:form.elements.delivery.value, prepare:form.elements.prepare.checked,
      change_alerts:form.elements.change_alerts.checked};
    issue.textContent = '';
    submit.disabled = true;
    submit.textContent = 'Saving…';
    try {
      const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json','X-RoleTrail':'local'},
        redirect:'error', body:JSON.stringify(selection)});
      if (!response.ok) {
        issue.textContent = (await response.json()).detail || 'Check board intervals.';
        return;
      }
      saved.textContent = 'Coverage saved. Restart the monitor to apply it. The status below shows the last worker run.';
      dialog.close();
    } catch {
      issue.textContent = 'Save could not be confirmed. Reopen coverage to check the current settings.';
    } finally {
      submit.textContent = 'Save coverage';
      render();
    }
  };
})();

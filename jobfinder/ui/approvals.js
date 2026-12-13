(() => {
  'use strict';
  const $ = id => document.getElementById('ap-' + id);
  const stages = [...$('filters').querySelectorAll('button')];
  const dialog = $('dialog');
  const when = value => new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  const status = {
    accepted: 'Accepted by SMTP', accepted_review: 'Accepted · check tracker',
    refused: 'Refused by SMTP', reserved: 'Reserved · verify delivery',
    uncertain: 'Delivery uncertain', unresolved: 'Verify provider receipt'
  };
  let state, stage = 'review', submit, revision = 0;
  function element(tag, text = '', name = '') {
    const node = document.createElement(tag);
    if (name) node.className = name;
    node.textContent = text;
    return node;
  }
  function link(title, url, name = '') {
    const a = element('a', title, name);
    a.href = url;
    return a;
  }
  function button(label, action, name = '') {
    const btn = element('button', label, name);
    btn.type = 'button';
    btn.onclick = action;
    return btn;
  }
  function tell(message, error = false) {
    $('feedback').textContent = message;
    $('feedback').classList.toggle('ap-error', error);
  }
  async function request(path = '', body) {
    const url = path.startsWith('/') ? path : '/api/approvals' + (path ? '/' + path : '');
    const result = await fetch(url, body ? {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-RoleTrail': 'local' },
      body: JSON.stringify(body)
    } : { cache: 'no-store' });
    const data = await result.json().catch(() => null);
    if (!result.ok || !data) {
      throw new Error(typeof data?.detail === 'string' ? data.detail : 'Unable to load this request. Refresh and check your connection.');
    }
    return data;
  }
  function policy() {
    $('mode').textContent = state.enabled ? 'Level 4 · Authorized emails only' : 'Level 3 · Manual review';
    let detail = 'You decide when to submit. Saved roles and résumé drafts appear here automatically.';
    if (state.enabled) {
      detail = state.sender === state.account
        ? state.account + ' · ' + state.used + ' of ' + state.daily_cap + ' attempts used today (UTC). '
        : 'Sending account unavailable or changed. Stop Level 4 and review your settings. ';
      if (state.used >= state.daily_cap) detail += 'Daily limit reached. ';
      detail += state.checked_at ? 'Worker last checked ' + when(state.checked_at) + '. ' : 'Waiting for the first worker check. ';
    }
    $('mode-detail').textContent = detail;
    if (state.enabled) $('mode-detail').append(link('Open monitor', '/monitor'));
    $('stop').hidden = !state.enabled;
    $('settings').textContent = state.enabled ? 'View rules' : 'Level 4 settings';
    $('policy').hidden = $('list').hidden = false;
  }
  function row(item) {
    const key = encodeURIComponent(item.job);
    const studio = '/resume?job=' + key;
    const tr = element('tr');
    const role = element('td'), version = element('td'), info = element('td'), next = element('td');
    const actions = element('div', '', 'ap-buttons');
    role.append(link(item.title, '/jobs?job=' + key), element('small', [item.company, item.location].filter(Boolean).join(' · ')));
    if (item.version) {
      version.append(link('Version ' + item.version, studio));
      if (stage === 'review') version.append(element('small', item.approved ? 'Approved' : 'Draft'));
    } else {
      version.append(element('small', 'No draft'));
    }
    if (stage === 'review') {
      const label = !item.available ? 'Check posting' : !item.version ? 'Preparation needed' :
        !item.approved ? 'Awaiting approval' : item.ready ? 'Email available' : 'Manual review';
      info.append(element('strong', label), element('small', item.message));
      if (item.hold) info.append(element('small', item.hold));
      if (!item.available) actions.append(link('Check posting', '/jobs?job=' + key, 'ap-button'));
      else if (!item.version) {
        actions.append(link('Studio', studio), button('Prepare draft', () => draft(item)));
      } else if (!item.approved) actions.append(link('Review draft', studio, 'ap-button'));
      else {
        actions.append(link('Apply manually', '/autofill?job=' + key, 'ap-button'));
        if (item.ready && state.enabled && state.account === state.sender) {
          actions.append(button('Review email', () => preview(item), 'primary'));
        }
      }
    } else if (stage === 'queued') {
      const expired = Date.parse(item.expires) <= Date.now();
      info.append(element('strong', expired ? 'Expired · awaiting review' : 'Authorized once'),
        element('small', item.recipient), element('small', (expired ? 'Expired ' : 'Expires ') + when(item.expires)));
      actions.append(button('Return to review', () => change('hold', { id: item.id }, 'Authorization cancelled.', 'review')));
    } else {
      info.append(element('strong', status[item.state]), element('small', when(item.started)), element('small', item.recipient));
      actions.append(button('View receipt', () => receipt(item)));
    }
    next.append(actions);
    tr.append(role, version, info, next);
    return tr;
  }
  function render() {
    policy();
    const query = $('search').value.trim().toLocaleLowerCase();
    const matches = state[stage].filter(item => (item.title + ' ' + item.company).toLocaleLowerCase().includes(query));
    for (const btn of stages) {
      btn.setAttribute('aria-pressed', String(stage === btn.dataset.stage));
      btn.querySelector('span').textContent = state[btn.dataset.stage].length;
    }
    $('table').hidden = !matches.length;
    $('table').querySelector('tbody').replaceChildren(...matches.map(row));
    $('empty').replaceChildren();
    if (!matches.length) {
      const [title, detail] = query ? ['No matching roles', 'Try another role or company.'] : {
        review: ['No applications to review', 'Save a job or prepare a résumé to bring it into this queue.'],
        queued: ['No emails queued', 'Only job-specific email authorizations appear here. You can cancel one until the worker reserves it.'],
        history: ['No Level 4 attempts', 'This history records automated email attempts. You can find your manual submissions in Applications.']
      }[stage];
      $('empty').append(element('h2', title), element('p', detail));
      if (query) $('empty').append(button('Clear filter', () => { $('search').value = ''; render(); }));
      else if (stage === 'review') $('empty').append(link('View saved jobs', '/jobs?view=all&saved=true', 'ap-button'));
      else if (stage === 'history') $('empty').append(link('Open applications', '/tracker', 'ap-button'));
      else $('empty').append(button('Review roles', () => go('review')));
    }
  }
  function go(to) {
    stage = to;
    $('search').value = '';
    render();
  }
  async function load(message = '') {
    const requestId = ++revision;
    $('refresh').disabled = true;
    try {
      const latest = await request();
      if (requestId !== revision) return;
      state = latest;
      render();
      tell(message);
    } catch (error) {
      if (requestId !== revision) return;
      tell([message, error.message, 'Refresh to get the latest status.'].filter(Boolean).join(' '), true);
    } finally {
      if (requestId === revision) $('refresh').disabled = false;
    }
  }
  async function change(path, payload, message, to) {
    try {
      const result = await request(path, payload);
      if (dialog.open) dialog.close();
      if (to) { stage = to; $('search').value = ''; }
      await load(result.message || message);
    } catch (error) {
      if (dialog.open) $('issue').textContent = error.message;
      else tell(error.message, true);
    }
  }
  function show(title, nodes, label, action) {
    submit = action;
    $('heading').textContent = title;
    $('issue').textContent = '';
    $('detail').replaceChildren(...nodes);
    $('confirm').hidden = !action;
    $('confirm').textContent = label || '';
    $('cancel').textContent = action ? 'Cancel' : 'Close';
    dialog.showModal();
    dialog.scrollTop = 0;
  }
  function consent(text) {
    const label = element('label', '', 'ap-check');
    const input = element('input');
    input.type = 'checkbox';
    input.required = true;
    label.append(input, text);
    return label;
  }
  function field(label, content) {
    const p = element('p');
    p.append(element('strong', label), content);
    return p;
  }
  function settings() {
    const nodes = [
      element('p', 'Level 4 sends only the exact application email and PDF you authorize for one verified employer address. Web forms stay in manual review.'),
      element('p', 'A job must match your current profile and have been seen in the past 24 hours. Authorization expires after 24 hours. Each email attempt uses one place in the daily limit, including refusals and uncertain deliveries.'),
      element('p', 'Stopping Level 4 cancels queued emails. It cannot recall an email already reserved for delivery.')
    ];
    if (!state.local) {
      nodes.push(element('p', 'Automatic delivery is available only in the local owner workspace. This browser workspace supports Level 3 review.'));
    } else {
      nodes.push(field('Worker', 'Start your monitor with --with-applications to process the queue.'),
        link('Check monitor status', '/monitor'));
      if (!state.sender) {
        nodes.push(field('Sending account required', 'Configure SMTP and set JF_APPLICATION_SMTP_ENABLED=true in the local environment.'),
          link('Open account setup', '/settings/connections'));
      } else if (!state.enabled) {
        const input = element('input');
        input.type = 'number'; input.min = 1; input.max = 20; input.value = 1; input.required = true;
        const limit = element('label', 'Daily attempts (1–20, resets at 00:00 UTC)');
        limit.append(input);
        nodes.push(field('From', state.sender), limit,
          consent('Enable unattended delivery of individually authorized emails from this account.'));
        return show('Level 4 settings', nodes, 'Enable Level 4', () => change('enable',
          { sender: state.sender, daily_cap: input.valueAsNumber, confirmed: true }, 'Level 4 enabled. Review each eligible email to queue it.'));
      } else {
        nodes.push(field('Sending limit', state.daily_cap + ' attempts per UTC day. Stop Level 4 to change this limit.'));
      }
    }
    show('Level 4 settings', nodes);
  }
  function draft(item) {
    show('Prepare a draft', [field(item.title, item.company), element('p',
      'Use your latest saved master résumé and the captured job description to prepare a new draft in Résumé Studio. You review it before approval.')],
      'Prepare draft', () => change('draft', { job: item.job, confirmed: true }));
  }
  function emailFields(packet) {
    const url = packet.message_id ? '/api/approvals/' + packet.id + '/attachment'
      : '/api/resume/versions/' + packet.version + '/download/pdf';
    return [field('From', packet.sender), field('To', packet.recipient), field('Subject', packet.subject),
      element('pre', packet.body), link('Download résumé ' + packet.version + ' (PDF)', url),
      field('PDF SHA-256', element('code', packet.sha))];
  }
  async function preview(item) {
    tell('Checking the current email and PDF…');
    try {
      const packet = await request('/api/application-email/preview', { job: item.job });
      if (packet.sender !== state.account) throw new Error('The sending account changed. Refresh the queue.');
      tell('');
      show('Authorize one email', [field(item.title, item.company), field('Employer posting', link(packet.posting, packet.posting)), field('Employer instruction', packet.instruction),
        ...emailFields(packet), element('p', 'The worker can send this email immediately after authorization. RoleTrail retains the exact message, posting, PDF and provider receipt in your local workspace.'),
        consent('I reviewed the recipient, message and attached PDF. Allow one send within 24 hours.')],
        'Authorize email', () => change('authorize', { job: packet.job, preview_id: packet.preview_id, confirmed: true },
          'Authorized for one attempt.', 'queued'));
    } catch (error) { tell(error.message, true); }
  }
  function receipt(item) {
    show('Delivery record', [field(item.title, item.company), field(status[item.state], when(item.started)),
      element('p', item.state.startsWith('accepted') ? 'SMTP acceptance does not confirm an employer response.' :
        'Automatic delivery will not retry. Check your provider’s record before taking further action.'),
      field('Message ID', element('code', item.message_id)), field('Original posting', item.posting),
      ...emailFields(item), link('Open application record', '/tracker?id=' + item.app + '#record')]);
  }
  $('form').onsubmit = async event => {
    event.preventDefault();
    if (!submit || $('confirm').disabled) return;
    $('confirm').disabled = true;
    try { await submit(); } finally { $('confirm').disabled = false; }
  };
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    $('detail').replaceChildren();
    submit = null;
  });
  $('close').onclick = $('cancel').onclick = () => dialog.close();
  $('settings').onclick = settings;
  $('stop').onclick = () => change('stop', {}, 'Level 4 stopped. Queued authorizations cancelled. Reserved deliveries may still complete.', 'review');
  $('refresh').onclick = () => load('Queue refreshed.');
  $('search').oninput = render;
  stages.forEach(btn => { btn.onclick = () => go(btn.dataset.stage); });
  setInterval(() => {
    if (!state?.enabled || document.hidden || document.querySelector('dialog[open]') ||
        $('refresh').disabled || $('table').contains(document.activeElement)) return;
    load();
  }, 60000);
  load();
})();

(() => {
  'use strict';
  const el = id => document.getElementById('wi-' + id);
  const crm = document.body.dataset.work === 'relationships';
  const endpoint = crm ? '/api/relationships' : '/api/inbox';
  const tabs = crm ? ['Companies', 'People'] :
    ['All', 'Replies', 'Interviews', 'Follow-ups', 'Issues', 'Priority', 'Leads', 'Decisions'];
  const panel = el('detail'), body = el('body'), list = el('list'), search = el('q');
  const pageSize = 36;
  let rows = [], tab = tabs[0], offset = 0, generation = 0, loading = true, failed = false;
  const icons = {
    All: 'M3 13 7 4h10l4 9v7H3zM3 13h5l2 3h4l2-3h5',
    Replies: 'M9 5 3 11l6 6M3 11h10q8 0 8 9',
    Interviews: 'M4 5h16v15H4zM8 3v5m8-5v5M4 11h16m-9 4h2',
    'Follow-ups': 'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18M12 7v5l3 2',
    Issues: 'M12 3 2 20h20L12 3Zm0 6v5m0 2v.5',
    Priority: 'M13 2 4 14h7l-1 8 10-13h-8z',
    Leads: 'M9 15l6-6m-4-2 3-3a4.2 4.2 0 1 1 6 6l-3 3m-4 4-3 3a4.2 4.2 0 1 1-6-6l3-3',
    Decisions: 'M5 4h14v16H5zM9 9h6m-6 5h4',
    Companies: 'M3 20h18M6 20V4h12v16M10 9h4m-4 4h4',
    People: 'M4 20a8 6 0 0 1 16 0M12 3a4 4 0 1 1 0 8 4 4 0 1 1 0-8',
    arrow: 'm9 6 6 6-6 6',
  };
  function node(tag, text, className) {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (className) n.className = className;
    return n;
  }
  function icon(key) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    svg.setAttribute('viewBox','0 0 24 24');
    svg.setAttribute('aria-hidden','true');
    path.setAttribute('d', icons[key]);
    svg.append(path);
    return svg;
  }
  function button(label, action, className) {
    const b = node('button', label, className);
    b.type = 'button';
    b.addEventListener('click', () => action(b));
    return b;
  }
  function link(text, href) {
    const a = node('a', text);
    a.href = href;
    if (/^https?:\/\//i.test(href)) {
      a.target = '_blank';
      a.rel = 'noreferrer noopener';
    }
    return a;
  }
  function group(...children) {
    const g = node('div', undefined, 'wi-actions');
    g.append(...children);
    return g;
  }
  function dateLabel(value, full = false) {
    if (!value) return 'Date unknown';
    const day = /^\d{4}-\d\d-\d\d$/.test(value);
    const d = new Date(day ? value + 'T00:00:00' : value);
    if (Number.isNaN(d.valueOf())) return value;
    const format = {day:'numeric', month:'short'};
    if (full || d.getFullYear() !== new Date().getFullYear()) format.year = 'numeric';
    if (full && !day) Object.assign(format, {hour:'numeric', minute:'2-digit'});
    return d.toLocaleString('en-IN', format);
  }
  function meta(key, value) {
    const g = node('div', undefined, 'wi-meta');
    g.append(node('span', key), node('span', value));
    return g;
  }
  async function request(path, data, method) {
    const options = {cache:'no-store', method: method || (data ? 'POST' : 'GET'),
                     headers:{'X-RoleTrail':'local'}};
    if (data) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(data);
    }
    let res;
    try { res = await fetch(path, options); }
    catch { throw Error('No connection. Check your workspace and try again.'); }
    const result = await res.json().catch(() => null);
    if (!res.ok || !result) {
      throw Error(typeof result?.detail === 'string' ? result.detail : 'Could not load the workspace. Try refreshing.');
    }
    return result;
  }
  function buildTabs() {
    const refocus = el('tabs').contains(document.activeElement);
    const controls = tabs.map(name => {
      const b = button(name, () => {
        tab = name;
        offset = 0;
        render();
        for (const t of el('tabs').children) t.setAttribute('aria-pressed', String(t === b));
      });
      const total = name === 'All' ? rows.length : rows.filter(r => r.group === name).length;
      b.append(node('span', total));
      b.setAttribute('aria-pressed', String(tab === name));
      return b;
    });
    el('tabs').replaceChildren(...controls);
    const selected = controls[tabs.indexOf(tab)];
    if (refocus) selected.focus();
    const rail = el('tabs').getBoundingClientRect(), item = selected.getBoundingClientRect();
    if (item.left < rail.left || item.right > rail.right) {
      el('tabs').scrollLeft += item.left - rail.left - 12;
    }
  }
  function companyRows(companies) {
    const result = [];
    for (const c of companies) {
      result.push({group:'Companies', title:c.company, detail:c.people.length === 1 ? '1 contact' : c.people.length + ' contacts',
        source:c.applications, other:c.outreach, stamp:c.updated, company:c});
      for (const p of c.people) {
        result.push({group:'People', title:p.name, detail:[p.title,c.company].filter(Boolean).join(' · '),
          source:p.stage, other:p.due ? dateLabel(p.due) : '—', stamp:p.updated, person:p, company:c});
      }
    }
    return result;
  }
  async function refresh(message = '') {
    const seq = ++generation;
    el('refresh').disabled = loading = true;
    failed = false;
    list.setAttribute('aria-busy','true');
    el('message').textContent = 'Refreshing…';
    try {
      const data = await request(endpoint);
      if (seq !== generation) return;
      rows = crm ? companyRows(data.companies) : data.items;
      el('message').textContent = [message, data.warning].filter(Boolean).join(' ');
      buildTabs();
    } catch (error) {
      if (seq !== generation) return;
      rows = [];
      failed = true;
      el('message').textContent = [message, error.message].filter(Boolean).join(' ');
      el('tabs').replaceChildren();
    } finally {
      if (seq === generation) {
        el('refresh').disabled = loading = false;
        list.setAttribute('aria-busy','false');
        render();
      }
    }
  }
  function placeholder(title, subtitle, action) {
    const box = node('div',undefined,'wi-placeholder');
    box.append(icon(tab), node('h3',title), node('p',subtitle));
    if (action) box.append(action);
    list.replaceChildren(box);
  }
  function render() {
    if (loading) return;
    const term = search.value.trim().toLowerCase();
    const filtered = rows.filter(r => (tab === 'All' || r.group === tab) &&
      [r.title,r.detail,r.source,r.group,r.url].join(' ').toLowerCase().includes(term));
    const sort = el('sort').value;
    filtered.sort((a,b) => sort === 'name' ? a.title.localeCompare(b.title) :
      (sort === 'new' ? -1 : 1) * a.stamp.localeCompare(b.stamp));
    if (offset >= filtered.length) offset = 0;
    const total = filtered.length, end = Math.min(offset + pageSize, total);
    el('pages').hidden = total <= pageSize;
    el('prev').disabled = offset === 0;
    el('next').disabled = end === total;
    el('count').textContent = total ? (total > pageSize ? (offset+1) + '–' + end + ' of ' : '') +
      total + (total === 1 ? ' record' : ' records') : '';
    if (failed) return placeholder('Couldn’t load records','Check your connection to RoleTrail.',
      button('Try again', () => refresh()));
    if (!total && term) return placeholder('No matches','Try another search in this view.',
      button('Clear search', () => {search.value=''; render(); search.focus();}));
    if (!total && crm) return placeholder(tab === 'People' ? 'No contacts yet' : 'Start with a contact',
      'Save a recruiter, hiring manager or referral and schedule a follow-up.', button('Add contact', () => edit()));
    if (!total && tab !== 'All') return placeholder('No ' + tab.toLowerCase() + ' to show',
      tab === 'Follow-ups' ? 'Scheduled follow-ups appear on their due date.' : 'This view updates from your workspace records.');
    if (!total) return placeholder('Your inbox is clear','Add a public hiring post or review your connected sources.');
    const labels = tab === 'Companies' ? ['Company','Applications','Outreach','Updated'] :
      tab === 'People' ? ['Contact','Stage','Follow-up','Updated'] : ['Update','Category','Source','Date'];
    const head = node('div',undefined,'wi-row wi-labels');
    for (const label of labels) head.append(node('span',label));
    head.lastChild.style.textAlign = 'right';
    list.replaceChildren(head);
    for (const r of filtered.slice(offset,end)) {
      const row = button('', () => detail(r), 'wi-row');
      row.dataset.group = r.group;
      const primary = node('span',undefined,'wi-main-cell');
      const mark = node('span',undefined,'wi-monogram');
      mark.setAttribute('aria-hidden','true');
      if (crm) mark.textContent = r.title.split(/\s+/).slice(0,2).map(x => x[0]).join('').toUpperCase();
      else mark.append(icon(r.group));
      const copy = node('span',undefined,'wi-copy');
      copy.append(node('span',r.title,'wi-name'), node('span',r.detail,'wi-sub'));
      primary.append(mark,copy);
      const when = node('time',dateLabel(r.stamp));
      when.title = dateLabel(r.stamp,true);
      if (r.stamp) when.dateTime = r.stamp;
      row.append(primary,node('span',crm ? r.source : r.group),node('span',crm ? r.other : r.source),when,icon('arrow'));
      list.append(row);
    }
  }
  function showPanel(label) {
    body.replaceChildren();
    el('heading').textContent = label;
    el('alert').textContent = '';
    if (!panel.open) panel.showModal();
    panel.scrollTop = 0;
    el('close').focus();
  }
  async function action(b, work) {
    b.disabled = true;
    el('alert').textContent = '';
    try { await work(); }
    catch (e) {
      if (b.isConnected) {
        el('alert').textContent = e.message;
        el('alert').scrollIntoView({block:'nearest'});
      }
    } finally { b.disabled = false; }
  }
  function detail(r) {
    if (r.person) return person(r.person);
    if (r.company) return company(r.company);
    showPanel(r.group);
    body.append(node('h2', r.title), node('p',r.detail),meta('Source',r.source),
      meta(r.group === 'Follow-ups' ? 'Due' : r.source === 'Posting changes' ? 'Change detected' :
           r.group === 'Priority' || r.signal ? 'First seen' : 'Recorded',
           dateLabel(r.stamp,true)));
    const actions = group(link(r.signal ? 'Research leads' : 'Open record',r.href));
    if (r.url) actions.prepend(link('View original ↗',r.url));
    body.append(actions);
    if (r.signal) {
      body.append(node('p','Verify the employer’s posting before adding a role. Marking a lead reviewed removes it from this view and keeps it in Research.'));
      body.append(group(button('Mark reviewed', b => action(b, async () => {
        await request('/api/research/review/' + r.signal,{});
        panel.close();
        await refresh('Lead marked reviewed.');
      }), 'wi-primary')));
    }
  }
  function company(c) {
    showPanel('Company');
    body.append(node('h2',c.company),group(button('Add contact',() => edit(null,c.company)),link('Outreach','/outreach')));
    body.append(node('h3','People'));
    if (!c.people.length) body.append(node('p','No contacts recorded.'));
    for (const p of c.people) body.append(group(button(p.name, () => person(p)),node('span',p.stage)));
    body.append(node('h3','Applications and outreach'));
    if (!c.activity.length) body.append(node('p','No linked records.'));
    for (const item of c.activity) {
      const record = node('section',undefined,'wi-profile');
      record.append(link(item.label,item.href),meta(item.state,dateLabel(item.stamp,true)));
      body.append(record);
    }
  }
  function person(p) {
    showPanel('Contact');
    body.append(node('h2',p.name),node('p',[p.title,p.company].filter(Boolean).join(' · ')),
      meta('Stage',p.stage),meta('Next follow-up',p.due ? dateLabel(p.due,true) : 'None scheduled'));
    const actions = group(button('Update contact', () => edit(p),'wi-primary'),link('Outreach','/outreach'));
    if (p.profile) actions.append(link('LinkedIn ↗',p.profile));
    body.append(actions,node('h3','Contact history'));
    for (const h of p.history) {
      const block = node('section',undefined,'wi-profile');
      block.append(meta(h.stage,dateLabel(h.recorded,true)));
      if (h.due) block.append(node('small','Follow-up · ' + dateLabel(h.due,true)));
      if (h.note) block.append(node('p',h.note));
      body.append(block);
    }
    body.append(group(button('Remove contact', () => {
      showPanel('Remove contact?');
      body.append(node('p','This removes ' + p.name + ' and their contact history. Applications and outreach records stay in place.'),
        group(button('Remove permanently', b => action(b, async () => {
          await request(endpoint + '/' + p.id + '?version=' + p.version, null, 'DELETE');
          panel.close();
          await refresh('Contact removed.');
        }), 'wi-danger'),button('Cancel',() => person(p))));
    })));
  }
  function edit(p = null, employer = '') {
    showPanel(p ? 'Update contact' : 'Add contact');
    const form = el('contact').content.firstElementChild.cloneNode(true);
    body.append(form);
    const f = form.elements;
    f.company.value = employer;
    if (p) for (const name of ['name','company','title','profile','stage','due']) f.namedItem(name).value = p[name];
    f.stage.onchange = () => { f.due.disabled = f.stage.value === 'Closed'; };
    f.stage.onchange();
    form.querySelector('[data-cancel]').onclick = () => p ? person(p) : panel.close();
    form.onsubmit = e => {
      e.preventDefault();
      action(e.submitter || form.querySelector('button'), async () => {
        const data = Object.fromEntries(new FormData(form));
        if (p) data.version = p.version;
        await request(endpoint + (p ? '/' + p.id : ''), data);
        panel.close();
        tab = 'People';
        offset = 0;
        search.value = '';
        await refresh('Contact saved.');
      });
    };
    (p ? f.note : f.namedItem('name')).focus();
  }
  // Remove tracking parameters in the browser. The shared intake adapter still
  // checks every candidate against the exact allowed public post and job routes.
  function candidate(raw) {
    let url;
    try { url = new URL(raw); } catch { return ''; }
    if (url.protocol !== 'https:' || url.username || url.password || url.port ||
        !/(?:^|\.)(?:linkedin\.com|instagram\.com|x\.com|twitter\.com|t\.me|naukri\.com|indeed\.com|greenhouse\.io|lever\.co|ashbyhq\.com|myworkdayjobs\.com|amazon\.jobs)$/i.test(url.hostname)) return '';
    if (url.hostname === 't.me' && !/^\/(?:s\/)?[A-Za-z][\w]{4,31}\/\d+\/?$/.test(url.pathname)) return '';
    const path = raw.split(/[?#]/)[0];
    const keys = url.searchParams.getAll('jk');
    if (/(^|\.)indeed\.com$/i.test(url.hostname) && keys.length === 1 &&
        /^[A-F0-9]{16}$/i.test(keys[0])) return path + '?jk=' + keys[0];
    return path;
  }
  function posts() {
    showPanel('Add public posts');
    body.append(el('posts').content.cloneNode(true));
    const form = body.querySelector('form'), preview = el('preview');
    let revision = 0;
    form.oninput = () => { revision++; preview.replaceChildren(); el('alert').textContent=''; };
    form.onsubmit = e => {
      e.preventDefault();
      const key = ++revision;
      preview.replaceChildren();
      action(e.submitter || form.querySelector('button'),async () => {
        const urls = (form.elements.text.value.match(/https?:\/\/[^\s<>"']+/gi) || [])
          .map(raw => candidate(raw.replace(/[.,;)\]}]+$/, ''))).filter(Boolean);
        if (!urls.length) throw Error('Include a public job or post URL.');
        const data = await request('/api/intake/preview',{source:form.elements.source.value,value:urls.join('\n')});
        if (key !== revision) return;
        if (!data.items.length) throw Error('No supported links found. Use a direct public post or job URL.');
        preview.append(node('h3','Choose links to save'));
        if (data.more) preview.append(node('p','Only the first group is shown. Preview remaining links separately.'));
        data.items.forEach((item,i) => {
          const choice = node('label',undefined,'wi-choice'), box = node('input');
          box.type = 'checkbox';
          box.value = i;
          const copy = node('span',item.platform);
          copy.append(node('small',item.url));
          choice.append(box,copy);
          preview.append(choice);
        });
        preview.append(group(button('Save selected leads', b => action(b, async () => {
          const indices = [...preview.querySelectorAll('input:checked')].map(input => Number(input.value));
          if (!indices.length) throw Error('Choose one or more links to save.');
          const result = await request('/api/intake/save',{token:data.token,indices});
          panel.close();
          tab = 'Leads';
          offset = 0;
          search.value = '';
          await refresh(result.added + ' added · ' + result.skipped + ' already saved');
        }), 'wi-primary')));
        preview.querySelector('input').focus();
      });
    };
    form.elements.text.focus();
  }
  el('add').onclick = () => crm ? edit() : posts();
  el('close').onclick = () => panel.close();
  panel.addEventListener('close', () => { if (!panel.open) body.replaceChildren(); });
  el('refresh').onclick = () => refresh();
  el('prev').onclick = () => { offset -= pageSize; render(); list.querySelector('button')?.focus(); };
  el('next').onclick = () => { offset += pageSize; render(); list.querySelector('button')?.focus(); };
  search.oninput = el('sort').onchange = () => {offset=0;render();};
  list.onkeydown = e => {
    const row = e.target.closest('button.wi-row');
    if (!row || !['ArrowDown','ArrowUp'].includes(e.key)) return;
    const next = e.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling;
    if (next?.matches('button')) {e.preventDefault();next.focus();}
  };
  // Read only local workspace records. Polling here cannot start scans or send alerts.
  if (!crm) {
    let checking = false;
    const busy = () => document.hidden || loading || panel.open || !!document.querySelector('dialog[open]') ||
      list.contains(document.activeElement);
    async function check() {
      if (checking || busy()) return;
      const seq = generation;
      checking = true;
      try {
        const data = await request(endpoint);
        if (busy() || seq !== generation) return;
        el('message').textContent = data.warning || '';
        if (failed || JSON.stringify(data.items) !== JSON.stringify(rows)) {
          failed = false;
          rows = data.items;
          buildTabs();
          render();
        }
      } catch {
        if (seq === generation && !failed) el('message').textContent = 'Refresh failed. Showing the previous records.';
      } finally { checking = false; }
    }
    setInterval(check, 60000);
    document.addEventListener('visibilitychange', check);
  }
  refresh().then(() => {
    if (!crm || failed) return;
    const id = Number(new URLSearchParams(location.search).get('contact'));
    if (!id) return;
    const selected = rows.find(row => row.person?.id === id);
    if (selected) person(selected.person);
    else el('message').textContent = 'This contact is no longer available.';
  });
})();

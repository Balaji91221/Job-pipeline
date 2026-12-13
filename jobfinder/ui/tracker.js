// Keep the application and answer snapshots server-side. Only column choices stay in the browser.
(() => {
  const root = document.querySelector('main.tracker');
  const record = root.querySelector('#record');
  const notice = root.querySelector('#notice');
  const showError = (node, message) => {
    const alert = node.closest('dialog')?.querySelector('[role=alert]') || notice;
    alert.textContent = message;
    if (message) alert.scrollIntoView({block:'nearest'});
  };
  const cleanURL = () => {
    const url = new URL(location.href);
    for (const key of ['id', 'job_id', 'catalog_key']) url.searchParams.delete(key);
    url.hash = '';
    return url;
  };
  const post = async (path, data) => {
    const response = await fetch(path, {method:'POST', headers:{'X-RoleTrail':'tracker'}, body:data, cache:'no-store'});
    const result = await response.json().catch(() => null);
    if (!response.ok || !result) throw Error(typeof result?.detail === 'string' ? result.detail : 'Unable to save or load the record. Check your connection.');
    return result;
  };
  root.querySelector('#new-app').onclick = () => root.querySelector('#add-job').showModal();
  for (const close of root.querySelectorAll('[data-close]')) close.onclick = () => close.closest('dialog').close();
  for (const menu of root.querySelectorAll('.menu')) {
    document.addEventListener('click', event => {
      if (!menu.contains(event.target)) menu.open = false;
    });
    menu.onkeydown = event => {
      if (event.key === 'Escape') {
        menu.open = false;
        menu.querySelector('summary').focus();
      }
    };
    menu.onfocusout = event => {
      if (event.relatedTarget && !menu.contains(event.relatedTarget)) menu.open = false;
    };
  }
  if (record) {
    record.addEventListener('close', () => {
      const id = new URL(location.href).searchParams.get('id');
      history.replaceState(null, '', cleanURL());
      record.remove();
      const origin = [...root.querySelectorAll('.company')].find(link => new URL(link.href).searchParams.get('id') === id);
      (origin || root.querySelector('#new-app')).focus();
    });
    record.showModal();
  }
  const visibility = root.querySelectorAll('[data-column]');
  if (visibility.length) {
    let hidden = [];
    try { hidden = JSON.parse(localStorage.getItem('roletrail-hidden-application-columns')) || []; } catch {}
    for (const input of visibility) {
      const update = () => {
        for (const cell of root.querySelectorAll('[data-col="' + input.dataset.column + '"]')) cell.hidden = !input.checked;
      };
      input.checked = !Array.isArray(hidden) || !hidden.includes(input.dataset.column);
      update();
      input.onchange = () => {
        update();
        const names = [...visibility].filter(box => !box.checked).map(box => box.dataset.column);
        try { localStorage.setItem('roletrail-hidden-application-columns', JSON.stringify(names)); } catch {}
      };
    }
  }
  const source = root.querySelector('select[name=source]');
  if (source) {
    const file = source.form.elements.pdf;
    source.onchange = () => {
      file.disabled = file.closest('label').hidden = source.value !== 'upload';
      file.required = !file.disabled;
    };
    source.onchange();
  }
  const addPair = root.querySelector('[data-add-pair]');
  if (addPair) {
    const pairs = root.querySelector('[data-pairs]');
    const profile = root.querySelector('[data-profile]');
    const choices = root.querySelector('[data-profile-fields]');
    profile.onclick = async () => {
      if (!choices.hidden) {
        choices.replaceChildren();
        choices.hidden = true;
        profile.textContent = 'Choose from profile';
        return;
      }
      showError(profile, '');
      profile.disabled = true;
      try {
        const response = await fetch('/api/autofill/profile', {cache:'no-store'});
        if (!response.ok) throw Error();
        const {values} = await response.json();
        const labels = {first:'First name', last:'Last name', full:'Full name', email:'Email',
          phone:'Phone', linkedin:'LinkedIn', github:'GitHub', portfolio:'Portfolio', city:'City'};
        const hint = document.createElement('p');
        hint.className = 'meta';
        hint.textContent = 'Select only the fields you actually submitted. Check the current values before saving.';
        choices.append(hint);
        for (const [key, label] of Object.entries(labels)) {
          if (!values[key]) continue;
          const option = document.createElement('button');
          option.type = 'button';
          option.className = 'secondary';
          option.textContent = label;
          option.onclick = () => {
            if (addPair.disabled) {
              showError(profile, 'Save up to 40 fields per application.');
              return;
            }
            addPair.click();
            const pair = pairs.lastElementChild;
            pair.querySelector('input').value = label;
            pair.querySelector('textarea').value = values[key];
            pair.querySelector('textarea').focus();
          };
          choices.append(option);
        }
        if (choices.childElementCount === 1) hint.textContent = 'No contact fields saved in Autofill yet.';
        choices.hidden = false;
        profile.textContent = 'Hide profile choices';
      } catch {
        showError(profile, 'Could not load contact details. Add a field manually or reopen the workspace.');
      } finally { profile.disabled = false; }
    };
    addPair.onclick = () => {
      const pair = document.createElement('div');
      pair.className = 'pair';
      pair.innerHTML = '<label>Question<input type="text" maxlength="300" autocomplete="off"></label>' +
          '<label>Answer<textarea rows="2" maxlength="12000" autocomplete="off"></textarea></label>' +
          '<button type="button" class="quiet" aria-label="Remove field">×</button>';
      const remove = pair.querySelector('button');
      remove.onclick = () => {
        pair.remove();
        addPair.disabled = false;
        addPair.focus();
      };
      pairs.append(pair);
      addPair.disabled = pairs.childElementCount >= 40;
      pair.querySelector('input').focus();
    };
  }
  const reveal = root.querySelector('[data-reveal]');
  if (reveal) {
    const values = root.querySelector('#answer-values');
    reveal.onclick = async () => {
      showError(reveal, '');
      const opening = values.hidden;
      values.replaceChildren();
      if (opening) {
        reveal.disabled = true;
        try {
          const result = await post(reveal.dataset.reveal);
          for (const [question, answer] of result.answers) {
            for (const [tag, text] of [['dt',question], ['dd',answer]]) {
              const item = document.createElement(tag);
              item.textContent = text;
              values.append(item);
            }
          }
        } catch (error) { showError(reveal, error.message); return; }
        finally { reveal.disabled = false; }
      }
      values.hidden = !opening;
      reveal.setAttribute('aria-expanded', String(opening));
      reveal.textContent = opening ? 'Hide answers' : 'Show answers';
    };
  }
  const board = root.querySelector('.board');
  if (board) {
    const handles = root.querySelectorAll('[data-scroll]');
    const refreshScroll = () => {
      handles[0].disabled = board.scrollLeft < 1;
      handles[1].disabled = board.scrollLeft + board.clientWidth >= board.scrollWidth - 1;
    };
    for (const button of handles) {
      button.onclick = () => {
        const step = board.children[1].offsetLeft - board.children[0].offsetLeft;
        board.scrollBy({left: Number(button.dataset.scroll) * step});
      };
    }
    board.addEventListener('scroll', refreshScroll, {passive:true});
    window.addEventListener('resize', refreshScroll);
    refreshScroll();
    const modal = root.querySelector('#move');
    const form = modal.querySelector('form');
    const destination = form.elements.value;
    destination.onchange = () => {
      form.querySelector('[data-closing]').hidden = !['rejected','withdrawn','offer','ghosted'].includes(destination.value);
    };
    const propose = (card, target) => {
      const stage = card.closest('.lane').dataset.lane;
      if (target === stage) return;
      if (stage === 'prepared') {
        location.assign(card.querySelector('.job').href);
        return;
      }
      if (target === 'prepared') {
        showError(board, 'An application with a recorded submission cannot return to Prepared.');
        return;
      }
      showError(board, '');
      showError(form, '');
      form.dataset.path = '/api/tracker/' + card.dataset.app + '/action';
      form.elements.expected.value = stage;
      modal.querySelector('#moving').textContent = card.querySelector('.job').textContent + ' · ' +
        card.querySelector('.company').lastChild.textContent;
      for (const option of destination.options) option.disabled = option.value === stage;
      destination.value = target || [...destination.options].find(o => !o.disabled).value;
      destination.onchange();
      modal.showModal();
      destination.focus();
    };
    for (const button of board.querySelectorAll('[data-move]')) {
      button.onclick = () => propose(button.closest('.application'));
    }
    let dragged = null;
    const clean = () => {
      dragged = null;
      board.querySelectorAll('.dropping').forEach(node => node.classList.remove('dropping'));
    };
    board.ondragstart = event => {
      dragged = event.target.closest('.application');
      if (!dragged) return;
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', dragged.dataset.app);
    };
    board.ondragend = clean;
    for (const lane of board.querySelectorAll('.lane')) {
      lane.ondragover = event => {
        if (!dragged) return;
        event.preventDefault();
        lane.classList.add('dropping');
        event.dataTransfer.dropEffect = 'move';
      };
      lane.ondragleave = event => {
        if (!lane.contains(event.relatedTarget)) lane.classList.remove('dropping');
      };
      lane.ondrop = event => {
        event.preventDefault();
        if (dragged) propose(dragged, lane.dataset.lane);
        clean();
      };
    }
  }
  root.addEventListener('submit', async event => {
    const form = event.target;
    if (!form.dataset.path) return;
    event.preventDefault();
    const button = form.querySelector('button[type=submit]');
    if (button.disabled) return;
    showError(form, '');
    const data = new FormData(form);
    if (form.hasAttribute('data-delete')) {
      if (!confirm('Remove the saved answers? The submission, receipt and résumé will stay on record.')) return;
      data.set('confirm','remove');
    }
    const pairs = [...form.querySelectorAll('.pair')].map(pair =>
      [pair.querySelector('input').value, pair.querySelector('textarea').value]);
    if (pairs.length || data.has('consent') || form.classList.contains('answers-only')) {
      form.querySelector('.answer-entry').open = true;
      if (!pairs.length || pairs.some(pair => pair.some(value => !value.trim()))) {
        showError(form, 'Enter a question and answer for each field or remove unused fields.');
        return;
      }
      if (!data.has('consent')) {
        showError(form, 'Review the fields and check the box to save these answers.');
        return;
      }
      data.set('answers', JSON.stringify(pairs));
    }
    if (data.has('pdf') && !data.get('pdf').size) data.delete('pdf');
    for (const field of form.querySelectorAll('[type=datetime-local]')) {
      if (field.value) data.set(field.name, new Date(field.value).toISOString());
    }
    button.disabled = true;
    const previous = button.textContent;
    button.textContent = 'Saving…';
    try {
      const result = await post(form.dataset.path, data);
      const url = cleanURL();
      if (!form.hasAttribute('data-board')) {
        url.searchParams.set('id',result.id);
        url.hash = 'record';
      }
      history.replaceState(null, '', url);
      location.reload();
    } catch (error) {
      showError(form, error.message);
      button.disabled = false;
      button.textContent = previous;
    }
  });
})();

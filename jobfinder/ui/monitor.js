(() => {
  const updates = document.getElementById('updates');
  const enabled = updates.querySelector('input');
  const notice = document.getElementById('notice');
  const snapshot = document.getElementById('snapshot');
  updates.hidden = false;

  // Keep keyboard focus on job links, even when a new listing arrives.
  const paused = () => document.hidden || !enabled.checked || snapshot.contains(document.activeElement);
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

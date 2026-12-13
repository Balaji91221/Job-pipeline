(() => {
  const root = document.documentElement;
  const system = window.matchMedia?.('(prefers-color-scheme: dark)');
  const key = 'roletrail-theme';
  function apply(value) {
    const mode = value === 'light' || value === 'dark' ? value : 'system';
    const dark = mode === 'system' ? !!system?.matches : mode === 'dark';
    root.dataset.appearance = mode;
    root.dataset.theme = dark ? 'dark' : 'light';
    document.querySelectorAll?.('.rt-themes [data-mode]').forEach(button => {
      button.setAttribute('aria-pressed', String(mode === button.dataset.mode));
    });
    const toggle = document.getElementById?.('theme-toggle');
    toggle?.setAttribute('aria-pressed', String(dark));
    toggle?.setAttribute('aria-label', dark ? 'Switch to light theme' : 'Switch to dark theme');
    const bar = document.querySelector?.('meta[name="theme-color"]');
    if (bar) bar.content = dark ? '#17181b' : '#ffffff';
  }
  try { apply(localStorage.getItem(key)); } catch { apply('system'); }
  document.addEventListener?.('DOMContentLoaded', () => apply(root.dataset.appearance));
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) apply(event.newValue);
  });
  system?.addEventListener?.('change', () => apply(root.dataset.appearance));
  document.addEventListener?.('click', event => {
    const button = event.target.closest?.('.rt-themes [data-mode], #theme-toggle');
    if (!button) return;
    const mode = button.dataset.mode || (root.dataset.theme === 'dark' ? 'light' : 'dark');
    apply(mode);
    try { localStorage.setItem(key, mode); } catch { /* Session-only fallback. */ }
  }, true);
})();

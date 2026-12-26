const layout = document.querySelector('#layout');
if (layout) {
  try {
    const key = 'contactly.view';
    const explicit = new URL(location.href).searchParams.has('view');
    const preferred = localStorage.getItem(key);
    if (
      !explicit &&
      ['flat', 'hierarchical'].includes(preferred) &&
      preferred !== layout.dataset.view
    )
      location.replace('/?view=' + preferred);
    layout.querySelectorAll('[data-mode]').forEach((el) =>
      el.addEventListener('click', () => {
        if (el.dataset.mode) localStorage.setItem(key, el.dataset.mode);
        else localStorage.removeItem(key);
      }),
    );
  } catch {
    /* Server-rendered view remains available. */
  }
}
const kind = document.querySelector('[name=contact_type]');
if (kind) {
  function showFields() {
    const service = kind.value === '2';
    document.querySelectorAll('[data-person]').forEach((label) => {
      label.hidden = service;
      label.querySelector('input').disabled = service;
    });
    document.querySelector('#title-label').textContent = service
      ? 'عنوان سرویس'
      : 'سمت';
  }
  kind.addEventListener('change', showFields);
  showFields();
}
document.querySelectorAll('[data-confirm]').forEach((form) =>
  form.addEventListener('submit', (e) => {
    if (!confirm(form.dataset.confirm)) e.preventDefault();
  }),
);

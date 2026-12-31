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
      const control = label.querySelector('input, select');
      if (control) control.disabled = service;
    });
    const title = document.querySelector('#title-label');
    if (title) {
      title.textContent = service ? 'عنوان سرویس' : 'سمت (اختیاری)';
      document.querySelector('[name=title]').required = service;
    }
    document.querySelectorAll('[data-service]').forEach((el) => {
      el.hidden = !service;
    });
  }
  kind.addEventListener('change', showFields);
  showFields();
}
document.querySelectorAll('[data-confirm]').forEach((form) =>
  form.addEventListener('submit', (e) => {
    if (!confirm(form.dataset.confirm)) e.preventDefault();
  }),
);

const submitImport = document.querySelector('#import-submit');
if (submitImport) {
  const form = submitImport.form;
  function updateSelection() {
    const count = form.querySelectorAll('[name=include]:checked').length;
    submitImport.disabled = count === 0;
    submitImport.textContent = 'ثبت ' + count.toLocaleString('fa-IR') + ' مخاطب';
  }
  form.addEventListener('change', updateSelection);
  updateSelection();
}

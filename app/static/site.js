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

const mappingForm = document.querySelector('#column-mapping');
if (mappingForm) {
  const controls = [...mappingForm.querySelectorAll('[data-field]')];
  const samples = [...mappingForm.querySelectorAll('[data-sample]')].map((row) => ({
    values: JSON.parse(row.dataset.sample),
    number: row.querySelector('th').textContent,
    cells: row.querySelectorAll('[data-output]'),
  }));
  const digits = '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩';

  function sampleValue(field, raw) {
    if (raw === null) return ['نوع دادهٔ نامعتبر', 'مقدار باید متن یا عدد صحیح باشد.'];
    const value = raw.normalize('NFC').trim().replace(/\s+/g, ' ')
      .replace(/[۰-۹٠-٩]/g, (digit) => String(digits.indexOf(digit) % 10))
      .replace(/ي/g, 'ی').replace(/ك/g, 'ک');
    if (value.startsWith('=') || value.includes('\0')) {
      return [value, 'فرمول یا نویسهٔ نامعتبر است.'];
    }
    if (field === 'extension') {
      const phone = value.replace(/[\s().-]/g, '');
      if (!/^[0-9]{1,30}$/.test(phone)) return [value, 'شماره داخلی معتبر نیست.'];
      return [phone.replace(/[0-9]/g, (digit) => digits[Number(digit)]), ''];
    }
    if (field !== 'title' && !value.replace(/[\p{Mn}ـ\u200c\u200d ]/gu, '')) {
      return [value, 'مقدار الزامی است.'];
    }
    const max = field === 'title' || field === 'service_name' ? 150 : 100;
    return [value, [...value].length > max ? 'متن بیش از حد طولانی است.' : ''];
  }

  function updateMapping() {
    let valid = true;
    controls.forEach((control, index) => {
      const column = control.value;
      const field = control.dataset.field;
      let problem = '';
      if (!column && control.required) {
        problem = 'یک ستون انتخاب کنید.';
      } else if (column && controls.some((other) => other !== control && other.value === column)) {
        problem = 'این ستون برای فیلد دیگری هم انتخاب شده است.';
      }
      const conflict = Boolean(problem);
      for (const row of samples) {
        const cell = row.cells[index];
        const [text, error] = column ? sampleValue(field, row.values[column]) : ['', ''];
        cell.textContent = text || '—';
        cell.classList.toggle('table-danger', conflict || Boolean(error));
        if (error && !problem) problem = 'ردیف ' + row.number + '، ' + error;
      }
      control.setCustomValidity(problem);
      control.classList.toggle('is-invalid', Boolean(problem));
      control.setAttribute('aria-invalid', String(Boolean(problem)));
      document.getElementById('error-' + field).textContent = problem;
      if (problem) valid = false;
    });
    document.querySelector('#mapping-next').disabled = !valid;
  }

  mappingForm.addEventListener('change', () => {
    mappingForm.querySelector('.import-errors')?.remove();
    updateMapping();
  });
  updateMapping();
  document.querySelector('#mapped-preview').hidden = false;
  document.querySelector('#original-sample').open = false;
}

// Sayfalar JavaScript olmadan da çalışır; buradakiler yalnızca kolaylık sağlar.
document.addEventListener('change', function (event) {
  // LO→PO matrisi: seçilen ağırlığın rengi hemen güncellensin
  if (event.target.matches('.matrix select')) event.target.className = 'w' + event.target.value;
});

(function () {
  // Not tablosu: değişen hücreleri işaretle, kaydetmeden çıkarken uyar
  var form = document.querySelector('[data-unsaved]');
  if (!form) return;
  var status = form.querySelector('[data-unsaved-count]');
  var idle = status.textContent;
  var saving = false;
  function changedFields() {
    return Array.prototype.filter.call(form.elements, function (field) {
      if (field.tagName === 'SELECT') {
        return !field.options[field.selectedIndex].defaultSelected;
      }
      return field.type === 'text' && field.value !== field.defaultValue;
    });
  }
  function update() {
    form.querySelectorAll('.changed').forEach(function (field) { field.classList.remove('changed'); });
    var changed = changedFields();
    changed.forEach(function (field) { if (field.type === 'text') field.classList.add('changed'); });
    status.textContent = changed.length ? changed.length + ' değişiklik kaydedilmedi' : idle;
  }
  form.addEventListener('input', update);
  form.addEventListener('submit', function () { saving = true; });
  window.addEventListener('beforeunload', function (event) {
    if (!saving && changedFields().length) event.preventDefault();
  });
  // Enter bir alttaki öğrencinin aynı sütununa geçer (Excel alışkanlığı)
  form.addEventListener('keydown', function (event) {
    if (event.key !== 'Enter' || event.target.type !== 'text') return;
    event.preventDefault();
    var cell = event.target.closest('td');
    var next = cell.parentElement.nextElementSibling;
    if (next) next.cells[cell.cellIndex].querySelector('input').select();
  });
})();

document.querySelectorAll('[data-print]').forEach(function (button) {
  button.addEventListener('click', function () { window.print(); });
});

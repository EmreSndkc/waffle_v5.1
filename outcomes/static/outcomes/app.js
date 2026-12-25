// Sayfalar JavaScript olmadan da çalışır; buradakiler yalnızca kolaylık sağlar.
document.addEventListener('change', function (event) {
  // LO→PO matrisi: seçilen ağırlığın rengi hemen güncellensin
  if (event.target.matches('.matrix select')) event.target.className = 'w' + event.target.value;
});

(function () {
  // Not tablosu: değişen hücreleri işaretle, kaydetmeden çıkarken uyar
  var form = document.querySelector('[data-unsaved]');
  if (!form) return;
  var status = form.querySelector('[data-unsaved-count]'); // syllabus önizlemesinde yok
  var idle = status && status.textContent;
  var saving = false;
  function changedFields() {
    return Array.prototype.filter.call(form.elements, function (field) {
      if (field.tagName === 'SELECT') {
        return !field.options[field.selectedIndex].defaultSelected;
      }
      return (field.type === 'text' || field.type === 'textarea') && field.value !== field.defaultValue;
    });
  }
  function update() {
    form.querySelectorAll('.changed').forEach(function (field) { field.classList.remove('changed'); });
    var changed = changedFields();
    changed.forEach(function (field) { if (field.type === 'text') field.classList.add('changed'); });
    if (status) status.textContent = changed.length ? changed.length + ' değişiklik kaydedilmedi' : idle;
  }
  form.addEventListener('input', update);
  form.addEventListener('submit', function () { saving = true; });
  window.addEventListener('beforeunload', function (event) {
    if (!saving && changedFields().length) event.preventDefault();
  });
  // Enter bir alttaki öğrencinin aynı sütununa geçer (Excel alışkanlığı)
  form.addEventListener('keydown', function (event) {
    if (event.key !== 'Enter' || event.target.tagName !== 'INPUT') return;
    event.preventDefault(); // Enter yanlışlıkla formu göndermesin
    var cell = event.target.closest('td');
    if (!cell) return;
    var next = cell.parentElement.nextElementSibling;
    while (next && next.hidden) next = next.nextElementSibling;
    if (next) next.cells[cell.cellIndex].querySelector('input[type=text]').select();
  });
})();

document.querySelectorAll('[data-print]').forEach(function (button) {
  button.addEventListener('click', function () { window.print(); });
});

// Uzun tabloda ada veya numaraya göre süz. Gizlenen satırlar formda kalır ve yine kaydedilir.
document.querySelectorAll('[data-filter]').forEach(function (box) {
  var rows = document.querySelectorAll(box.dataset.filter);
  box.addEventListener('input', function () {
    var wanted = box.value.trim().toLocaleLowerCase('tr');
    rows.forEach(function (row) {
      row.hidden = !row.cells[0].textContent.toLocaleLowerCase('tr').includes(wanted);
    });
  });
});

// Akış haritası: üstüne gelinen satırın beslendiği ve beslediği çizgiler öne çıksın
document.querySelectorAll('[data-flow]').forEach(function (map) {
  var links = Array.prototype.slice.call(map.querySelectorAll('[data-from]'));
  function follow(start, near, far, found) {
    links.forEach(function (link) {
      if (link.dataset[near] !== start || found.has(link)) return;
      found.add(link);
      follow(link.dataset[far], near, far, found);
    });
    return found;
  }
  function show(event) {
    var node = event.target.closest('[data-node]');
    if (!node) return clear();
    var found = follow(node.dataset.node, 'to', 'from', new Set());
    follow(node.dataset.node, 'from', 'to', found);
    var names = new Set([node.dataset.node]);
    found.forEach(function (link) { names.add(link.dataset.from); names.add(link.dataset.to); });
    map.classList.add('active');
    links.forEach(function (link) { link.classList.toggle('on', found.has(link)); });
    map.querySelectorAll('[data-node]').forEach(function (other) {
      other.classList.toggle('on', names.has(other.dataset.node));
    });
  }
  function clear() { map.classList.remove('active'); }
  map.addEventListener('mouseover', show);
  map.addEventListener('focusin', show);
  map.addEventListener('mouseleave', clear);
  map.addEventListener('focusout', clear);
});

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
  var tab = document.querySelector('.tabs a[aria-current]');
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
    if (tab) {
      tab.classList.toggle('unsaved', changed.length > 0);
      tab.title = changed.length ? 'Kaydedilmemiş değişiklik var' : '';
    }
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

// Başarı mesajı bildirim olarak çıkar, 8 saniye sonra kapanır. Hatalar sayfada kalır.
document.querySelectorAll('main > .alert-success').forEach(function (message) {
  message.classList.add('toast');
  var close = document.createElement('button');
  close.type = 'button';
  close.textContent = 'Kapat';
  message.append(close);
  document.body.append(message);
  function hide() { message.remove(); }
  close.addEventListener('click', hide);
  var timer = setTimeout(hide, 8000);
  message.addEventListener('mouseenter', function () { clearTimeout(timer); });
  message.addEventListener('focusin', function () { clearTimeout(timer); });
});

// Eşik simülatörü: puanlar değişmez, yalnızca çentik kayar ve altta kalanlar kırmızıya döner
(function () {
  var box = document.querySelector('[data-simulator]');
  if (!box) return;
  var base = Number(box.dataset.simulator);
  var slider = box.querySelector('input');
  var rows = Array.prototype.filter.call(document.querySelectorAll('[data-score]'), function (row) {
    return row.dataset.score !== '';
  });
  if (!rows.length) return;
  function show() {
    var limit = Number(slider.value);
    var low = [];
    rows.forEach(function (row) {
      var below = Number(row.dataset.score) < limit;
      row.classList.toggle('low', below);
      if (below && row.dataset.po) low.push(row.dataset.po);
    });
    document.querySelectorAll('.track .limit').forEach(function (mark) { mark.style.left = limit + '%'; });
    document.querySelectorAll('.flow-map .limit').forEach(function (mark) { mark.setAttribute('x', 2.36 * limit - 1); });
    document.querySelectorAll('[data-threshold]').forEach(function (label) { label.textContent = limit; });
    box.querySelector('output').textContent = limit;
    box.querySelector('p').textContent = limit === base
      ? 'Bölümün eşiği ' + base + '. Kaydırıp başka bir eşiği deneyin.'
      : low.length
        ? 'Eşik ' + limit + ' olsaydı ' + low.length + ' çıktı altında kalırdı: ' + low.join(', ') + '.'
        : 'Eşik ' + limit + ' olsaydı altında kalan çıktı olmazdı.';
  }
  box.hidden = false;
  slider.addEventListener('input', show);
  // Rapor her zaman bölümün gerçek eşiğiyle yazdırılır
  window.addEventListener('beforeprint', function () { slider.value = base; show(); });
  slider.value = base; // geri tuşu eski konumu getirmesin
  show();
})();

// Bölüm özeti: PO başlığına tıklanınca o çıktıyı besleyen dersler öne çıkar, yeniden tıklanınca eski hâline döner
document.querySelectorAll('[data-focus]').forEach(function (table) {
  var status = document.querySelector('[data-focus-status]');
  var heads = Array.prototype.slice.call(table.tHead.rows[0].cells, 1);
  var rows = Array.prototype.slice.call(table.tBodies[0].rows);
  var buttons = heads.map(function (head) {
    var button = document.createElement('button');
    button.type = 'button';
    button.textContent = head.textContent;
    button.setAttribute('aria-pressed', 'false');
    head.replaceChildren(button);
    button.addEventListener('click', function () { focus(button, head); });
    return button;
  });
  function focus(button, head) {
    var on = button.getAttribute('aria-pressed') !== 'true';
    buttons.forEach(function (other) { other.setAttribute('aria-pressed', String(on && other === button)); });
    table.classList.toggle('focused', on);
    var names = [];
    rows.forEach(function (row) {
      var cell = row.cells[head.cellIndex];
      var feeds = on && cell && cell.classList.contains('pocket');
      row.classList.toggle('feeds', Boolean(feeds));
      Array.prototype.forEach.call(row.cells, function (other) { other.classList.toggle('in-focus', Boolean(feeds) && other === cell); });
      if (feeds) names.push(row.cells[0].querySelector('strong').textContent);
    });
    status.hidden = !on;
    status.textContent = names.length
      ? button.textContent + ' çıktısını besleyen dersler: ' + names.join(', ') + '.'
      : button.textContent + ' çıktısını besleyen ders yok.';
  }
});

// Waffle gözlerinin açıklaması: tarayıcının geç açılan title kutusu yerine hemen görünen bir kutu
(function () {
  var tip = document.createElement('div');
  var target = null;
  tip.className = 'tip';
  tip.setAttribute('aria-hidden', 'true');
  function hide() {
    if (!target) return;
    target.title = target.dataset.title;
    target = null;
    tip.remove();
  }
  document.addEventListener('mouseover', function (event) {
    var next = event.target.closest('.waffle-grid [title], .strip [title], .track [title]');
    if (next === target || (target && target.contains(event.target))) return;
    hide();
    if (!next) return;
    target = next;
    target.dataset.title = tip.textContent = target.title;
    target.removeAttribute('title');
    document.body.append(tip);
    var place = target.getBoundingClientRect();
    var top = place.top - tip.offsetHeight - 8;
    tip.style.top = (top < 8 ? place.bottom + 8 : top) + 'px';
    tip.style.left = Math.max(8, Math.min(place.left + place.width / 2 - tip.offsetWidth / 2, window.innerWidth - tip.offsetWidth - 8)) + 'px';
  });
  window.addEventListener('scroll', hide, true);
})();

// Enhance the server-rendered ledger. Sorting and filtering remain server-owned.
for (const region of document.querySelectorAll('[data-ledger-table]')) {
  const tbody = region.querySelector('tbody');
  const table = tbody.closest('table');
  const nav = region.querySelector('.cds-pagination');
  const batch = region.querySelector('[data-batch]');
  const pageSize = 25;
  let page = 0;
  let rows = [];
  const selected = new Set();

  function checkbox(label) {
    const element = document.createElement('input');
    element.type = 'checkbox';
    element.setAttribute('aria-label', label);
    return element;
  }

  const selectPage = checkbox('Select transactions on this page');
  const heading = document.createElement('th');
  heading.scope = 'col';
  heading.textContent = 'Select';
  const selectPageLabel = document.createElement('label');
  selectPageLabel.className = 'cds-density';
  selectPageLabel.append(selectPage, ' Select page');
  region.querySelector('[data-select-page]').append(selectPageLabel);
  table.tHead.rows[0].prepend(heading);

  function update() {
    const pages = Math.max(1, Math.ceil(rows.length / pageSize));
    const visible = rows.slice(page * pageSize, (page + 1) * pageSize);
    for (const row of rows) row.hidden = !visible.includes(row);
    if (tbody.id === 'expenseTableBody') {
      for (const row of visible) {
        const link = row.querySelector('a[data-edit-transaction]');
        if (!link) continue;
        const editUrl = new URL(link.href);
        if (page) editUrl.searchParams.set('page', page + 1);
        else editUrl.searchParams.delete('page');
        link.href = editUrl.href;
      }
    }
    const count = visible.filter(row => selected.has(row)).length;
    selectPage.disabled = !rows.length;
    selectPageLabel.hidden = !rows.length;
    selectPage.checked = count > 0 && count === visible.length;
    selectPage.indeterminate = count > 0 && count < visible.length;
    batch.hidden = !selected.size;
    batch.querySelector('[data-selected-count]').textContent = selected.size + ' selected';
    nav.hidden = pages <= 1;
    nav.querySelector('[data-prev]').disabled = page === 0;
    nav.querySelector('[data-next]').disabled = page + 1 >= pages;
    nav.querySelector('[data-page]').textContent = 'Page ' + (page + 1) + ' of ' + pages;
  }

  function loadRows() {
    selected.clear();
    page = 0;
    rows = Array.from(tbody.querySelectorAll('tr[id]'));
    for (const row of rows) {
      const input = checkbox('Select ' + row.cells[1].textContent.trim());
      const cell = document.createElement('td');
      cell.dataset.label = 'Select';
      cell.append(input);
      row.prepend(cell);
      input.addEventListener('change', () => {
        if (input.checked) selected.add(row);
        else selected.delete(row);
        update();
      });
    }
    const empty = tbody.querySelector('td[colspan]');
    if (empty) empty.colSpan = table.tHead.rows[0].cells.length;
    update();
  }

  selectPage.addEventListener('change', () => {
    for (const row of rows.filter(row => !row.hidden)) {
      row.cells[0].firstElementChild.checked = selectPage.checked;
      if (selectPage.checked) selected.add(row);
      else selected.delete(row);
    }
    update();
  });
  batch.querySelector('[data-clear]').onclick = () => {
    for (const row of selected) row.cells[0].firstElementChild.checked = false;
    selected.clear();
    update();
  };
  batch.querySelector('[data-export]').onclick = () => {
    function csvRow(row) {
      return Array.from(row.cells).slice(1, -1).map(cell => {
        let value = cell.innerText.trim() || cell.textContent.trim();
        if (/^[=+@-]/.test(value)) value = "'" + value;
        return '"' + value.replace(/"/g, '""') + '"';
      }).join(',');
    }
    const records = [table.tHead.rows[0], ...rows.filter(row => selected.has(row))];
    const file = new Blob([records.map(csvRow).join('\r\n')], {type: 'text/csv;charset=utf-8'});
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = 'selected-transactions.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  nav.querySelector('[data-prev]').onclick = () => { page--; update(); };
  nav.querySelector('[data-next]').onclick = () => { page++; update(); };
  new MutationObserver(loadRows).observe(tbody, {childList: true});
  loadRows();
  if (tbody.id === 'expenseTableBody') {
    const index = rows.findIndex(row => '#' + row.id === location.hash);
    const requested = Number(new URL(location.href).searchParams.get('page'));
    if (index >= 0) {
      page = Math.floor(index / pageSize);
    } else if (Number.isInteger(requested) && requested > 0) {
      page = Math.min(requested - 1, Math.max(0, Math.ceil(rows.length / pageSize) - 1));
    }
    update();
    if (index >= 0) rows[index].scrollIntoView({block: 'center'});
  }
}

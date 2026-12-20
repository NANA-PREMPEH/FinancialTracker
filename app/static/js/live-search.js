// Debounced live search for the expenses/transactions page
(function() {
  var debounceTimer;
  var latestRequest = 0;

  function renderFilters() {
    const chips = document.getElementById('filterChips');
    const form = document.getElementById('filterForm');
    if (!chips || !form) return;
    chips.replaceChildren();
    for (const field of form.querySelectorAll('input:not([type=hidden]),select')) {
      if (!field.value || !field.labels.length) continue;
      const value = field.selectedOptions ? field.selectedOptions[0].textContent : field.value;
      const label = field.labels[0].textContent + ': ' + value;
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'cds-tag cds-tag-blue';
      chip.textContent = label + ' \u00d7';
      chip.setAttribute('aria-label', 'Remove filter ' + label);
      chip.onclick = () => {
        field.value = '';
        field.focus();
        liveSearch();
      };
      chips.append(chip);
    }
  }
  renderFilters();

  function liveSearch() {
    renderFilters();
    var request = ++latestRequest;
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(function() {
      var form = document.getElementById('filterForm');
      if (!form) return;

      var params = new URLSearchParams(new FormData(form));
      params.set('ajax', '1');

      var tbody = document.getElementById('expenseTableBody');
      var countEl = document.getElementById('resultCount');
      var totalEl = document.getElementById('filteredTotal');
      const loading = document.getElementById("transactionLoading");
      if (loading) loading.hidden = false;
      if (tbody) {
        tbody.setAttribute('aria-busy', 'true');
      }

      fetch(form.action + '?' + params.toString())
        .then(function(r) { return r.json(); })
        .then(function(data) {
          if (request !== latestRequest) return;
          params.delete('ajax');
          for (const [key, value] of Array.from(params)) {
            if (!value) params.delete(key);
          }
          const listUrl = new URL(form.action);
          listUrl.search = params.toString();
          history.replaceState(history.state, '', listUrl);
          for (const link of document.querySelectorAll('[data-ledger-table] thead a[href]')) {
            const previous = new URL(link.href);
            const sorted = new URL(listUrl);
            sorted.searchParams.set('sort', previous.searchParams.get('sort'));
            sorted.searchParams.set('order', previous.searchParams.get('order'));
            link.href = sorted.href;
          }
          if (tbody && data.html !== undefined) {
            tbody.innerHTML = data.html.trim();
            if (!tbody.rows.length) {
              const cell = tbody.insertRow().insertCell();
              cell.colSpan = tbody.closest('table').tHead.rows[0].cells.length;
              cell.append(document.getElementById('emptyTransactions').content.cloneNode(true));
            }
          }
          if (countEl && data.count !== undefined) {
            countEl.textContent = data.count + ' transaction(s)';
          }
          if (totalEl && data.total_display !== undefined) {
            totalEl.textContent = data.total_display;
          }
          if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons();
          }
        })
        .catch(function(err) {
          if (request !== latestRequest) return;
          console.error('Live search error:', err);
        })
        .finally(function() {
          if (request !== latestRequest) return;
          if (loading) loading.hidden = true;
          if (tbody) tbody.removeAttribute('aria-busy');
        });
    }, 300);
  }

  // Expose globally
  window.liveSearch = liveSearch;
})();

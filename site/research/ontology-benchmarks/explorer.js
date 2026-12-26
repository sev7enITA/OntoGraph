/* SPDX-FileCopyrightText: 2026 OnToGraPh contributors
 * SPDX-License-Identifier: MIT */
'use strict';

for (const explorer of document.querySelectorAll('[data-explorer]')) {
  const form = explorer.querySelector('[data-filters]');
  const search = form.querySelector('[data-search]');
  const filter = form.querySelector('[data-filter]');
  const results = explorer.querySelector('[data-results]');
  const empty = explorer.querySelector('[data-empty]');
  const rows = [...explorer.querySelectorAll('[data-entry]')].map((row) => ({
    row,
    family: row.dataset[explorer.dataset.explorer],
    search: row.textContent.toLocaleLowerCase(),
  }));
  const mapNodes = explorer.dataset.explorer === 'family' ? document.querySelectorAll('[data-map-family]') : [];

  function update() {
    const terms = search.value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
    let displayed = 0;
    for (const entry of rows) {
      const matches = (!filter.value || filter.value === entry.family) && terms.every((term) => entry.search.includes(term));
      entry.row.hidden = !matches;
      if (matches) displayed += 1;
    }
    results.textContent = `${results.dataset.label} ${displayed} / ${rows.length}`;
    empty.hidden = displayed !== 0;
    for (const node of mapNodes) {
      const active = filter.value === node.dataset.mapFamily;
      node.classList.toggle('is-active', active);
      node.setAttribute('aria-pressed', String(active));
    }
  }

  // Gemini's capability-map selection shares the existing census filter and reset.
  for (const node of mapNodes) {
    const family = node.dataset.mapFamily;
    node.querySelector('[data-family-count]').textContent = rows.filter((entry) => entry.family === family).length;
    node.setAttribute('role', 'button');
    node.setAttribute('aria-controls', explorer.id);
    node.addEventListener('keydown', (event) => {
      if (event.key === ' ') {
        event.preventDefault();
        node.click();
      }
    });
    node.addEventListener('click', (event) => {
      event.preventDefault();
      filter.value = filter.value === family ? '' : family;
      update();
      explorer.querySelector('h2').focus({preventScroll: true});
      explorer.scrollIntoView();
    });
  }

  form.addEventListener('submit', (event) => event.preventDefault());
  search.addEventListener('input', update);
  filter.addEventListener('change', update);
  form.addEventListener('reset', (event) => {
    event.preventDefault();
    search.value = '';
    filter.value = '';
    update();
  });
  form.hidden = false;
  update();
}

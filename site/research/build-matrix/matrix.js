const fold = value => value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
for (const controls of document.querySelectorAll(".matrix-controls")) {
  const rows = [...document.querySelectorAll("#" + controls.dataset.target + " tbody tr")];
  const list = rows.map(row => [row, fold(row.textContent)]);
  const query = controls.querySelector("input"), category = controls.querySelector("select");
  const count = controls.querySelector("output");
  function filter() {
    const terms = fold(query.value.trim()).split(/\s+/).filter(Boolean);
    let visible = 0;
    for (const [row, content] of list) {
      row.hidden = !(terms.every(term => content.includes(term)) && (!category.value || category.value === row.dataset.group));
      if (!row.hidden) visible++;
    }
    count.value = visible + " / " + rows.length + " rows";
  }
  query.addEventListener("input", filter);
  category.addEventListener("change", filter);
  filter();
}

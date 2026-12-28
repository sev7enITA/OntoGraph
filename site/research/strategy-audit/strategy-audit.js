/* SPDX-FileCopyrightText: 2026 OnToGraPh contributors
 * SPDX-License-Identifier: MIT */
(() => {
  const controls = document.querySelector(".audit-controls");
  const search = controls.elements.namedItem("q");
  const evidence = controls.elements.namedItem("evidence");
  const stage = controls.elements.namedItem("stage");
  const reset = controls.querySelector("button");
  const count = document.querySelector(".audit-count");
  const empty = document.querySelector(".audit-empty");
  const normalize = value => value.normalize("NFKC").toLowerCase();
  const sections = Array.from(document.querySelectorAll(".audit-section"), section => {
    const rows = Array.from(section.querySelectorAll(".audit-item"), element => ({
      element,
      text: normalize(element.textContent),
      tags: element.dataset.evidence.split(" "),
    }));
    return { element: section, rows };
  });

  function selectIfKnown(select, value) {
    select.value = Array.from(select.options).some(option => option.value === value) ? value : "";
  }

  function apply(updateUrl = true) {
    const terms = normalize(search.value).trim().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const section of sections) {
      let visible = 0;
      for (const row of section.rows) {
        const match = (!stage.value || stage.value === section.element.id)
          && (!evidence.value || row.tags.includes(evidence.value))
          && terms.every(term => row.text.includes(term));
        row.element.hidden = !match;
        visible += Number(match);
      }
      section.element.hidden = visible === 0;
      shown += visible;
    }
    const message = count.dataset.template.replace("{n}", String(shown));
    if (count.textContent !== message) count.textContent = message;
    empty.hidden = shown !== 0;
    reset.disabled = !search.value && !stage.value && !evidence.value;
    if (updateUrl) {
      const url = new URL(location.href);
      for (const field of [search, evidence, stage]) {
        if (field.value.trim()) url.searchParams.set(field.name, field.value.trim());
        else url.searchParams.delete(field.name);
      }
      history.replaceState(null, "", url);
    }
  }

  function clearFilters() {
    for (const field of [search, evidence, stage]) field.value = "";
    apply();
  }

  function revealPermalink() {
    const target = document.getElementById(location.hash.slice(1));
    if (!target?.classList.contains("audit-item") || !target.hidden) return;
    clearFilters();
    target.scrollIntoView();
  }

  const params = new URLSearchParams(location.search);
  search.value = params.get("q") || "";
  selectIfKnown(evidence, params.get("evidence"));
  selectIfKnown(stage, params.get("stage"));
  controls.hidden = false;
  apply(false);
  revealPermalink();

  controls.addEventListener("input", () => apply());
  controls.addEventListener("submit", event => event.preventDefault());
  controls.addEventListener("reset", event => {
    event.preventDefault();
    clearFilters();
    search.focus();
  });
  window.addEventListener("hashchange", revealPermalink);
})();

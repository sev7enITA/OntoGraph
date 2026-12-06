// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
// Both the public research page and the standalone workbench read the published graph.
export function createRegressionExplorer({selector, detail, isChinese, loadGraph, csvUrl, initialCase}) {
  const t = (en, zh) => isChinese() ? zh : en;
  let research, loading, researchLanguage;
  function el(tag, text, attrs = {}) {
    const element = document.createElement(tag);
    if (text !== null) element.textContent = text;
    for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
    return element;
  }
  function showCase() {
    if (!research) return;
    const nodes = new Map(research.nodes.map(node => [node.id, node]));
    const next = (id, relation) => research.edges.filter(e => e.from === id && e.relation === relation).map(e => nodes.get(e.to));
    const id = selector.value;
    const [observation] = next(id, "hasObservation"), [family] = next(observation.id, "classifiedAs");
    const [full] = next(id, "revisedPhase1"), replay = next(id, "priorProposalPassedIsolatedReplay");
    const list = el("dl", null);
    function row(name, value) { list.append(el("dt", name), el("dd", value)); }
    row(t("Observed difference", "观察到的差异"), observation.excerpt);
    row(t("Author classification", "作者分类"), family.label);
    row(t("Revised Full · Phase 1", "修订后的完整测试 · 第一阶段"), full.label);
    row(t("Earlier isolated replay", "先前的独立回放"), replay.map(n => n.label).join(", ") || t("No passing replay recorded for this intervention.", "未记录此干预的通过回放。"));
    const link = el("a", t("Source CSV · data row ", "来源 CSV · 数据行 ") + observation.source_row,
      {href:csvUrl + "#row=" + (1 + observation.source_row)});
    detail.replaceChildren(list, link);
  }
  selector.onchange = showCase;
  async function explore() {
    try {
      if (!research) {
        loading ||= loadGraph();
        research = await loading;
      }
      if (researchLanguage === isChinese()) return;
      researchLanguage = isChinese();
      const prior = selector.value || initialCase;
      selector.replaceChildren(...research.nodes.filter(n => n.kind === "Question").map(n => el("option", n.id, {value:n.id})));
      if ([...selector.options].some(o => o.value === prior)) selector.value = prior;
      showCase();
    } catch (error) { loading = null; detail.textContent = error.message; }
  }
  return explore;
}

const publicPanel = document.querySelector("[data-public-regressions]");
if (publicPanel) {
  const explore = createRegressionExplorer({
    selector:publicPanel.querySelector("select"), detail:publicPanel.querySelector("[aria-live]"),
    isChinese:() => document.documentElement.lang === "zh-Hans",
    initialCase:new URLSearchParams(location.search).get("case"),
    csvUrl:"/research/deepseek-recovery/regressions.csv",
    loadGraph:async () => {
      const response = await fetch("/research/methodology/discovery-graph.json");
      if (!response.ok) throw Error("HTTP " + response.status);
      return response.json();
    },
  });
  void explore();
}

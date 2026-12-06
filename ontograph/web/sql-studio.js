// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
import {createRegressionExplorer} from "./regression-explorer.js";
// SQL scope is evaluated by the same Python projection used by the adapter.
export function createSQLStudio({$, el, field, selectInput, call, openDialog, changed, canChange,
  tell, getModel, getSelection, isChinese}) {
  const t = (en, zh) => isChinese() ? zh : en;
  const columns = () => [...new Set($("sql-columns").value.split(/\r?\n/).map(x => x.trim()).filter(Boolean))];
  const result = $("sql-results");
  let generation = 0, lastLanguage;
  const strings = {
    "sql-tab": ["SQL glossary", "SQL 术语表"], "sql-title": ["SQL glossary", "SQL 术语表"],
    "sql-mode-label": ["Source", "来源"], "sql-file-label": ["Registry export (.json)", "注册表导出文件 (.json)"],
    "sql-pin-label": ["Expected release SHA-256 from the review record", "审查记录中的预期版本 SHA-256"],
    "sql-columns-label": ["Allowed column labels, one per line", "允许的列名，每行一个"],
    "sql-preview": ["Preview glossary", "预览术语表"], "map-field": ["Map SQL field", "映射 SQL 字段"],
    "research-tab": ["Regression evidence", "回归证据"], "research-title": ["Regression evidence", "回归证据"],
    "case-label": ["Question", "问题"],
    "research-scope": ["24 cases previously solved by Qwen and missed by DeepSeek. Observations were coded by the author. Full outcomes and isolated replays are recorded separately.",
      "这 24 道题之前由 Qwen 答对而 DeepSeek 未答对。观察由作者编码，完整测试结果和独立回放分别记录。"],
  };
  function labels() {
    if (lastLanguage === isChinese()) return;
    lastLanguage = isChinese();
    for (const [id, pair] of Object.entries(strings)) $(id).textContent = t(...pair);
    $("sql-mode").options[0].textContent = t("Current draft", "当前草稿");
    $("sql-mode").options[1].textContent = t("Pinned release", "固定版本");
    $("sql-mode").options[2].textContent = t("Synthetic orders release", "合成订单示例版本");
    $("sql-columns").placeholder = "invoices.status\ninvoices.gross_cents\ninvoices.tax_cents";
    $("map-field").title = t("Drag a field onto a concept, or choose both here.", "将字段拖到概念上，或在此选择两者。");
    for (const id of ["panel-sql", "panel-research"]) $(id).lang = isChinese() ? "zh-Hans" : "en";
    invalidate();
  }
  function invalidate() {
    generation++;
    result.replaceChildren();
    $("sql-release-inputs").hidden = $("sql-mode").value !== "release";
  }
  function invalidateDraft() { if ($("sql-mode").value === "draft") invalidate(); }
  for (const id of ["sql-mode", "sql-columns", "sql-pin", "sql-file"]) {
    $(id).addEventListener("input", invalidate);
    $(id).addEventListener("change", invalidate);
  }
  function drawPreview(data) {
    const {context, excluded} = data;
    const terms = new Map(context.terms.map(term => [term.id, term]));
    const withheld = new Map(excluded.map(term => [term.id, term]));
    const ids = [...terms.keys(), ...withheld.keys()];
    result.append(el("h3", $("sql-mode").value === "example" ? t("Verified synthetic orders release", "已验证的合成订单示例版本")
      : data.mode === "release" ? t("Verified release bundle", "已验证的版本包") : t("Draft simulation", "草稿模拟")));
    if (context.release) result.append(el("code", context.release));
    result.append(el("p", t("Included terms", "纳入术语") + " · " + terms.size + " / " + ids.length));
    if (ids.length) {
      const picker = selectInput("concept", ids.map(id => [id, terms.get(id)?.term || id]));
      const path = getSelection();
      if (data.mode === "draft" && path[0] === "nodes") {
        const id = getModel().nodes[path[1]]?.id;
        if (ids.includes(id)) picker.value = id;
      }
      const detail = el("div", null);
      const show = () => {
        const term = terms.get(picker.value), excludedTerm = withheld.get(picker.value);
        if (term) detail.replaceChildren(el("p", term.definition), el("code", term.columns.join(", ")));
        else detail.replaceChildren(el("p", excludedTerm.mapped
          ? t("Excluded. Missing allowed columns", "未纳入。缺少允许的列") + " · " + excludedTerm.missing.join(", ")
          : t("Excluded. No mapped field.", "未纳入。无映射字段。")));
      };
      picker.addEventListener("change", show);
      result.append(field(t("Inspect concept", "查看概念"), picker), detail);
      show();
    }
    const exact = el("details", null);
    exact.append(el("summary", data.mode === "release" ? t("Agent context (JSON)", "代理上下文 (JSON)") : t("Simulated context (JSON)", "模拟上下文 (JSON)")),
      el("pre", JSON.stringify(context, null, 2)));
    result.append(exact);
  }
  $("sql-preview").addEventListener("click", async () => {
    invalidate();
    const ticket = generation;
    try {
      let payload = {allowed_columns: columns()};
      if ($("sql-mode").value === "release") {
        const file = $("sql-file").files[0], pin = $("sql-pin").value.trim();
        if (!file || !/^[a-f0-9]{64}$/.test(pin)) throw Error(t("Select an export and enter its independent SHA-256 pin.", "请选择导出文件并输入独立取得的 SHA-256。"));
        if (file.size > 8000000) throw Error(t("The export exceeds 8 MB.", "导出文件超过 8 MB。"));
        payload = {...payload, expected_release: pin, bundle: JSON.parse(await file.text())};
      } else if ($("sql-mode").value === "example") {
        payload.bundle = await call("./examples/studio-orders.release.json");
        payload.expected_release = "e13fa903680628d6d2482cf05be9baed02cc83e07d85e0916f98350d306a7f75";
      } else {
        canChange();
        payload.model = getModel();
      }
      const data = await call("./api/sql-preview", payload);
      if (ticket === generation) drawPreview(data);
    } catch (error) {
      if (ticket === generation) result.textContent = error.message;
    }
  });

  function mapField(source, target) {
    const model = getModel();
    const choices = kind => model.nodes.filter(n => n.kind === kind).map(n => [n.id, n.label + " · " + n.id]);
    const fields = choices("field"), concepts = choices("concept");
    if (!fields.length || !concepts.length) throw Error(t("Add a field and a concept first.", "请先添加字段和概念。"));
    openDialog(t("Map a field to a concept", "将字段映射到概念"), form => {
      const from = selectInput("source", fields), to = selectInput("target", concepts);
      if (source) from.value = source;
      if (target) to.value = target;
      const impact = el("p", "", {role:"status"});
      const allowed = columns();
      let revision = 0, ready = false;
      function candidate() {
        const draft = structuredClone(model);
        draft.edges.push({source:from.value, predicate:"mapsTo", target:to.value});
        return draft;
      }
      async function review() {
        const request = ++revision;
        ready = false;
        impact.textContent = "";
        if (model.edges.some(e => e.source === from.value && e.target === to.value && e.predicate === "mapsTo")) {
          impact.textContent = t("This mapping already exists.", "映射已存在。");
          return;
        }
        try {
          const previews = await Promise.all([model, candidate()].map(m =>
            call("./api/sql-preview", {model:m, allowed_columns:allowed})));
          if (request !== revision) return;
          const describe = ({context, excluded}) => {
            const term = context.terms.find(x => x.id === to.value);
            if (term) return t("included", "已纳入") + " (" + term.columns.join(", ") + ")";
            const row = excluded.find(x => x.id === to.value);
            return row?.mapped ? t("excluded; missing", "未纳入，缺少") + " " + row.missing.join(", ")
              : t("no mapped field", "无映射字段");
          };
          impact.textContent = t("Draft glossary for the selected column scope", "所选列范围的草稿术语表") + " · " + previews.map(describe).join(" → ");
          ready = true;
        } catch (error) { if (request === revision) impact.textContent = error.message; }
      }
      from.onchange = to.onchange = review;
      form.append(field(t("Field", "字段"), from), field(t("Concept", "概念"), to), el("code", "mapsTo"), impact);
      void review();
      return () => {
        canChange();
        if (!ready || getModel() !== model) throw Error(t("Review a valid mapping before applying.", "应用前请先审查有效的映射。"));
        const draft = candidate();
        changed(draft, ["edges", draft.edges.length - 1]);
        tell(t("Mapping added to the draft.", "映射已添加到草稿。"), "ok");
      };
    }, t("Apply to draft", "应用到草稿"));
  }
  function propose(source, target) {
    try { mapField(source, target); } catch (error) { tell(error.message, "error"); }
  }
  $("map-field").onclick = () => {
    const [group, index] = getSelection(), n = group === "nodes" && getModel().nodes[index];
    propose(n?.kind === "field" ? n.id : null, n?.kind === "concept" ? n.id : null);
  };
  const graph = $("graph");
  function graphNode(element) {
    const group = element?.closest("[data-graph-path]");
    if (!group || !graph.contains(group)) return {};
    const [collection, index] = JSON.parse(group.dataset.graphPath);
    return collection === "nodes" ? {group, node:getModel().nodes[index]} : {};
  }
  let drag, hovered;
  function reset() { hovered?.classList.remove("mapping-target"); hovered = null; drag = null; }
  graph.addEventListener("pointerdown", event => {
    const {node, group} = graphNode(event.target);
    if (event.button !== 0 || !event.isPrimary || node?.kind !== "field") return;
    drag = {source:node.id, x:event.clientX, y:event.clientY, id:event.pointerId, group, active:false};
  });
  graph.addEventListener("pointermove", event => {
    if (drag?.id !== event.pointerId) return;
    if (!drag.active && Math.hypot(event.clientX-drag.x, event.clientY-drag.y) >= 5) {
      drag.active = true; drag.group.setPointerCapture(event.pointerId);
    }
    if (!drag.active) return;
    const {node, group} = graphNode(document.elementFromPoint(event.clientX, event.clientY));
    hovered?.classList.remove("mapping-target");
    hovered = node?.kind === "concept" ? group : null;
    hovered?.classList.add("mapping-target");
  });
  window.addEventListener("pointerup", event => {
    if (drag?.id !== event.pointerId) return;
    const {active, source} = drag;
    const {node} = graphNode(document.elementFromPoint(event.clientX, event.clientY));
    reset();
    if (active && node?.kind === "concept") propose(source, node.id);
  });
  window.addEventListener("pointercancel", reset);
  window.addEventListener("blur", reset);

  const explore = createRegressionExplorer({
    selector:$("research-case"), detail:$("research-detail"), isChinese,
    loadGraph:() => call("./research/discovery-graph.json"), csvUrl:"./research/regressions.csv",
  });
  return {labels, invalidateDraft, explore};
}

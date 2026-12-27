/* SPDX-FileCopyrightText: 2026 OnToGraPh contributors
   SPDX-License-Identifier: MIT */

const messages = {
  title: ["Source review", "来源审查"],
  setup: ["Start Studio with a registry and publish a baseline release to review sources.", "连接注册中心并发布基准版本后，即可在工作室审查来源。"],
  token: ["Registry role token", "注册中心角色令牌"],
  file: ["Observed XLSX or release JSON", "观测到的 XLSX 或发布 JSON"],
  reference: ["Source reference", "来源引用"],
  compare: ["Compare with active release", "与当前版本比较"],
  compareDraft: ["Compare Studio draft", "比较工作室草稿"],
  idle: ["Comparing…", "正在处理…"],
  baseline: ["Active baseline", "当前基准"],
  before: ["Approved release", "已批准版本"],
  after: ["Observed source", "观测来源"],
  affected: ["Potentially affected", "可能受影响"],
  changes: ["Changes", "变更"],
  evidence: ["Evidence changes", "证据变更"],
  recaptured: ["Observation time only", "仅观测时间变化"],
  stale: ["Resolutions whose evidence basis changed", "证据依据已变更的裁定"],
  sources: ["Source proposals", "来源提案"],
  load: ["Load proposals", "加载提案"],
  stage: ["Stage proposal", "暂存提案"],
  none: ["No changes beyond release effective time.", "除生效时间外没有变更。"],
  empty: ["No source proposals.", "暂无来源提案。"],
  recorded: ["Proposal recorded for human review.", "提案已保存，等待人工审查。"],
  amend: ["Open draft to amend", "打开草稿进行修订"],
  promote: ["Create release candidate", "创建发布候选版本"],
  recent: ["Current baseline", "当前基准"],
  historical: ["Superseded baseline", "基准已被替代"],
  draft: ["Draft", "草稿"],
  promoted: ["Candidate created", "已创建候选版本"],
  rejected: ["Rejected", "已拒绝"],
  reject: ["Reject proposal", "拒绝提案"],
  reviewers: ["Reviewer IDs, separated by commas", "审查员 ID，以逗号分隔"],
  quorum: ["Required approvals", "所需批准数"],
  reason: ["Decision rationale", "决定依据"],
  amendment: ["Amending proposal", "正在修订提案"],
  more: ["Additional changes are omitted from this preview.", "此预览省略其余变更。"],
  migrationVersion: ["Migration version (optional)", "迁移版本（可选）"],
  migrationNotes: ["Versioned migration notes", "版本化迁移说明"],
  done: ["Candidate created. Use Registry & CI to review and publish it.", "已创建候选版本。请在注册中心与 CI 中审查和发布。"],
  noEvidence: ["No evidence changes.", "没有证据变更。"],
  inspect: ["Compare proposal with active baseline", "将提案与当前基准比较"],
  approve: ["Approve candidate", "批准候选版本"],
  object: ["Object to candidate", "反对候选版本"],
  approved: ["Approved", "已批准"],
  objected: ["Objected", "已反对"],
  voteSaved: ["Candidate review saved.", "候选版本审查已保存。"],
  fileLimit: ["The file exceeds the upload limit.", "文件超过上传大小限制。"],
  hostedDone: ["Candidate created for the assigned reviewers.", "已为指定审查员创建候选版本。"],
};

const copy = {en: {}, zh: {}};
for (const [key, [english, chinese]] of Object.entries(messages)) {
  copy.en[key] = english;
  copy.zh[key] = chinese;
}

function element(tag, text = "", properties = {}) {
  const item = Object.assign(document.createElement(tag), properties);
  item.textContent = text;
  return item;
}

function field(title, control) {
  const label = element("label", "", {className: "semantic-field"});
  label.append(element("span", title), control);
  return label;
}

export function createSourceReview(root, api) {
  let language = api.locale || "en", preview = null, amendment = null, queue = null, busy = false;
  const selector = element("select");
  for (const [value, text] of [["en", "English"], ["zh", "简体中文"]]) selector.add(new Option(text, value));
  selector.setAttribute("aria-label", "Source review language / 语言");
  const content = element("div", "", {className: "semantic-checks"});
  const token = element("input", "", {type: "password", autocomplete: "off", id: "source-token"});
  const source = element("input", "", {type: "text", maxLength: 500, id: "source-reference"});
  const upload = element("input", "", {type: "file", accept: ".xlsx,.json", id: "source-file"});
  const status = element("p", "", {id: "source-status"});
  status.setAttribute("role", "status");
  const result = element("div", "", {id: "source-results"});
  const list = element("div", "", {id: "source-proposals"});
  const controls = element("fieldset", "", {className: "source-controls"});
  const heading = document.getElementById("sources-title");
  const registry = (action, args = {}) => api.registry ? api.registry(action, args) : localRegistry(action, args);
  const localRegistry = async (action, args) => {
    if (!token.value.trim()) throw new Error(copy[language].token);
    return (await api.call("./api/registry", {action, arguments: args}, {
      headers: {Authorization: "Bearer " + token.value.trim()},
    })).result;
  };

  function button(label, work, id) {
    const item = element("button", label, {type: "button", id: id || ""});
    item.addEventListener("click", async () => {
      if (busy) return;
      busy = true;
      for (const control of [controls, selector]) control.disabled = true;
      status.textContent = copy[language].idle;
      try { await work(); }
      catch (error) { status.textContent = error.message; }
      finally {
        busy = false;
        for (const control of [controls, selector]) control.disabled = false;
      }
    });
    return item;
  }

  function values(before, after, t) {
    const output = element("div", "", {className: "source-values"});
    for (const [label, value] of [[t.before, before], [t.after, after]]) {
      const column = element("div");
      column.append(element("h4", label), element("pre", JSON.stringify(value ?? null, null, 2)));
      output.append(column);
    }
    return output;
  }

  function renderPreview() {
    result.replaceChildren();
    if (!preview) return;
    const t = copy[language], report = preview.data.review;
    result.append(element("p", `${t.baseline} · ${preview.data.activation} · ${preview.data.release}`));
    const affected = Object.values(report.affected).flat();
    result.append(element("p", `${t.affected} · ${affected.join(", ") || "∅"}`));
    if (amendment) result.append(element("p", `${t.amendment} · ${amendment}`));
    if (!report.diff.total) { result.append(element("p", t.none)); return; }

    const evidence = element("section", "", {id: "source-evidence"});
    evidence.append(element("h3", `${t.evidence} · ${report.evidence.length}`));
    if (!report.evidence.length) evidence.append(element("p", t.noEvidence));
    for (const item of report.evidence) {
      const details = element("details", "", {open: true});
      details.append(element("summary", [item.id, item.observation_only ? t.recaptured : item.changed.join(", ")].join(" · ")));
      details.append(values(item.before, item.after, t));
      const refs = [item.references_before, item.references_after].filter(Boolean);
      const rules = [...new Set(refs.flatMap(entry => [...entry.rules, ...entry.nodes]))];
      const edges = [...new Set(refs.flatMap(entry => entry.edges.map(edge => `${edge.source} ${edge.predicate} ${edge.target}`)))];
      if (rules.length || edges.length) details.append(element("p", [...rules, ...edges].join(" · ")));
      evidence.append(details);
    }
    if (report.stale_resolutions.length) {
      evidence.append(element("h4", t.stale));
      for (const edge of report.stale_resolutions) evidence.append(element("p", `${edge.source} ${edge.predicate} ${edge.target}`));
    }
    const differences = element("details", "", {id: "source-diffs", open: !report.evidence.length});
    differences.append(element("summary", `${t.changes} · ${report.diff.total}`));
    for (const entry of report.diff.items) {
      if (entry.path[0] === "evidence") continue;
      differences.append(element("h4", `${entry.path.join(" / ")} · ${entry.op}`), values(entry.before, entry.after, t));
    }
    if (report.diff.total > report.diff.items.length) differences.append(element("p", t.more));
    result.append(evidence, differences);
    if (!api.registry || api.role === "author") result.append(button(t.stage, async () => {
      const id = await registry("source_stage", {observed: preview.observed, source: source.value.trim(),
        expected_activation: preview.data.activation, amends: amendment});
      amendment = null;
      await refresh();
      status.textContent = `${t.recorded} ${id}`;
    }, "source-stage"));
  }

  async function refresh() {
    queue = await registry("source_list");
    renderList();
    status.textContent = "";
  }

  function renderList() {
    list.replaceChildren();
    if (!queue) return;
    const t = copy[language];
    if (!queue.items.length) list.append(element("p", t.empty));
    for (const item of queue.items) {
      const section = element("details", "", {className: "source-proposal"});
      const state = item.decision?.status || "draft";
      section.append(element("summary", `${t[state]} · ${item.source} · ${item.current ? t.recent : t.historical}`));
      section.append(element("p", `${item.author} · ${item.created_at} · ${item.proposal}`));
      if (item.amends) section.append(element("p", `${t.amendment} · ${item.amends}`));
      if (item.decision) {
        section.append(element("p", item.decision.reason));
        if (item.decision.candidate) section.append(element("code", item.decision.candidate));
      } else {
        const reason = element("textarea", "", {rows: 2, maxLength: 2000});
        if (queue.role === "reviewer") {
          section.append(field(t.reason, reason), button(t.reject, async () => {
            await registry("source_reject", {proposal: item.proposal, reason: reason.value.trim()});
            await refresh();
          }));
        }
        if (queue.role === "author" && item.current) {
          const reviewers = element("input", "", {type: "text", value: queue.reviewers?.join(", ") || ""});
          const quorum = element("input", "", {type: "number", min: "1", max: "20", value: "1"});
          const migration = element("input", "", {type: "text"});
          const notes = element("textarea", "", {rows: 2});
          section.append(button(t.amend, async () => {
            const draft = await registry("source_draft", {proposal: item.proposal});
            api.apply(draft);
            amendment = item.proposal;
            source.value = item.source;
            status.textContent = `${t.amendment} · ${item.proposal}`;
          }), field(t.reviewers, reviewers), field(t.quorum, quorum), field(t.reason, reason),
          field(t.migrationVersion, migration), field(t.migrationNotes, notes),
          button(t.promote, async () => {
            const args = {proposal: item.proposal, reviewers: reviewers.value.split(",").map(value => value.trim()).filter(Boolean),
              quorum: Number(quorum.value), reason: reason.value.trim()};
            if (migration.value.trim() || notes.value.trim()) args.migration = {
              version: migration.value.trim(), strategy: "versioned", notes: notes.value.trim(),
            };
            const id = await registry("source_promote", args);
            await refresh();
            status.textContent = `${api.registry ? t.hostedDone : t.done} ${id}`;
          }));
        }
      }
      if (api.registry) {
        section.append(button(t.inspect, async () => {
          amendment = null;
          await compare(await registry("source_draft", {proposal: item.proposal}));
        }));
        if (item.candidate_review) candidateReview(section, item, t);
      }
      list.append(section);
    }
  }

  function candidateReview(section, item, t) {
    const {reviewers, quorum, votes} = item.candidate_review;
    section.append(element("p", `${t.quorum} · ${quorum}`));
    for (const reviewer of reviewers) {
      const state = {approve: t.approved, object: t.objected}[votes[reviewer]];
      section.append(element("p", state ? `${reviewer} · ${state}` : reviewer));
    }
    if (queue.role === "reviewer" && item.current && reviewers.includes(queue.principal)) {
      const reason = element("textarea", "", {rows: 2, maxLength: 2000});
      section.append(field(t.reason, reason));
      for (const [choice, label] of [["approve", t.approve], ["object", t.object]]) {
        section.append(button(label, async () => {
          await registry("source_candidate_review", {proposal: item.proposal, choice, reason: reason.value.trim()});
          await refresh();
          status.textContent = t.voteSaved;
        }));
      }
    }
  }

  async function compare(input) {
    const observed = structuredClone(input);
    preview = {observed, data: await registry("source_compare", {observed})};
    renderPreview();
    status.textContent = "";
  }

  function render() {
    const t = copy[language];
    heading.textContent = t.title;
    content.lang = language === "zh" ? "zh-Hans" : "en";
    if (!api.hasRegistry()) {
      content.replaceChildren(element("p", t.setup));
      return;
    }
    controls.replaceChildren(...(api.registry ? [] : [field(t.token, token)]),
      ...(!api.registry || api.role === "author" ? [field(t.reference, source)] : []), field(t.file, upload),
      button(t.compare, async () => {
        const selected = upload.files[0];
        if (!selected) { upload.focus(); throw new Error(t.file); }
        if (selected.size > (api.maxFileSize || 8_000_000)) throw new Error(t.fileLimit);
        if (!source.value.trim()) source.value = selected.name;
        const observed = /\.xlsx$/i.test(selected.name)
          ? await importWorkbook(selected)
          : JSON.parse(await selected.text());
        await compare(observed);
      }, "source-compare"), button(t.compareDraft, () => compare(api.getDraft()), "source-compare-draft"),
      status, result, element("h3", t.sources), button(t.load, refresh, "source-load"), list);
    content.replaceChildren(controls);
    renderPreview();
    renderList();
  }

  async function importWorkbook(file) {
    if (api.importWorkbook) return api.importWorkbook(file);
    return (await api.call("./api/import-workbook", file, {type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})).model;
  }

  selector.addEventListener("change", () => { language = selector.value; render(); });
  token.addEventListener("input", () => {
    preview = queue = amendment = null;
    status.textContent = "";
    renderPreview();
    renderList();
  });
  root.replaceChildren(...(api.registry ? [] : [selector]), content);
  render();
  return {invalidate() { preview = null; renderPreview(); }};
}

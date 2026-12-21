/* SPDX-FileCopyrightText: 2026 OnToGraPh contributors
   SPDX-License-Identifier: MIT */

const copy = {
  en: {
    title: "Source review", setup: "Start Studio with a registry and publish a baseline release to review sources.",
    token: "Registry role token", file: "Observed XLSX or release JSON", reference: "Source reference",
    compare: "Compare with active release", compareDraft: "Compare Studio draft", idle: "Comparing…",
    baseline: "Active baseline", before: "Approved release", after: "Observed source", affected: "Potentially affected",
    changes: "Changes", evidence: "Evidence changes", recaptured: "Observation time only", stale: "Resolutions whose evidence basis changed",
    sources: "Source proposals", load: "Load proposals", stage: "Stage proposal", none: "No changes beyond release effective time.",
    empty: "No source proposals.", recorded: "Proposal recorded for human review.", amend: "Open draft to amend",
    promote: "Create release candidate", recent: "Current baseline", historical: "Superseded baseline",
    draft: "Draft", promoted: "Candidate created", rejected: "Rejected", reject: "Reject proposal",
    reviewers: "Reviewer IDs, separated by commas", quorum: "Required approvals", reason: "Decision rationale",
    amendment: "Amending proposal", more: "Additional changes are omitted from this preview.",
    migrationVersion: "Migration version (optional)", migrationNotes: "Versioned migration notes",
    done: "Candidate created. Use Registry & CI to review and publish it.", noEvidence: "No evidence changes.",
  },
  zh: {
    title: "来源审查", setup: "连接注册中心并发布基准版本后，即可在工作室审查来源。",
    token: "注册中心角色令牌", file: "观测到的 XLSX 或发布 JSON", reference: "来源引用",
    compare: "与当前版本比较", compareDraft: "比较工作室草稿", idle: "正在处理…",
    baseline: "当前基准", before: "已批准版本", after: "观测来源", affected: "可能受影响",
    changes: "变更", evidence: "证据变更", recaptured: "仅观测时间变化", stale: "证据依据已变更的裁定",
    sources: "来源提案", load: "加载提案", stage: "暂存提案", none: "除生效时间外没有变更。",
    empty: "暂无来源提案。", recorded: "提案已保存，等待人工审查。", amend: "打开草稿进行修订",
    promote: "创建发布候选版本", recent: "当前基准", historical: "基准已被替代",
    draft: "草稿", promoted: "已创建候选版本", rejected: "已拒绝", reject: "拒绝提案",
    reviewers: "审查员 ID，以逗号分隔", quorum: "所需批准数", reason: "决定依据",
    amendment: "正在修订提案", more: "此预览省略其余变更。",
    migrationVersion: "迁移版本（可选）", migrationNotes: "版本化迁移说明",
    done: "已创建候选版本。请在注册中心与 CI 中审查和发布。", noEvidence: "没有证据变更。",
  },
};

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
  let language = "en", preview = null, amendment = null, queue = null, busy = false;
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
  const registry = async (action, args = {}) => {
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
    result.append(evidence, differences, button(t.stage, async () => {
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
          const reviewers = element("input", "", {type: "text"});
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
            status.textContent = `${t.done} ${id}`;
          }));
        }
      }
      list.append(section);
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
    controls.replaceChildren(field(t.token, token), field(t.reference, source), field(t.file, upload),
      button(t.compare, async () => {
        const selected = upload.files[0];
        if (!selected) { upload.focus(); throw new Error(t.file); }
        if (selected.size > 8_000_000) throw new Error("The file exceeds the 8 MB limit.");
        if (!source.value.trim()) source.value = selected.name;
        const observed = /\.xlsx$/i.test(selected.name)
          ? (await api.call("./api/import-workbook", selected, {type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})).model
          : JSON.parse(await selected.text());
        await compare(observed);
      }, "source-compare"), button(t.compareDraft, () => compare(api.getDraft()), "source-compare-draft"),
      status, result, element("h3", t.sources), button(t.load, refresh, "source-load"), list);
    content.replaceChildren(controls);
    renderPreview();
    renderList();
  }

  selector.addEventListener("change", () => { language = selector.value; render(); });
  token.addEventListener("input", () => {
    preview = queue = amendment = null;
    status.textContent = "";
    renderPreview();
    renderList();
  });
  root.replaceChildren(selector, content);
  render();
  return {invalidate() { preview = null; renderPreview(); }};
}

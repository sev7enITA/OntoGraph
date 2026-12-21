/* SPDX-FileCopyrightText: 2026 OnToGraPh contributors
   SPDX-License-Identifier: MIT */

const copy = {
  en: {
    title: "Semantic release review", baseline: "Baseline", local: "Reference in Versions",
    active: "Active registry release", token: "Registry role token", profile: "Reasoning profile",
    shapes: "SHACL shapes (Turtle, optional)", baseAxioms: "Baseline axioms (Turtle)",
    draftAxioms: "Draft axioms (Turtle)", axioms: "Add axioms for this comparison",
    compare: "Compare with draft", example: "Run Aurora 21",
    scope: "SHACL preview checks the closure under the selected profile. Additional axioms apply to this comparison only.",
    download: "Download review evidence", importTitle: "Stage RDF vocabulary", rdfFile: "Local RDF file",
    observed: "Source observation time (UTC)", stage: "Preview import", apply: "Apply to draft",
    unmapped: "Triples outside the vocabulary mapping", mapped: "Mapped terms",
    queryTitle: "Query a pinned release", bundle: "Release bundle JSON", pin: "Expected release digest",
    query: "SPARQL SELECT or ASK", execute: "Run query", affected: "Potentially affected applications",
    inferred: "Inferred", asserted: "Asserted", passed: "SHACL conforms", failed: "SHACL violations",
    notEvaluated: "SHACL not evaluated", coverage: "SHACL coverage of model nodes", typed: "Native field changes",
    migration: "Versioned migration note required for this SHACL-governed candidate.",
    added: "Added", removed: "Removed", still: "Removed assertions that remain entailed",
    now: "Previously entailed facts now asserted", loading: "Running…", cleared: "Draft changed. Run a fresh comparison.",
    staleImport: "Draft changed. Preview the import again.", applied: "Vocabulary staged for human review."
  },
  zh: {
    title: "语义发布审查", baseline: "基准", local: "版本中的参考模型", active: "注册中心当前版本",
    token: "注册中心角色令牌", profile: "推理配置", shapes: "SHACL 约束（Turtle，可选）",
    baseAxioms: "基准公理（Turtle）", draftAxioms: "草稿公理（Turtle）", axioms: "为本次比较添加公理",
    compare: "与草稿比较", example: "运行 Aurora 21",
    scope: "SHACL 预览验证所选配置下的推理闭包。附加公理仅用于本次比较。",
    download: "下载审查证据", importTitle: "暂存 RDF 词汇", rdfFile: "本地 RDF 文件",
    observed: "来源观测时间（UTC）", stage: "预览导入", apply: "应用到草稿",
    unmapped: "词汇映射范围外的三元组", mapped: "已映射术语", queryTitle: "查询指定发布版本",
    bundle: "发布包 JSON", pin: "预期发布摘要", query: "SPARQL SELECT 或 ASK", execute: "运行查询",
    affected: "可能受影响的应用", inferred: "推理得出", asserted: "显式声明", passed: "符合 SHACL 约束",
    failed: "违反 SHACL 约束", notEvaluated: "SHACL 未评估", coverage: "模型节点的 SHACL 覆盖范围",
    typed: "原生字段变更", migration: "当前受 SHACL 约束的候选版本需要版本化迁移说明。",
    added: "新增", removed: "移除",
    still: "移除声明后仍可推理得到的事实", now: "先前可推理、现已显式声明的事实", loading: "运行中…",
    cleared: "草稿已变更，请重新比较。", staleImport: "草稿已变更，请重新预览导入。",
    applied: "词汇已暂存，等待人工审查。"
  }
};

function element(tag, value = "", attrs = {}) {
  const node = document.createElement(tag);
  node.textContent = value;
  for (const [key, val] of Object.entries(attrs)) node.setAttribute(key, val);
  return node;
}

function control(label, input) {
  const wrapper = element("label", "", {class: "semantic-field"});
  wrapper.append(element("span", label), input);
  return wrapper;
}

function options(...entries) {
  const select = element("select");
  for (const [value, label] of entries) select.append(element("option", label, {value}));
  return select;
}

export function createSemantics(root, api) {
  let language = "en", epoch = 0, reviewResult, importResult;
  const heading = document.getElementById("semantics-title");
  const locale = options(["en", "English"], ["zh", "简体中文"]);
  locale.setAttribute("aria-label", "Semantic review language / 语言");
  const content = element("div", "", {class: "semantic-checks"});
  root.replaceChildren(locale, content);

  const draw = () => {
    const t = copy[language];
    heading.textContent = t.title;
    content.lang = language === "zh" ? "zh-Hans" : "en";
    reviewResult = element("div", "", {role: "status", class: "semantic-output"});
    importResult = element("div", "", {role: "status", class: "semantic-output"});
    const qResult = element("div", "", {role: "status", class: "semantic-output"});
    const profile = options(["rdfs", "RDFS"], ["owl-rl", "OWL 2 RL"]);
    const baseline = options(["local", t.local], ...(api.hasRegistry() ? [["active", t.active]] : []));
    const token = element("input", "", {type: "password", autocomplete: "off"});
    const tokenField = control(t.token, token);
    tokenField.hidden = true;
    const text = (rows = "4") => element("textarea", "", {rows, maxlength: "256000", spellcheck: "false"});
    const shapes = text(), baseAxioms = text(), draftAxioms = text();
    baseline.addEventListener("change", () => {
      tokenField.hidden = baseline.value !== "active";
      baseAxioms.disabled = baseline.value === "active";
    });
    const axioms = element("details");
    axioms.append(element("summary", t.axioms), control(t.baseAxioms, baseAxioms), control(t.draftAxioms, draftAxioms));
    const button = (label, run, output) => {
      const item = element("button", label, {type: "button"});
      item.addEventListener("click", async () => {
        item.disabled = true;
        output.textContent = t.loading;
        try {
          await run();
        } catch (error) {
          output.textContent = error.message;
        } finally {
          item.disabled = false;
        }
      });
      return item;
    };
    const downloadReview = value => button(t.download, async () => {
      api.download(JSON.stringify(value, null, 2), "ontograph-semantic-review.json");
    }, element("div"));
    const renderReview = value => {
      const review = value.review || value;
      const shape = value.rdfs_shape_check ?? review.shacl;
      reviewResult.replaceChildren();
      for (const [key, label] of [["asserted", t.asserted], ["inferred", t.inferred]]) {
        const delta = review[key];
        const section = element("details");
        section.open = key === "inferred";
        section.append(element("summary", `${label} · +${delta.added_count} / −${delta.removed_count}`));
        if (delta.added.length) section.append(element("h4", t.added), element("pre", delta.added.join("\n")));
        if (delta.removed.length) section.append(element("h4", t.removed), element("pre", delta.removed.join("\n")));
        reviewResult.append(section);
      }
      const transitions = review.assertion_transitions;
      for (const [key, label] of [["still_entailed", t.still], ["now_asserted", t.now]]) {
        if (!transitions?.[key + "_count"]) continue;
        const section = element("details");
        section.append(element("summary", `${label} · ${transitions[key + "_count"]}`),
          element("pre", transitions[key].join("\n")));
        reviewResult.append(section);
      }
      reviewResult.append(element("p", `${t.affected}: ${review.affected_applications.join(", ") || "∅"}`));
      if (review.typed_fields?.changes.length) {
        const fields = element("details");
        fields.append(element("summary", `${t.typed} · ${review.typed_fields.changes.length}`),
          element("pre", JSON.stringify(review.typed_fields.changes, null, 2)));
        if (review.typed_fields.migration_required) fields.append(element("p", t.migration));
        reviewResult.append(fields);
      }
      if (shape) {
        reviewResult.append(element("p", shape.status === "not_evaluated" ? t.notEvaluated : shape.conforms ? t.passed : t.failed),
          element("pre", JSON.stringify(shape.results, null, 2)));
        if (shape.model_node_coverage) {
          const coverage = element("details");
          coverage.append(element("summary", t.coverage));
          const rows = Object.entries(shape.model_node_coverage).map(([id, state]) =>
            `${id} · ${state === "not_evaluated" ? t.notEvaluated : state === "violation" ? t.failed : t.passed}`);
          coverage.append(element("pre", rows.join("\n")));
          reviewResult.append(coverage);
        }
      }
      if (value.scope) reviewResult.append(element("p", value.scope));
      reviewResult.append(downloadReview(value));
    };
    const compare = button(t.compare, async () => {
      api.canChange();
      const request = ++epoch;
      const data = {draft: api.getDraft(), profile: profile.value};
      for (const [key, field] of [["shapes", shapes], ["base_axioms", baseAxioms], ["draft_axioms", draftAxioms]]) {
        if (!field.disabled && field.value.trim()) data[key] = field.value;
      }
      let response;
      if (baseline.value === "active") {
        response = (await api.call("./api/registry", {action: "semantic_review", arguments: data},
          {headers: {Authorization: "Bearer " + token.value}})).result;
      } else {
        data.base = api.getBaseline();
        response = await api.call("./api/semantic-review", data);
      }
      if (request === epoch) renderReview(response);
    }, reviewResult);
    const example = button(t.example, async () => {
      const request = ++epoch;
      const response = await api.call("./api/semantic-demo", {});
      if (request === epoch) renderReview(response);
    }, reviewResult);

    const rdfFile = element("input", "", {type: "file", accept: ".ttl,.jsonld,.json"});
    const date = element("input", "", {type: "datetime-local", step: "1"});
    date.value = api.getDraft().effective_at.slice(0, 19);
    const stage = button(t.stage, async () => {
      api.canChange();
      const request = ++epoch;
      const file = rdfFile.files[0];
      if (!file || file.size > 256000 || !date.value) throw new Error(t.rdfFile + " · " + t.observed);
      const staged = await api.call("./api/rdf-draft", {
        draft: api.getDraft(), source: await file.text(), syntax: /\.ttl$/i.test(file.name) ? "turtle" : "json-ld",
        observed_at: new Date(date.value + "Z").toISOString().replace(".000Z", "Z"),
      });
      if (request !== epoch) return;
      const apply = button(t.apply, async () => {
        if (request !== epoch) throw new Error(t.staleImport);
        api.apply(staged.model);
        importResult.textContent = t.applied;
      }, importResult);
      importResult.replaceChildren(element("p", `${t.mapped}: ${staged.mapping.length} · ${t.unmapped}: ${staged.unmapped_triple_count}`),
        element("pre", JSON.stringify({source_sha256: staged.source_sha256, mapping: staged.mapping,
          unmapped_triples: staged.unmapped_triples}, null, 2)), apply);
    }, importResult);
    const bundle = element("input", "", {type: "file", accept: ".json"});
    const pin = element("input", "", {maxlength: "64", autocomplete: "off"});
    const query = text("5");
    query.maxLength = 8000;
    query.value = "SELECT ?s ?p ?o WHERE { ?s ?p ?o } LIMIT 20";
    const runQuery = button(t.execute, async () => {
      if (!bundle.files[0] || bundle.files[0].size > 4000000 || !/^[a-f0-9]{64}$/.test(pin.value.trim())) {
        throw new Error(t.bundle + " · " + t.pin);
      }
      const result = await api.call("./api/semantic-query", {
        bundle: JSON.parse(await bundle.files[0].text()), release: pin.value.trim(), query: query.value,
      });
      qResult.replaceChildren(element("pre", JSON.stringify(result, null, 2)));
    }, qResult);

    const check = element("section", "", {class: "semantic-card"});
    const intake = element("section", "", {class: "semantic-card"});
    const search = element("section", "", {class: "semantic-card"});
    check.append(control(t.baseline, baseline), tokenField, control(t.profile, profile), control(t.shapes, shapes),
      element("p", t.scope), axioms, compare, example, reviewResult);
    intake.append(element("h3", t.importTitle), control(t.rdfFile, rdfFile), control(t.observed, date), stage, importResult);
    search.append(element("h3", t.queryTitle), control(t.bundle, bundle), control(t.pin, pin), control(t.query, query), runQuery, qResult);
    content.replaceChildren(check, intake, search);
  };
  locale.addEventListener("change", () => { epoch += 1; language = locale.value; draw(); });
  draw();
  return {invalidate() {
    epoch += 1;
    reviewResult.textContent = copy[language].cleared;
    importResult.replaceChildren();
  }};
}

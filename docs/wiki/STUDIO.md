[OnToGraPh Wiki](README.md)

# OnToGraPh Visual Studio

Use the [guided journey](GUIDED-JOURNEY.md) to choose a case and download a model to import. [English](https://openontograph.org/journey/) · [简体中文](https://openontograph.org/zh/journey/)

For the installed stable engine and its SDK, use the [Zion install guide](../releases/1.0.0/README.md) and [runnable contract and ranking examples](../releases/1.0.0/SDK.md). The examples run in Python. Use Studio for the modeling, draft, source review and evidence workflows below.

## Run the photographed version

[Illustrated product tour](https://openontograph.org/visual-studio/) · [简体中文操作指南](https://github.com/sev7enITA/OntoGraph/wiki/Visual-Studio-zh-Hans)

The standalone Studio runs in your browser on a local Python server. A process owner can edit the workflow, a steward can inspect the definitions and field mappings, and a reviewer can check the glossary visible to an SQL agent. The public case explorer also works directly on the website. Access to the hosted private portal is a separate sign-in.

The five screenshots in the tour were captured from [application commit 19d495c](https://github.com/sev7enITA/OntoGraph/commit/19d495cb0a06f791b39faf2030ff62e837a23083). [Download its source ZIP](https://github.com/sev7enITA/OntoGraph/archive/19d495cb0a06f791b39faf2030ff62e837a23083.zip), extract it and open a terminal in the folder that contains README.md. With Python 3.10 or later, run `python3 -m ontograph studio` and open the local address printed in the terminal. The process workbook and semantic release use separate import controls.

### Reproduce the mapping screenshot

The synthetic orders release ships with this version. To start the graph with its payload as an editable draft, run these two commands from the extracted source directory. Use an unused output filename for the draft.

```sh
python3 -c "import json; from pathlib import Path; b=json.loads(Path('examples/sql_benchmark/studio-orders.release.json').read_text()); open('orders-studio-draft.json','x').write(json.dumps(b['payload']))"
python3 -m ontograph studio --model orders-studio-draft.json
```

1. In **SQL glossary**, enter `invoices.status`, `invoices.gross_cents` and `invoices.tax_cents` on separate lines. Choose **Current draft** and preview *Booked revenue*. All three dependencies are in scope.
2. In **Graph**, select the **Semantics** layer and **Entire model**. Drag `returns.status` onto *Booked revenue*. Alternatively, choose **Map SQL field** and select both objects with the keyboard.
3. The dialog shows that accepting the proposed relationship would exclude the term. The current scope omits `returns.status`. Cancel by closing the dialog or pressing Escape, then preview again. To test persistence instead, choose **Apply to draft** and reload. The original bundle remains independently available under **Synthetic orders release**.

![The draft mapping preview identifies returns.status as the missing column.](https://openontograph.org/visual-studio/images/mapping.webp)

Run from the repository root:

```sh
python3 -m ontograph studio
```

Open [OnToGraPh Studio](http://127.0.0.1:8765/). The local server uses a synthetic starting dataset and runs without a language model, portal account or cloud service.

[Practical guide with importable models for a personal app, departmental file exchange and a Copilot glossary](../../examples/adoption/README.md)

## Start in the process modeler

The native Process Modeler is the first screen. It includes the process inventory, block, sequence and entity views, an editable canvas, shape palette, live properties, source panel and exports. The browser saves draft changes and layout. Export the modeler workbook to transfer the draft with its nodes and links, then reload it using the import control.

[Process modeler preview](../../assets/studio/process-modeler.png)

## Inspect the SQL agent's glossary

Start the standalone workbench with `python3 -m ontograph studio` and choose **Semantic Studio → SQL glossary**. Select **Synthetic orders release**. Enter these three column labels on separate lines, then choose **Preview glossary → Booked revenue**.

```text
invoices.status
invoices.gross_cents
invoices.tax_cents
```

The inspector shows the definition supplied to the agent. Expand **Agent context (JSON)** to inspect the full projection. Remove `invoices.tax_cents` and preview again. *Booked revenue* drops out because its definition requires all three fields. The author can inspect the reason outside the agent JSON. For your own bundle, choose **Pinned release**, upload a registry export and enter its SHA-256 from the independent review record. Verification checks the bundle and its scope. Activation is recorded separately in the registry.

![Synthetic orders release and its scoped glossary](../../assets/studio/sql-glossary.png)

## Review a mapping before changing the draft

In **Graph**, select **Semantics → Entire model** to see fields and concepts together. Drag a field onto a concept, or use **Map SQL field** with the keyboard. The dialog previews the selected concept before and after the proposed link under the column scope entered in **SQL glossary**. Cancel to leave the draft intact, or choose **Apply to draft**. **Undo**, local versions and the existing registry review workflow still apply. Use **Current draft** in the glossary to inspect your edits. A release uploaded for inspection remains independent of the working draft.

## Trace the benchmark evidence

Open **Regression evidence** in Studio or [browse the same 24 records on the research site](https://openontograph.org/research/#regression-evidence). Select any of the earlier regressions. Each card links its question to the author's observation and classification, its revised Full Phase 1 outcome, any recorded passing isolated intervention, and the original CSV data row. A successful replay applies to the recorded proposal. A later Full result alone cannot establish its cause. Browsing these records leaves both benchmark outcomes and the ontology untouched.

![A paired observation, Full outcome and isolated replay](../../assets/studio/regression-evidence.png)

## Move from a process to a control

1. Open **Semantic Studio** from the process modeler.
2. In **Structure**, select a process and the control to associate with it. This creates an explicit reference in the governance draft. Continue editing the detailed inventory and layout in the modeler.
3. Select an object or edge in **Graph**. Linked references are navigable. The inspector opens nested objects, lists and values and displays their paths. Edit a value with its typed control or use the JSON editor for the same document.
4. Use **Validate** to run engine checks. **Save version** stores a working copy with a note in this browser. In **Versions**, compare properties and affected IDs with the baseline or an earlier version.
5. In **Evidence**, follow Aurora 21. The report concerns the two built-in simulators. Use model validation to analyze your own draft.

The link between the workspaces is an explicit projection of a process. Release documents and process inventories use distinct formats and each has its own editor.

[Graph and property inspector preview](../../assets/studio/semantic-studio.png)

## Follow a change across layers

Use **Semantics**, **Controls and delivery**, or **Sources and tests** on the graph. The selected layer is emphasized and related context remains visible. The graph scope controls the visible dependencies. Everything stays linked to the same editable model and field-level inspector.

In **Structure**, use **Import PolicyWatcher evidence** with a published evidence packet and an authorized excerpt. Set the draft’s UTC effective time to cover the new and existing captures. The source opens in the inspector pending human review. The offline intake preserves the upstream references and computes the local excerpt hash.

In **Evidence**, choose a release phase and application. Compare the expected package with the declared receipt, then open the observed case and its artifact reference, hash, observer and capture time. Aurora 21 labels the simulated systems. An unreachable app stays unproven and business outcome remains unassessed.

[Evidence workbench preview](../../assets/studio/evidence-workbench.png)

## Compare two pilot arms

Open **Paired pilot** to compare OnToGraPh and the incumbent using the same preregistered cases. Record each arm's activation for a case and the exact consuming instance. Enter the observer, UTC capture time, artifact SHA-256 and laboratory or customer custody reference. Use the same measurement window for review, first and second adapter and maintenance effort.

Load Aurora 21 to rehearse the workflow. Only OnToGraPh's synthetic outcomes are filled. Run the review against a second arm when its measurements are available. A false withdrawal confirmation fails the assessment. Export the dossier and its assessment together, or re-import the dossier to continue editing.

The assessor checks consistency of the submitted bindings and calculates outcomes from the declared cases. Verify actual instance identity, artifact bytes and custody with the operator responsible for the pilot.

## Formats and local registry

| Workspace | Import and export |
| --- | --- |
| Process modeler | OnToGraPh Excel workbooks, including earlier inventories based on the modeler's template. JSON, Mermaid, PlantUML, SVG and ZIP exports. |
| Semantic Studio | Release JSON and the `OntoGraph Release` workbook with individual paths, types and values. JSON-LD, XLSX, Mermaid, PlantUML, SVG and ZIP exports. |

Keep the **Path**, **Type** and **Value** columns in the semantic workbook. Edit values in their declared type. Workbook import uses the same validator as JSON import.

Start with your own semantic document:

```sh
python3 -m ontograph studio --model examples/aurora-21.json
```

Operate a release using an **existing local registry**:

```sh
python3 -m ontograph studio --registry path/to/registry.sqlite
```

The **Local registry** panel in **Evidence** uses a role token to prepare a candidate, record a vote, publish, withdraw and inspect the audit trail. The registry enforces identity, quorum and operation validity. Enter tokens in the panel at the time of use. The panel is available on the configured local server.

[Release protocol](../PROTOCOL.md) · [Aurora 21](AURORA-21.md)

## Deliver a reviewed rule through CI

Start the standalone Studio with `--registry` and open **Semantic Studio → Release → Registry & CI**. Choose whether a candidate requires CI evidence to activate. After the required reviews, export its deterministic OPA package. The package ties the Rego policy, scoped data and tests to the frozen release digest.

GitHub Actions and Azure Pipelines use the same verification command. An auditor can record the resulting evidence before activation. The release status then shows its commit, run and artifact alongside each application's separate observations.

[DevOps quickstart and reproducible pilot](../../examples/devops/README.md)

## Assess a relationship

In Graph select an explicit relationship, choose **Assess relationship**, and enter criticality, confidence, source, assessor and rationale. Open **Weighted impact** and select a changed object to inspect the path and change its release requirement. [Interactive case](https://openontograph.org/weights/)

### Resolve contradictory assessments

Sign in, open **Relationship evidence**, and import the unresolved WBS model from the pilot. Select the disputed relationship. Read each source, date, rationale and pair of grades. Choose a supported assertion, name the reviewer, give the reason and save the resolution. Reload to confirm the draft was saved. Changing a claim or evidence basis requires a new resolution. The hosted workspace stores drafts by account and detects conflicting saves. Authenticated release approval remains a separate registry operation. [Hosted workspace](https://openontograph.org/OntoGraph/decisions/?lang=en) · [中文](https://openontograph.org/OntoGraph/decisions/?lang=zh-Hans) · [Working models and native results](https://openontograph.org/wbs/)

In a guided workspace, **Run saved draft checks** opens the reference decisions for the saved revision. Use **Save checklist** to keep your steps and observation notes. [Guided checklist](GUIDED-JOURNEY.md#verify-the-saved-draft) · [简体中文](GUIDED-JOURNEY.zh-Hans.md#核验已保存的草稿)

### Edit the library from the introductory lesson

The [library lesson](https://openontograph.org/learn/ontology/) opens the catalogue in Studio's guided graph editor. It carries the state of loan 17 in the link. Copy C is a new physical copy of the same title. Adding it increases availability by one and leaves the existing loan attached to copy A. Reloading the editor keeps the scenario encoded in its URL. The public exercise runs in the browser.

Download the JSON to import the complete lending model, including its availability probes, into Semantic Studio. In a local checkout, start Studio and select **Library** in the semantic workspace. **Open full local editor** opens the same scenario directly in the general graph editor.

In the library workspace, lend copy C to open loan 18. Try lending it again while that loan is open. The refusal identifies the active loan, and the available count stays the same. Register the return to close the record. Lending C again creates loan 19 and preserves the earlier record in the graph and JSON export.

Choose a fictional reader before lending copy C. Try Anna first, then select Luca while loan 18 is open. The refusal identifies the current holder and leaves the catalogue intact. Return C and lend it to Luca. The reader nodes link to their individual loan records, and the history shows Anna’s closed loan 18 and Luca’s open loan 19. Older shared scenarios retain any loans whose reader was unrecorded.

To try reservation priority, lend C to Anna, select Luca and reserve C. Each open loan accepts one reservation from another reader. Return C and select Sara. Her attempted checkout identifies Luca’s reservation and leaves the catalogue intact. Select Luca to collect C. The reservation links the original loan, the copy, the reserving reader and the resulting loan. The export includes checks for the returned-copy and reader-match conditions.


## Source review

Compare an observed workbook or release JSON with an active registry release. Stage or amend source proposals in the ledger and review material evidence changes before publication. [Source review with pilot examples](https://openontograph.org/source-review/) · [Studio and registry API](../SOURCE-REVIEW.md)

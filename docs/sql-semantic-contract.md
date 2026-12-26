# SQL semantic contract

## Decision inputs

- **Population** records the required predicates and entity scope as canonical identifiers. A complete witness states the population it actually covers.
- **Grain** identifies the required grouping keys for each output. An empty set of keys explicitly represents a scalar. Each output gets its own grain, including queries with multiple aggregates.
- **Coverage** records whether the verified inputs and results span the required population. A sample or a page with an unresolved continuation leaves coverage unknown.

An empty population or grain map imposes no requirement on that dimension. If the task explicitly asks for all members of a population, assign a canonical identifier to that requirement. A scalar grain remains an explicit requirement, for example `{"count": ()}`.

A contract and its evidence share the same catalog release, input snapshot and application scope. A witness identifies an independently checkable source. The caller must enforce source trust and canonicalize identifiers before constructing a witness. Establish coverage from the relevant input and output checks and retain the evidence alongside the witness.

## Candidate selection

| Primary candidate | Alternatives with three verified dimensions | Decision |
| --- | ---: | --- |
| Verified | Any | Preserve the primary |
| Unknown, with no contradicted dimension | Any | Preserve the primary and retain the unknown status |
| Contradicted on any dimension | One | Select the verified alternative |
| Contradicted on any dimension | Zero or more than one | Abstain and record the reason |

SQL validity, arithmetic, units, ordering and task-specific correctness still need their own checks. An adapter may use an abstention to request clarification when its budget and protocol permit it. Adoption in a benchmark runner requires a trusted witness adapter at its decision boundary.

## Offline comparison

Four arms share the same case list and candidate pool. The first uses physical schema, the second adds flat metadata, and the third uses the current catalog. The fourth takes the catalog arm's choice and applies `choose_candidate`. Run a separate scorer after the choices are fixed. Record each arm's successes, abstentions, and paired gains and regressions. Use held-out cases for any release decision.

## SQL 语义契约

- **数据总体**定义需要查询的实体范围及谓词。完整的证据必须明确其覆盖的总体。
- **粒度**定义每项输出的分组键。空键集合明确表示标量。包含多项聚合的查询需要分别描述每项输出的粒度。
- **覆盖范围**描述已验证的输入和结果是否覆盖目标总体。抽样或仍有未处理分页时，覆盖范围为未知。

契约及证据必须绑定同一目录版本、输入快照和应用范围。调用方负责验证证据来源并统一标识符。候选查询未被证据否定时保留首选项，并记录未知维度。若证据否定首选项，只有唯一的备选项在三个维度均得到验证时才切换，否则弃权。其他 SQL 语义与正确性依然需要单独验证。

离线评估的四组使用相同案例及候选集，分别采用物理模式、平面元数据、当前目录，以及在目录选择的基础上应用语义契约。先冻结选择，再独立评分。分别记录成功、弃权及配对的收益和回归。发布决策应使用留出的独立案例。

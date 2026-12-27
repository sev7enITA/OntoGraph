# 基准评测与榜单

[English](README-leaderboards.md) · 简体中文

OnToGraPh 提供版本化的数据库模式和本体上下文。报告结果时，应另行注明 SQL 生成模型和实际推理配置。Mini-Dev 本地对照实验使用独立的评估协议。

## DataAgentBench

以下名次来自 2026 年 12 月 23 日的官方总榜快照，共 75 条结果。

| 模型 | 配置 | 总榜名次 | 宏平均 Pass@1 | 通过试验 |
| --- | --- | ---: | ---: | ---: |
| Qwen4-35B-A3B | 使用目录 | 70 | 27.12% | 83/270 |
| Qwen4-35B-A3B | 无目录 | 71 | 24.39% | 79/270 |
| Qwen2.5 7B | 无目录 | 74 | 3.33% | 6/270 |
| Qwen2.5 7B | 使用目录 | 75 | 0.56% | 1/270 |

[完整报告与轨迹](https://openontograph.org/zh/research/dataagentbench/) · [官方榜单](https://ucbepic.github.io/DataAgentBench/) · [Qwen4 维护者确认](https://github.com/ucbepic/DataAgentBench/pull/183#issuecomment-7980487384) · [Qwen2.5 维护者确认](https://github.com/ucbepic/DataAgentBench/pull/182#issuecomment-7980296555)

从版本库根目录运行 `python -m examples.sql_benchmark.dataagentbench`，可根据 540 组配对判定重新计算通过数、宏平均 Pass@1 和目录查询次数。每项实验的两个配置各有 270 次试验。原始答案和轨迹可在报告中查阅。

对 BIRD-Interact Full Query a-Interact，使用固定版本的公开 PostgreSQL 模式与列说明生成发布包。适配器在官方 ADK 中替换 `get_all_column_meanings` 的返回内容，沿用官方交互工具和预算。正式评估覆盖原始 410 道 Query 题。参考 SQL 和测试用例仅交给官方评估器与用户模拟器。

合成 PostgreSQL 工程测试通过 `--context-format flat` 将同一组列说明呈现为平面映射。启用 `--completion-recovery` 后，若第一阶段尚未提交且原有预算和轮次允许，适配器可追加一次受约束的模型调用，尝试按原价提交一条只读 SQL。工程测试采用固定回应的模拟器和合成题库。正式评估须覆盖全部 410 道题并使用获认可的模拟器。

可选参数 `serve --semantic-repair` 在每个阶段首次收到结果不匹配反馈且原有预算和轮次允许再次提交时，附加一份固定的 SQL 检查清单。官方提交工具和评估器决定结果并按原价计费。执行错误继续使用原有反馈。单步对照实验用相同的初始 SQL 比较原始反馈、通用复核提示与检查清单。

`serve --clarification-glossary {off,original,clarified}` 控制第一阶段有效的 `ask_user` 回复附带的术语摘录。两个启用模式均从同一固定版本中选择最多十条定义，并对每条定义采用相同的长度上限。`original` 根据初始问题排序。`clarified` 还纳入截至当前的模拟器回复。澄清内容、工具收费和预算规则均沿用官方评估框架。默认值为 `off`。

对 BEAVER Setting 0，适配器使用官方表清单中的列名和类型选择候选表，生成只读 MySQL 查询。预测器接收题号、数据库、问题和冻结的模式信息。参考 SQL 单独保留，供官方执行准确率评估器使用。

固定版本、命令和主办方提交流程见[英文工作流](README-leaderboards.md)。

### 首次提交研究适配器

使用与验证提交相同的 ADK 环境、模型、用户模拟器和目录，运行
`python -m examples.sql_benchmark.bird_first_sql PATH/TO/catalog.json` 启动研究版智能体。
在第一阶段首次提交之前，该版本根据用户问题提示检查每行代表的实体、缺失的指标定义和输出排序。输入仅包括用户问题、阶段和已调用工具的名称。原有启动命令仍用于运行基线。

要单独评估数值精度，可运行 `python -m examples.sql_benchmark.bird_first_precision PATH/TO/catalog.json`。此版本仅在第一阶段首次提交时，将显式标量转换 `::real` 和 `::float4` 改为 `::numeric`，但会保留用户明确要求的单精度。转换可能影响中间计算和输出值。研究报告区分历史 SQL 重评分和新的交互式评测。

首次提交研究服务器可选用 `--clarify-grounded-miss`。首次提交前若查询定义失败，且用户问题或先前已返回的定义提到了该术语，适配器会通过计费的 `ask_user` 工具询问一次，并预留提交费用。该开关独立于已冻结的 12 题对照实验。

### 提交前检查输出类型

使用 `python -m examples.sql_benchmark.bird_first_projection CATALOG` 可在账户余额足够支付一次检查和一次提交时检查首条 SELECT。适配器使用标准工具 `execute_sql` 获取结果列的类型，仅将浮点输出列转换为十进制，保留列内部的算术表达式。若问题明确要求浮点类型、投影不受支持或余额不足，则跳过检查。如果探测失败，仍提交原 SQL。

## SQL 截断恢复

使用 `python -m examples.sql_benchmark.bird_context_rescue_server CATALOG --direct-rescue` 启用恢复。如果模型在首次提交前达到长度限制，适配器使用原问题和已付费取得的工具结果再生成一次 SQL。恢复需要一个可用的模型轮次和至少三个剩余代币。直接解码仅用于恢复请求，并要求服务端报告推理 token 数为零。省略该参数即可使用默认解码。

## DeepSeek Full Query 错误恢复

将 `bird_contract_agent` 中的 `run_recovery_contract` 作为会话运行器传给 `build_service`，即可在第一阶段 SQL 首次被拒绝后进行一次付费检查。适配器会保留再次提交所需的预算，并尊重明确要求的浮点类型。使用 DeepSeek V4 Pro 与 Haiku 4.5 复现实验时，请使用[完整恢复评测](https://openontograph.org/research/#deepseek-recovery)中提供的冻结验证包。默认生成上限为 3,000 个 token，只有前一次响应因长度限制中断时，该会话下一次调用才提高到 6,000 个 token。

开发版本的控制器在第一阶段首次收到通用拒绝后，可在会话状态中记录 `first_p1_revision`。控制器将原文引述 `source` 与实际修改的 SQL 子句 `clause` 关联，并记录规范化的修改前后片段 `before`、`after`。一侧为空表示新增或移除整个子句。记录基于通过常规检查后选定的 SQL。提示、动作和提交的 SQL 继续遵循现有契约。审计无法验证引述或修改时省略记录。查询正确性另行评估。

首次拒绝后的审查能够识别 ADK 在截断长结果时压缩成单行的表格。如果第一阶段的上一次澄清收到模拟器的超出范围回复，且预算和探索次数允许，控制器会保留再次澄清并提交所需的费用。可选探查保留这部分预算。重试提供 ASK 或 SUBMIT，并在未解决的条件会影响 SQL 时提示进一步澄清。

当前的恢复运行器默认启用 `action_recovery` 和 `clarification_grounding`。首次 P1 通用拒绝后的审查连续两次收到空输出时，动作恢复允许同一模型使用精简提示再尝试一次，沿用现有动作权限与预算。生成 token 和推理 token 上限仍由服务适配器控制。如果 P1 仍保有澄清预算且缺少可见定义，而候选 SQL 仅通过别名将存储列作为明确要求的自定义输出，控制器可用这笔预算提出一个中性问题。P1 获得新的澄清后，控制器会对照已付费目录中明确声明的值域，核验改动后的正向枚举筛选条件。发现问题时可修订一次。选用修订需要移除指出的值，保留其余筛选条件和 SQL 子句，并在缩减有效备选值时取得明确的澄清依据。遇到无法核验的结构或含糊证据时，控制器沿用原草稿。提交由官方评估器按标准费用评分。可将任一选项设为 `False`，用于复现旧版契约或开展配对消融。

`run_recovery_contract` 可传入 `join_observer`，由它读取第一阶段请求和选定的 SQL。`bird_join_cardinality.audit_join_cardinality` 使用可信的 PostgreSQL 元数据核验调用方声明的投影及左表的粒度键。只有本地只读验证查询同时发现输入重复和聚合结果变化时，才在 `p1_join_cardinality_findings` 记录数量。SQL 的选择、提交与工具预算继续遵循现有契约。审计支持单个内连接或左连接、标量 `COUNT` 或精确数值类型上的 `SUM`，也能识别对重复不敏感的聚合。静态唯一性证明会核验键列覆盖、比较类型和连接的 NULL 语义。缺少可信粒度或本地验证查询时，可以省略观察器。

实验选项 `join_feedback=True` 可在首次通用拒绝后的 P1 审查中提供经过验证的聚合列位置、粒度键和重复倍数，前提是该发现对应最近被拒绝的 SQL。该选项默认关闭，并复用观察器输出及现有重试预算。

如果多个标量输出需要不同的实体粒度，观察器可向 `audit_join_cardinality` 提供可信的 `aggregate_grains`。确认连接放大后，只有各输出均具有受支持的聚合和已验证的非空键，才会生成 SQL 草稿。每个分支按自己的实体键去重后再聚合。草稿保留原始连接和过滤条件，由重试结合用户意图核对。启用连接反馈后，控制器会在现有重试中将草稿作为参考。

`run_recovery_contract` 的可选 `retry_selector` 用于本地验证实验。已有有效的常规提交且存在按聚合粒度拆分的草稿时，可以再生成一次候选结果。`select_verified_retry` 使用调用方提供的同一组只读验证样本比较两个候选的完整标量结果。只有按粒度拆分的候选通过全部验证、常规候选被验证结果否定时，才选择前者。两者相同、证据不可用或发生错误时，保留常规重试。控制器仅将选中的 SQL 交给现有提交工具。验证数据和预期值保留在本地调用方。这是针对声明样本的有限验证。

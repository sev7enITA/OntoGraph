# Zion 1.0.0 Python API 示例

[English](SDK.md) · [功能与发行指南](README.zh-Hans.md) · [生成的函数签名（英文）](../../API.md)

先下载[签名的 Zion wheel](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0)，按[验证和安装步骤](README.zh-Hans.md#安装与升级)安装。将两个脚本保存在 `ontograph-1.0` 环境所在目录，在该目录运行。示例只使用合成数据，无需 RDF 或 MCP。

```sh
ontograph-1.0/bin/python -I contract-demo.py
ontograph-1.0/bin/python -I ranking-demo.py
```

[契约脚本](../../../site/changelog/demos/contract-demo.py) · [预期契约 JSON](../../../site/changelog/demos/contract-demo.expected.json) · [排序脚本](../../../site/changelog/demos/ranking-demo.py) · [预期排序 JSON](../../../site/changelog/demos/ranking-demo.expected.json)

## 评估显式语义契约

`Contract` 声明发布版本、快照标识、范围标识、由稳定原子标识组成的总体、各输出的粒度键，以及是否要求完整覆盖。`Witness` 提供相同的上下文标识、来源标签，以及可选的总体、粒度和覆盖证据。调用方负责收集证据、核实其来源并填入标签。

| 检查 | 输入与结果 |
| --- | --- |
| 上下文绑定 | 缺少证据、来源为空，或版本、快照、范围不同时，三个维度均为 `unknown`。 |
| 总体 | 若契约声明了总体，比较完整标识集合。顺序和重复标识不影响比较。证据不全时用 `None`，不同的已证实集合返回 `contradicted`。 |
| 输出粒度 | 核对每个已声明输出的确切名称与键集合。缺少某一输出的证据返回 `unknown`，但其他声明输出发生冲突时返回 `contradicted`。标量输出需要明确提供 `()`。额外输出不参与评估。 |
| 覆盖 | 当契约要求完整覆盖时，`True`、`False`、`None` 对应 `verified`、`contradicted`、`unknown`。证据已绑定时，空总体、空粒度声明和可选覆盖各自视为已满足。 |

`evaluate_contract(contract, witness)` 返回包含 `population`、`grain`、`coverage` 的 `Assessment`。三项都通过才是 `verified`，任一冲突即为 `contradicted`。无效记录或参数类型会引发 `ValueError`。

`choose_candidate(primary, candidates, contract)` 需要调用方提供候选标识到证据或 `None` 的映射，主候选必须在其中。函数返回 `Selection(selected, reason, assessments)`。

| 主候选的证据 | 结果 |
| --- | --- |
| 全部通过 | 保留主候选，原因为 `primary_verified`。 |
| 无冲突，但证据不足 | 保留为提案，标记 `primary_unverified`。若调用策略要求验证，此状态仍未解决。 |
| 存在冲突，且只有一个备选全部通过 | 返回该备选，标记 `alternative_verified`。 |
| 存在冲突，且无备选通过或有多个通过 | 返回 `None`，原因为 `no_verified_alternative` 或 `ambiguous_alternatives`。 |

**合成示例。** 一月份开票与收款总额都为 €150，但总体和标识不同。将一笔 €30 收款移至二月，一月开票仍为 €150，收款变为 €120。所提供的收款证据满足现金契约，而发票证据与总体及粒度要求冲突。API 比较调用方提供的证据。它不解释请求、不查看 SQL 或其结果、不证明查询等价，也不核验证据真实性或授权执行。

## 根据本地证据为候选排序

在调用方控制的 SQLite 文件上创建 `PredictionStore`。用命名空间、发布版本、可见元数据和授权范围的 SHA-256 摘要创建 `PredictionScope`，其摘要还包含解析器模式版本。命名空间、插槽和候选项使用规范符号标识，签名和证据编号采用由 64 个十六进制字符组成的 SHA-256 摘要。

- `observe` 记录接受或拒绝信号，来源标签可为 `authorized_clarification`、`approved_definition` 或 `independent_semantic_check`。插入返回 `True`，完全相同的重放返回 `False`。无效输入或冲突的证据编号复用引发 `ValueError`。
- `view(scope)` 创建独立只读快照。`rank(slot, signature, candidates)` 按接受数减去拒绝数排列调用方提供的候选，排除已撤销证据。同分保留输入顺序，返回元组。
- `approve` 是显式写入。仅当范围内该插槽与签名没有有效批准，且匹配的已接受记录尚未批准时， `authorized_clarification` 或 `approved_definition` 记录才能激活。写入返回布尔值。`independent_semantic_check` 可改变顺序，但无法激活规则。`approved` 返回有效的 `(candidate, evidence_id)` 或 `None`。
- `revoke` 返回是否撤销了有效批准。此证据从未来快照的排序和批准中移除，现有快照不变。已撤销的证据无法再次批准。
- 存储需要文件路径，拒绝特殊的内存 SQLite 路径。调用方应处理 SQLite 读写和锁错误，核实来源并在存储之外授权每次写入。

排序示例记录一条调用方提供的合成信号后，`cash` 排到 `invoice` 前面，批准结果仍是 `null`。证据排序独立于语义契约评估、查询授权和模型训练。

[词汇表投影与集成顺序（英文）](../../AGENT-INTEGRATION.md) · [发布协议与授权（英文）](../../PROTOCOL.md)

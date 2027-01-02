# OnToGraPh · Zion 1.0.0

[English](../README.md) · [Italiano](README.it.md)

**管理业务定义的版本，验证应用是否按批准的定义运行。** OnToGraPh 是一个开源 Python 引擎，面向在多个应用和 AI 智能体之间共享术语与规则的团队。它把定义、来源、审批、允许访问的字段和实际行为证据连接起来。

[签名发行版](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [运行本地演示](../README.md#run-the-engine-and-studio) · [Zion 功能说明](releases/1.0.0/README.zh-Hans.md) · [文档索引](README.md) · [探索 Studio](#ontograph-studio)

## OnToGraPh Studio

**在 Studio 中建模流程和业务定义。** 使用 Process Modeler 编排活动和决策，使用 Semantic Studio 定义概念、映射字段并预览智能体可获取的受限词汇表。

[打开 Studio 导览](https://openontograph.org/zh/visual-studio/#interface) · [从签名的 Zion wheel 启动 Studio](https://openontograph.org/zh/try/) · [探索 Studio · Zion 1.0.0](https://openontograph.org/zh/changelog/#studio)

[![语义工作台图谱显示已入账收入、映射字段和检查器中的定义](../assets/studio/zion/graph.webp)](../assets/studio/zion/graph.webp)

*语义工作台 · 已入账收入及字段映射。截图为英文界面。*

### 发布流程

```mermaid
flowchart TB
    A["在 Studio 中建模"] --> B["审查与批准"]
    B --> C["激活并交付授权定义"]
    C --> D["观察并核对应用行为"]
```

交付回执记录应用收到了什么。独立测试记录应用在规定案例中的实际行为。撤回或恢复后需取得新的证据。

<details>
<summary>更多 Studio 截图</summary>

**流程建模器。** 编排活动并查看应用规则的决策节点。

[![流程建模器中的活动、决策节点及其连线](../assets/studio/zion/process.webp)](../assets/studio/zion/process.webp)

**字段映射。** 保存草稿前，先预览建议的字段映射。

[![将 SQL 字段映射到已入账收入概念的草稿预览](../assets/studio/zion/mapping.webp)](../assets/studio/zion/mapping.webp)

**受限词汇表。** 在合成练习中移除 `returns.status` 后，可用术语由五项减少为四项。

[![按获准列筛选的 SQL 词汇表预览](../assets/studio/zion/glossary.webp)](../assets/studio/zion/glossary.webp)

</details>

## 何时使用

商店在收到退货后才统计退货件数。数量和收货状态缺一不可。如果应用获准访问这两个字段，Zion 可以提供“已退回件数”的定义。如果应用只能访问数量，该定义将从它收到的词汇表中排除。[集成示例](AGENT-INTEGRATION.md)

在合成案例 **Aurora 21** 中，两个应用报告相同的发布版本，但独立测试发现 PMS 仍在使用上一版规则。交付回执记录收到的版本。行为观察记录特定测试中发生的结果。[案例与证据](wiki/AURORA-21.md)

使用 [Protégé](https://protege.stanford.edu/) 编辑 OWL 本体，使用 [Apache Jena](https://jena.apache.org/) 存储和查询 RDF 图，使用 [OPA](https://www.openpolicyagent.org/docs) 执行策略。需要审批业务定义、按应用限制交付范围，并追踪发布后行为时，可以使用 OnToGraPh。[工具定位与标准](wiki/MARKET-AND-STANDARDS.md)

Zion 加入语义契约功能，可根据调用方提供的证据检查数据总体、输出粒度及覆盖范围。它还利用本地 SQLite 证据为提供的候选项排序。排序、批准和 SQL 执行权限各自独立。[Python 示例](releases/1.0.0/SDK.zh-Hans.md) · [架构](ARCHITECTURE.md)

[OnToGraPh 学院](https://openontograph.org/zh/academy/) · [发布前研究影片](https://openontograph.org/zh/academy/race-to-the-top-10/) · [发行版验证](RELEASE-VERIFICATION.md)

历史 BIRD-Interact 结果 **85/410** 为作者自行运行的 **Result-Only (Unverified)** 结果。片中排名为作者当时的估算，与官方榜单名次分开。[BIRD 验证方法](BIRD-VALIDATION.md)

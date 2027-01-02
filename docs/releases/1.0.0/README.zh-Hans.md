# OnToGraPh 1.0.0 · Zion

[项目简介](../../README.zh-Hans.md) · [English](README.md) · [Italiano](../../README.it.md)

Zion 于 2027 年 1 月 1 日发布，是经签名的稳定版 Python 引擎，包含通过资格验证的核心及显式契约和候选证据 API。

[GitHub](https://github.com/sev7enITA/OntoGraph/releases/tag/v1.0.0) · [SourceForge](https://sourceforge.net/projects/openontograph/files/python-engine/v1.0.0/) · [公开验证记录](https://github.com/sev7enITA/OntoGraph/actions/runs/53130906824)

## 稳定软件包新增功能

- **类型化语义契约评估与候选选择。** `Contract`、`Witness` 和 `evaluate_contract` 比较绑定到发行版、快照和范围的总体、各声明输出的粒度及覆盖。状态有 `verified`、`contradicted` 与 `unknown`。`choose_candidate` 保留没有冲突的主候选，并明确标识证据不足的情形。主候选存在冲突时，仅在恰有一个已提供且完全通过验证的备选时才替换。无备选通过或有多项通过时，不选择任何候选。[标签中的实现](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/ontograph/semantic_contract.py)
- **本地参考排序与显式批准记录。** `PredictionStore` 按 `PredictionScope` 保存调用方证据，独立视图以接受数减去拒绝数为候选排序，同分保留输入顺序。批准和撤销需单独操作，调用方核实证据并授权写入。[标签中的实现](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/ontograph/sql_prediction.py)
- **配套词法证据工具。** `ground_scoped_sql_request` 从已授权且固定版本的词汇表和调用方可见字段中提取参考项与候选。调用方核实所提供词汇表上下文的授权，词法匹配只提供可供审查的线索。[标签中的实现](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/ontograph/sql_grounding.py)
- **可选 SHACL 重放修正。** Zion 避免复用先前图的空白节点消息文本，保持冻结报告、推理配置和零目标规则的既有约定。[标签中的回归测试](https://github.com/sev7enITA/OntoGraph/blob/v1.0.0/tests/test_semantic_release.py)

[使用已安装的 wheel 运行两个合成示例](SDK.zh-Hans.md) · [生成的 Python API（英文）](../../API.md)

## 功能一览

| 工作环节 | 稳定引擎支持的能力 | 状态与范围 |
| --- | --- | --- |
| 为含义建模 | 通过稳定标识、嵌套属性和有范围的控制项定义词典、分类体系及类型化图。在本地工作台编辑草稿，以 XLSX 或 JSON 交换。 | 延续既有功能。本地草稿与登录后试点工作区各自遵循其权限。 |
| 追溯与审查 | 对照观测来源和当前版本，检查变更与可能受影响的应用，暂存提案并保留修订。指定审查员按人数要求批准或提出异议，发布者激活符合条件的候选。 | 延续既有功能。暂存、审查和激活是独立的操作。 |
| 验证与批准 | 查看 RDFS 或 OWL 2 RL 推理结果，重放冻结的 SHACL 报告，检查覆盖和零目标。按要求为不兼容的类型化字段变更附上版本化迁移说明。OPA 和 CI 回执可补充证据。 | RDF 为可选工具，OPA/CI 为外部集成。物理变更由数据库负责人实施。 |
| 评估契约与候选证据 | 根据所提供的证据作出类型化评估与选择。从本地 SQLite 证据为候选排序，单独记录显式批准。 | 新增核心 API，依赖调用方证据，不授予执行权限。 |
| 交付获批范围 | 按应用交付软件包与摘要。可选只读 MCP 提供 `release_info`、`consumer_rules` 与 `sql_glossary`。完整映射必须同时符合请求列、应用登记授权和服务器上限。 | 延续既有功能。旧注册库无已存词汇表授权时，初始范围为空。行访问和查询权限另行管理。 |
| 观测应用行为 | 记录交付回执与独立探测，关联激活、阶段、时间、时效及证据引用。`verified`、`mismatch`、`unproven` 仅对应登记案例。 | 延续既有功能。回执证明交付，独立探测评估应用行为。业务结果和外部证据保管另行核实。Zion 不保证冲突证据裁定与顺序无关。 |
| 撤回与恢复 | 停止提供已撤回软件包，按阶段核对应用。恢复精确历史载荷时重新审查、激活并获取新证据。 | 延续既有功能。已证实的停用记录为 `withdrawal_verified`，无法观测的停用状态仍未证实，外部影响需另行处置。旧程序回滚使用备份。 |
| 验证供应链 | 验证 wheel、源码包、清单、ZIP 和标签签名，查看构建证明与公开镜像核验。基础包可用 Python 3.10+ 和 SQLite 离线安装。 | 稳定发行版。RDF/MCP 可选，OPA 为外部集成。 |

Zion 交付 Python 核心。工作台延续建模、草稿比较、来源审查及注册中心回执和探测流程。类型化契约和候选排序示例通过 Python 使用。发布包不包含类型化语言或地区解释、自动语义消歧、对话澄清、独立 SQL 证明、SQL 执行授权、EQSI、SEG 或基准测试运行工具。研究影片是发布前工作，候选版本结果仅对应影片中所述设置。

## 安装与升级

基础包要求 Python 3.10 或更高版本及标准库 SQLite，无第三方运行时依赖。RDF/SHACL 和 MCP 分别通过 `rdf` 和 `mcp` 可选依赖启用。OPA 是单独安装的外部可选集成。需要精确重放历史 SHACL 摘要时，使用已审核的依赖版本。

1. 先核验签名、清单及软件包字节。[发布验证指南](../../RELEASE-VERIFICATION.md)
2. 记录当前软件版本、激活版本、事件链末端、授权及使用方固定的版本摘要。使用 SQLite 备份接口生成一致的备份，并保留旧版安装包。
3. 在独立环境中从已验证的 wheel 安装，离线使用可选扩展时使用已审查并固定的依赖。

   ```sh
   python3 -m venv ontograph-1.0
   ontograph-1.0/bin/python -m pip install --no-index --no-deps ./ontograph-1.0.0-py3-none-any.whl
   ontograph-1.0/bin/python -m ontograph demo
   ```

4. 先在备份副本上运行示例，核对有效载荷、交付摘要、事件历史及授权。验证覆盖了 0.1.0、0.2.0、0.3.0 和 0.3.1 的 `ontograph.release/1` 测试注册库。没有已存授权的词汇表默认范围为空。
5. 保留旧环境，直至使用方固定版本及回读结果与预期一致。[来源审查](../../SOURCE-REVIEW.zh-Hans.md)

## 回滚

**在当前引擎中恢复有效载荷。** 保留现有事件历史，撤回当前激活并完成核对。提交历史有效载荷的原样恢复提案。按流程审核并生成新的激活记录，重新固定使用方版本，取得新的签收与独立观测。

**恢复旧版引擎。** 暂停变更并保留当前注册库与使用方记录。用原版本打开经核验的升级前备份副本。检查目标版本、授权及事件链末端，按需重新固定版本并回读。单独核对备份后产生的事件与签收，再恢复运行。此流程使用备份副本。

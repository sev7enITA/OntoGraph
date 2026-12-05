# SQLite 术语表试验

[English](README.md) · 简体中文

这个试验比较同一模型使用三种输入时生成 SQL 的准确率：仅数据库模式、模式加现行术语表、模式加历史术语表。仓库、业务定义和审批记录均为合成数据。

有关向 BIRD-Interact 和 BEAVER 公开排行榜提交评测，请参阅[评测适配器](README-leaderboards.zh-Hans.md)。

## 运行试验

从仓库根目录运行。使用 Python 3.10 或更新版本，并在 LM Studio 中启动与 OpenAI 兼容的本地服务。填写服务提供的模型 ID，并指定一个新目录。

```sh
python3 -m examples.sql_benchmark.run \
  --model qwen2.5-3b-instruct \
  --output out/sql-glossary-local
```

参数 `--prepare-only` 仅生成试验清单并验证预期结果。参数 `--limit 3` 可用于验证连接与评分。Gemini 4 的高推理级别调用示例见[英文版](README.md#run-the-pilot)。

## 适配器和评分

`ontograph.sql_context.project_sql_context` 根据调用方保存的发布摘要校验导出包。适配器沿 `mapsTo` 关系读取概念、定义、别名和实际列名。若任一映射列不在允许的集合内，则省略整个概念。输出包含发布摘要及生效时间。调用方负责选择适用版本和控制术语表的分发权限。

30 道题包括 12 道定义已变更的题、8 道定义未变的题和 10 道可从数据库模式直接回答的题。三个试验组使用相同问题、数据库模式、说明和模型参数，每次调用使用独立会话。生成的 SQL 必须在三个只读 SQLite 快照中得到与参考查询相同的列数和结果多重集，重复行计入。模型看不到参考 SQL 和预期结果。

`manifest.json` 保存设置与摘要，`predictions.jsonl` 保存每次响应，`report.json` 保存完整试验的合计和逐题变化。可用 `python3 -m examples.sql_benchmark.replay out/sql-glossary-local` 重评分，检查接受直接返回的 `SELECT` 或 `WITH` 语句后，结果是否受输出格式影响。

## 2026 年 11 月 30 日的本地结果

| 模型与运行环境 | 仅数据库模式 | 历史术语表 | 现行术语表 |
| --- | ---: | ---: | ---: |
| Qwen2.5 3B Instruct · LM Studio | 7/30 | 8/30 | 17/30 |
| Qwen2.5 7B · Ollama | 14/30 | 16/30 | 26/30 |

与仅提供数据库模式相比，3B 模型有 11 题改善、1 题退步，7B 模型有 12 题改善。接受直接输出的 SQL 后，3B 模型三个组的成绩分别为 8/30、11/30 和 20/30，7B 模型的成绩保持一致。Gemini 4 Neon High 审阅了试验方法。最终快照改变了不同市场的客户数量，以减少错误查询碰巧返回正确结果的情况。

本次试验覆盖一个合成仓库中的五个术语。外部基准需要额外的独立问题、未见过的模式、预先锁定的数据和模型设置，以及官方评分器。[BIRD Mini-Dev](https://github.com/bird-bench/mini_dev) · [BIRD-Interact](https://bird-interact.github.io/)

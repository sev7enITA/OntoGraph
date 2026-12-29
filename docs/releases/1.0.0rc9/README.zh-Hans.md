# OnToGraPh 1.0.0rc9

[English](README.md)

RC9 的首条 SQL 语言观察功能新增西班牙语和德语，与英语、意大利语和法语共同使用。`request-lexical-v2` 记录语法线索、混合语言片段、不确定结果和启发式置信等级。术语片段与整句判断分开。观察功能以影子模式运行，保留原始提示、SQL、工具动作和预算。

离线验证包括 50 条单语请求、10 条混合语言请求和 15 条中性或超出范围的样例。每种语言均为 9 条正确、1 条不确定、0 条误判；10 条混合请求全部正确。18 项配对 SQL 验证没有丢失已有通过结果。SQL 验证复用了给定的类型化计划。Tencent 盲测仍固定在 `6c80c9a`。

测试请使用 [发布分支](https://github.com/sev7enITA/OntoGraph/tree/release/1.0.0rc9) 或 `v1.0.0rc9` 标签。首条 SQL 适配器位于源码目录 `examples/sql_benchmark`。

```sh
uv sync --group quality
uv run --offline --group quality python -m unittest discover -s tests -p 'test_bird_language_observer*.py'
```

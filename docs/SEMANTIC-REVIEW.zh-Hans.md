# 语义发布审查

在本地比较草稿与基准版本，检查新增或失去的显式三元组与推理结论，并找出可能受影响的应用及其验证用例。

```sh
uv run --extra rdf python -m ontograph demo --semantic --report aurora.json --html aurora.html --language zh-Hans
uv run --extra rdf python -m ontograph studio
```

在 Semantic Studio 中选择 **Semantic review**，将语言切换为 **简体中文**，然后选择 **运行 Aurora 21**。该假设变更使物业单元被推断为楼宇记录。显式图符合 SHACL 约束，加入 RDFS 推理结果后则存在违规。应用模拟独立记录 CRM 与 PMS 的实际判定及撤回验证结果。

- **与草稿比较**支持 RDFS 和 OWL 2 RL。报告绑定模型摘要、附加公理摘要和推理引擎版本，可下载审查证据。
- **暂存 RDF 词汇**支持本地 Turtle 或使用内联上下文的 JSON-LD。预览显示映射与未映射的三元组，应用到草稿后需要人工确认来源。
- **查询指定发布版本**使用已导出的发布包与独立保留的预期摘要，支持本地 SPARQL SELECT 和 ASK。
- **发布前验证**可为候选版本固定 SHACL 约束、数据图配置和附加公理。批准和激活均需要与冻结报告一致的合规结果。
- **只读 MCP**仅提供当前激活且摘要匹配的发布版本、与应用匹配的规则和授权列范围内的术语。注册中心管理员为应用凭据授予列权限，MCP 服务可进一步缩小范围。撤回版本后，后续请求会被拒绝。

[完整命令、协议说明与独立证书验证](SEMANTIC-REVIEW.md)

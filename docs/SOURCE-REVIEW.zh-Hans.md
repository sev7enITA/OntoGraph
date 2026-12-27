# 在工作室审查来源

将注册中心的当前发布版本与观测到的 OnToGraPh 工作簿或发布 JSON 比较。使用 `python3 -m ontograph studio --registry REGISTRY.sqlite` 启动工作室，打开 `/governance` 中的**来源审查**。输入角色令牌，选择观测文件或比较工作室草稿。结果会显示基准的激活编号和发布摘要。

- **比较来源。** 按模型标识对齐定义、别名和关系，找出可能受影响的流程、控制项和应用。仅修改发布日期不会生成提案。
- **暂存提案。** 作者保存来源引用和观测草稿。修订产生关联到原提案的新草稿。审查员可拒绝提案并记录理由。作者可以指定审查员和批准人数，把草稿提交为候选版本。当前的 SHACL 和 CI 要求继续适用。
- **审查证据。** 工作室并排展示旧证据和观测证据，标明关联规则、节点以及依据失效的裁定。只改变观测时间的情况会单独标注。结果使用上传的来源模型。

## 登录在线工作室

使用已获试点权限的账户登录，在 [Aurora 21](https://openontograph.org/OntoGraph/decisions/?lang=zh-Hans&workspace=source-aurora-21#source-review) 或[私人图书馆](https://openontograph.org/OntoGraph/decisions/?lang=zh-Hans&workspace=journey-personal-library#source-review)中打开**来源审查**。查看者可以比较来源和阅读提案，编辑者可以暂存变更、修订提案和创建候选版本，指定审查员可以批准或提出异议。激活仍遵循现有的发布流程。

**Aurora 21** 案例比较建筑定义，追踪修订提案和候选版本。**私人图书馆**案例比较借阅交接证据，其中定义保持一致。

[带有工作室截图的示例](https://openontograph.org/zh/source-review/) · [角色与 API 参数](SOURCE-REVIEW.md)

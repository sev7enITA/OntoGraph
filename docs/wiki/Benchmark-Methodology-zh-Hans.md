# OnToGraPh 的 BIRD-Interact 评测方法

五个 SQL 智能体在相同的十二道题上完成测试，用户模拟器均为 Haiku 4.5。Opus 5.5 答对五题，Kimi K3.1 Pro 和 DeepSeek V4 Pro 各答对三题，DeepSeek V4.1 Flash 答对两题，GLM 5.3 答对一题。Qwen3.8 27B 仅有两题得到有效评分，两题均未提交 SQL。考虑实测成本后，作者选择了 DeepSeek Pro。[各模型的优点、局限及成本](https://openontograph.org/zh/research/paired-sql-agents/)

![十二题配对评测的首次提交与第一阶段成绩](https://openontograph.org/research/methodology/model-screen.png)

## 如何从错误追踪到适配器修改

对比早期 Qwen 和 DeepSeek，发现有 24 道题由前者答对、后者答错。逐题检查发现数值类型、单位、符号、输出列、行粒度、过滤范围、事件顺序和未提交等差异。三个已有提案只改变输出数值类型即可通过回放。新系统使用付费类型检查，并在生成截断后调整下一次的长度上限。24 道题中有 11 道在新的完整会话中通过。知识图分别记录观察、单独干预与后续结果。[24 题记录](https://openontograph.org/research/deepseek-recovery/regressions.csv) · [证据图 JSON](https://openontograph.org/research/methodology/discovery-graph.json)

![从模型观察到验证结果的四条路径](https://openontograph.org/research/methodology/discovery-map.png)

适配器冻结后，团队又审计了最先完成的 94 题，其中 70 题失败。15 题有得到回放验证的充分解释。第 85 例包含五个表和五条外键，箭头指向父表。候选 SQL 只使用其中三个表。改变一个条件常量，这个提案便在同一数据库中通过。[94 题审计记录](https://openontograph.org/research/deepseek-recovery/checkpoint94.csv)

![第 85 例的匿名化外键图](https://openontograph.org/research/methodology/case85.png)

DeepSeek 和 Haiku 组合在 410 题上的成绩由 64 题提高至 82 题。35 题由错变对，17 题由对变错，47 题两次均答对，311 题两次均未通过。所有题目此前都已评估；独立排名由 BIRD 确认。[研究及图表](https://openontograph.org/zh/research/#methodology) · [英文论文](https://openontograph.org/research/ontograph-text-to-sql.pdf)

本地 LM Studio 中的 Qwen3.8 27B Uncensored 对论文提出四项质疑，涉及事后选型、同时修改多个部件、外键图的因果解释，以及回放和独立重复实验的区别。核对协议后，64 到 82 题的两次实验均使用相同的 Haiku 模拟器。

## 排除 24 道开发题后，差异有多大？

其余 386 题均在以前的评估中出现过。早期配置答对 64 题，调整后答对 71 题，24 题由错变对、17 题由对变错。配对差异为 +1.81 个百分点，按 22 个数据库重采样的描述性 95% 区间为 −1.88 至 +5.93。全部 410 题的差异为 +4.39 个百分点（+0.75 至 +8.33）。[数据](https://openontograph.org/research/methodology/paired-sensitivity.json) · [离线验证脚本](https://github.com/sev7enITA/OntoGraph/blob/main/tools/verify_bird_paired_results.py)

Inkling 最终方法审查记录了重试计数、新的 SQL 回放抽查和排名对比的适用范围。[阅读英文审查记录](https://github.com/sev7enITA/OntoGraph/blob/main/docs/BIRD-FINAL-AUDIT.md)

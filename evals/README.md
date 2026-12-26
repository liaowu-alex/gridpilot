# 费用补录与审批分流示例

从项目根目录运行 `python3 regress.py --export-demo bundle.json`，得到可在界面导入的完整对照包。查看[评测集构建与离线重放教程](../docs/EVALS.md)了解预期结果和故障测试。

| 文件 | 用途 |
| --- | --- |
| [dataset.json](dataset.json) | 7 条独立编写的输入与验收标准。例程只拿每例编号、输入执行，评分器另读标准。 |
| [v1](prompts/v1.txt)、[v2](prompts/v2.txt)、[v3](prompts/v3.txt) | 系统提示词原文。第二行从原样返回改为合并票据字段，第三版只补缺失的费用。 |
| [报销分流](skills/route/SKILL.md)、[核验金额](skills/validate/SKILL.md)、[元转分](skills/to-fen/SKILL.md) | 三级调用中的退回方式、金额下限与换算系数。 |
| [匹配审批档位](skills/approval/SKILL.md)、[limits.csv](skills/approval/limits.csv) | 唯一允许的表和行键。区间单位为分，两端包含，空上限表示不封顶。 |

[演示程序](../app/scenarios.py)只读取随包文件，按固定逻辑处理 Skill 头部参数和提示词中的指定指令。它不会运行任意 Markdown、请求大模型或发起真实审批。自己的业务数据请按[回归协议](../docs/regression-schema.md)另建对照包。

## 本地模型实测

保留 v1 到 v3 的确定性回放。另附 [v4 补录](prompts/v4.txt)、[v5 分流](prompts/v5.txt) 和 [v6 分工](prompts/v6.txt)。v6 保存按任务选择的两份指令原文，fill 使用 v4，route 使用 v5。模型推理只由显式运行的 [本地采集脚本](../tests/probe_ollama.py) 触发。

[查看五次对照与复现命令](../docs/verification.md#回归测试发现了什么)。可以在评测中心的回归测试页导入相应 JSON，对照 v5 的关键退步和 v6 的修复。导入会在当前工作区留档，建议在测试环境操作。

---
name: 匹配审批档位
description: 查审批权限表并返回唯一命中的处理方式。
lookup: 审批权限
table: skills/approval/limits.csv
---

金额单位为分。上下限均含端点，空上限表示无上限。必须记录命中行的 row。
命中「免审」由报销助理登记，命中「复核」则先移交财务专员，由其建立待审单。

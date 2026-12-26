---
name: 核验金额
description: 将人民币金额统一到分，按最低金额检查能否报销。
minimum_fen: 0
---

调用「元转分」后，再用整数分与 minimum_fen 比较。等于下限时允许分流。

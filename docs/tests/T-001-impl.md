# T-001 按轮次对照图片、视频并复核 实现记录

- **测试文档**　[T-001.md](T-001.md)
- **怎么补**　后续复验向上追加变化和证据，保留本次结果。
- **对不上的地方**　按下表逐项登记。首次补录之前的过程无法由本轮复跑还原。

---

## 第 1 次补录　2026-12-26，2.5.2 工作副本

2026-12-26　2.5.2 事后补录。按当前需求整理已有用例与本轮复跑证据。未改测试代码，不追认开发前写过测试文档。 [原验收记录](../../.sdd/test-reports/T-001.md) 只作历史参考。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 环境 | Python 3.13.4、Flask 3.1.3、SQLite 3.49.1、Node v24.14.0 | 项目根目录，临时库或内存夹具 |
| 素材限制 | 每侧一次，每个文件最多 32 MiB。PNG、JPEG、WebP、MP4、WebM | app/media.py |
| 来源 | 本地测试仅 T-10446 第 1 轮。上传和执行端上报单独标识 | app/media.py、demo-media/ |
| 复核 | 结论为布尔值，意见必填，最长 1500 字符 | app/quality.py、docs/tech-spec.md API-003 |
| 模型调用 | 0 次。温度、远程超时、模型重试均不适用 | 本地自动化 |

### 功能里的规则

- **两侧元数据**　input、output → quality.read、记录与轮次。file、id、task、attempt → 权限、成功轮次、路径、文件名、类型、字节和空槽。
- **媒体响应**　Range → 单段合法范围并逐次鉴权。画面、声音 → 不查创作质量。
- **复核决定**　id、passed、note → quality.review、未复核、意见有效，图生视频通过时两侧完整。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档里有没有 | 处理 |
|---|---|---|
| input、output。返回 name、mime、size、source、url。未上传的侧为空，匿名 401。 | 有，两侧元数据 | 一致 |
| file、id、task、attempt。保存对应侧。拒绝错轮和覆盖，保留旧文件。 | 有，两侧元数据 | 一致 |
| Range。整文件 200，分段 206。越界 416，未登录 401。 | 有，媒体响应 | 一致 |
| 画面、声音。原生播放或放大。解码失败显示原因。 | 有，媒体响应 | 一致 |
| id、passed、note。写入人、时间和决定。重复或缺侧通过返回 400。 | 有，复核决定 | 一致 |

### 复跑结果

在项目根目录执行 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -v`。首次全量 191 项中 4 项失败，涉及并行开发中的 T-012 暂缓汇总与筛选。变更后全量重跑 191/191 通过，耗时 41.791 秒，无跳过。首轮和复跑的区别见[集成记录](../../.sdd/test-reports/test-T-004.md)。

相关模块包含 `test_media.py` 9 项、`test_quality_flow.py` 11 项、`test_render.py` 2 项。不同任务引用相同测试，不重复计入全量。

| 用例 | 关联 | 本轮自动检查结果 | 证据（tests/ 下） |
|---|---|---|---|
| 001-01 | AC-101 | 通过。两侧来源和 PNG 一致，其他记录为空。历史解码见 independent.md 第 01 项。 | test_media.py::test_demo_only_preset_and_reset |
| 001-02 | AC-102 | 通过。分段和拒绝状态符合预期，重开临时库后原图一致。 | test_media.py::test_real_round_permissions_ranges_review_and_restart、test_worker_credentials_attempt_output_and_revocation、test_no_links_outside_paths_special_files_or_large_files、test_format_size_and_path_fail_closed |
| 001-03 | AC-103 | 通过。缺侧被拦截，补齐后 operator 的决定保留，并发仅一条事件。 | test_media.py::test_real_round_permissions_ranges_review_and_restart、test_review_freezes_empty_slot，test_quality_flow.py::test_competing_reviews_commit_one_outcome_and_one_event |

自动化范围内未发现待用户决定的规则差异。未复验视频控件、首帧观感和窄屏布局。缺少开发前档案，无法比对历史原始测试快照。旧版首帧解码和拖动记录见[历史报告](../../.sdd/test-reports/independent.md)及 T-001 原验收记录。

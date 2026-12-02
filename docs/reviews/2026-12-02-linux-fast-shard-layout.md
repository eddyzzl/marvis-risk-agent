# Linux 快速测试分片归属

八个 Linux runner 的每个测试文件只归一片。调度表的 `shard_8` 列记录已测文件的归属，取值 1–8。新增文件按估计耗时从高到低分到当前负载最轻的片，删除文件不计入负载。没有对应分片数归属列的调度表继续按耗时分组。每片在日志中输出各文件的 setup、call、teardown 合计秒数，前缀为 `shard_file_seconds`。

首轮八片的测试步骤合计 17,877 秒，极差 974 秒。第二轮按加权耗时对全部文件重新排序，1,124 个有 fast 用例的文件中有 986 个换片。合计增至 18,993 秒，极差增至 1,268 秒。第二轮最慢片中，25 个可跨轮匹配的慢阶段耗时比中位数为 1.55。两轮采用相同运行器标签，耗时仍有波动。[首轮 Ubuntu 原始记录](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46834829933) · [第二轮 Ubuntu 原始记录](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46847674048)

### 重建第三轮归属

在首轮提交 `ca46bc1e` 对完整仓库测试文件调用当时的 `balanced_file_groups(repository_test_files(root), 8, root=root)`，使用其默认计时表，以一为起点编号。对 Linux 调度表中列出的 1,124 个文件保留这个编号，再应用以下八处调整。表中的秒数延用首轮 Linux 的文件成本估计。

| 测试文件（位于 tests/） | 首轮 | 第三轮 |
| --- | ---: | ---: |
| test_runtime_domain_archives.py | 3 | 4 |
| test_runtime_fault_archives.py | 6 | 4 |
| test_fitted_input_time.py | 2 | 3 |
| test_modeling_reason_delivery.py | 2 | 3 |
| test_reviewed_reject_inference.py | 2 | 8 |
| test_runtime_normal_monitoring.py | 6 | 5 |
| test_strategy_asset_stability.py | 4 | 3 |
| test_strategy_model_evidence_tool.py | 1 | 5 |

前两处让同一个 pytest 进程的消费者共用 session fixture。第 4 片已有 `test_formal_core_native_archives.py` 和 `test_formal_safety_adapters.py`，分别覆盖 `actual_archive`、`actual_refit_archive` 及 `core_originals`。第二轮仅建模与监控等五个参数的两组重复 setup 就分别占 413.59 和 344.71 秒。module 级 fixture 仍按原作用域初始化。

其余六个文件用于平衡两轮观察到的负载。候选文件要求两轮成本都至少 24 秒、两轮成本比在 0.72–1.40 之间，且有一轮在实际 pytest 慢 call 阶段中可直接计得至少 12 秒。用两轮 Linux 进度区间、每片 25 个有精确耗时的阶段和原有逐例 JUnit 记录估算文件成本。分别按两轮成本估计回放，并在每轮同时考察共享收益为零和共享一次的情景。在四种情景的极差均不超过 520 秒的约束下，优先最少迁移文件。两个成本模型得到的分片极差分别约 493 和 490 秒。15 分钟门槛由使用该表的 GitHub Actions 实跑核定。

### 第三轮实测与第四轮调整

第三轮八片均通过，测试步骤合计 17,577 秒。第 6 片最慢，耗时 2,606 秒，第 2 片最快，耗时 1,612 秒。实际极差 994 秒，距 900 秒目标还差 94 秒。第 4 片的 `test_formal_core_native_archives.py` 在 setup 上用了 362.1483 秒，同片的 `test_runtime_domain_archives.py` 仅用了 0.0054 秒。[第三轮 Ubuntu 原始记录](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46859801774)

重建第四轮归属时，先使用上表的第三轮布局，再把 `test_model_score_evidence_tool.py` 从第 6 片分给第 2 片。该文件第三轮的 setup、call、teardown 分别是 0.0228、212.8821、0.0050 秒。对两个已在第三轮采得耗时的新文件，将原有归属写入调度表。`test_reject_inference_fit_scope.py` 保留在第 8 片，`test_stress_risk_presentation.py` 保留在第 2 片。这样 1,126 个第三轮 fast 文件中只有一个换片。

按第三轮的实测文件耗时平移，预计极差 699 秒。第 6 片和第 2 片的慢阶段与第一轮相同阶段相比，耗时比中位数分别是 1.354 和 0.748；以两者之比估算文件移到第 2 片后的耗时，预计极差 794 秒。按第一、二轮的文件成本估计回放，对应极差约 518、770 秒。验收使用第四轮测试步骤的实际起止时间。

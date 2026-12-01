# P4-1：Tool 到 Workflow 的可达性审计与最小接线设计

初始日期：2026-11-13。审计工作树：`risk_manager`，分支 `codex/audit-plan-development`，初始代码基线 `9e9f00848138b7a6a9d193748fd1438e8086f216`。首轮是实施前设计，后续实施及当前处置见文末；开篇计数与基线定位保留历史口径，不作为当前状态。

## 一页设计

**不能把“未出现在模板步骤中”直接算作“用户不能使用”。** 实际加载的 85 个内置 Workflow 直接引用 117 个不同 Tool；156 个 manifest Tool 中有 39 个未被直接引用。所有内置步骤的 `granted_tools` 合计为 0，没有隐藏的内置子 Agent 授权覆盖。39 项进一步分为：

| 分类 | 数量 | 当前结论 |
| --- | ---: | --- |
| D：动态组合已覆盖 | 2 | 建模交付经 `post_training_action` 执行同一底层能力；不补重复模板 |
| S：专用入口已存在 | 8 | Draft HTTP 5、候选稳定性命令/API 2、决策反馈治理调度 1；保留各自执行边界 |
| G：通用规划候选 | 20 | 在启用且版本兼容的 Tool catalog 中可供通用规划选择；未找到该 Tool 的标准对话模板步骤，部分能力已有更高层入口 |
| B：标准入口缺口 | 4 | strategy 诊断 3 与业务上下文绑定 1；通用建计划明确拒绝非受信 strategy 计划，不能算作自由 LLM 可达 |
| T：测试工具 | 5 | `_sample` 故障、超时、随机和资源测试工具；不作为产品补齐目标 |

因此当前需逐项作产品处置的是 **24 个原子 Tool**，不是新建 39 个模板；其中 20 与旧记录中的“20”数值相同，**不代表已恢复旧清单或旧统计口径**。没有可复核的旧逐项清单，不回填历史结论。

**入口契约。** 普通任务对话按已识别任务/请求选择固定模板，走 `PlanDriver.start → Planner.from_template → PlanValidator → Executor → ToolRunner`。另有通用 `POST /api/tasks/{task_id}/plans` 的新颖意图走 `Planner.generate → PlanValidator`，经过策略入口限制、读权限检查、计划确认及执行；catalog 可见只是候选资格，不证明 LLM 一定选中、参数足够或实际执行成功。专用 HTTP/调度/命令路径单独记账，不伪装成同一模板链路。

**最小实施顺序。**

1. 先补 B 类三个只读诊断的受信领域请求与小模板，以及 G 类独立分群诊断、CSI 趋势的显式入口。请求只接受确定的操作枚举和任务内证据引用；服务端绑定数据/模型身份，缺关键语义先澄清。结果沿已有对话结果卡片呈现。
2. 再补六种可复用特征预处理（数值/类别 WOE、One-hot、标准化、缺失填补、截尾）。用每种操作固定 ToolRef 的小模板，组合时显式串联上一步 `result_dataset_id`；拟合范围、列、方法和顺序可审阅，训练参数可回放。日期衍生优先复用已有显式 recipe 的特征衍生入口。
3. 拒绝推断、校准、坏定义建议、业务上下文绑定分别做有语义约束的入口：推断假设不能变成观察标签；校准拟合与评估口径不能混写；定坏建议不能自动采用；独立业务声明保留现有人工决策门。实现不得仅在宽泛关键词中注入 Tool 名称。
4. Excel/字段信息/对齐/格式/去重等与现有入口重叠的能力，先按下表登记“复用”或“有差异才补”，不为了降低静态差集重跑导入、拼接或数据加工。D/S/T 类本轮不新增模板。

**安全与验收。** 所有新模板仍经过 `PlanValidator`，不放宽通用 strategy 拦截、不引入新 runtime。任务、数据字节、模型/样本版本与当前 workspace 状态由平台绑定；业务阈值、日期和推断假设来自明确请求，不能由 LLM 补成事实。最小验收是“用户请求 → 正确模板/澄清 → 真实 ToolRunner → 结构化结果/产物”，并覆盖缺参、跨任务、源变化、非法 fit、拒绝/过期确认不产生副作用。纯函数或 schema 单测不能替代这条入口证据；本次只完成静态盘点和设计，尚未执行新增入口验收。

## 全部 39 项处置表

下表的“必需”先列 manifest 必需项，再列实现中的关键前置；并非只满足 JSON schema 就能执行。G 表示通用规划的潜在执行路径，不能标成普通对话已支持。风险和最小措施合列，避免把同一事实重复计算为多个缺口。

### D：动态组合已覆盖（2）

| Tool | 必需输入及执行前置 | 当前入口、风险与最小处置 |
| --- | --- | --- |
| `modeling.export_pmml` | `artifact_id`；任务内模型及实验，模型能力支持 PMML | 三个建模模板的 `post_training_action.actions` 已包含导出，使用相同 `_pmml_path`。保留原子 Tool；不加自动重复导出。native-only 模型的 `skipped` 及原因不能报成失败或成功导出。 |
| `modeling.handoff_to_validation` | `experiment_id, sample_dataset_id`；任务内产物/样本，支持验证交付 | 同一 `post_training_action` 已调用 `handoff_to_validation`。有新建验证任务副作用；沿现有交付动作和能力检查，不补第二条隐式创建路径。 |

### S：专用入口已存在（8）

| Tool | 必需输入及执行前置 | 当前入口、风险与最小处置 |
| --- | --- | --- |
| `drafts.web_search` | `query`；有界结果数、网络允许性 | `/api/drafts/web-search`；离线/拒绝必须如实显示。保留研究入口，不自动附加到信贷数据处理流程。 |
| `drafts.fetch_url` | `url`；地址及字节数限制 | `/api/drafts/fetch-url`；外部内容只作为不受信资料。保留专用入口和网络限制。 |
| `drafts.distill_learning` | `query, contents, sources`；非空来源/内容、可用模型 | `/api/drafts/learning-notes`；写学习笔记并调用 LLM。保留来源关联，不把摘要当确定性指标。 |
| `drafts.draft_script` | `goal`；HTTP 还要求有效 `task_id`，可选学习笔记/模型 | `/api/drafts/author`；写 Draft，存在任意执行边界检查。保留草稿状态和后续治理，不能自动成为正式 Tool。 |
| `drafts.run_draft` | `draft_id, inputs`；草稿状态及 sandbox 接受 | `/api/drafts/{id}/run`，工具面板有运行控件；走 Draft sandbox。若编排进计划，仍须通过 `PlanValidator` 的 Draft 确认检查，不能借模板绕过。 |
| `strategy.freeze_candidate_asset_stability` | `source_ref, sample_design_ref, partitions`；当前、认证的候选与 V2 样本设计完整哈希引用；显式 validation/OOT 分区 | 任务 API `/strategy-asset-stability/freeze`、准确 ID 的“冻结候选资产稳定性”命令；写冻结证据。保留原入口，禁止推断候选、默认选 OOT 或顺便采纳/部署。 |
| `strategy.measure_candidate_asset_stability` | `frozen_ref`；冻结证据身份及来源保持有效 | `/strategy-asset-stability/measure` 和准确 ID 的“测量候选资产稳定性”命令；固定 development 基线，只测冻结对象。无需新标准模板才能使用。 |
| `analysis.decision_ledger_feedback` | `binding, starts_at, ends_at, evaluated_at`；任务/环境/包哈希、来源完整截止与标签成熟期、阈值、明确时区窗口 | 治理调度 `BuiltinDecisionFeedbackExecutor → invoke_scheduled → ToolRunner`，有运行租约和执行身份绑定。保持独立调度入口；不可移除绑定后当成任意对话统计，也不允许自动改变策略。 |

### G：通用规划候选、标准入口需处置（20）

| Tool | 必需输入及执行前置 | 当前能力重叠、风险与最小安全入口 |
| --- | --- | --- |
| `analysis.feature_csi_trend` | `experiment_id`；训练产物有基准分布，另需 `dataset_ids` 或 `dataset_id + month_col`，月份和特征可确定 | 2026-11-25 已接入 `model_diagnostic_feature_csi_trend`：结构化/限定中文请求、手动模型诊断面板、审阅执行及对话结果。冻结实验/基准/月表及完整月份映射，额外月表需同一认证冻结预处理；同名原始列不足以证明可比。缺基准/月份澄清，全缺失、小样本与空月份分开；证据与限制见文末跟进。 |
| `labeling.suggest_bad_definition` | `states, matrix, at_mob`；矩阵维度匹配、有来源的状态顺序/MOB | 没有普通对话入口。以已保存 roll-rate 输出的引用生成候选，不能让模型自由填写测量矩阵；单独展示建议及阈值，采用仍走现有标签构造语义确认。 |
| `modeling.reject_inference` | `dataset_id, target_col, decision_col`；原始观察通过样本和拒绝样本、二分类标签；方法、拒绝坏率/权重/分数方向明确 | 2026-11-25 已接入 `reviewed_reject_inference`：建模任务限定中文／手动表单、审阅确认及真实 ToolRunner。仅训练成员推断，观察评估保留、未观察拒绝评估明确排除；来源／权重／原标签及参数来源链保留。结果不自动采用，不声称选择偏差已纠正。 |
| `modeling.calibrate_model` | `artifact_id, dataset_id`；任务内二分类模型、有效观察标签和分区、每个拟合集最小样本及双类别；原生产收据校验 | 2026-11-25 已接入 `reviewed_model_calibration`：限定中文／手动表单、审阅／开始／独立确认后更新现有校准。绑定模型版本、数据、拟合与评估分区；显式区分校准器样本分离和同样本评估，均不证明原模型训练独立性。冻结参数回放受核验，PMML 保持不变；监控使用原模型分数与原训练基准比较。 |
| `modeling.segment_value_evaluation` | `artifact_id, dataset_id, segment_col`；二分类模型、任务内数据、有效观察标签、明确 test/OOT 和小组门槛 | 2026-11-25 已接入 `model_diagnostic_segment_value_evaluation`：结构化/限定中文请求、手动面板、审阅执行及对话结果。只绑定原实验数据和明确 test/OOT，拒绝已标识推断标签；缺失分群、小群合并及单类指标不可算均可见。这是同一模型的分群表现，不代表已训练分群模型或证明收益。 |
| `data_ops.ingest_excel` | `path`；任务材料路径、Excel 大小/行数/工作表限制 | 上传入口已通过同一 `ingest_sheet` 核导入。优先复用材料上传与数据登记；仅在明确多 sheet 自动编排需求时补固定导入模板，不能把任意路径变成新读取权限。 |
| `data_ops.infer_schema` | `dataset_id`；已登记数据及列画像 | 已是规划 catalog 核心工具，标准界面有数据结构。优先复用画像/字段信息；需要独立查询时用只读固定模板，服务端核验任务归属和内容身份。 |
| `data_ops.align_columns` | `anchor_id, feature_ids`；已登记表、可对齐字段 | JOIN proposer 内已有字段对齐能力。保持“诊断候选键”与“执行 JOIN”分离；单独入口只回显对齐证据，不能跳过 JOIN 确认、行数和粒度约束。 |
| `data_ops.clean_format` | `dataset_id, ops`；操作列存在且 op 受支持 | 现有 `dataset_transform` 已有更强的版本/血缘边界，但不等价于所有旧 `ops`。优先把必要的格式操作编译到受信加工入口；有语义差异才补模板，禁止静默转换关键字段或覆盖源数据。 |
| `data_ops.dedup_rows` | `dataset_id, keys`；键存在；同键值冲突须显式处理策略 | 现有加工入口支持显式排序的 deduplicate；旧 Tool 有“完全重复安全删除 + 同键冲突报告”语义。明确用户需要哪种，保留未决冲突；不自动使用 first/last，也不为了接线再去重一次。 |
| `feature.bin_feature` | `dataset_id, feature, target_col, method`；数值特征、有效标签、缺失标签处理明确，分箱配置有效 | 标准特征分析已有 `analyze_feature_bins`，但配置不完全等价。独立单变量分箱模板只在用户要求其特定方法/单调约束时调用，绑定分析范围，结果不得自动改变训练编码。 |
| `feature.compute_psi` | `dataset_id, feature`；数值字段、明确基准/比较过滤器及足量样本 | 标准特征指标有 PSI 能力，但原子 Tool 默认过滤器可落在同一全集。新增入口须显式基准/比较人群，不把两次同全集的 0 当稳定性证明。 |
| `feature.correlation_analysis` | `dataset_id, features`；列存在、支持的相关方法/阈值 | 标准特征指标已有共线性结果。按需提供固定只读诊断模板；输出相关结构，不直接删列、不把相关当因果。 |
| `feature.woe_encode` | `dataset_id, features, target_col`；数值特征、标签确认、明确训练拟合成员及 fit-time 检查 | 无独立标准预处理步骤。数值 WOE 小模板，拟合参数/边界只来自训练成员，产出新 dataset 与可回放映射；全量拟合只能来自显式授权。 |
| `feature.woe_encode_categorical` | `dataset_id, features, target_col`；类别列、标签确认、训练拟合成员和时间边界，平滑/小类口径 | 同上，类别 WOE 固定模板；必须回放未知类别/缺失类别规则，不能从 OOT 学习类别坏率。 |
| `feature.onehot_encode` | `dataset_id, columns`；训练拟合成员和时间边界、类别上限 | One-hot 固定模板，训练阶段冻结类别词表并保留映射；不能用全量类别集偷看评估分区。 |
| `feature.normalize` | `dataset_id, columns, method`；数值列、训练拟合成员和时间边界、minmax/zscore 参数 | 标准化固定模板；新数据集保留训练拟合参数/特殊值处理，评分回放不重新 fit。 |
| `feature.impute_missing` | `dataset_id, columns, strategy`；拟合范围；非 constant 统计量需时间边界，constant 需明确值 | 数据加工已有填补能力，但不等同于可复用模型预处理。预处理小模板保留训练统计量、sentinel 与缺失指示列顺序；禁止静默全量统计。 |
| `feature.cap_outliers` | `dataset_id, columns`；数值列、训练拟合成员/时间边界、iqr 或 quantile 范围 | 截尾小模板；训练阈值回放到其它分区，原数据不变，返回边界及拟合行数。 |
| `feature.derive_date_features` | `dataset_id, recipe`；只接受 month/datediff/tenure_months，日期字段及固定 anchor 明确 | `feature_derivation → cross_features → derive_with_parameters` 已支持相同日期 recipe 核。优先复用显式 recipe 入口；日期只在用户选择时进入模型，不能用“今天”替代历史观察点。 |

### B：通用 strategy 入口明确阻断（4）

| Tool | 必需输入及执行前置 | 风险与最小安全入口 |
| --- | --- | --- |
| `strategy.diagnose_time_leakage` | `dataset_id, feature_cols`；任务内数据，特征观测时间映射/统一观测时间与标签窗口语义 | 新增受信只读诊断模板及结构化请求；时间缺失返回未知/缺证据，不自动给“无泄漏”结论，不改变准入。 |
| `strategy.diagnose_selection_bias` | `approval_dataset_id, risk_dataset_id, columns, target`；两表均属任务，样本总体/标签值/成熟度口径可比较 | 新增受信只读两总体比较模板；先确认两总体含义及选择阶段，报告数量/率/分布证据，不声称已校正选择偏差。 |
| `strategy.segment_disparity_evidence` | `dataset_id, segment_col, action_col, target_col`；任务内应用结果，必要时原因码列 | 新增受信只读分群证据模板；保留 `evidence_only` 和中性文案，缺失/小组样本可见，不输出合规或公平性通过结论，不自动调策略。 |
| `strategy.bind_business_context` | `sample_design_ref, declaration`；完整认证 V2 样本成员/包引用，独立业务声明；可选认证标签生产收据 | 2026-11-25 已接入 `strategy_bind_business_context`：策略任务限定中文／手动表单、准确原生 V2 样本、审阅及独立人工门；可选标签生产收据按成员重放核验。声明来源与认证来源分开，observed 声明本身不证明真实标签、成熟或因果效果。 |

### T：测试工具，不新增产品 Workflow（5）

| Tool | 必需输入/用途 | 处置 |
| --- | --- | --- |
| `_sample.fail` | 无；故意抛执行错误 | 保留故障测试用途，不加业务入口。 |
| `_sample.bad_output` | 无；故意违反输出 schema | 保留输出校验测试用途。 |
| `_sample.sleep` | `seconds`；超时测试 | 保留超时测试用途。 |
| `_sample.random` | `key`；随机/seed 测试 | 保留确定性与 seed 测试用途。 |
| `_sample.memory_hog` | `megabytes`；内存约束测试 | 保留资源测试用途。 |

## 实施验收清单与证据边界

| 验收族 | 必须增加/复用的真实消费路径断言 |
| --- | --- |
| 入口和策略限制 | 新请求进入指定固定模板；不完整/歧义请求仅澄清；不相关请求不误触发；通用非受信 strategy 计划仍 422；现有模板与 dedicated 路径不倒退。 |
| 只读诊断 | 真实 Runner 输出与确定性核一致；跨任务/源变化拒绝；基准、月份、样本/分区和过滤器不足不能返回貌似成功的业务结论。 |
| 特征预处理 | train-only fit；改动 holdout 不能改变拟合参数；缺 split 不默认全量；WOE 缺失标签需明确处理；产物登记、原始数据不变、保存参数评分回放一致。 |
| 拒绝推断/校准 | 假设、版本、方向与拟合/评估范围绑定；推断标签不能混入观察验证；校准回显同样本评估限制和 PMML 标志；拒绝/过期确认无写入，失败回滚产物。 |
| 建议和业务声明 | 建议读取已保存生产者证据而非模型编造矩阵；声明须独立明确且确认精确引用；建议不自动成为标签，声明不升级证据可信级别。 |
| UI 结果 | 在对话流展示真实 step output/产物；字段和值不靠解析 Agent 自由文本；新状态/错误/恢复动作需真实桌面浏览器检查，不新增页面或常驻说明块。 |

盘点方法：加载 `marvis.orchestrator.templates.load_builtin_templates()` 后枚举 `list_templates()` 的 `steps[*].tool_ref` 和 `granted_tools`，与 `marvis/packs/*/manifest.json` 的 `name + tools[*].name` 作集合差；再审查间接调用、领域 HTTP、对话路由和调度。精确 ToolRef 计数与“同一底层核已在其它入口使用”分别记录。本次未连接真实业务数据、未调用外部模型、未运行新入口 E2E；现有测试代码仅作设计定位，不宣称本轮已通过。

关键代码定位（均为上述基线）：

- catalog/规划/执行边界：`marvis/plugins/registry.py:192`、`marvis/orchestrator/planner.py:284`、`marvis/routers/plans.py:111` 和 `:750`、`marvis/agent/plan_driver.py:1854`、`marvis/orchestrator/validator.py:62`、`marvis/orchestrator/subagent.py:110`。
- 动态和专用入口：`marvis/packs/modeling/delivery_tools.py:158`、`marvis/orchestrator/templates/modeling.py:155`、`marvis/routers/drafts.py:74`、`marvis/agent/asset_stability_request.py:28`、`marvis/routers/strategy_asset_stability.py:50`、`marvis/operations/decision_feedback.py:332`、`marvis/operations/native_invocations.py:32`。
- 原子工具与重叠能力：`marvis/packs/data_ops/tools.py`、`marvis/routers/data.py:552`、`marvis/orchestrator/templates/data_transform.py`、`marvis/packs/feature/tools.py:1006`、`marvis/orchestrator/templates/feature.py:191`、`marvis/packs/modeling/prepare_tools.py:46`、`marvis/packs/modeling/calibrate_tools.py:57` 和 `:366`、`marvis/packs/analysis/tools.py:219`、`marvis/packs/labeling/tools.py:219`、`marvis/packs/strategy/diagnostics_tools.py`、`marvis/business_context.py:59`。
- 可复用测试定位：`tests/test_data_ops_pack.py`、`tests/test_feature_pack.py`、`tests/test_modeling_pack.py`、`tests/test_modeling_reject_inference_isolation.py`、`tests/test_strategy_diagnostics_tools.py`、`tests/test_business_context_producers.py`、`tests/test_strategy_asset_stability.py`、`tests/test_drafts_api.py`。这些底层测试不替代上表要求的新入口验收。


## 实施跟进（2026-11-23）

B 类三项诊断已通过固定模板接入中文请求、审阅确认、实际 ToolRunner 与对话结果。任务内来源、内容版本、明确坏类/动作编码、用户声明和当前活动数据在平台绑定；声明与成熟度不升级为实证。Agent 模式保留双遍语义授权；三个 validated 模板的开始按钮走带 CAS 的会话启动，其他 manual 计划保持旧路径。46 项原工作流与 5 项 Agent 授权补充、69 项相关、22 项前端路由、14 个真实 HTTP 场景和六个实际 Chromium 执行链路通过；Agent 模型响应为显式合成夹具。证据 `.omc/eval-artifacts/current-plan/p4-diagnostics-20261123/FINAL-MANIFEST.json`。此段仅更新三个 B 类 Tool，其他处置和待办仍按上述设计推进。

## 实施跟进（2026-11-25）：G 类两项模型诊断

两项固定模板均走现有 PlanValidator/ToolRunner。平台绑定实验、模型生产回执与文件、基准分布、任务内数据内容、月份/分区成员、用户声明和当前工作区版本；审阅后改变来源、取消或过期确认不产生诊断结果。来源声明仍是 unverified、标签成熟度 unknown、结果 evidence_only。

任务内“模型诊断”面板提供 CSI 单表月份列/逐月多表和单模型分群表现，Agent/手动模式均可审阅开始。中文入口使用明确操作首句和分号字段，例如“请检查特征CSI趋势；实验：lr；数据：training.csv；月份列：month；特征：x1、x2；数据口径：合成按月样本”；名称须在当前任务内唯一。拒绝问句、否定、示例和追加部署指令；这不是任意中文语义覆盖。

CSI 额外月表只接受与训练相同的认证冻结预处理链，或原实验数据；不由用户一句“字段相同”替代值空间验证。结果保留全部请求特征，明确全缺失、小样本、空月份，阈值标为审阅后的技术阈值。常量训练特征只能形成一个非缺失箱；其 CSI 不辨别箱内数值变化，不能单凭低 CSI 断言业务稳定。逐月多表验收发现训练原先未去除重复分位边界，导致一个常量/重复值特征丢失整份基准；现按既有 development refit 口径去重，常量/全缺失保留一个非缺失箱和独立缺失箱，不重建历史模型基准。

分群诊断固定原模型和原实验 test/OOT，要求明确 1坏0好、观察标签来源和缺失标签排除声明；已标识推断标签拒绝。缺失分群与小群合并名称可读，合并/单类/可比分群不足不伪造指标。面板请求已处理但计划读取失败时提示刷新核对；旧任务的迟到读取不覆盖新任务。系统文案随语言切换，用户字段/名称/声明保持原值。

2026-11-24 四个实际 Chromium→本地 HTTP→真实训练模型/ToolRunner 场景通过（Agent/手动 × 两工具），含中英往返和重复打开不重复执行；语义/critic 回复为合成夹具。合成身份的既有 `/api/production-governance/me` 403 单独记录，未修改权限。三项面板状态消费者通过，翻译库存 5,729/5,729、HTML 153 文件/3,711 条目零待审或错误；2026-11-25 核对这 32 份来源文件与保存快照一致。新增基准/逐月回归先红后绿，五项通过。最终受影响检查与源码清单见 `.omc/eval-artifacts/current-plan/p4-g-diagnostics-20261125/`，前一日 UI 证据见同级 `p4-g-diagnostics-20261124/`。

2026-11-25 最终模型诊断/训练基准/监控/趋势消费者 66 passed／237.58 秒，受影响 Ruff/diff 通过。完整失败、修复、检查记录和最终交付源码哈希见该目录 `RESULTS.md` 与 `FINAL-MANIFEST.json`。

本节只交付 G 类上述两工具；六类预处理、拒绝推断、校准、坏定义建议、业务上下文绑定及其他逐项处置继续保留。未运行远端 CI、真实托管模型或机构业务/生产验收。

## 2026-11-25 六类预处理后端推进（入口未整体闭合）

新增 `feature_preprocessing_*` 六个固定模板和 `feature_preprocessing_request` 结构化消息输入；普通 PlanDriver 审阅／开始／人工确认后执行原六个 Tool，结果进入同一对话表格。明确训练及评估分区、特征和方法；全量探索需单独声明。源数据、工作区和父参数链在准备、计划发布、执行、产物提交前复核；新数据与参数收据共同提交，不自动选为活动数据。

WOE 缺失标签的可选口径为 `exclude_from_label_statistics`：排除标签统计，无监督边界仍使用全部训练特征分布；审阅分别显示拟合总行数和标签统计行数，观察来源声明未核实。新填补请求采用 `all_selected` 缺失指示列，旧直接工具默认行为保留。父链必须训练专用或行局部且旧拟合成员均属于当前训练集；全量、未认证和重划分泄漏拒绝。

208 项相关回归通过；最终上游强化后 40 项新链路／回放／继承检查通过（与 208 重叠），额外 2 项跨任务／发布换源和 15 项消息幂等检查分别通过。真实 ToolRunner 已验六类操作；自然语言入口、手动面板和真实浏览器仍待完成。不得以静态差集减少六个就称六项产品入口已闭合。验收证据在 `.omc/eval-artifacts/current-plan/p4-preprocessing-20261125/`。

## 2026-11-25 六类预处理用户入口验收

接续上述后端阶段，六类操作已提供限定中文入口与手动面板，复用同一审阅、开始、确认和 ToolRunner。Agent 模式需独立双遍一致；中文采用明确操作首句及分号字段，缺项澄清，不声称任意中文覆盖。WOE 明确观察标签与来源、1坏0好和缺失策略，全量拟合须探索声明；保存后的参数链与原有来源／训练成员保护不变。

数据处理／特征分析／建模任务可使用面板，六操作字段独立，旧任务异步结果不覆盖当前任务。完成结果可下载；面板显式选择来源或结果数据，经哈希及工作区版本复核后仅写入草稿，需保存才切换。拒绝未保存编辑、源变化和过期任务结果，不自动激活派生数据。

合并入口与相关消费者 123 passed／129.62 秒；最终数据选择增强后面板 8 passed／0.73 秒，与 123 集合重叠。实际 Chromium 1440×1000 手动／Agent 两条标准化流程完成真实执行、下载、刷新，各仅一个成功 Tool run；完整下载哈希相同，10 行数值符合训练 8 行拟合。手动路径选择后保存前不更新数据库，保存后才活动；Agent 结果保持非活动。六操作字段显隐及中英文往返通过；六种真实执行的覆盖来自 HTTP 用例，并非六种浏览器执行。静态检查／翻译 5,849/5,849／HTML 156 文件 3,740 条目零待审通过。

本地浏览器原始证据 `/tmp/marvis-preprocessing-browser/`，相关回归和 HTML 证据 `.omc/eval-artifacts/current-plan/p4-preprocessing-20261125/`。只有合成语义响应与合成数据，既有生产治理身份 403 单独记录；真实模型语义准确率、历史业务和生产验收未确认。这六项用户入口现已本地闭合，其他逐工具处置与 P4-1 整体仍未完成。

## 实施跟进（2026-11-25）：拒绝推断

该项入口现已完成本地软件验收：明确通过／拒绝编码、观察标签来源、训练成员、坏率／权重与评分口径后生成固定审阅计划，开始和确认均通过既有门禁。受限中文格式见 `tests/test_reject_inference_natural_workflows.py`；Agent 保留双遍语义同意，手动面板不调用模型补假设。数据／工作区／上游参数变化、拒绝或过期确认不产生新数据。旧直接工具合同保留。

独立结果保留原始标签、推断目标／权重／来源及逐行源位置；仅训练分区推断，观察评估不变，未观察拒绝评估按显式声明排除。复制／重排后的预处理证据和已知时间依赖继续可核验，推断自身的拟合成员亦被冻结，后续划分不能将其变为评估。实际推断比例单独展示；声明未核实、历史标签时点未知，不把结果提升为偏差纠正或独立验证结论。

最终相关后端／HTTP／自然入口 101 项、前端／模板／catalog 114 项通过；前置消费者 129 项单独记录不混加。实际 Chromium 手动硬标签／Agent 模糊扩增两条执行链通过，分别 38／48 行；原数据不变，下载哈希一致，刷新不重算；显式选择数据只有保存才生效。中英往返、字段转义、异步任务隔离、缺失声明及重复提交保护已核验。HTML 157 文件／3,749 项零待审及错误，翻译 5,886／5,886，Ruff／JS／diff 通过。证据目录 `.omc/eval-artifacts/current-plan/p4-reject-inference-20261125/` 与 `/tmp/marvis-reject-browser/`。合成语义响应及本地软件验收不能替代真实模型、业务或生产验收。

按原 24 项处置表，拒绝推断阶段累计 12 项新入口完成本地验收（3 项 B 诊断、2 项 G 模型诊断、6 类预处理、拒绝推断）；其余逐项处理，包含应复用既有入口的重叠能力，不据此新建重复模板。


## 实施跟进（2026-11-25）：模型校准

**P4-1 模型校准入口完成（2026-11-25，本地软件验收）**：新增 `reviewed_model_calibration` 固定模板，建模任务可通过限定中文或手动表单发起；均先审阅、开始，再独立确认更新。Agent 中文入口仍需路由与复核双遍一致；不会由模型补默认拟合分区、标签来源或更新授权。绑定模型生产收据／文件／元数据、原训练数据、校准数据、工作区版本及完整口径，执行与发布前再次复核，变化或写入故障回滚模型参数和文件。旧直接 Tool 合同保留。

Sigmoid／保序校准支持显式分离分区评估或显式拟合同样本评估；缺失标签只能拒绝或明确排除，拒绝已标识推断标签、非 0/1 标签、非有限／非概率分数、样本不足及单类样本。校准拟合只用声明的拟合成员，改变评估标签不会改变校准器。原始输入回放冻结预处理与已认证模型特征空间均受核验，两者指标相同；重复应用预处理或缺字段拒绝。Brier／ECE、可靠性分箱、拟合与评估样本数进入对话，样本分离不证明原模型训练独立性，标签来源／成熟度仍未验证。本次更新当前模型校准参数；原模型文件、源数据和 PMML 不变，不声称 PMML 含校准。

同时修复校准后监控的分数口径：内部重评分与训练基准均使用原模型未校准分数；已校准模型拒绝无法证明口径的外部预评分列，要求提供原始数据。旧未校准模型的预评分路径仍可用，但明确记录口径未核实、是否校准未知，不把外部列伪称已认证原模型分数。

校准核心与旧校准消费者 **22 passed／116.14 秒**，补充原始输入回放 **1 passed／10.85 秒**；监控／来源冻结／HTTP／面板最终组合 **46 passed／228.72 秒**；末项预评分口径变更的定向 **2 passed／18.78 秒**；模板／语义路由／展示消费者 **143 passed／51.85 秒**。各集合有重叠，不混加。首次失败包括未登记语义意图、监控新增输出字段未声明、测试夹具使用错误的标准化方法名和浏览器选择器；修复后定向通过，原日志保留。

实际 Chromium 1440×1000 完成手动 Sigmoid／分离样本与 Agent 保序／同样本两条 localhost HTTP→审阅→开始→独立确认→真实 ToolRunner→结果→刷新链路；每次拟合、评估各 40 行，刷新后各仍仅执行一次。原模型和源数据逐字节不变；表单中英往返保留用户声明，初轮复选框尺寸过大已修成 16×16，并通过 DOM 尺寸复验。最终两条浏览器检查 **2 passed／35.13 秒**，语义及 critic/summary 为合成响应，不代表真实模型或业务结论。既有未绑定生产身份的治理读取 403 单独保留，无页面脚本错误。

受影响 Ruff、JS 语法／ESLint／项目配置的类型检查、翻译清单 **5,918/5,918**、diff 通过；HTML **158 文件／3,761 条目**，零待审、诊断和失效记录。新增浏览器用例加入既有 CI 选择，未运行远端 CI。证据 `.omc/eval-artifacts/current-plan/p4-calibration-20261125/`；最终截图与 HTTP 收据 `/tmp/marvis-calibration-browser-final/`。P4-1 仍未整体完成，下一项为有来源的坏定义建议与业务上下文绑定；全部开发计划继续，未推送或发布。

当前新入口累计 13 项本地闭合；坏定义建议、业务上下文绑定及其余重叠工具处置继续保留，不因某个原子工具已有 Python 调用而认定其用户入口已完成。

## 坏定义建议本地交付（2026-11-25）

**P4-1 有来源的坏定义建议入口完成（2026-11-25，本地软件验收）**：新增 `reviewed_bad_definition` 固定模板及限定中文／手动表单入口，数据处理、特征分析、建模、策略、Vintage 任务可引用本任务已完成的滚动率步骤与准确输出版本。核验执行记录、原数据字节／登记、CSV／Markdown 产物及工作区版本，再从同一认证数据计算明确的 `MOB m → m+1` 配对；原全期相邻观测矩阵不冒充指定账龄结论。明确声明数值账龄列、来源、首桶为好且其余逾期状态从轻到重、回滚阈值、最小实际转移数和候选用途，不由模型补假设。

分别展示实际转移数、计数／起始余额分母、缺一期／缺状态排除数和回到更好状态比例。无分母、小样本、等于阈值和无候选各自保留；不得跨缺期配对，加权溢出拒绝。确认后只生成候选，不修改标签、活动数据或业务口径；采用仍走现有标签构造的完整语义确认。来源声明仍为 unverified，标签成熟度 unknown，单月观测不证明永久不再回好。旧自由矩阵 Tool 调用保持兼容，新分支拒绝混入自由矩阵。

新入口／旧标签与滚动率回归 **122 passed／157.25 秒**；补充真实跨任务、发布期间漂移、余额溢出及模板／语义／结果消费者 **146 passed／60.60 秒**；最后结构化请求否定／混合指令定向 **4 passed／19.23 秒**（与主组有重叠，不混加）。Agent／手动实际 Chromium → HTTP → 审阅 → 开始 → 独立确认 → ToolRunner → 结果／重开 **2 passed／48.47 秒**，每任务一次执行；页面状态完成，M1 回滚比例 0.5、M2 候选与手算一致，原数据及工作区不变，零页面脚本错误和 HTTP 错误。双遍语义与 critic／summary 为合成夹具，非托管模型验收。首轮测试发现并修复结构化请求附带“不要生成”仍可建审阅的问题；其余测试夹具错误与失败日志保留。

受影响 Ruff、JS 语法／ESLint／配置内类型检查、翻译清单 **5,941/5,941** 与 diff 通过；HTML **159 文件／3,771 条目**，零待审、诊断和失效记录。保留原扫描器和合同；58 条旧应用调用按完整差分核对，2 处新选项组合逐值转义。浏览器用例加入现有 CI 选择，未运行远端 CI。证据 `.omc/eval-artifacts/current-plan/p4-bad-definition-20261125/`，最终浏览器收据和截图 `/tmp/marvis-bad-definition-browser-final/`。累计 14 项新入口本地闭合；业务上下文绑定及重叠工具处置继续，P4-1 和全部计划未整体完成。未推送或发布，不作历史业务／生产验收声明。

**P4-1 独立业务上下文入口完成（2026-11-25，本地软件验收）**：`strategy_bind_business_context` 固定模板通过策略任务结构化请求、限定中文及「更多操作 → 业务上下文」进入原 PlanDriver／ToolRunner。用户明确选择本任务原生 V2 样本包及准确内容版本，平台从生产登记补齐成员和设计完整引用并重放认证；失效或非当前工作区版本不列入选项。业务线、决策环节、总体、责任来源、风险分区、声明标签来源及用途确认由用户提供；未提供项不从模型或文件推断。切换样本清空旧声明，空分区不可提交。

计划审阅和原 manifest 的独立人工决策门均保留；准备、发布审阅事务和执行时复核来源。缺参、否定、混合指令、跨任务、内容变化、工作区过期、取消和新请求误入旧确认门均不写绑定。可选标签生产收据须覆盖准确成员；无收据的 observed 仍显示“用户声明／观察标签来源未获认证”，有收据只认证与登记标签生产者的成员一致性，不升级为外部真实标签或因果证据。结果在对话流展示声明、样本完整引用和产物；只保存不可变声明，不改变数据、标签、指标，也不自动采纳模型或策略。

入口／来源／前端状态 **29 passed／100.61 秒**，包含真实标签收据完整覆盖与缺成员拒绝；最后错误提示恢复消费者 **5 passed／0.54 秒**（与主组有重叠，不相加）。旧业务生产者／策略诊断／开始路由 **73 passed／191.89 秒**；模板／语义路由／展示消费者 **143 passed／52.39 秒**。Agent 与手动两条实际 Chromium 1440×1000 → localhost HTTP → 审阅 → 开始 → 独立确认 → ToolRunner → 结果／重开通过，每任务一次执行、一个新业务声明产物，源数据与工作区版本不变。表单中英往返保留用户值；修复分区选项漏译、布局及字段补齐后旧错误残留。最终浏览器 **2 passed／57.02 秒**，零页面脚本或 HTTP 错误；目录／编译器与末项入口定向 **97 passed／28.07 秒**（与前述入口组有重叠）。受影响 Ruff／JS／ESLint／配置内类型检查、翻译清单 **5,973/5,973**、生成合同零漂移与 diff 通过；HTML **160 文件／3,771 条目**，零待审、诊断及失效记录。语义双遍及 critic／summary 为合成夹具，不是托管模型或历史业务验收。

浏览器用例加入现有 CI 选择，未运行远端 CI。证据 `.omc/eval-artifacts/current-plan/p4-business-context-20261125/`，最终浏览器收据和截图 `/tmp/marvis-business-context-browser-delivery/`。累计 15 项新入口本地闭合，余下 9 项重叠能力继续逐工具确认复用或差异接线；P4-1 和全部开发计划仍未整体完成，未推送或发布。

## 2026-11-25 九项重叠能力复核与后续设计

本次读取 `1941ae79` 的实现、模板、请求编译器和界面消费者，沿原 24 项清单逐项处置。**三项复用既有专用入口，六项仍有真实差异或入口缺口。** 不要求所有原子 ToolRef 都进入模板；也不把共享计算函数当作完整产品入口证明。以下是当前处置，优先于上方历史待办措辞。

当前实际加载 **101 个模板、直接引用 133 个不同 Tool；157 个 manifest Tool 中 24 个未直接引用**。这 24 个静态差集由原 D/S/T 的 15 项加本节九项组成，与“原需产品处置的 24 项”不是同一集合。完整列表在本次 `FINAL-MANIFEST.json`，不通过增加重复模板消除差集。

| Tool | 已有路径与实际差异 | 处置与下一步验收 |
| --- | --- | --- |
| `data_ops.ingest_excel` | 材料读取与 `/api/tasks/{id}/datasets/upload` 调用同一 `ingest_sheet`；上传支持指定 sheet 或默认全部 sheet，并登记工作表、来源及内容版本。多 sheet 名称规整后的碰撞不会覆盖文件，任一登记失败回滚整批。 | **复用处置完成**。保留现有上传/本地材料入口，不新增允许任意路径的模板，也不重复导入。HTTP 已验 XLS/XLSX、指定/全部 sheet、大小/行数限制、碰撞、回滚和预览；不是本轮新增浏览器验收。 |
| `data_ops.infer_schema` | 原子工具读取登记的列画像及目标列；数据列表/任务所属预览返回同一登记信息，预览隐藏敏感值。现有数据工作区维护用户确认的目标与字段角色，数据表表头展示类型、角色及缺失率。推断画像与用户确认语义不是同一事实。 | **复用处置完成**。使用字段信息/数据工作区，不增加重复画像任务。任务所属 HTTP 预览已验跨任务拒绝、文件漂移拒绝与脱敏；前端消费者已验字段渲染、语义保存与版本冲突。未重跑浏览器，不声称本轮视觉验收。 |
| `data_ops.align_columns` | `ColumnAligner.align` 仅取 `propose_keys(...).key_pairs`；现有 JOIN 的 `propose_join_plan` 调用同一 `propose_keys`，额外保留候选、备选键、命中证据及独立 C2 决策门。 | **复用处置完成**。使用现有 JOIN 诊断，不创建自动拼接或重复对齐步骤。真实 HTTP 对话经过角色确认→审阅→诊断→确认→实际执行→下载；未确认执行拒绝、跨任务拒绝、重复执行拒绝均沿用。 |
| `data_ops.clean_format` | 旧工具提供 `strip/lower/upper/to_numeric/to_datetime`。受治理加工的 cast 能表达显式 strict/try 数值/日期类型转换，但不等于 pandas 自动解析；现已增加三种固定 Unicode 字符串操作。 | **差异闭合（2026-11-26，本地软件验收）**。通过既有加工模板和工具的 `format_columns`、限定请求及手动字段面板执行；先审阅精确来源、字段、方法，确认后发布不可变新数据。非文本拒绝、NULL 保留，逐列变更证据可见；旧数值／日期显式 cast 合同保留，不用任意 SQL、表达式或隐式 `errors=coerce` 代替。详见末节清理验收。 |
| `data_ops.dedup_rows` | 旧工具先删完全重复，再保留同键冲突并出报告；受治理 `deduplicate` 要求明确排序，会选定每键一行。JOIN 的冲突门只解决拼接侧样本，不代替独立数据清理。 | **差异闭合（2026-11-26，本地软件验收）**。既有加工新增 `deduplicate_exact`，仅去全部字段完全相同的重复并报告指定键冲突；保留首次原始顺序，NULL 纳入相等／冲突判定，全部冲突记录保留且可下载。旧显式排序去重不变；安全删除数、冲突组／行／字段与缺失键组数可见，审计不保存原始冲突键值。详见末节清理验收。 |
| `feature.bin_feature` | 现有 `analyze_feature_bins` 不接受旧工具的等宽、手动切点、卡方合并、树分箱及单调方向参数，不能用默认十箱替代这些请求。 | **差异未完成**。固定单变量诊断入口，明确字段、观察标签来源/编码、缺失处理、分析成员、方法/切点/单调口径；只输出诊断，不更新训练编码。监督式选边界的样本不能被标为独立评估。缺参、单类或来源变化要拒绝/澄清。 |
| `feature.compute_psi` | 既有指标支持预定义的训练/测试/OOT/月度视图；原子 Tool 支持任意基准/比较过滤器，省略过滤器会比较两份同一全集。现有四视图不覆盖任意两个人群。 | **差异未完成**。固定只读诊断入口要求两份明确人群定义、基准分箱及样本量口径，平台计算成员与重叠情况；完全相同成员拒绝作为稳定性比较，空集/不足/不可分箱单独显示。不得从默认全集的 PSI=0 推断稳定。 |
| `feature.correlation_analysis` | 现有选中 VIF 的特征指标调用 `correlation_report(method="pearson")`；原子工具还支持 Spearman，独立无标签数据亦有诊断需求。VIF 仍是线性回归口径，不因相关方法改成 Spearman 而变为秩 VIF。 | **差异未完成**。固定只读入口明确字段、方法、阈值和成员，分别展示相关矩阵/成对样本量与线性 VIF 的有效性；保留常量/全缺失/小样本限制。不得直接删列或输出因果判断，不能把未知相关视作已证明不相关。 |
| `feature.derive_date_features` | `cross_features` 与日期原子 Tool 共用 `derive_with_parameters` 的三种日期 recipe。`feature_derivation` 可经 `/plans` slots 提交 recipe，但它还要求目标、基础指标和筛选；当前对话数据加工只编译算术派生，没有日期 recipe 面板/限定中文端到端证据。 | **入口未完成**。复用已有三种 recipe 和参数回放核，增加显式日期衍生请求/手动入口；不再新写日期算法。明确源字段、输出名、month/datediff/tenure_months 及适用的固定参考日或观察点列，不默认今天。产出非活动新数据，保留来源与时点依赖，显式保存才切换。 |

实施顺序：先补格式清理与保留冲突去重的受治理加工差异，再补三种独立特征诊断，最后补日期衍生的用户入口。每项沿现有 PlanValidator/ToolRunner、来源认证和工作区版本门禁，使用各自实际产物完成验收；本节只是六项的设计，不能据此勾选实现。

### 本次验证与边界

- 既有 HTTP 导入/字段/对齐检查 **22 passed / 7.74s**，包括两次字段命中证据重算与完整 JOIN 确认执行。
- 任务所属预览、内容漂移、上传事务、JOIN 对话及前端消费者组合首轮 **20 passed / 1 failed / 13.64s**。唯一失败为旧测试固定“1:1 保持”的词序，而产品已显示“保持 1:1”。只修测试：保留 1:1 提示，并从实际下载的 Parquet 核验 50 行及每户原标签/对应 balance，未改产品文案或运行逻辑。最终该对话用例 **1 passed / 11.35s**，含下载竞态、旧消息恢复和内容替换拒绝。此单例与前组重叠，不混加为一次全绿运行。
- 本次没有修改 UI/Tool/模板、未新增或执行浏览器场景，未调用外部模型或真实业务材料；API 与前端消费者证据分别记录。旧 Excel 引擎弃用与 Starlette 警告保留，没有关闭警告来取得通过。

证据与来源哈希见 `.omc/eval-artifacts/current-plan/p4-overlap-20261125/`。原 24 项中当前为 **15 项新入口本地验收＋3 项既有入口复用处置＋6 项待实现/验收**；P4-1 与全部开发计划仍未完成。


## 格式与去重差异验收（2026-11-26）

复用已有 `dataset_transform` 模板与 `data_ops.transform_dataset`，没有为了消除静态 ToolRef 差集新增重复模板或重复计算。新增 `format_columns`／`deduplicate_exact` 闭合操作，明确文本字段、固定方法和冲突检查键；新操作始终先发布来源／步骤审阅，用户开始后才运行。Agent 保留双遍语义授权。手动模式没有自由输入框，新增紧凑字段面板，覆盖数据处理、特征分析、建模、策略四类任务；先核对已保存的活动数据，审阅时再次显示平台绑定的准确来源。用户最终仍在对话中确认来源和切换新数据的行为。特殊分隔符字段不拼接为指令，缺项／否定／混合动作澄清，不部分执行。

核心及既有回归 94 passed／54.77 秒；最终发布换源／前端状态／启动绑定／渲染 31 passed／21.95 秒；四类任务真实 HTTP 与负控 9 passed／28.62 秒（集合重叠，分别记录）。HTTP 回读下载 Parquet，确认 6 行变 4 行，删除 2 条完全重复，客户 A 的 2 条异值全部保留，原表字节不变；刷新不会多次执行。最终实际 Chromium 手动／Agent **2 passed／42.12 秒**，中英往返、零页面／HTTP／控制台异常；受影响静态门禁通过，翻译 **5,995/5,995**、HTML **161 文件／3,771 条目** 零待审／诊断／失效记录。详细证据见 `.omc/eval-artifacts/current-plan/p4-cleanup-20261125/DELIVERY.md`。最初浏览器发现手动开始通道和表格平台标签问题，均修复并复验。结果仍明确“冲突未解决”，不将清理产物当作拟合参数或历史可用性认证。

截至本节，原 24 项为 **15 项新入口本地验收＋3 项既有入口复用＋2 项清理差异闭合＋4 项待实现/验收**。剩余为 `feature.bin_feature`、`feature.compute_psi`、`feature.correlation_analysis`、`feature.derive_date_features`，按上节真实语义差异继续；P4-1 仍未整体完成。未运行真实托管模型、远端 CI、历史业务或生产验收，未推送／发布。

## 三项诊断当前验收（2026-12-01）

**P4-1 三项诊断补验（2026-12-01，本地软件验收）**：在当前工作树重新执行单变量分箱、任意两总体 PSI、独立相关性诊断的完整入口检查，核心/HTTP/状态 **141 passed**，原特征/模板/语义路由 **191 passed**。修正审阅卡片未应用显示口径的问题，混合键值表只翻译明确标记的平台单元格，用户字段与标签来源保持原文；相应表格消费者最终 **80 passed**，三类任务的最终 HTTP 与表格消费者 **88 passed**（集合重叠，不合并计数）。六条实际 Chromium（手动/Agent × 三种诊断，1440×1000）通过，覆盖中英审阅与结果、一次真实执行、刷新恢复、源数据和工作区不变，零页面/HTTP/控制台异常。语义路由与总结使用合成夹具，不代表托管模型准确率。受影响 Ruff、JS/ESLint、项目配置的类型检查、翻译清单与 diff 通过；HTML 163 文件/3,771 条目，零待审、诊断或失效记录。证据与截图已保存在 `.omc/eval-artifacts/current-plan/p4-feature-diagnostics-20261201/DELIVERY.md`。

原 24 项处置现为 **15 新入口＋3 复用＋5 差异闭合＋1 日期衍生待实现/验收**；P4-1 及完整开发计划继续，未推送、发布或运行远端 CI。日期衍生按 `docs/superpowers/specs/2026-12-01-reviewed-date-derivation.md` 推进：显式解析格式、无效日期处理及参考时间，另存不可变新数据，选择并保存后才切换活动数据。现有月份算法为整日差除以 30.436875 后向下取整，须明确披露，不冒充日历完整月差。设计文档不是实现验收。

**P4-1 日期衍生与逐工具处置完成（2026-12-01）**。手动与 Agent 入口均可审阅并执行月份提取、日期差和月数派生。解析格式、无效值处理、输出名与参考日期由用户指定。月份差采用整日差除以 30.436875 后向下取整。结果卡提供新数据及冻结参数，两条桌面流程均验证下载、重放、刷新后只执行一次，以及选择并保存才切换活动数据。自定义输出名保留上游已知时间依赖。

核心与兼容用例 38 项、HTTP 15 项、导出相关组 39 项、真实 Chromium 2 项通过，各组有重叠。HTML 164 文件、3,773 项，零待审或错误。原审计的 24 项现为 15 项新增入口、3 项复用、6 项差异已补齐。语义响应用合成夹具，历史可得性和机构业务效果须另行验证。原始结果及截图见 `.omc/eval-artifacts/current-plan/p4-date-derivation-20261201/`。

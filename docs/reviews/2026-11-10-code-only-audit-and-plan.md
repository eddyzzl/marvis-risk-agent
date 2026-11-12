# MARVIS 纯代码审计与修改计划（2026-11-10）

**方法**：只读 `marvis/`、`tests/`、`scripts/`、CI 配置的源码，没有参考任何设计、计划、路线或历史审查文档。基线是 `main` @ `c07ba2e6`（V3.0.1）。四条并行只读审计（Agent 运行时、策略域冗余、全流程能力、平台外壳/前端/测试）加上我自己的模块级扫描和抽查。

**可信度标注**：

- **[已核实]**：我或审计代理读过对应代码行；其中标 ★ 的是我本人又抽查过一遍的。
- **[推测]**：从代码结构推断，没有跑通验证，动手前要先确认。

本次没有运行测试，也没有用真实模型跑过任何流程。所有结论都是静态阅读的结论。

**状态更新（2026-11-11）**：P0 的代码改动已完成并经过独立复核，见第 7 节"P0：对话可用性"。P0 还剩三项未做：真实模型基线（P0-1b，本机当时连不上模型）、用户消息去重（P0-3d）、单轮 LLM 调用上限（P0-4b）。第 1-6 节是 2026-11-10 的审计原文，其中 1.1 的 JSON 解析问题、2.3 的 AUTO 问题已被 P0 修掉，未回头改写。第 7 节已扩写成可以照着做的步骤。

---

## 0. 一页结论

| 问题 | 结论 |
|---|---|
| 1. 我最不自信的 | Agent 在真实本地模型上到底能不能把对话走下去。CI 里的 LLM 全是固定应答的假模型，仓库里没有任何一份真实模型的路由准确率或卡住率数据。 |
| 2. 你最大的盲点 | 投入严重失衡：策略域占全库约 2/3 的代码，而它用来做决策的利润口径是错的；数据接入、特征工程、贷后、监控这些决定"能不能独立负责业务线"的环节很薄或没有。 |
| 3. 三个月后失败的最可能原因 | 第一次真实用户用真实模型、真实数据上手时，对话反复停在"已保持当前状态"，而此时代码量已经大到单人改不动。 |
| 4. 我会加的功能 | 账户级现金流利润引擎 + 随机化冠军挑战者实验 + 生产结果回流，让策略优化有正确的目标函数和反馈信号。 |
| 5. 僵尸/屎山 | 真正的死代码很少（约 4.5K 行可低风险删除）。问题是重复和层层复验：同名小工具函数重复 1.3 万行，纯做字典形状检查的投影层 1.4 万行，测试里 1,715 条源码字符串断言把重构成本抬得很高。 |
| 6. 能否全流程、能否赋能业务人员 | 不能。建模、验证、策略开发这三段是真的能用；一个不会写代码的业务人员今天独立负责一条业务线还缺六块，见第 6 节。 |

规模事实 [已核实 ★]：Python 510,796 行 / 972 文件；JS 58,452 行；CSS 22,879 行；测试 435,706 行 / 1,033 文件；单一作者，5 个月 1,253 次提交。

---

## 1. 我最不自信的是什么

### 1.1 真实模型下的对话可用性（最不自信）

- **CI 证明的是确定性护栏，不是 Agent 质量。** 运行时评测里的"模型"永远回答 `confirm` / `current_workflow`，并把整句用户原话当证据引用（`tests/test_runtime_agent_benchmark.py:45-66`）。真实模型评测存在但明确不进 CI（`marvis/orchestrator/eval/cli.py:13`），`llm` 测试标记被 0 个测试使用，70 个测试文件用假 LLM。[已核实]
- **语义路由对弱模型极不宽容。** 自由文本要经过两次独立 LLM 调用（路由 + 复核），两者必须一致、`confidence=="high"`、且 `evidence_quote` 是用户原文的字面子串，否则回"已保持当前状态"，没有任何词法兜底（`marvis/agent/semantic_intent.py:240-316, 508, 678-700`）。[已核实]
- **JSON 解析是严格的 `json.loads(raw.strip())`，不剥代码围栏**（`marvis/agent/semantic_intent.py:476-485`）★。模型只要把回复包在 ```` ```json ```` 里就判 `non_json`，而且因为 `parsed_object=None`，修复步骤不会启动。同一仓库里 planner 和 gate 用的是宽容解析（`marvis/agent/json_reply.py:57`）。本地服务如果不支持 `response_format=json_object`（`marvis/llm_client.py:309-311`），这条路几乎每次都会停住。[代码已核实；目标模型的实际行为未知]
- **一次自由文本最多串行 4 次 LLM 调用**，策略请求编译再加 2-3 次（`marvis/agent/strategy_request_compiler/core.py:457,489,556`）。超时是按 socket 读计的，不是按调用计的（`marvis/llm_client.py:390,424`），慢速流式输出永远不会超时。[已核实]

### 1.2 策略请求的中文正则能否覆盖真实说法

`agent/` 加策略模板约 8.9 万行里，策略相关约 5.1 万行，主体是正则"落地"：全运行时共 590 个含中文字面量的正则，`strategy_request_compiler/pool.py` 86 个、`tree.py` 80 个。测试覆盖 268 次 `compile_strategy_request` 调用。换一种说法大概率落到澄清循环。[数量已核实；泛化能力是推测]

### 1.3 其他不自信的点

1. `marvis/agent/turn_handlers/dispatch.py:238-780` 里约 15 条分流通道的先后顺序是隐式的，LLM 之前的词法通道可能截走本该去别处的话。[推测]
2. AUTO 循环在确认中途失败后的状态（见 2.2）。[已核实代码路径，后果未实测]
3. 我没有读完策略域 15.9 万行的每一行；对它的判断来自结构统计和抽样。

---

## 2. 你最大的盲点

### 2.1 投入分布和"独立负责业务线"的目标错位

| 环节 | 代码量 | 状态 |
|---|---|---|
| 策略（`packs/strategy`） | 159,436 行，67 个工具，约 60 个模板里占 40 个 | 很深 |
| 建模（`packs/modeling`） | 32,311 行 | 扎实 |
| 验证（`validation/`） | 约 11K 行 | 扎实 |
| 数据（`data/` + `packs/data_ops`） | 约 23K 行 | 只支持文件和三种 SQL 源 |
| 特征（`feature/` + `packs/feature`） | 约 9.6K 行 | 宽表筛选为主 |
| 组合/Vintage | 约 5K 行 | 有基础 |
| 监控 | 约 4K 行 | 有检查，调度依赖应用常开 |
| 催收 | 约 3K 行 | 只有队列分配 |
| 贷后管理（预警、调额、客户管理） | 0 | 没有 |

全库提到 strategy 的 Python 文件合计 340,901 行，约占 2/3 [已核实 ★]。最近三个月的改动热点也全在策略对话处理和它的前端测试上。

### 2.2 确定性计算里有口径错误，而平台的立身之本是"确定性指标可信"

1. **利润和定价高估高风险段利润** [已核实 ★]：`marvis/packs/strategy/profit.py:77-81`、`marvis/packs/strategy/pricing.py:166-170`。收入按 EAD×利率×期限对所有贷款计（含违约户），再减 EAD×PD×LGD。违约后不停息、没有摊还和使用率、PD 观察期没有对齐贷款期限。后果是 cutoff 和定价网格系统性偏向多批高风险客户。策略域 15.9 万行的优化都建立在这个目标函数上。
2. **Markov 损失概率偏高** [已核实 ★]：`marvis/packs/analysis/loss.py:209-212` 丢掉 exited（结清）列后按行重新归一，结清的概率质量被摊回逾期和损失状态。结清应该是第二个吸收态。
3. **评分卡 WOE 不带样本权重** [已核实 ★]：`marvis/packs/modeling/recipes/scorecard.py:130-143` 的 chimerge、单调方向、WOE/IV 都没用权重，而 LR 拟合用了（`:64-68`）。和模糊拒绝推断（`reject_inference.py:242-261`，每个拒绝样本拆成权重 p 和 1−p 的一坏一好）组合时，WOE 会被拉向 0。[组合路径是否在默认流程里可达：推测]
4. **特征 PSI 丢掉缺失值** [已核实]：`marvis/feature/binning.py:227-232`、`marvis/feature/metrics.py:445`。缺失率漂移在 CSI 里看不到，而缺失率突变恰恰是线上最常见的数据事故。
5. **特征筛选在没有 split 列时静默用全量数据** [已核实 ★]：`marvis/feature/screen.py:173-174`，和 `feature/fit_scope.py:31-58` 的"无切分即报错"不一致。

### 2.3 AUTO 模式会留下不真实的记录

- `agent_autodrive_turn` 不检查确认的返回值（`marvis/agent/turn_handlers/dispatch.py:948-956`）★：确认失败会在同一个门上空转到预算耗尽；`DriverError` 在"AUTO 已确认"消息落库（`:907`）之后才抛出。[已核实]
- 模型没给理由时，平台替它写上"结果正常，继续。"（`marvis/agent/auto_drive.py:403`）★。这是编造的依据。
- `confidence` 不是必填（`auto_drive.py:152`），只有是数字时才比较阈值（`:450`）★，缺失就放行。
- 红旗只以"数量"传给模型（`auto_drive.py:92`），停机只看 envelope 里的 `risk_flags` 子串（`:502-506`）。

### 2.4 安全假设只在 macOS 成立

- Notebook 沙箱（sandbox-exec）和"Notebook 不能反调 API"的检查只在 darwin 生效（`marvis/local_execution.py:100-102`、`marvis/local_peer.py:125`、`marvis/plugins/native_isolation.py:97`），但仓库有 Windows 安装包工作流，CI 跑在 ubuntu，约 22 个 darwin 专属测试在 CI 里从不执行。默认网络模式是 `trusted_local`，命令不加包装直接跑。[已核实]
- 没有 Origin/Host 校验（`marvis/app.py:560-689`）：未设本地 token 时，用户自己浏览器里的恶意网页可以对多段表单端点发跨站 POST（`routers/materials.py:61`、`routers/validation_batches.py:80`、`routers/scans.py:137`、`routers/data.py:169,498`），DNS 重绑定也开着。[已核实]
- LLM API key 明文、默认权限、非原子写入（`marvis/llm_settings.py:117-122`）。[已核实]

### 2.5 测试数量给了虚假的安全感

43.6 万行测试里，217 个文件读 `marvis/static` 源码，约 1,715 条 `assert "字面量" in 源码`；`tests/test_frontend_static_v2.py` 一个文件 11,062 行。这类断言保护的是"代码长这样"，不是"功能是对的"，并且让每次删改都要同步改测试。CI 已经从 4 片拆到 8 片，每片上限 120 分钟。[已核实]

> 2026-11-11 实测更正：CI 慢不是这些断言造成的。它们单个不到 0.1 秒，这一档合计只占测试总时间的 1.2%；时间花在 487 个 5 秒以上的测试（46%）和分片方式上。删这些断言的理由只剩"让重构不被无意义的红测试拖住"。数据和做法见第 7 节 P3 的 T0。

---

## 3. 三个月后失败的最可能原因

按可能性排序：

1. **首次真实使用即卡住。** 真实本地模型 + 真实业务说法 → 语义路由和策略编译反复要求澄清。用户感知是"它听不懂"，而你手里没有任何卡住率数据能在此之前发现问题（1.1、1.2）。
2. **复杂度超过单人维护能力。** 51 万行、65 个超 2,000 行的文件、727 个超 100 行的函数、6 套意图判定机制、5 种 LLM JSON 解析器，一个作者。最近三个月 +30.3 万 / −10.1 万行，增速没有放缓。任何一次底层调整都要穿过 13,494 行重复小函数和 1,715 条源码断言。
3. **一个口径错误在真实业务里被发现。** 利润口径（2.2-1）最危险：它直接决定通过率建议。一次被风控负责人指出"这个利润算法不对"，平台"确定性指标可信"的定位就没了。
4. **用户的真实场景落在薄弱环节。** 来的人要做贷后预警、调额、或者从流水/征信明细造特征，平台没有。

---

## 4. 我会加的一个功能：闭环决策经济学引擎

策略域的深度已经够了，缺的是正确的目标函数和反馈信号。

1. **账户级现金流利润**：按期摊还、违约即停息、提前结清、使用率、资金成本、PD 观察期对齐贷款期限。替换 `profit.py` / `pricing.py` 现在的静态公式，所有 cutoff、定价网格、影响立方体、策略池改用它。
2. **价格弹性 / 提款率模型**：定价不再假设提款率恒定。
3. **随机化冠军挑战者实验设计**：样本量、分流比例、功效计算、停止规则；现在的冠军挑战者只是离线报告对比（`marvis/packs/strategy/tools.py:4377`）。
4. **生产结果回流**：实验组的真实表现回灌到监控和下一轮策略开发。

为什么是它：市面上的工具大多停在"通过率 vs 坏账率"，能把策略直接对到利润并用真实实验闭环的很少；而这正好能把已经投入的 15.9 万行策略代码的价值兑现。第 1 步同时修掉 2.2-1 的口径错误。

备选（更小、更快见效）：**逐户原因码 / SHAP 解释**。代码里没有任何 SHAP 解释器，拒绝原因和监管解释现在都出不了。

---

## 5. 僵尸代码与屎山：现状和减法清单

### 5.1 现状

- **模块级死代码很少** [已核实 ★]：无入边且无字符串引用的模块合计约 1.7K 行。
- **函数级死代码** [已核实]：54 个无任何引用（556 行），92 个只被测试引用（2,171 行）。
- **没有孤儿 JS**：124 个 JS 文件都能从 `app.js` 到达。CSS 约 3%（63 个类选择器）无引用。
- **重复** [已核实]：出现 6 次以上的同名小函数合计 13,494 行。

| 函数 | 副本数 | 行数 |
|---|---|---|
| `_canonical_json` | 85（策略域 70） | 901 |
| `_hash` | 64 | 313 |
| `_text` | 60 | 299 |
| `_sha256` | 52 | 172 |
| `_non_negative_int` / `_positive_int` | 46 / 41 | 402 |
| `_exact_fields` | 38 | 498 |
| `_validate_inputs` | 28 | 1,434 |
| `_tool_output` | 17 | 748 |
| `_prepare_output_directory` | 14 | 406 |
| `_validate_provenance` / `_artifact_provenance` | 8 / 8 | 1,325 |

  其中 49 组函数的 AST 完全相同（783 行）。共享位置已经存在但没人用：`marvis/decision_twin/_canonical.py:10`、`marvis/packs/strategy/input_validation.py:53`（只有 2 个导入方，另有 14 份本地 `_require_exact_fields`）。

- **校验做了两遍以上** [已核实]：`marvis/plugins/runner.py:362` 已按 manifest 的 JSON Schema 校验输入，67 个策略工具里 65 个是封闭 schema，各工具的 `_validate_inputs` 又查一遍缺失和多余键。`validate_automatic_tree_asset` 在 13 个文件里被调 25 次。
- **不做计算的大文件** [已核实]：`packs/strategy/report_bundle_adapters.py`（8,464 行）和 `candidate_lab_projection.py`（5,748 行）里没有任何 groupby/numpy 运算，全是字典的复验和投影。策略域有 152 个 `*SCHEMA_VERSION*` 常量、223 个不同的 `"strategy.*.vN"` 字面量，manifest 是 17,338 行 JSON。
- **并行的新旧实现都还活着** [已核实]：
  - 样本设计三套模板（`marvis/orchestrator/templates/strategy.py:1071, 1230, 1380`），约 14.8K 行 / 7 个文件；选择器在 `marvis/agent/strategy_workflows/_foundation_delivery.py:1592`。
  - 交互树修订 v1 只为剪枝保留（`interactive_tree_tools.py:1112`），v2 已有等价的 `build_pruned_interactive_tree_revision_v2`。
  - 回测两套结果类型用 `backtest_compat.py:11` 的联合类型接在一起。
- **6 套意图/授权判定机制** [已核实]：`agent/service.py` 的 `is_*_intent`、`semantic_intent`、`instruction_router`、`orchestrator/intent.IntentRouter`、`utterance_targets_*` 门、`is_confirm`。
- **分层违规** [已核实]：`marvis/llm_client.py:16` 导入 `agent.json_reply`；`orchestrator/planner.py:14`、`reviewer.py:10` 导入 agent；`packs/strategy/asset_stability_report_service.py:12` 导入 `agent.turn_handlers.strategy_candidates` 的私有函数。
- **超长函数** [已核实]：`risk_analysis/calculations.py:188 calculate_vtg_terminal` 812 行；`turn_handlers/dispatch.py:109 dispatch_driver_turn` 694 行；`routers/validation_agent.py:763 post_agent_message` 627 行。圈复杂度都在 100 以上。
- **错误吞没** [已核实 ★]：全库 679 处 `except Exception`，Agent 运行时范围内 238 处、其中 40 处静默。
- **前端** [已核实]：`app.js` 10,667 行、566 个顶层函数，55 个是指向模块的薄转发（迁移做了一半）。i18n 用中文原文做 key，6,559 个 key 里 108 个已失配；改任何中文文案都会静默弄坏英文界面。前端有 5 处把后端自由文本当业务事实解析（`js/material-binding-dialog.js:43-55`、`js/api.js:29`、`app.js:6107-6114`、`js/v2/model_delivery_panel.js:618-621`、`app.js:10392-10406`）。
- **持久化** [已核实]：148 张表、多个 schema 所有者。主 schema 有版本迁移（`db_schema.py`，v46），但约 30 张表是无版本的 `CREATE TABLE IF NOT EXISTS`（`agent_memory_schema.py`、`institution/schema.py`、`risk_context/source_schema.py`、`reference_decision/schema.py`、`plugins/capability_versions.py`），以后改列没有升级路径。

### 5.2 减法清单

**低风险（合计约 4.5K 行，功能不变）**

| # | 动作 | 约省 | 位置 |
|---|---|---|---|
| S1 | 删除无非测试入边的模块及其测试 | 1.9K | `decision_twin/counterfactual.py`(857)、`orchestrator/eval/runtime_cases.py`(263)、`sample_data.py`(217)、`kernel_probe.py`(183)、`orchestrator/eval/runtime_archive_online.py`(182)、`runtime_archive_strategy.py`(123)、`data/sampler.py`(46)、`db.py`(39)、`drafts/language.py`(31) |
| S2 | 删除已核实的死函数 | 0.55K | `interactive_tree_revision.py:445`、`candidate_stability_tools.py:1676`、`interactive_tree_revision_v2.py:1610`、`validation_batch_runner.py:495`、`validation_app_service.py:1285/1393/1413`、`agent/validation_stages.py:1038`、`pool_impact_tools.py:1684`、`scorecard_candidate.py:547/656`、`strategy_adoption.py:75` |
| S3 | 49 组 AST 相同的函数并入共享模块 | 0.78K | 新建 `marvis/packs/strategy/_shared.py` 或扩充 `input_validation.py` |
| S4 | `_canonical_json` / `_sha256` / `_object_without_duplicate_keys` 统一为一个带 `error=` 参数的实现 | 1.0K | 逐个副本核对 `ensure_ascii` / `allow_nan` / `sort_keys`，保证哈希输出不变 |
| S5 | manifest 入口直接指向 `run_*`，删掉 46 个薄包装 | 0.4K | `packs/strategy/tools.py:35-233` 及对应 `tool_*` |
| S6 | 删 63 个无引用 CSS 选择器、108 个失配 i18n key、3 个无引用脚本 | 小 | `v2-governance.css`、`dialogs-governance.css`、`js/i18n-en.js`、`scripts/acceptance_screenshots.py` 等 |

不要删：`orchestrator/eval/acceptance.py`（`scripts/check_audit_closure.py` 在用）、`institution_adapters/reference_endpoint.py`（独立 CLI）、`legacy_strategy_to_spec`（`tools.py` 里 8 处调用）、再导出垫片模块（如 `packs/modeling/recipes/xgb_multiclass.py`）。

**中风险（要先确认前提）**

| # | 动作 | 约省 | 前提 |
|---|---|---|---|
| M1 | 其余同名小函数（`_text`、`_hash`、`_positive_int`、`_exact_fields` 等）收敛 | 5-8K | 错误信息会变，断言精确报错文本的测试要同步改 |
| M2 | 28 个 `_validate_inputs` 去掉键集合检查，只留业务校验 | 0.5-0.8K | 确认没有绕过 runner 直接调工具的路径（路由、测试） |
| M3 | 剪枝改发 v2，v1 只留旧产物的只读校验 | 0.6-0.9K | 旧 v1 产物仍可读 |
| M4 | 退役 `STRATEGY_SAMPLE_DESIGN_V2` 兼容链，全部走 native | 1-3K | [推测] native 是超集，需要用现有兼容用例验证 |
| M5 | 6 套意图判定收敛为"精确短值 + 语义路由"两层 | 待估 | 先有 P0 的真实模型评测基线，才能证明没退化 |
| M6 | `dispatch_driver_turn`、`post_agent_message`、`calculate_vtg_terminal` 拆分 | 不省行，降复杂度 | 行为测试覆盖到位 |
| M7 | `app.js` 剩余逻辑迁到模块，删 55 个转发 | 待估 | 先处理源码字符串断言（见 T1） |

**高风险（收益最大，放最后）**

| # | 动作 | 约省 | 说明 |
|---|---|---|---|
| H1 | `report_bundle_adapters.py` + `candidate_lab_projection.py` 的复验塌缩为"加载时验一次，之后信任已认证的绑定" | 数千行 | [推测] 需要先画清信任边界，单独写设计 |
| H2 | 152 个 schema 版本常量、17K 行 manifest 的生成化 | 待估 | 改用单一来源生成，手写部分只留差异 |

**测试侧（T1，决定以上所有减法的成本）**

把约 1,715 条源码字符串断言分三类处理：能用现有 node 行为测试覆盖的直接删；表达真实行为的改写成行为测试；纯粹锁定实现细节的删。先从 `tests/test_frontend_static_v2.py` 开始。目标是测试行数下降、CI 时间下降，而行为覆盖不降。

---

## 6. Agent 能做全流程吗？能赋能业务人员独立负责业务线吗？

**不能。** 建模 → 验证 → 策略开发这一段是真的；前后两头和生产衔接不够。

### 6.1 各环节状态 [已核实，除非另标]

| 环节 | 状态 | 有什么 | 缺什么 |
|---|---|---|---|
| 数据 | 部分 | CSV/Excel/parquet/feather；DuckDB/SQLite/PostgreSQL 的 SQL（`data/sql_ingest.py:57-59`）；JOIN 引擎、as-of join、标签构建和账龄成熟度（`packs/labeling/tools.py:60,151`）；时间外切分；无切分即报错的训练集拟合约束 | Hive/Oracle/数仓连接器；SQL 默认 100 万行上限（`:65`）；DuckDB 4GB 上限（`data/backend.py:13,67`） |
| 特征 | 部分 | WOE/IV、chimerge、单调分箱、手工切点、PSI/CSI、相关性、交叉和日期特征 | 从流水/征信明细批量造多时间窗特征的工厂；现有衍生只有宽表交叉和 count/sum/mean（`feature/derive.py:15-17`） |
| 建模 | 基本完整 | LGB/XGB/LR/CatBoost/评分卡/DNN、调参、单调约束、PDO 刻度、校准、PMML 导出、实验对比、报告 | SHAP 和逐户原因码；ONNX；公平性只出证据不出结论；拒绝推断只有 MVP（`packs/modeling/reject_inference.py:68`） |
| 验证 | 完整 | KS/AUC/PSI、lift、稳定性、月度 PSI、压力测试、过拟合、Notebook vs PMML 一致性 | — |
| 策略 | 很深 | cutoff、规则挖掘、自动树和交互树、交叉矩阵、投票、策略池、影响立方体和换入换出、回测、额度×利率网格、导出 DSL/Python/DuckDB SQL | 利润口径错误（2.2-1）；随机化 A/B 实验设计；价格弹性 |
| 组合/Vintage | 部分 | Vintage、滚动率、流转率、迁移矩阵、Markov 损失 | Markov 口径错误（2.2-2）；IFRS9 分阶段、全周期 PD、折现、资本 |
| 监控 | 部分 | 分数 PSI、特征 CSI、KS/AUC 下降（`packs/modeling/monitor_tools.py:282-303`）、策略监控、SQLite 租约调度（`operations/lifecycle.py:20-58`） | 调度只在应用开着时跑；告警只进应用内收件箱（`operations/integration.py:225`） |
| 贷后 | 基本没有 | 催收队列分配（`collection/planning.py`） | 催收评分卡、早期预警、调额、客户管理 |
| 部署 | 部分 | 规则部署的制单/复核/管理员三人审批（`institution_adapters/deployment.py:24-26`） | 实时模型打分服务；参考端点明确不是生产验收（`reference_endpoint.py:1-5`）；角色只有管理员和分享 ACL |

另外有 20 个 manifest 工具（如 `modeling.calibrate_model`、`modeling.reject_inference`、`feature.woe_encode_categorical`、`strategy.diagnose_time_leakage`）不在任何模板里，只能通过 LLM 自由规划到达，对话主路径走不到。[引用关系已核实；实际是否可达：推测] 也就是说校准、拒绝推断这些"已实现"的能力，普通用户很可能用不上。

### 6.2 业务人员独立负责业务线的阻塞项（按严重度）

1. **对话可用性未经真实模型验证**（第 1 节）。这是前提，不过关其余都谈不上。
2. **没有贷后**：预警、调额、催收模型。存量资产管理是一条业务线一半以上的日常工作。
3. **宽表要别人先准备**：没有明细级特征工厂和数仓连接器，实际上还是需要会写 SQL/代码的人。
4. **模型出不了生产**：只有 PMML 文件和规则部署，没有打分服务。
5. **监控不可靠**：依赖桌面应用常开，告警出不去。
6. **没有原因码**：拒绝原因和监管解释做不了。
7. **利润口径不能直接用于决策**（2.2-1）。
8. **没有拨备和资本**：财务和监管报送做不了（是否在你的目标范围内由你定）。

---

## 7. 修改计划

每一项都按同一格式写：**为什么**、**改哪里**、**怎么改**、**怎么验收**。标 ✅ 的已完成并合并到本地 `main`（提交 `75a722bd`，2026-11-11，未推送）；标 ⬜ 的未做。

通用约定：

- Python 命令用 `/opt/miniconda3/envs/py_313/bin/python`。
- 每项单独提交；先写会失败的测试，再改代码。
- 改确定性口径的，测试里必须有一个能手算核对的小样例，并在产物里带口径版本号。
- 行号是 2026-11-11 的位置，动手前以函数名为准重新定位。

### P0：对话可用性

#### 已完成（2026-11-11）

| 项 | 改了什么 | 位置 |
|---|---|---|
| ✅ P0-2 语义路由容忍包装 | 严格解析失败时，只在全文恰好有一个顶层 `{...}` 的情况下剥掉代码围栏、`<think>` 块或前后说明文字再解析；重复键、非标准常量、字段、证据子串等检查全部不变。两个对象、同一对象重复、外层未闭合都拒绝 | `marvis/agent/json_reply.py::extract_sole_json_object`、`marvis/agent/semantic_intent.py::_parse` |
| ✅ P0-3a AUTO 决策必须自带依据 | confirm/adjust/replan 缺 `reason` 或缺 `confidence` 即转人工（先走已有的一次重试）；`confidence` 接受 0–1 的有限数值，也接受 high/medium/low 标签（折算 0.9/0.5/0.2，只有 high 过 0.6 门槛）；NaN/inf/布尔值不算置信度；平台不再替模型写"结果正常，继续"；schema 的 required 加了 `confidence`；提示词升到 v3 | `marvis/agent/auto_drive.py::_parse_decision`、`_confidence`、`_gate_decision_schema`；`marvis/llm_prompts.py::GATE_SYSTEM_TEMPLATE` |
| ✅ P0-3b AUTO 循环不再静默或空转 | 调整无值、重规划无计划、驱动器拒绝（`DriverError`）都写一条停机消息；动作后同一个门（内容和 metadata 完全相同）仍开着即判定"没推进"并停机 | `marvis/agent/turn_handlers/dispatch.py::agent_autodrive_turn` |
| ✅ P0-3c 严重红旗停机 | 门上带"疑似硬泄漏 / 拼接行数变化或膨胀 / 同键冲突"时，AUTO 不能直接 confirm；仍可通过节点声明的控件 adjust。口径由项目负责人 2026-11-11 确认 | `marvis/agent/auto_drive.py::_severe_red_flags`、`_halt_confirm_on_severe_red_flags` |
| ✅ P0-4a 整次调用总时限 | 一次逻辑调用（含重试、含流式）有总时限：默认取 300 秒、4 倍读超时、`max_tokens / 2` 三者最大值；profile 里的 `total_timeout_seconds` 可覆盖；过了时限不再重试 | `marvis/llm_client.py::_call_budget_seconds`、`complete`、`_read_completion_content` |
| ✅ P0-5 验证启动判定收紧 | 按子句判断：承载启动短语的子句如果是解释、提问、条件或推迟（等会/稍后/明天），不算启动命令；其他子句里的附带说明不影响 | `marvis/agent/service.py::_start_is_only_mentioned`、`is_start_validation_intent` |
| ✅ P0-1a 卡住率评测工具 | 回放带标注的说法，分别报告卡住率、误路由率、误动作率、每条 LLM 调用数和耗时；模型没回答的用例单独计数、不进比率，超过一成即判定本次不算基线；报告不含任何原文或模型回复 | `marvis/orchestrator/eval/semantic_stall.py`、`scripts/eval_semantic_stall.py`、`scripts/eval_data/semantic_stall_seed.jsonl` |

独立复核（只读代理）结论为"修完再通过"，提出的必修项和建议项均已处理。已知遗留：

- `total_timeout_seconds` 目前只有直接传 profile 字典才生效，`marvis/llm_settings.py:229` 构造 profile 时没有透传，设置界面也没有这一项。
- AUTO 捕获 `DriverError` 后，接口从原来的 409 变成 200 加一条停机消息。前端没有发现依赖 409 的代码。
- `marvis/llm_client.py` 的 `except TimeoutError` 分支重试前不检查是否已经向界面推过内容（本次改动之前就有），流中途超时可能重复输出。见 P2-9。

#### ⬜ P0-1b 跑出真实模型基线

**为什么**：这是整个 P0 的验收依据。2026-11-11 试跑时本机连不上 `api.deepseek.com`（SSL 握手被断开），46 条用例模型一条都没回答，没有得到任何数字。

**怎么做**：

1. 让本机能连上模型。优先把 `workspace` 的默认模型切成目标本地模型（32-72B），因为托管 DeepSeek 的结果只能当上限参考。
2. 先确认连通：
   ```bash
   curl -sS -o /dev/null -w "%{http_code}\n" --max-time 15 <模型地址>/models
   ```
3. 跑基线：
   ```bash
   /opt/miniconda3/envs/py_313/bin/python scripts/eval_semantic_stall.py --workspace workspace
   ```
   退出码 0 才算有效；退出码 3 表示太多用例没得到模型回答，这次不算。
4. 把生成的 `workspace/eval/semantic-stall-<时间>.json` 复制一份留作基线，之后每次改路由、提示词或换模型都带 `--baseline <那份文件>` 重跑。卡住率允许浮动 5 个百分点，误路由率和误动作率不允许上升。
5. 目标模型和一个更弱的对照模型各跑一次，两份都留。

**用例要换成真的**：`scripts/eval_data/semantic_stall_seed.jsonl` 里的 46 条是我手写的。请向业务同事收集每个工作流至少 30 条原话替换或追加。格式是一行一个 JSON：

```json
{"id": "唯一编号", "group": "分组名", "task_type": "vintage|modeling|strategy|data_join|feature_analysis|validation|portfolio", "context": {...}, "allowed_intents": [...], "instruction": "用户原话", "expected_intent": "期望意图，不该动作的填 none"}
```

`context` 和 `allowed_intents` 必须和线上一致，照 `marvis/agent/turn_handlers/semantic.py::_semantic_intent_route_contract` 对应任务类型的分支抄；`tests/test_semantic_stall_eval.py::test_seed_cases_load_and_use_contexts_the_platform_accepts` 会检查平台是否接受这些上下文。目前只覆盖了 vintage 选目标、modeling、strategy 三种场景，缺 data_join、待确认问数（`{"pending": "adhoc_query"}`）和 vintage 等材料阶段。

**验收**：有两份带数字的报告；用例数不少于 150 且来自真实说法；把卡住原因分布（报告里的 `stall_failure_codes`）贴进本文件，作为 P0-1c 和 M5 的输入。

#### ⬜ P0-1c 根据基线处理最大的卡住原因

基线出来后按 `stall_failure_codes` 从多到少处理。先约定判断方式：

| 原因码 | 含义 | 处理方向 |
|---|---|---|
| `..._non_json` | 包装之外的格式问题 | 看 `workspace` 日志里的响应形状（不含原文），决定是否需要再放宽 |
| `..._evidence_quote_not_in_instruction` | 模型引用的不是原文 | 修复调用已存在；看修复成功率，考虑允许忽略空白和全半角差异后再比对 |
| `semantic_intent_pass_disagreement` | 两遍判断不一致 | 多数是意图定义有重叠；改 `marvis/agent/semantic_intent.py::_INTENT_DEFINITIONS` 的措辞，不要去掉第二遍 |
| `semantic_intent_unsafe_decision` | 模型给了 medium/low 置信度或带保留标志 | 先看是不是用例本身有歧义；不要直接降低门槛 |
| `accepted_as_none` | 模型认为不在允许范围 | 多半是说法落在意图定义之外；补定义或补意图 |

每处理一类就重跑基线对比。误路由率或误动作率上升的改动一律回退。

#### ⬜ P0-3d 用户消息去重

**为什么**：`marvis/agent/turn_handlers/turn_runner.py:52-59` 在进入事务之前就把用户消息写库。网络重试或双击会留下两条一样的用户消息，并可能把同一句话执行两次。后端分不清"重试"和"用户真的又说了一遍"，所以要让前端每次发送带唯一编号。

**改哪里、怎么改**：

1. 请求体加字段。`marvis/api_schemas.py::AgentMessageRequest`（约 2254 行）加 `client_message_id: str | None = None`，限制为 8-64 位的字母数字和连字符。
2. 前端生成编号。`marvis/static/js/v2/api_v2.js:104` 发送 `/api/tasks/{id}/agent/messages` 时带上 `crypto.randomUUID()`。**同一次发送的重试必须复用同一个编号**，所以编号要在用户点发送时生成，而不是在每次 fetch 时生成。同时检查 `app.js` 里是否还有别的地方直接发这个接口。
3. 落库。`agent_messages` 表（`marvis/db_schema.py:434`）加可空列 `client_message_id TEXT`，加唯一索引：
   ```sql
   CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_messages_client_id
       ON agent_messages(task_id, client_message_id)
       WHERE client_message_id IS NOT NULL;
   ```
   走 `db_schema.py` 的版本迁移（`SCHEMA_VERSION` 加 1，写一个迁移函数），不要只改建表语句。
4. 入口判重。`marvis/routers/validation_agent.py::post_agent_message`（761 行）和 V2 驱动入口在做任何事之前先查 `(task_id, client_message_id)`：已存在就直接返回当前会话状态（和首次请求同样的响应形状），不再执行。
5. 往下传。`marvis/repositories/tasks.py::add_agent_message` / `add_agent_message_on_connection` 增加可选参数 `client_message_id`；`turn_runner.py:53` 写用户消息时带上。AUTO 自己发的"确认"不带编号。
6. 唯一索引冲突（两个并发请求同时通过第 4 步）要捕获 `sqlite3.IntegrityError` 并按"已存在"处理，不能 500。

**怎么验收**：

- 同一编号连发两次：库里一条用户消息，驱动器只执行一次，两次响应的会话内容一致。
- 两个线程并发发同一编号：同上，且没有 500。
- 不带编号的旧客户端：行为和现在完全一样。
- 同样的文字、不同编号：两条消息都执行（用户真的说了两遍）。
- 旧工作区升级后能正常读写。

#### ⬜ P0-4b 单轮 LLM 调用次数和耗时上限

**为什么**：总时限只管单次调用。一轮对话里语义路由最多 4 次调用，策略编译再加最多 3 次（`marvis/agent/strategy_request_compiler/core.py:457,489,556`），都在同步请求里串行。

**先决条件**：等 P0-1b 的基线给出"正常一轮用几次、多久"。没有基线时先用宽松值：每轮最多 10 次调用、最长 15 分钟。基线出来后收紧到"P95 的 2 倍"。

**改哪里、怎么改**：

1. 新建 `marvis/agent/llm_turn_budget.py`，一个包装类：
   ```python
   class TurnBudgetExceeded(LLMClientError): ...

   class TurnBudgetedClient:
       def __init__(self, client, *, max_calls, max_seconds, clock=time.monotonic): ...
       def complete(self, **kwargs):
           # 超过次数或总耗时 -> raise TurnBudgetExceeded(error_kind=TIMEOUT)
           # 否则计数后转给 self._client.complete(**kwargs)
       def __getattr__(self, name): return getattr(self._client, name)
   ```
2. 在构造每轮运行时的地方包一层。找 `DriverTurnRuntime` 的构造处（`grep -rn "DriverTurnRuntime(" marvis`），把传进去的 `llm_client` 换成 `TurnBudgetedClient(llm_client, ...)`。**每轮新建一个包装**，不要复用。
3. AUTO 循环（`agent_autodrive_turn`）一轮里会连续处理多个门，它有自己的门数预算（`shared_lane._auto_gate_budget`）。AUTO 用的客户端单独包一层，上限取 `门数预算 × 2`（每个门最多一次决策加一次重试）。
4. 超限时用户要看到一句明确的话。语义路由已经会把 `client.complete` 的异常变成 `request_failed` 并回"已保持当前状态"，但那句话没说原因。在 `marvis/agent/turn_handlers/dispatch.py` 调 `route_semantic_intent` 之后，如果包装对象记录了超限，把回复换成"这一轮模型调用超出上限（N 次 / M 秒），已停止，没有执行任何动作。请重试或换一种更直接的说法。"
5. 上限放进 `marvis/llm_settings.py` 可配置，默认值写成模块常量。

**怎么验收**：

- 假客户端每次都返回需要修复的回复：第 11 次调用抛 `TurnBudgetExceeded`，会话里有上面那句话，没有任何计划被创建或推进。
- 假时钟推进超过上限：同上。
- 正常一轮（2 次调用）不受影响。
- 下一轮预算重新计数。
- 评测脚本的 `llm_calls_per_case` 没有因此变化。

### P1：修确定性口径

每项的固定流程：写手算小样例测试（先失败）→ 改 → 受影响的报告和产物加口径版本号 → 旧产物读取时标注"旧口径"，不静默重算。

#### ⬜ P1-1 利润和定价公式

**为什么**：`marvis/packs/strategy/profit.py:77-81` 的 `revenue = EAD × 年利率 × 期限` 对所有贷款计全额利息，违约户也算；`expected_loss = EAD × PD × LGD` 另减。结果是高风险段利润被高估，cutoff 和定价网格偏向多批高风险客户。`marvis/packs/strategy/pricing.py:166-170` 是同一个公式。

**最小修法**（本项只做这个，完整的现金流引擎见 P4-6）：

1. `ProfitParams` 加两个参数：
   - `default_timing_fraction: float = 0.5`：违约户在违约前平均付了多少比例的利息。0 表示一分没付，1 表示付满（等于现在的行为）。
   - `pd_horizon_months: int | None = None`：PD 的观察期。
2. 公式改为：
   ```
   存活收入 = EAD × 年利率 × 期限 × (1 − PD)
   违约户收入 = EAD × 年利率 × 期限 × PD × default_timing_fraction
   revenue = 存活收入 + 违约户收入
   expected_loss = EAD × PD × LGD            # 不变
   funding_cost、operating_cost             # 不变
   ```
3. PD 期限对齐：`pd_horizon_months` 给了且不等于 `term_months` 时，用恒定风险率换算：`PD_term = 1 − (1 − PD)^(term_months / pd_horizon_months)`，并在结果里记录用了换算。没给时在结果的 warnings 里写"未声明 PD 观察期，按与贷款期限一致处理"。
4. `pricing.py` 调同一个函数，不要再抄一遍公式。
5. 结果对象加 `formula_version = "profit.v2"`。所有读利润结果的地方（影响立方体、策略池、报告适配器）遇到没有版本号的旧产物要显示"旧利润口径（违约户计全额利息）"。用 `grep -rn "net_profit\|ProfitResult" marvis/packs/strategy marvis/output` 找全。

**手算样例**：EAD 10,000，年利率 24%，期限 12 个月，PD 10%，LGD 60%，资金成本 4%，单笔运营成本 50，`default_timing_fraction = 0.5`。

- 旧：收入 2,400，损失 600，资金 400，运营 50，净利 1,350。
- 新：收入 = 2,400×0.9 + 2,400×0.1×0.5 = 2,280，净利 1,230。

**验收**：样例测试通过；`default_timing_fraction=1` 时和旧结果逐位一致；PD 越高，新旧差距越大（单调性测试）；一份真实策略产物重算后，高风险段利润下降、最优 cutoff 不比原来更松。

#### ⬜ P1-2 Markov 损失概率

**为什么**：`marvis/packs/analysis/loss.py:195-220`（把 N×(N+1) 平均矩阵收缩成 N×N 的那个函数）丢掉 exited（结清）列后按行重新归一，结清的概率被摊回逾期和损失状态，损失概率偏高。

**怎么改**：

1. 保留 exited 作为第二个吸收态。方阵变成 (N+1)×(N+1)：原 N 个状态加 exited；exited 行是自环。
2. 不再做"丢列后重新归一"。行和不为 1 时（数值误差之外）报错。
3. 吸收概率按标准吸收马尔可夫链算：把状态分成瞬态 T 和吸收态 {loss, exited}，`B = (I − Q)^-1 R`，取 loss 那一列。
4. "无法估计"的行为保持：某状态没有任何迁出观测时，P(损失) 置 None 并示警。但"只迁往 exited"现在是有效观测，P(损失) = 0，不再算无法估计。
5. 输出加 `p_exit` 一列和 `method_version = "markov.v2"`。

**手算样例**：两个瞬态 M0、M1，加 loss 和 exited。M0 → M0 0.8、M1 0.1、exited 0.1；M1 → M0 0.3、M1 0.2、loss 0.5。手算 M0 的 P(损失) = 0.3846（5/13），P(结清) = 0.6154（8/13）。旧算法因为把 M0 的 0.1 结清质量摊回去，会得到 1.0。

**验收**：样例测试；每个瞬态的 P(损失) + P(结清) = 1；没有 exited 列的旧输入结果不变。

#### ⬜ P1-3 评分卡 WOE 带样本权重

**为什么**：`marvis/packs/modeling/recipes/scorecard.py::_fit_woe_maps`（122-146 行）调 `chimerge_edges`、`monotonic_direction`、`monotonic_edges`、`compute_woe_iv` 时都没传权重，而后面的 LR 拟合用了权重（64-68 行）。有权重列时分箱和 WOE 与模型不是同一个口径。和模糊拒绝推断（`reject_inference.py:242-261`）组合时影响最大。

**怎么改**：

1. `marvis/feature/` 下这四个函数各加可选参数 `sample_weight: np.ndarray | None = None`。内部把"计数"换成"权重和"：好坏样本数、箱占比（`min_bin_pct` 按权重占比）、卡方统计量的观测值和期望值。`None` 时走原路径，保证不带权重的结果逐位不变。
2. `_fit_woe_maps` 从 `train[config.sample_weight_col]` 取权重传下去。
3. 特征筛选和 IV 排序（`feature/screen.py`、`feature/metrics.py`）同样接收权重；这一步可以拆成单独提交。
4. 权重校验：负数、NaN、全零报错。
5. 报告里写明"分箱与 WOE 按样本权重计算"。

**手算样例**：一个特征两个箱。箱 A：好 80、坏 20；箱 B：好 60、坏 40，权重全 1 时 WOE_A = ln((80/140)/(20/60)) = 0.539。把箱 B 的坏样本权重改成 2：坏的权重和 = 20 + 80 = 100，WOE_A = ln((80/140)/(20/100)) = 1.050。（这里按 ln(好占比/坏占比) 写；代码如果用相反符号，数值取负即可，以现有约定为准。）

**验收**：样例测试；权重全为 1 与不传权重结果一致；把每行复制 k 份与权重为 k 结果一致（这是加权实现正确性最强的检查）；模糊拒绝推断后的 WOE 不再被拉向 0。

#### ⬜ P1-4 PSI/CSI 包含缺失箱

**为什么**：`marvis/feature/binning.py:227-232` 把 NaN 分到 -1 箱，`marvis/feature/metrics.py:445` 计算时把它排除。缺失率从 2% 变成 30% 这种最常见的线上数据事故，在 CSI 里完全看不出来。

**怎么改**：

1. PSI/CSI 计算把缺失作为一个独立的箱参与求和。
2. 某一侧占比为 0 时沿用现有的平滑处理（先读清楚现在用的是加小常数还是跳过，保持一致）。
3. 额外输出 `missing_rate_expected`、`missing_rate_actual`、`missing_rate_delta` 三列。
4. 监控检查（`marvis/packs/modeling/monitor_tools.py:282-303`）加一条：缺失率绝对变化超过阈值（默认 5 个百分点）单独告警。
5. 输出加 `psi_version = "psi.v2_with_missing"`；历史监控结果对比时，不同版本的 PSI 不直接比较，界面上标注。

**手算样例**：两个非缺失箱各占 49%，缺失 2%；实际分布两个非缺失箱各 35%，缺失 30%。PSI = 2×(0.35−0.49)×ln(0.35/0.49) + (0.30−0.02)×ln(0.30/0.02) = 0.0942 + 0.7583 = 0.8525。旧算法先剔除缺失再归一，两边都是 50/50，PSI = 0。

**验收**：样例测试；没有缺失的数据结果不变；监控在样例上触发缺失率告警。

#### ⬜ P1-5 特征筛选没有切分列时不再静默用全量

**为什么**：`marvis/feature/screen.py::_dev_mask`（165-178 行）在没有 split 列或没有 holdout 值时返回全 True，筛选会看到 OOT。同一仓库的 `marvis/feature/fit_scope.py:31-58` 对同样情况是报错。

**怎么改**：`_dev_mask` 在没有可用切分时抛 `fit_scope` 里已有的那个带类型的错误，除非调用方显式传 `allow_full_fit=True`。工具层（`marvis/packs/feature/tools.py` 里调筛选的地方）把这个错误转成一个需要用户确认的门："当前数据没有切分列，是否用全量数据筛选特征（结果会偏乐观）"。确认后才带 `allow_full_fit=True` 重跑，并在结果里标注。

**验收**：无切分列直接调用报错；经确认后能跑且结果带标注；有切分列的行为不变；AUTO 不能自动确认这个门（给它声明一个人工复核的风险标记）。

#### ⬜ P1-6 拒绝推断样本是否进入 test/OOT 指标（先查再定）

**为什么**：推断出来的"坏/好"不是真实标签，只应该进训练集。如果它们也进了 test 或 OOT 的 KS/AUC，评估是虚的。这一项我没有追踪完。

**怎么查**：从 `marvis/packs/modeling/reject_inference.py` 的输出开始，看增广后的数据集是整表替换还是只替换训练部分；再看 `marvis/packs/modeling/evidence.py` 和评估工具取 test/OOT 时有没有按"是否为推断样本"过滤。写一个测试：构造带拒绝样本的数据，跑完整流程，断言 test/OOT 的样本量等于原始已批准样本量。

**怎么改**（如果确实混进去了）：增广行加一列 `is_inferred`，切分时强制归入训练集，评估时过滤并在报告里写明"评估仅用真实标签样本"。

### P2：安全和可靠性

#### ⬜ P2-1 Host 和 Origin 校验

**为什么**：`marvis/app.py:560-689` 的本地访问守卫只看对端是不是回环地址。没设本地 token 时，用户浏览器里的任意网页可以对多段表单端点发跨站 POST（`routers/materials.py:61`、`validation_batches.py:80`、`scans.py:137`、`data.py:169,498`），DNS 重绑定也可以读接口。

**怎么改**：在守卫最前面加两条检查。

1. `Host` 头必须是 `127.0.0.1[:端口]`、`localhost[:端口]`、`[::1][:端口]` 或环境变量 `MARVIS_ALLOWED_HOSTS` 里列出的值，否则 421。
2. 非 GET/HEAD/OPTIONS 请求：有 `Origin` 头时，它的主机和端口必须等于 `Host`（或在允许列表里），否则 403。没有 `Origin` 头的放行（命令行工具和测试客户端不带）。

**验收**：`Host: evil.example` 被拒；带 `Origin: https://evil.example` 的表单 POST 被拒；页面自身的请求正常；`TestClient` 默认的 `Host: testserver` 需要在测试夹具里加入允许列表，注意这会碰到很多现有测试，先跑一遍看范围。

#### ⬜ P2-2 API key 落盘

`marvis/llm_settings.py:117-122`：改成先写同目录临时文件（创建时权限 0600），再 `os.replace` 原子替换；已有文件启动时修正权限为 0600。可以照 `marvis/routers/plugins.py` 里插件管理 token 的写法。Windows 上 `chmod` 基本无效，测试按平台跳过权限断言。

#### ⬜ P2-3 非 macOS 上的 Notebook 隔离

**为什么**：沙箱和"Notebook 不能反调接口"只在 darwin 实现（`marvis/local_execution.py:100-102`、`marvis/local_peer.py:125`、`marvis/plugins/native_isolation.py:97`），但仓库有 Windows 安装包工作流。

**怎么改**（按成本从低到高，至少做前两条）：

1. 启动时探测隔离能力，没有沙箱时在健康检查接口和任务创建界面明确显示"当前平台不隔离 Notebook，仅运行你信任的 Notebook"。
2. 没有沙箱时，执行 Notebook 前要求一次显式确认（每个任务一次），确认记录进审计。
3. CI 加一个 macOS 任务，只跑约 22 个带 darwin `skipif` 的测试。
4. Linux 上用 `bubblewrap` 或 `unshare` 做网络隔离（可选，另立设计）。

#### ⬜ P2-4 资源上限

- Notebook 子进程内存上限：`marvis/execution_environment.py:30-35` 默认 None。改成默认取物理内存的一半，可配置；`marvis/plugins/subprocess_worker.py:995` 的 rlimit 里加 `RLIMIT_AS`（macOS 上不可靠，改用 `marvis/resource_monitor.py` 已有的进程树监控按 RSS 超限终止）。
- 材料上传单文件上限：`marvis/routers/materials.py:46-57` 边读边计数，超过上限（默认 2GB，可配置）即中止并删除半截文件，返回 413。

#### ⬜ P2-5 记忆整理线程

`marvis/agent_memory/consolidation.py:42`（节流检查）和 `:88`（起线程）之间没有锁，并发请求可以各起一个线程。改成模块级 `threading.Lock` 保护"检查并登记"，并用一个最大并发为 1 的执行器；已有整理在跑时新请求直接返回"已在进行"。

#### ⬜ P2-6 无版本的附属表并入迁移链

约 30 张表用 `CREATE TABLE IF NOT EXISTS` 且没有版本：`marvis/agent_memory_schema.py`（5）、`marvis/institution/schema.py`（12）、`marvis/risk_context/source_schema.py`（4）、`marvis/reference_decision/schema.py`（3）、`marvis/plugins/capability_versions.py`（6）。以后加列没有升级路径。

**怎么改**：每个附属 schema 模块暴露 `SCHEMA_VERSION` 和 `migrate(conn, from_version)`；在 `marvis/db_schema.py::init_db` 的迁移链末尾统一调用，各自的版本记在一张 `schema_components(name, version)` 表里。第一次迁移只登记当前版本，不改结构。照 `marvis/operations/schema.py` 现有的 `operations_schema_meta` 做法即可。

**验收**：全新工作区和从 V3.0.1 升级的工作区，表结构一致；降级保护仍然有效。

#### ⬜ P2-7 空输出不算成功

`marvis/plugins/executor.py:546` 的 `output = result.output or {}` 把空结果当成功存下来，凭据检查只覆盖 `CANONICAL_RESULT_TOOLS`（`:670`）。改成：工具在 manifest 里声明了输出 schema 且有必填字段时，空输出记为失败，错误码 `tool_empty_output`。先统计有多少工具合法地返回空（`grep` manifest 里没有必填输出字段的工具），避免误伤。

#### ⬜ P2-8 静默吞异常

Agent 运行时范围内 238 处 `except Exception`，其中 40 处是 `pass` 或 `continue`。找法：

```bash
grep -rnE -A1 'except (Exception|BaseException)' --include='*.py' marvis/agent marvis/orchestrator marvis/plugins marvis/agent_memory | grep -E -B1 '^\S+-[0-9]+-\s+(pass|continue)$'
```

逐个分三类处理：确实可以忽略的，加一行说明为什么并记 debug 日志；应该让用户知道的，改成带原因码的消息；掩盖了真实故障的，去掉捕获。优先处理这四处：`plugins/executor.py:1389`（hook 分发）、`:1368`（`_no_progress` 探测出错时返回 False，等于"有进展"，方向反了）、`:825`（预检当建议）、`agent/plan_recovery.py:93,131`（恢复收尾出错即跳过）。

#### ⬜ P2-9 流中途超时不重复输出

`marvis/llm_client.py` 的 `except TimeoutError` 分支：重试条件加上 `not delta_fired["value"]`，和旁边 `OSError` 分支一致。已经向界面推过内容后超时，按"流中断"报错，不重试。

### P3：做减法

**顺序很重要**：T0 → T1 → S1-S6 → M1-M4 → 分层修复 → M5-M7 → H1/H2。减法清单本身在第 5.2 节，这里只写做法。

#### ⬜ T0 测试提速（2026-11-11 实测；最先做，后面每一项都要反复跑测试）

**为什么**：改一处要等一个多小时才知道有没有弄坏别的，后面所有项都会被拖慢。慢的原因是少数重测试和跑法，不是测试数量。

**实测**（提交 `75a722bd`，快速测试范围 `-m "not slow and not e2e and not llm and not pmml_runtime"`，本机 16 核）：

- 17,031 个测试全部通过，耗时合计 3.3 小时（8 组同时跑时量的，单独串行会略少）。
- 按文件分 8 组并行，35 分钟跑完，各组 19–35 分钟，没有互相干扰导致的失败。
- 时间分布：

  | 单个测试耗时 | 测试数 | 占测试数 | 占总时间 |
  |---|---|---|---|
  | 不到 0.1 秒 | 11,062 | 65.0% | 1.2% |
  | 0.1–1 秒 | 3,063 | 18.0% | 8.2% |
  | 1–5 秒 | 2,419 | 14.2% | 44.7% |
  | 5–30 秒 | 461 | 2.7% | 35.8% |
  | 30 秒以上 | 26 | 0.2% | 10.0% |

- 最慢的 100 个文件（共 976 个）占 69%；`test_strategy_*` 占 31%，`test_runtime_*` 占 13%，`test_modeling_*` 占 9%。
- 74% 的时间在测试本体，20% 在测试前的准备（fixture）。
- CI（2026-11-10 的 main，run 42753351122）：快速测试 8 片合计 6.2 小时，单片 32–63 分钟；每片最慢 25 个合计 200 个测试占 31%，其中 64% 是准备时间。

明细数据：

- [2026-11-11-test-timing-by-file.csv](2026-11-11-test-timing-by-file.csv)：每个文件的测试数、合计/平均/最大秒数、准备秒数、5 秒以上的测试数。
- [2026-11-11-test-timing-slow-tests.csv](2026-11-11-test-timing-slow-tests.csv)：487 个 5 秒以上的测试（分布在 144 个文件里，合计 5,494 秒）。

重新计时的命令（把测试文件按行数从大到小轮流分进 8 个清单 `group0.txt`…`group7.txt`，每组一个进程）：

```bash
xargs /opt/miniconda3/envs/py_313/bin/python -m pytest -q -p no:cacheprovider -m "not slow and not e2e and not llm and not pmml_runtime" --durations=0 --durations-min=0.5 --junitxml=junit0.xml < group0.txt
```

**怎么改**（按收益排序，前三步不删任何测试）：

1. **T0-1 本机按文件分组并行。** 给 `scripts/check` 加 `--jobs N`：把选中的测试文件分成 N 组，每组起一个 pytest 进程，任一组失败则整体失败，最后合并输出各组的汇总行。分组优先按 `2026-11-11-test-timing-by-file.csv` 的 `total_seconds` 配平（从大到小，每次放进当前最轻的组），没有记录的文件按行数。必须按文件分，不能按单个测试分，原因见 T0-2。装 `pytest-xdist` 用 `-n 8 --dist loadfile` 是另一条路，但没有试过，且要加开发依赖。
2. **T0-2 CI 按文件分片并配平。** `scripts/pytest_shard.py::shard_for_nodeid` 现在按单个测试的 nodeid 取哈希，同一个文件的测试被打散到 8 片，文件级和会话级共用的准备在每片各做一遍（`core_originals` 一次 55–100 秒，8 片都出现）。改成按文件路径分片（对 `item.nodeid.split("::")[0]` 取哈希），再进一步按耗时表配平。现有的"每个测试恰好属于一片"的测试要保留并改成对文件成立。
3. **T0-3 共用的准备函数搬进 `tests/conftest.py`。** 一个 fixture 被另一个测试文件 import 后，pytest 把它当成两份，各做一遍。已确认三处：
   - `tests/test_formal_safety_adapters.py:17` 从 `tests/test_runtime_fault_archives.py` import `core_originals`；
   - `tests/test_formal_core_native_archives.py:14-15` 从 `tests/test_runtime_domain_archives.py` import `actual_archive`、`actual_refit_archive`（本机实测多花 265 秒）。

   把这三个 fixture 连同它们依赖的辅助函数搬到 `tests/conftest.py`（或 `tests/support/` 下由 conftest 注册），原文件删掉定义和 import。再用下面的命令找其余同类情况，逐个确认被 import 的名字是不是 fixture：
   ```bash
   grep -rnE "^from tests\.test_[a-z_0-9]+ import" tests --include='test_*.py'
   ```
   全库有 483 行跨测试文件 import，大多数 import 的是普通辅助函数，那些不影响耗时，可以留到 T1 再整理。
4. **T0-4 给 5 秒以上的测试分层（需要先定取舍）。** 487 个测试占 46% 的时间，按 `pyproject.toml` 里 `slow` 的定义（超过约 5 秒）本该打标记，但都没打。直接标 `slow` 会让它们从 CI 的快速测试里消失，只在手动触发的全量检查里跑。建议新加一个标记 `heavy`：CI 快速测试照跑，本机日常用 `scripts/check --affected` 时跳过，阶段收尾用 `--affected-full` 或全量。名单直接取 `2026-11-11-test-timing-slow-tests.csv`。
5. **T0-5 压 1–5 秒这一档。** 2,419 个测试占 45%，是最大的一块。按 `2026-11-11-test-timing-by-file.csv` 从上往下逐个文件看，常见的三种做法：
   - 每个测试都重建工作区、数据库、FastAPI 应用的，把只读的部分提成文件级 fixture，测试里只做各自的改动；
   - 每个测试都真实训练一次的，同一份训练结果供多个只读断言共用；
   - 同一条端到端路径被多个测试各走一遍、只在最后一步断言不同的，合成一个测试里的多个断言，或者用一次运行的产物做参数化断言。

   先做的 10 个文件：`tests/test_strategy_v2_agent_workflows.py`（435 秒）、`tests/test_strategy_report_bundle_tools.py`（398）、`tests/test_fold_tuning.py`（194）、`tests/test_modeling_holdout.py`（193）、`tests/test_modeling_api.py`（184）、`tests/test_agent_api.py`（168）、`tests/test_native_producer_recovery.py`（156）、`tests/test_strategy_request_turn.py`（151）、`tests/test_strategy_report_bundle_turn_e2e.py`（151）、`tests/test_feature_pack.py`（149）。每个文件慢在哪还没有逐个看过，动手前先用 `--durations=0` 确认是准备慢还是本体慢。

**怎么验收**：

- T0-1：`scripts/check --fast --jobs 8` 在本机 40 分钟内跑完且全部通过；故意改坏一个测试，整体退出码非 0。
- T0-2：CI 快速测试各片耗时的最大值和最小值相差不超过 15 分钟；合计机器时间比 6.2 小时明显下降（具体能降多少没有数据，以改后第一次 CI 为准）。
- T0-3：用 `--setup-show` 跑相关的四个文件，`core_originals`、`actual_archive[modeling]` 等每个只出现一次 SETUP。
- T0-4：标记后本机日常跑法的耗时合计下降四成以上；CI 快速测试的测试总数不变。
- T0-5：每改一个文件，附改动前后该文件的 `total_seconds`，测试数量和断言内容不减少。

#### ⬜ T1 测试解耦（在 T0 之后先做，否则后面每次重构都会碰坏一批测试）

**T1 不提速**：源码字符串断言都落在不到 0.1 秒那一档，整档只占总时间的 1.2%。做它的理由是这些断言锁死了实现细节，一重构就红，而且红了也不代表功能坏了。

1. 找出全部源码字符串断言：
   ```bash
   grep -rnE 'assert\s+["'"'"'].*["'"'"']\s+(not\s+)?in\s+\w*(source|src|text|js|css|html|content)\b' tests | wc -l
   ```
   再人工补上"先 `read_text()` 再断言包含"的写法。
2. 从 `tests/test_frontend_static_v2.py`（11,062 行）开始，每条断言归三类：
   - **已被行为测试覆盖**（约 530 个 node 行为测试）：直接删。
   - **表达了真实行为但只有字符串断言**：改写成 node 行为测试（照现有 harness 的写法），再删原断言。
   - **只锁定实现细节**（函数名、变量名、某段代码存在）：删。
3. 每删一批，用变异检查确认没丢覆盖：手动把对应功能改坏，确认仍有测试失败。
4. `marvis/api.py:1-85` 那批"为测试保留的再导出"：让测试改从真实模块导入，然后删掉再导出。

**验收**：源码字符串断言数量下降八成以上；前端关键流程各有至少一个行为测试。（原先写的"CI 分片从 8 回到 4"已删：实测表明删这些断言不省时间，CI 耗时的验收归 T0。）

#### ⬜ S1-S6 低风险删除

每个单独提交。S1、S2 删之前再用下面两条命令确认零引用（含字符串引用和 manifest）：

```bash
grep -rn "<模块或函数名>" marvis scripts pyproject.toml --include='*.py' --include='*.json' --include='*.toml'
grep -rn "<模块或函数名>" tests
```

S4（统一 `_canonical_json` / `_sha256`）是这一组里唯一会影响数据的：统一前先写一个对照测试，对每个旧副本和新实现喂同一批样例（含中文、浮点、嵌套、None、NaN），断言输出字节完全一致。`ensure_ascii`、`sort_keys`、`separators`、`allow_nan` 任何一个参数不同的副本单独处理，不要强行合并，否则已有产物的哈希会全部失配。

#### ⬜ M1-M7、H1-H2

按第 5.2 节表里的"前提"逐个确认后再动。两点补充：

- **M5（意图判定收敛）必须等 P0-1b 有基线之后做**，每合并一套机制就重跑基线，三个比率不能变差。
- **H1（投影层复验塌缩）先写设计**：画出每个产物从生成到被消费经过了哪些校验、哪一步是真正的信任边界（建议定为"从磁盘或数据库加载时"），再决定删哪些。没有这张图不要动。

#### ⬜ 分层修复

- `marvis/llm_client.py:16` 导入 `agent.json_reply`：把 `json_reply.py` 移到 `marvis/` 顶层（如 `marvis/llm_json.py`），`agent/json_reply.py` 留一个再导出，之后逐步改引用。
- `marvis/packs/strategy/asset_stability_report_service.py:12` 导入 `agent.turn_handlers.strategy_candidates` 的私有函数：把那个函数下沉到 `packs/strategy`，agent 侧反过来导入它。
- 加一个导入方向测试防止回退：`packs/` 不得导入 `agent/`、`routers/`；`llm_client` 不得导入 `agent/`。可以用 AST 扫描实现，几十行。

#### ⬜ 前端和国际化

- 5 处自由文本解析改为后端返回原因码：`js/material-binding-dialog.js:43-55`、`js/api.js:29`、`app.js:6107-6114`、`js/v2/model_delivery_panel.js:618-621`、`app.js:10392-10406`。每处先在后端响应里加 `code` 字段，前端改读 `code`，保留旧的文本匹配一个版本作兜底后删除。
- i18n：先加 CI 检查（`scripts/ui_i18n_inventory.py` 已有基础）：界面里出现的中文文案在 `js/i18n-en.js` 里找不到对应 key 即失败；108 个已失配 key 删除。稳定 key 的改造另排。

### P4：补全流程缺口

**启动条件**：P0-1b 基线里目标模型的卡住率可以接受，P1 修完。按下面顺序做，每项都先写一页设计（放 `docs/superpowers/specs/`）。

| # | 做什么 | 关键内容 | 复用什么 |
|---|---|---|---|
| ⬜ P4-1 | 把走不到的工具接进模板 | 20 个 manifest 工具不在任何模板里（如 `modeling.calibrate_model`、`modeling.reject_inference`、`feature.woe_encode_categorical`、`strategy.diagnose_time_leakage`）。先确认每个在对话主路径上是否真的不可达；再决定是加成现有模板的可选步骤，还是新建模板 | `marvis/orchestrator/templates/` |
| ⬜ P4-2 | 逐户原因码 | 评分卡：按各特征分值相对中性分的贡献排序取前 N；树模型：SHAP（`shap.TreeExplainer`）。输出进模型报告、打分结果和导出物。原因码文案走数据字典 | `packs/modeling/scoring.py`、数据字典 |
| ⬜ P4-3 | 监控可靠化 | 调度从应用内守护线程（`operations/lifecycle.py`）拆成可独立运行的命令 `python -m marvis operations-tick`，由 launchd/cron/任务计划程序驱动；告警加出口（邮件、企业 IM webhook），带重试和送达记录 | `operations/` 现有的 SQLite 租约 |
| ⬜ P4-4 | 明细级特征工厂 | 流水/征信明细 → 按实体、按多个时间窗（7/30/90/180/360 天）的聚合（次数、金额、最大、最近一次距今、去重计数、占比、趋势）；强制观察点截断防泄漏；配数仓连接器并去掉 100 万行上限（改流式落盘） | `risk_context/event_contracts.py`、`data/sql_ingest.py` |
| ⬜ P4-5 | 贷后 | 早期预警（行为评分 + 规则）、调额（提额/降额策略与影响测算）、催收评分卡（滚动率/回款率模型）。三者都是"换标签和样本定义后的建模 + 策略" | 建模、策略、`collection/` |
| ⬜ P4-6 | 闭环决策经济学引擎 | 第 4 节的四步；第 1 步替换 P1-1 的最小修法 | `packs/strategy/profit.py`、`pricing.py`、`typed_backtest.py` |
| ⬜ P4-7 | 打分服务 | 先批量：给定数据集和已登记模型，输出分数和原因码，带一致性校验；再实时：本地 HTTP 服务加载 PMML | `packs/modeling/scoring.py`、`institution_adapters/` |
| ⬜ P4-8 | 拨备和资本 | 是否在范围内由项目负责人决定 | `packs/analysis/loss.py` |

### 建议同时做的一个决定

在 P0-1b 的数字出来、P1 修完之前，**暂停给策略域加新能力**。它已经是全库的 2/3，而它的目标函数是错的、它的对话入口未经真实模型验证。

### 交给复核时请附上

每项完成后提交复核，附这四样能让复核快很多：

1. 改动对应本文件的哪一项。
2. 新增或修改的测试名，以及"改动前这个测试是失败的"的证据（一行输出即可）。
3. 涉及口径的：手算样例的数字。
4. 涉及对话的：改动前后的 `eval_semantic_stall.py` 报告。

---

## 8. 没做和不确定的

- 没有运行测试套件，没有用真实模型跑任何流程。
- 策略域 15.9 万行只做了结构统计和抽样阅读，没有逐行读完。
- "49 个只在测试里出现的 API 路由"里有不少是前端动态拼接路径调用的，真正的死路由数量要靠一次覆盖率运行才能确定，本计划没有把它列入删除清单。
- 拒绝推断与加权 WOE 的组合、兼容链是否可退役、20 个模板外工具是否实际可达，都标了 [推测]，动手前需要先确认。
- 分析脚本在会话临时目录里，没有入库；需要的话我可以把它们整理进 `scripts/`。

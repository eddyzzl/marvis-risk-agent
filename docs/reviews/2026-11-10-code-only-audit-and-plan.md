# MARVIS 纯代码审计与修改计划（2026-11-10）

**方法**：只读 `marvis/`、`tests/`、`scripts/`、CI 配置的源码，没有参考任何设计、计划、路线或历史审查文档。基线是 `main` @ `c07ba2e6`（V3.0.1）。四条并行只读审计（Agent 运行时、策略域冗余、全流程能力、平台外壳/前端/测试）加上我自己的模块级扫描和抽查。

**可信度标注**：

- **[已核实]**：我或审计代理读过对应代码行；其中标 ★ 的是我本人又抽查过一遍的。
- **[推测]**：从代码结构推断，没有跑通验证，动手前要先确认。

本次没有运行测试，也没有用真实模型跑过任何流程。所有结论都是静态阅读的结论。

**状态更新（2026-11-11）**：P0 的代码改动已完成并经过独立复核，见第 7 节"P0：对话可用性"。P0 还剩三项未做：模型基线（P0-1b；2026-11-12 定为用 DeepSeek pro/flash 两档加 204 条模拟用例，用例已备好，本机仍连不上 DeepSeek）、用户消息去重（P0-3d）、单轮 LLM 调用上限（P0-4b）。第 1-6 节是 2026-11-10 的审计原文，其中 1.1 的 JSON 解析问题、2.3 的 AUTO 问题已被 P0 修掉，未回头改写。第 7 节已扩写成可以照着做的步骤。

**状态更新（2026-11-12）**：U4、U7、U13、F12 已由用户定下做法，U5、U11 已在真实工作区复查。第 7 节新增两节前端内容："界面与体验改进点（U1-U17）"和"前端工程改进点（F1-F12）"。这两节不是纯读代码得出的，用浏览器看了真实任务的界面并做了实测，方法和限制写在各节开头。都还没有动手。

**开发状态更新（2026-11-13）**：以上两段保留各自时间点的事实；最新实施与验收以第 7 节逐项记录为准。开发仍在本地 `codex/audit-plan-development`，未合并 main、未推送发布。P0 两档托管模型基线、去重与预算已完成；P1 确定性修复和用户要求的合成利润材料已交付，真实利润材料验收仍保留。U3/U4/U5/U13、F1/F2/F5/F12、T1、S1/S2/S3/S4 与分层修复已有本地证据；S5 复核后保留必要包装；T0、强隔离、其余 P3/前端项目及有前置条件的 P4 尚未整体闭合。

**开发状态更新（2026-12-02）**。P4-1 至 P4-7 已完成本地软件验收，P4-8 按负责人决定排除。U1 至 U17 均有本地验证记录。U5 已核对三批五个模型的交付状态、结果卡及当前 Excel 导出。历史汇总中仍有两个模型显示低风险，详见 U5。U7 接受保留正文后的 13.49 屏。F1 至 F12 及 H1/H2 已有本地验收记录。T0 本机完整快测在冻结版本用时 30 分 4.276 秒，37,884 通过、8 跳过。同一版本的独立日常快测累计用例耗时下降 41.92%。第四轮 CI 八个快速分片均通过，耗时极差 10 分 55 秒，机器时间较历史基线下降 22.55%，达到 T0-2 门槛。第五轮沿用相同分配，八片全绿，机器时间下降 22.07%，极差为 24 分 10 秒，超过 15 分钟目标。M7 工作台入口迁移已完成本地验收，原 55 个同名声明已逐项复核。P0-1c 与 M5 联合候选 `d6ad48a2` 已在 Pro 和 Flash 通过 204 条完整路由、8 条改选边界及 54 条实际入口对照。路由已整合进本地开发分支。全量快测 38,287 通过、8 跳过；报告重写专项通过两档实际模型复核。P2 的远端 macOS 隔离检查已通过。负责人确认 P1-1 按合成算例完成本轮开发验收，并将真实旧策略利润回放单列为后续业务验证。

**本轮开发完成 83/83 项（100%），剩余 0 项。** 以第 7 节独立编号的 TODO 计数，各组分别为 P0 11/11、P1 6/6、P2 9/9、P3 21/21、P4 7/7、U 17/17、F 12/12。P4-8 已由负责人排除。真实机构效果仍需业务样本验证。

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
| S1 | 删除确无入口的模块；逐项复核后收窄 | 857 | `decision_twin/counterfactual.py`；其余 8 项为实际入口、验收基础设施或兼容垫片，保留，证据见实施记录 |
| S2 | 删除已核实的死函数 | 0.55K | `interactive_tree_revision.py:445`、`candidate_stability_tools.py:1676`、`interactive_tree_revision_v2.py:1610`、`validation_batch_runner.py:495`、`validation_app_service.py:1285/1393/1413`、`agent/validation_stages.py:1038`、`pool_impact_tools.py:1684`、`scorecard_candidate.py:547/656`、`strategy_adoption.py:75` |
| S3 | 49 组 AST 相同的函数并入共享模块 | 0.78K | 新建 `marvis/packs/strategy/_shared.py` 或扩充 `input_validation.py` |
| S4 | `_canonical_json` / `_sha256` / `_object_without_duplicate_keys` 统一为一个带 `error=` 参数的实现 | 1.0K | 逐个副本核对 `ensure_ascii` / `allow_nan` / `sort_keys`，保证哈希输出不变 |
| S5 | 复核后保留 46 个 runtime 注入包装；原直接改 manifest 方案不成立 | 0 | 2026-11-13：真实 worker 固定双参调用，目标 `run_*` 必须三参；见实施记录 |
| S6 | 删除经逐项核实的 111 个 CSS 选择器分支和 29 个失效 i18n key；3 个脚本有入口，保留 | 557 行 CSS + 29 key | 13 个样式文件及 `js/i18n-en.js`，动态类和不确定项保留，见实施记录 |

不要删：`orchestrator/eval/acceptance.py`（`scripts/check_audit_closure.py` 在用）、`institution_adapters/reference_endpoint.py`（独立 CLI）、`legacy_strategy_to_spec`（`tools.py` 里 8 处调用）、再导出垫片模块（如 `packs/modeling/recipes/xgb_multiclass.py`）。

**中风险（要先确认前提）**

| # | 动作 | 约省 | 前提 |
|---|---|---|---|
| M1 | 同名小函数按语义族复核／收敛完成（2026-11-16） | A/B −4、字段 −28、数值文本 +38 行 | 同合同归并；不同接受集合、异常、转换及低收益新原语明确保留 |
| M2 | 复核后保留 28 个输入键集合边界，撤回 runner 已全覆盖的前提 | 0 | 12 项另有生产认证/派生请求入口，16 项有直接 Python 边界；schema 与本地规范化并非等价，见实施记录 |
| M3 | 新剪枝统一 v2，旧 v1 保留只读校验（2026-11-15 完成） | 不以减行为验收 | 旧产物字节／登记不变，新旧父链与下游均验证 |
| M4 | 前提复核后保留双路兼容链（2026-11-15） | 0 | 同源成员可相同，产物身份、旧锚点与评分方向仍不等价；见反例 |
| M5 | 6 套意图判定收敛为"精确短值 + 语义路由"两层 | 待估 | 先有 P0 的真实模型评测基线，才能证明没退化 |
| M6 | 三个入口均已完成等价拆分（2026-11-16） | 不省行，降复杂度 | 冻结差分、相关消费者和合并窄回归通过；见实施记录 |
| M7 | 工作台入口迁移完成，原 55 个同名声明已移出 | `app.js` 10,667 → 963 行 | 55 项逐名核对、前端消费者与桌面 Chromium 结果见第 7 节 |

**高风险（收益最大，放最后）**

| # | 动作 | 约省 | 说明 |
|---|---|---|---|
| H1 | `report_bundle_adapters.py` + `candidate_lab_projection.py` 的复验塌缩为"加载时验一次，之后信任已认证的绑定" | 数千行 | [推测] 需要先画清信任边界，单独写设计 |
| H2 | 版本目录与 manifest 生成化已完成（2026-11-16） | manifest 手工源 17,368→11,950 行 | 191 个赋值／2 个别名／67 工具合同保持，默认门禁检查生成漂移 |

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

每一项都按同一格式写：**为什么**、**改哪里**、**怎么改**、**怎么验收**。2026-11-11 的 ✅ 已合并到本地 `main`（提交 `75a722bd`，未推送）；2026-11-12 的新增开发在 `codex/audit-plan-development` 分支，逐项记录本地验证，不代表已合并、发布或真实业务验收。标 ⬜ 的尚未闭合验收。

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

- `total_timeout_seconds` 的配置保存/读取透传已在 2026-11-12 的 P0-4b 补齐；设置界面尚无专用控件，现有界面保存时会保留未提交的预算字段。
- AUTO 捕获 `DriverError` 后，接口从原来的 409 变成 200 加一条停机消息。前端没有发现依赖 409 的代码。
- `marvis/llm_client.py` 的 `except TimeoutError` 分支重试前不检查是否已经向界面推过内容（本次改动之前就有），流中途超时可能重复输出。见 P2-9。

#### ✅ P0-1b 跑出模型基线（2026-11-12，DeepSeek 两档 + 模拟用例）

**为什么**：这是整个 P0 的验收依据。2026-11-11 和 2026-11-12 两次在本机试连 `api.deepseek.com` 都在 SSL 握手时被断开（沙箱内外一样，没有配置代理），模型一条都没回答，还没有任何数字。

**2026-11-12 的决定**（项目负责人）：

- 不等本地模型，直接用 workspace 里已有的两个 DeepSeek 配置：
  - 强档：`deepseek-v4-pro`，`model_id = model-55a028c09d`
  - 弱档：`deepseek-v4-flash`，`model_id = model-452c506756`（也是当前默认模型）
- 用例先用模拟的，不等业务同事收集。

这两点的代价要写在报告旁边：托管 DeepSeek 比 32-72B 本地模型强，得到的卡住率偏乐观，只能当上限参考；模拟用例是想象出来的说法，卡住率说明的是"路由对这种说法的处理"，不能当生产数字。目标本地模型确定后要用同一份用例再跑一次。

**用例（已准备，2026-11-12）**：`scripts/eval_data/semantic_stall_seed.jsonl` 共 204 条，全部是模拟的：

- 46 条是 2026-11-11 的种子，158 条是 2026-11-12 新增。
- 每条都有 `source` 字段，`kind` 是 `simulated`，并写明生成者、日期、标注依据（`semantic_intent._INTENT_DEFINITIONS`）。标注只有生成者自己做过，没有第二个人复核。
- 144 条应该动作，60 条不该动作（`none`）。
- 15 个分组：vintage 选分析、vintage 等材料、vintage 等材料时改选分析、建模、建模（有 SQL 数据源和监控选项时）、特征分析、合表（三张表、只有一张表、角色确认、角色确认时纠正平台建议）、策略（样本已绑定、可绑定样本）、待确认问数（确认/拒绝/修改）、组合、验证。17 个意图每个都至少有 4 条用例。
- 有意放进去的几类难点：
  - 用问句提要求（"能帮我把这几个表合起来吗？"）。提示词规定礼貌措辞的明确请求不算问句，路由对真问句只放行问数、分析、SQL、监控四类。这类用例量的是模型是否遵守这条规定：遵守就正常路由，不遵守才会卡住。
  - 意图定义的边界：导出报告不是导出数据，"马上跑一次监控"不是排期监控，只有一张表时要求合表应该不动作。后两类里模型若选 `current_workflow` 也会记成误动作，但平台走 `current_workflow` 时通常只会回复"需要两张表"之类，不是有害动作，读误动作率时要先看是不是这几条。
  - 条件句、推迟、闲聊、一句话要三种分析。
  - 两个单独分组量的是规则，不是模型能力。`join_confirm_correction`：纠正平台已给出的角色或目标列建议，路由只对改问数口径放行"要求修改"，这两条预期必然卡住。`vintage_switch`：平台在等标准 Vintage 的材料时用户改要利润或终值。**2026-11-12 项目负责人确定允许中途改选**，所以这两条被拦就是真卡住，修法见 P0-1c 的"改选分析被拦"。读总卡住率时先把这两组拿出来看。

所有用例的上下文都已经过平台检查（`tests/test_semantic_stall_eval.py::test_seed_cases_load_and_use_contexts_the_platform_accepts`）。

**怎么跑**：

1. 换一台能连上 `api.deepseek.com` 的机器或网络，或者给本机配好代理。先确认连通，返回 `401` 或 `200` 都说明连上了，`000` 就是没连上：
   ```bash
   curl -sS -o /dev/null -w "%{http_code}\n" --max-time 15 https://api.deepseek.com/models
   ```
2. 两档各跑一次：
   ```bash
   /opt/miniconda3/envs/py_313/bin/python scripts/eval_semantic_stall.py --workspace workspace --model-id model-55a028c09d --out workspace/eval/baseline-pro.json
   ```
   ```bash
   /opt/miniconda3/envs/py_313/bin/python scripts/eval_semantic_stall.py --workspace workspace --model-id model-452c506756 --out workspace/eval/baseline-flash.json
   ```
   退出码 0 才算有效；退出码 3 表示超过一成的用例没得到模型回答，这次不算。每条用例一到四次调用（第一遍就失败时只有一次），一档大约 400-800 次调用。
3. 两份报告都留作基线。之后每次改路由、提示词或换模型，都带 `--baseline workspace/eval/baseline-pro.json`（或 flash）重跑同一份用例。卡住率允许浮动 5 个百分点，误路由率和误动作率不允许上升。
4. 怎么读两档的差别：如果 flash 的卡住率明显高于 pro，说明链路太依赖模型能力，P0-1c 应该先放宽解析和意图定义；两档差不多、都高，说明问题在规则本身（例如问句规则），换模型解决不了。

**真实说法以后怎么加**（不影响这次基线）：

- 格式不变，只是 `source` 换成真实来源：
  ```json
  "source": {"kind": "real", "channel": "工单|群聊|访谈", "collected": "YYYY-MM-DD", "contributor": "anon-03", "labeled_by": "两位标注人的匿名编号", "deidentified": true}
  ```
  `kind` 为 `real` 时必须写 `deidentified: true`，否则用例文件读不进来。
- 脱敏：机构名、产品名、人名、客户号、手机号、证件号、具体金额和日期都替换掉；表名和字段名换成同结构的假名，不要直接删，否则合表和问数的说法会失真。
- 标注：两个人各自独立标 `expected_intent`，对不上的讨论后再定；讨论后仍有两种合理理解的，标 `none`。
- 报告里的 `by_source_kind` 会把真实和模拟分开算。真实用例到 150 条以后，以真实那一栏为准。

**验收**：pro 和 flash 各有一份退出码为 0 的报告；把两份报告的三个比率和 `stall_failure_codes` 贴进本文件，作为 P0-1c、P0-4b 和 M5 的输入；在旁边写明"DeepSeek 托管 + 模拟用例"。

**基线已取得（2026-11-12，P0-1b 运行验收完成）**：网络恢复后，在冻结的改前路由/提示词上运行同一份 204 条用例，两档均退出 0、基础设施失败 0、测试器错误 0。来源限定为 **DeepSeek 托管 + 模拟用例**，不能作为本地模型或生产效果。

| 模型 | 应动作/不动作 | 卡住 | 误路由 | 误动作 | 卡住原因 | 平均调用/条 | P95 秒 |
|---|---|---|---|---|---|---:|---:|
| pro | 144 / 60 | 14/144（9.72%） | 0/144（0%） | 16/60（26.67%） | unsafe_decision 8；pass_disagreement 6 | 2.0 | 4.345 |
| flash | 144 / 60 | 9/144（6.25%） | 2/144（1.39%） | 4/60（6.67%） | unsafe_decision 8；pass_disagreement 1 | 2.0 | 3.095 |

报告为 `workspace/eval/baseline-pro.json`、`workspace/eval/baseline-flash.json`；用例 SHA256 为 `a8befb9cf38fa9a2113c74b38e17de6751fd7a7239b4310d1542fb92050786ad`。改前代码与各文件哈希冻结于 `.omc/eval-artifacts/current-plan/p0-baseline-20261112/manifest.json`（来源提交 `3baaa725` 加当时已更新的评测器）。初次遗漏本地化依赖 JS 的不完整快照报告另存，不混入基线。两档 `vintage_switch` 均 2/2 卡住；flash 的四次误动作全部来自只有一张表的合表请求降级为 current_workflow。pro 还在概念/闲聊等边界发生误动作；不能把“较强模型”理解成路由更安全。

这些耗时只覆盖顶层路由的两次模型调用，未包含规划、工具执行和产物评审，因此不把 2×路由 P95 直接套作整个对话轮的上限；P0-4b 暂保留已验证的分层预算。P0-1c 继续对同源用例逐组比较；基线有效不等于误动作水平已可接受。

#### ✅ P0-1c 根据基线处理最大的卡住原因（双档比较通过，保留已知残留）

基线出来后按 `stall_failure_codes` 从多到少处理。先约定判断方式：

| 原因码 | 含义 | 处理方向 |
|---|---|---|
| `..._non_json` | 包装之外的格式问题 | 看 `workspace` 日志里的响应形状（不含原文），决定是否需要再放宽 |
| `..._evidence_quote_not_in_instruction` | 模型引用的不是原文 | 修复调用已存在；看修复成功率，考虑允许忽略空白和全半角差异后再比对 |
| `semantic_intent_pass_disagreement` | 两遍判断不一致 | 多数是意图定义有重叠；改 `marvis/agent/semantic_intent.py::_INTENT_DEFINITIONS` 的措辞，不要去掉第二遍 |
| `semantic_intent_unsafe_decision` | 模型给了 medium/low 置信度或带保留标志 | 先看是不是用例本身有歧义；不要直接降低门槛 |
| `accepted_as_none` | 模型认为不在允许范围 | 多半是说法落在意图定义之外；补定义或补意图 |

每处理一类就重跑基线对比。误路由率或误动作率上升的改动一律回退。

**已知必修：改选分析被拦（不用等基线）**

产品口径（2026-11-12 项目负责人确定）：风险分析在等材料阶段（`risk_setup_phase` 为 `request_materials` 或 `await_materials`）允许用户中途改选另一种分析，例如"算了不看账龄了，改成算利润"。

现状：下游已经支持，路由先把它拦下了。

- 下游：`marvis/agent/risk_analysis_setup.py::advance_risk_analysis_setup` 里的 `changed_kind` 分支，在收到与当前 `analysis_kind` 不同的分析种类时会重新走 `_select_analysis`。
- 路由：这句话按提示词契约会被标 `requests_change=true`（改的是上下文里已选定的 `analysis_kind`），"算了"还可能被标 `withholds_action=true`。`marvis/agent/semantic_intent.py::_pass_is_safe` 只对 `adhoc_revise` 放行 `requests_change`，所以两遍都判对了也会以 `semantic_intent_unsafe_decision` 结束，用户看到"未执行任何动作"。

怎么改：

1. `_pass_is_safe` 增加一个上下文相关的放行条件。需要把 `context` 传进去（`route_semantic_intent` 手里已经有）：
   - 条件全部满足才放行：`context["risk_setup_phase"]` 是 `request_materials` 或 `await_materials`；`intent` 是三个 risk 意图之一；`intent` 对应的分析种类不等于 `context["analysis_kind"]`；`confidence == "high"`；`is_question`、`is_conditional` 都是 false。
   - 满足时忽略 `requests_change`。`withholds_action` 也忽略，因为"算了"撤回的是旧分析，不是新请求的这个；但仍要求 `evidence_quote` 原文里含有新分析的说法（现有的引文校验已保证引文是原文子串）。
   - 选的分析与当前相同（"还是做账龄"）不走这个放行，按原规则处理。
2. 提示词契约（`marvis/llm_prompts.py::_TOP_LEVEL_INTENT_FLAG_CONTRACT`）补一句："等材料阶段改选另一种允许的分析，就是选择该意图本身"。这只是减少两遍判断的分歧；放行的依据仍是第 1 步的确定性条件，不能只靠提示词。改提示词要同步更新 `tests/test_llm_prompts.py` 里的哈希锁。
3. 测试（先写，确认改之前是失败的）：
   - 在 `tests/test_semantic_intent_routing.py` 用脚本化模型返回 `intent=risk_profitability, requests_change=true, withholds_action=true`，上下文 `await_materials + standard_vintage`：应当接受。
   - 同样的回答，上下文换成 `ask_goal` 或 `ready`：仍然拒绝。
   - 上下文 `analysis_kind` 已是 `profitability`、模型又选 `risk_profitability` 并标 `requests_change`：仍然拒绝。
   - `is_conditional=true`（"如果数据不够就改成算利润"）：仍然拒绝。
   - 端到端：在 vintage 任务的等材料阶段发这句话，`advance_risk_analysis_setup` 返回的状态里 `analysis_kind` 变成 `profitability`。

**验收**：上面的测试通过；重跑基线，`vintage_switch` 两条从卡住变成正确路由，其余分组的误路由率和误动作率不上升。

**首轮实施与对照（2026-11-13）**：仅 vintage 等材料阶段使用切换专用提示词，并对不同分析种类的高置信度请求豁免 `requests_change`。**实现相对原方案收窄**：不忽略 `withholds_action`，因为现有单个布尔值不能证明撤回的是旧选择还是新动作；提示词要求分别理解撤回旧选择与提出新请求，任一遍仍判断为暂缓/否定时继续停止。概念咨询不降级为问数，只有一张表的合表请求不降级为 current_workflow，区分角色探索与已有角色建议确认。完整来源/用例冻结，工作区代码与被冻结的候选相符。113 项本地回归、Ruff/diff 与独立只读评审通过。

下表是 **DeepSeek 托管 + 同一份 204 条模拟用例** 的 v6 候选：两档均退出 0，infra/harness 错误均为 0；整体和各分组的误路由率、误动作率均未高于改前基线，两个 vintage_switch 均正确路由。

| 模型 | 卡住（改前 → 改后） | 误路由（改前 → 改后） | 误动作（改前 → 改后） | 当前卡住原因 | 平均调用/条 | P95 秒 |
|---|---|---|---|---|---:|---:|
| pro | 14/144（9.72%）→ 7/144（4.86%） | 0/144 → 0/144 | 16/60（26.67%）→ 1/60（1.67%） | unsafe_decision 6；pass_disagreement 1 | 1.9804 | 9.095 |
| flash | 9/144（6.25%）→ 5/144（3.47%） | 2/144（1.39%）→ 0/144 | 4/60（6.67%）→ 0/60 | unsafe_decision 5 | 2.0 | 3.876 |

独立增加的切换边界集每档 8 条：2 条明确切换均成功，6 条否定/暂缓/条件表达均未动作。Pro 的 4 条单表合表请求在第一遍返回不允许意图时提前安全停止，因此平均调用略低于 2；不能据此宣称整体对话更快，其路由 P95 反而上升。仍有 1 条 `modeling_sql-none-s01` 将“立即运行一次监控”路由为调度请求，以及保守停止的 7/5 条表达，本项保留残留边界，不宣称生产可用性整体验收。

候选原始报告、8 条边界报告、冻结代码与16项判定汇总保存在 `.omc/eval-artifacts/current-plan/p0-join-phases-v6-20261112/`，汇总为 `acceptance-v6-20261113.json`。此前更宽的候选出现误动作或合表分组退化，未采用；2026-11-13 首次 SSL 失败报告单独保留，未覆盖有效结果。结果仍不能代表本地模型、真实说法、完整工具执行或生产收益。

**P0-1c 明确改选的本地候选（2026-12-02）**。`codex/p0-explicit-risk-switch` 的 `7238e045` 在两个等材料阶段核对整句是否明确撤回当前分析并指定新的分析，以及两遍引文是否都包含新选择。附加参数、暂缓、条件、问句、只引用旧动作或模型选错目标均保留停止行为。修前 9 个明确改选的路由正例和 2 个真实本地 HTTP 场景失败。候选最终路由与 HTTP 组 139 项通过，旧材料解析器的 2,647 个输入逐项一致。两种等材料阶段均能切到盈利测算，未生成额外计划。

在固定的模拟模型回复下，204 条基线、8 条边界及 10 条当前入口语料的逐条结果与原实现一致。12 月 2 日再次从开发机连接已配置的 DeepSeek 主机时，TLS 握手返回 curl 35，HTTP 状态为 000。该候选保留在独立本地分支，待两档托管模型取得可比较结果再切换。日志见本机 `.omc/eval-artifacts/current-plan/p0-explicit-switch-20261202/`。

#### ✅ P0-3d 用户消息去重（2026-11-12）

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

**实施与验证**：v47 迁移加入消息唯一索引和独立请求回执；入口先原子登记回执再执行，首条用户消息通过任务作用域关联编号，AUTO 后续确认不占用编号。串行/并发/跨进程重试不会重复执行，编号被用于不同请求时返回冲突；19 处前端发送调用统一接入助手，网络重试复用编号，成功后同文发送使用新编号。专项先红后绿，最终 15 项通过；前端组合 292 项通过（含当时 13 项专项）；数据库、Agent API/门/恢复/路由 272 项通过。相关 Ruff、全部改动 JS 语法、diff 检查通过。进程崩溃遗留的处理中回执不自动重放，需先核对任务状态；页面刷新不恢复客户端内存中的编号。尚未宣称浏览器实机验收。

#### ✅ P0-4b 单轮 LLM 调用次数和耗时上限（2026-11-12）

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

**实施与验证**：普通驱动轮默认 10 次逻辑调用、900 秒；AUTO 按门数×2 单独计数并沿用整轮截止时间，动态扩展门数时同步调用预算。线程上下文覆盖规划工厂和恢复中新建的原生客户端，网络重试共用一次调用额度且等待时间不越过截止时间。为避免语义解析的普通异常兜底吞掉停止信号，使用只在轮边界捕获的内部 `BaseException`；停止后只写一次明确提示，job 记为 failed，并释放锁及取消令牌。新预算测试 11 项通过；相关客户端/设置/驱动/调用记录/模块契约回归先后 191、85、95 项通过（集合重叠，不累加），Ruff 与 diff 检查通过。子进程工具内部的模型调用不继承此上下文；正式模型基线仍未取得，未据此调整默认预算。已有步骤可能在超限前完成，因此提示准确说明保留产物，不笼统声称“没有执行任何动作”。

**集成补修（2026-11-12）**：真实 HTTP 的多步骤策略夹具暴露出两个问题：普通对话 10 次额度误计了每份工具产物的评审；预算耗尽时成功工具仍留在 CHECKING、计划留在 RUNNING。现将冻结产物评审限定为每份输出两次（回答及修复），最终评审亦两次，重复进入同一输出不重置额度，且全部共用原轮截止时间；意图/规划与 AUTO 的原次数上限保持。停止时计划/当前步骤失败，已成功工具的 receipt/output 不变，未完成调用标 interrupted/unknown_effect，后续需显式核对，不能自动重放。两条新增集成回归先红后绿；相关预算/执行器/评审/传输 188 项通过，补充中断账本后执行器/AUTO 等 191 项通过、预算文件最终 15 项通过（集合重叠），正常策略与拒绝采纳两条真实 HTTP/native 工具路径分别通过。Ruff/diff 检查通过。这是可解释的预算分层修正，不能再把“单轮 10 次”误读为包含全部产物评审的总调用数。

### P1：修确定性口径

每项的固定流程：写手算小样例测试（先失败）→ 改 → 受影响的报告和产物加口径版本号 → 旧产物读取时标注"旧口径"，不静默重算。

#### ✅ P1-1 利润和定价公式（合成算例完成本轮验收）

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

**实施与验证（2026-11-12）**：利润、定价、typed economics、ImpactCube、决策批次及分群分析共用收入/损失核，贯通 API/Agent/工具参数；新增 `profit.v2`、PD 期限换算记录与未声明观察期提示。手算新净利 1,230（旧 1,350），半年 PD 10% 换成全年 19% 时净利 582；全额利息模式保留历史浮点计算顺序。旧 typed/cube payload 读取不注入新字段、不改哈希，监控沿用采纳时的口径，报告与结果卡标明旧利润口径。14 个初始手算回归改前失败；广泛回归首轮 427 通过、2 个旧期望失败，更新预期后相关 70 项及最终契约 33 项通过；独立参考和策略 HTTP 回归中的 37 项先通过，另两条受调用预算问题影响的真实 HTTP/native 路径经 P0 集成补修后分别通过。Ruff/diff 检查通过。

**验收边界**：本地找到的 4 份真实旧 Cube 和 1 份旧 typed 产物可原样读回、哈希不变，但均不带利润输入；1,350 的旧利润读回来自合成回归。因此“真实带利润产物重算后高风险段下降、最优 cutoff 不更松”仍待对应材料，不能用合成数据冒充完成。

**采纳链补修（2026-11-12）**：S2 的现存策略回归发现，定价回测的 `profit_convention` 已进入采纳证据，但 manifest 的封闭输出 schema 未同步，合法采纳结果会被拒绝。已补齐有界字段定义并保留其可选性，历史无该字段的产物合同不变。现存测试先失败；修复后 typed adoption 全部 24 项通过，并断言利润口径完整透传，Ruff/diff 通过。

**合成材料补充（2026-11-13，按用户要求）**：用户确认没有对应真实材料，改为先生成明确标注的合成算例。`scripts/create_synthetic_profit_fixture.py` 交付 1,300 笔、13 个 PD 档的 CSV，实际调用利润、定价与策略回测计算器枚举阈值；旧口径最优最低分 700（1,100 笔、1,227,000 元），新口径 740（1,000 笔、1,064,400 元）。统一按新口径比较，旧阈值利润为 1,043,400 元，收紧增加 21,000 元、少通过 100 笔；PD 30% 单笔利润由 150 变为 -210，定价可行性翻转。另造合成旧格式 typed 文件，实际 reader 读回字节及原件哈希一致，实际 presenter 保留旧口径标签。产物位于 `workspace/eval/synthetic-profit-20261113/`，含中文说明、输入合同、逐档/逐阈值 CSV、原始输出及哈希清单；22 项相关测试、9/9 产物核验、Ruff/diff 通过。本材料可复算且全部为合成，不替代真实带利润产物验收。

**本轮验收决定（2026-12-02）**。负责人确认按上述合成算例完成 P1-1 开发验收。存档清单中的 11 个产物已逐一核对 SHA-256。

**后续业务验证**。取得一份含 EAD、PD、LGD、利率与期限等利润输入的真实旧策略产物后，在副本上按旧口径与 `profit.v2` 分别重算，对照高风险段利润与最优 cutoff，记录原件哈希、输入口径和结果差异。本轮完成的是合成算例，真实旧策略回放仍待材料。

#### ✅ P1-2 Markov 损失概率（2026-11-12）

**用户确认（2026-11-12）**：保留期限内概率用于 EL，另加长期概率；已按此实现。长期 exited 依照现有数据仅可称“退出”，不据此断言已经结清。

**为什么**：`marvis/packs/analysis/loss.py:195-220`（把 N×(N+1) 平均矩阵收缩成 N×N 的那个函数）丢掉 exited（结清）列后按行重新归一，结清的概率被摊回逾期和损失状态，损失概率偏高。

**怎么改**：

1. 保留 exited 作为第二个吸收态。方阵变成 (N+1)×(N+1)：原 N 个状态加 exited；exited 行是自环。
2. 不再做"丢列后重新归一"。行和不为 1 时（数值误差之外）报错。
3. 吸收概率按标准吸收马尔可夫链算：把状态分成瞬态 T 和吸收态 {loss, exited}，`B = (I − Q)^-1 R`，取 loss 那一列。
4. "无法估计"的行为保持：某状态没有任何迁出观测时，P(损失) 置 None 并示警。但"只迁往 exited"现在是有效观测，P(损失) = 0，不再算无法估计。
5. 输出加 `p_exit` 一列和 `method_version = "markov.v2"`。

**手算样例**：两个瞬态 M0、M1，加 loss 和 exited。M0 → M0 0.8、M1 0.1、exited 0.1；M1 → M0 0.3、M1 0.2、loss 0.5。手算 M0 的 P(损失) = 0.3846（5/13），P(结清) = 0.6154（8/13）。旧算法因为把 M0 的 0.1 结清质量摊回去，会得到 1.0。

**验收**：样例测试；每个瞬态的 P(损失) + P(结清) = 1；没有 exited 列的旧输入结果不变。

**口径澄清与实施**：保留现有 `p_to_loss` 的 horizon 月含义及 EL 使用方式，新增最终吸收 `p_loss` / `p_exit`，统一标 `markov.v2`；5/13 与 8/13 是最终概率，不替换期限概率。保留 exited 质量，只有 exited 的迁出行现在是有效零损失；无观测仍为 None。按照现有数据定义，exited 只表示缺失下一期快照，不能证明结清，展示改称“退出”。存在闭类/未知状态时输出 `p_unresolved` 并示警，不伪造两项吸收概率和为 1；只有完整吸收链才要求该和为 1。独立重算器不调用生产计算核；旧归档缺版本按 v1 读回，新归档由调用方冻结 v2，不能依赖待验输出选择算法。旧报告/卡片标明旧口径且不修改原数值。

**验证**：最初 14 项内核/投影测试失败；修复后 10 文件共 151 项回归通过，含实际 ToolRunner 输出、报告下载、独立 Excel 重算和 archive/trend。补充旧口径显示先红后绿后专项 18 项通过；相关 Ruff/JS语法/diff 检查通过。无 exited 的旧合法输入保留期限结果；本项未改写真实历史业务产物。

#### ✅ P1-3 评分卡 WOE 带样本权重（2026-11-12）

**为什么**：`marvis/packs/modeling/recipes/scorecard.py::_fit_woe_maps`（122-146 行）调 `chimerge_edges`、`monotonic_direction`、`monotonic_edges`、`compute_woe_iv` 时都没传权重，而后面的 LR 拟合用了权重（64-68 行）。有权重列时分箱和 WOE 与模型不是同一个口径。和模糊拒绝推断（`reject_inference.py:242-261`）组合时影响最大。

**怎么改**：

1. `marvis/feature/` 下这四个函数各加可选参数 `sample_weight: np.ndarray | None = None`。内部把"计数"换成"权重和"：好坏样本数、箱占比（`min_bin_pct` 按权重占比）、卡方统计量的观测值和期望值。`None` 时走原路径，保证不带权重的结果逐位不变。
2. `_fit_woe_maps` 从 `train[config.sample_weight_col]` 取权重传下去。
3. 特征筛选和 IV 排序（`feature/screen.py`、`feature/metrics.py`）同样接收权重；这一步可以拆成单独提交。
4. 权重校验：负数、NaN、全零报错。
5. 报告里写明"分箱与 WOE 按样本权重计算"。

**手算样例**：一个特征两个箱。箱 A：好 80、坏 20；箱 B：好 60、坏 40，权重全 1 时 WOE_A = ln((80/140)/(20/60)) = 0.539。把箱 B 的坏样本权重改成 2：坏的权重和 = 20 + 80 = 100，WOE_A = ln((80/140)/(20/100)) = 1.050。（这里按 ln(好占比/坏占比) 写；代码如果用相反符号，数值取负即可，以现有约定为准。）

**验收**：样例测试；权重全为 1 与不传权重结果一致；把每行复制 k 份与权重为 k 结果一致（这是加权实现正确性最强的检查）；模糊拒绝推断后的 WOE 不再被拉向 0。

**实施与验证**：IV/WOE、ChiMerge、单调分箱、最小箱占比均按权重和计算，接通训练、调参、特征 IV 筛选、fold 选择与建模模板。整数频数预分箱等价于复制样本；小数权重按聚合同值后的加权 CDF 中点插值，避免低总量权重使分箱坍塌。未传权重及全 1 权重保留原数值路径。新模型 artifact 带 `marvis.woe.frequency_weighted.v1`，真实 Excel 单元格验证了口径文本、版本和小数计数；旧 artifact 不误标。核心先有 34 个失败用例，最终专项 44 项通过；数值/特征 98 项、选择/fold/模板 163 项、模型/报告/ToolRunner 30 项回归通过，Ruff/diff 检查通过。KS、PSI、相关性继续保留原诊断定义。数值函数允许单行零权重但拒绝全零；模型训练原有严格正权重约束保持不变，fuzzy 输出原本即删除零权重副本。

**策略评分卡消费链补修（2026-11-13）**：S4 广泛回归发现 5 条现存链路把加权 `count=5.2` 当作非法行数，隔离加载重构前模块也全部失败，确认是 P1 的消费者合同遗漏。评分卡策略产物现仅在冻结训练证据明确提供 `marvis.woe.frequency_weighted.v1` / `sample_weight_sum` 时接受有限非负的 count/bad_count/good_count；实际样本行数、分段和 cutoff 人数继续要求整数。新产物记录该可选口径，重建时从受哈希与事务校验保护的训练元数据重新核对；旧整数产物不注入字段、JSON 类型和完整字节/哈希不变。小数加回误差仅容许 2 ULP，布尔、文本、负数、NaN/Inf、不支持口径和质量不守恒仍拒绝。

22 项新增断言改前失败，修复后首轮核心/加权/原失败链 91 项通过，最终消费者 54 项通过（集合重叠）；另用合成数据实际训练全 1 权重模型、生成旧格式文件并由当前 loader 重建，1 项通过且兼容分支故障注入被检出。序列化差分复跑 2,878 项通过，Ruff/diff 通过；未重复整套 76 文件回归。提交 `27c2752e` 与 S4 重构分开，日志及哈希清单保存于 `.omc/eval-artifacts/current-plan/p1-weighted-scorecard-20261113/`，这是本地真实工具链上的合成证据，不是历史业务产物验收。

**评分卡抽样权重（2026-12-02，本地软件验收）**。项目负责人选择保留频数权重默认行为，并允许建模者显式选择抽样权重。建模创建、规格调整、特征筛选、折内调参、最终训练和策略评分卡均传递 `woe_weight_mode`。选择 `sampling` 时，每个拟合分区将正权重归一至均值 1；预分箱按同值聚合后的加权 CDF 中点计算，ChiMerge、WOE 平滑和评分卡逻辑回归使用相同质量。既有频数权重保留整数样本复制等价。详见 [样本权重指南](../sample_weight_guide.md)。

同一合成评分卡的权重分别乘以 0.001、13.7 和 10¹²⁰ 后，切点、WOE、箱内好坏计数和预测通过对照。数值与工作簿 56 项通过，实际生成的两种 Excel 均读回正确版本和箱计数单位。单次划分和两折调参各跑两组单位，最优参数与加权测试 KS 一致。两条桌面 Chromium 检查验证创建和规格调整提交的权重列及口径；策略候选工具链验证原生训练、评分证据、分档及 cutoff。HTML 的 3,778 项插值全部通过，6,202 项平台词条无缺失。实现提交 `163a3c18`、`9eb5607c`、`51466de5`，日志在 `.omc/eval-artifacts/current-plan/woe-sampling-20261202/`。

评分卡权重改动对应的策略请求提示词已登记为 v56（`3efb31af`）。改前内容哈希检查失败，改后提示词及评分卡请求编译器 52 项通过。

#### ✅ P1-4 PSI/CSI 包含缺失箱（2026-11-12）

**为什么**：`marvis/feature/binning.py:227-232` 把 NaN 分到 -1 箱，`marvis/feature/metrics.py:445` 计算时把它排除。缺失率从 2% 变成 30% 这种最常见的线上数据事故，在 CSI 里完全看不出来。

**怎么改**：

1. PSI/CSI 计算把缺失作为一个独立的箱参与求和。
2. 某一侧占比为 0 时沿用现有的平滑处理（先读清楚现在用的是加小常数还是跳过，保持一致）。
3. 额外输出 `missing_rate_expected`、`missing_rate_actual`、`missing_rate_delta` 三列。
4. 监控检查（`marvis/packs/modeling/monitor_tools.py:282-303`）加一条：缺失率绝对变化超过阈值（默认 5 个百分点）单独告警。
5. 输出加 `psi_version = "psi.v2_with_missing"`；历史监控结果对比时，不同版本的 PSI 不直接比较，界面上标注。

**手算样例**：两个非缺失箱各占 49%，缺失 2%；实际分布两个非缺失箱各 35%，缺失 30%。PSI = 2×(0.35−0.49)×ln(0.35/0.49) + (0.30−0.02)×ln(0.30/0.02) = 0.0942 + 0.7583 = 0.8525。旧算法先剔除缺失再归一，两边都是 50/50，PSI = 0。

**验收**：样例测试；没有缺失的数据结果不变；监控在样例上触发缺失率告警。

**实施与验证**：缺失作为最后一个箱，零占比保留现有 1e-6 平滑；两侧均无缺失时不让新增零箱改变旧数值。新训练/重拟合 baseline 为 schema 2、`psi.v2_with_missing`，保存实际全体分布；旧 baseline 与结果不迁移，仍按 v1 独立重算。监控独立检查全部特征的最大缺失率绝对变化（默认 >5pp），不受 CSI Top10 截断影响；全缺失也能检测。逐月趋势同步版本与缺失率，报表、结果卡和安全出站聚合保留三项缺失元数据，跨版本明确不直接比较。手算 0.8525；无缺失精确兼容、单侧零、旧值不变及真实 Excel 单元格均有验证。

核心相关回归 123 项先通过、1 个旧箱数断言更新后单独通过；最终 PSI/翻译 27 项、安全出站 81 项通过；普通/重拟合基线与监控真实归档链 13 项通过（249 秒）。趋势新增 9 项通过，相关复测 39 项通过，包含真实训练与新旧 baseline HTTP 归档/Excel 独立验证；测试集合重叠，不累加。补齐本轮利润/旧损失口径的精确翻译，用户字段不翻译。Ruff、JS 语法、diff 检查通过。

#### ✅ P1-5 特征筛选没有切分列时不再静默用全量（2026-11-12）

**为什么**：`marvis/feature/screen.py::_dev_mask`（165-178 行）在没有 split 列或没有 holdout 值时返回全 True，筛选会看到 OOT。同一仓库的 `marvis/feature/fit_scope.py:31-58` 对同样情况是报错。

**怎么改**：`_dev_mask` 在没有可用切分时抛 `fit_scope` 里已有的那个带类型的错误，除非调用方显式传 `allow_full_fit=True`。工具层（`marvis/packs/feature/tools.py` 里调筛选的地方）把这个错误转成一个需要用户确认的门："当前数据没有切分列，是否用全量数据筛选特征（结果会偏乐观）"。确认后才带 `allow_full_fit=True` 重跑，并在结果里标注。

**验收**：无切分列直接调用报错；经确认后能跑且结果带标注；有切分列的行为不变；AUTO 不能自动确认这个门（给它声明一个人工复核的风险标记）。

**实施与验证**：无切分或无法实际排除 holdout 时，feature/modeling 工具在分发前检查数据归属与认证的切分列，返回 `fit_requires_split`，避免已分发写产物工具被误当作可安全重试。执行器升级为人工门、清除旧设置确认；只有新的人工作出决定后才冻结 `allow_full_fit=True` 并执行。AUTO 与无治理凭据的直接调用都不能代为授权。结果及对话带拟合范围、行数与乐观偏差提示。

显式 train-only 分区沿用现有 `fit_scope` 契约；未知标签、只有 test/OOT、没有有效 holdout 的 fallback 会被拒。自定义 development 只有实际排除 holdout 才保持旧行为；工具层显式空 holdout 列表沿用原默认 OOT，四条真实 worker 路径均验证只拟合 40/60 行。内部折筛选只在已经冻结的训练成员投影上显式声明全量，不扩大训练范围。筛选/折拟合/provenance 133 项、执行器/计划/AUTO/治理 701 项、英文消息 11 项通过；后补空列表四路径 4 项通过；测试集合有重叠，不累加。Ruff/diff 检查通过，未做浏览器验收。

#### ✅ P1-6 拒绝推断样本是否进入 test/OOT 指标（2026-11-12）

**为什么**：推断出来的"坏/好"不是真实标签，只应该进训练集。如果它们也进了 test 或 OOT 的 KS/AUC，评估是虚的。这一项我没有追踪完。

**怎么查**：从 `marvis/packs/modeling/reject_inference.py` 的输出开始，看增广后的数据集是整表替换还是只替换训练部分；再看 `marvis/packs/modeling/evidence.py` 和评估工具取 test/OOT 时有没有按"是否为推断样本"过滤。写一个测试：构造带拒绝样本的数据，跑完整流程，断言 test/OOT 的样本量等于原始已批准样本量。

**怎么改**（如果确实混进去了）：增广行加一列 `is_inferred`，切分时强制归入训练集，评估时过滤并在报告里写明"评估仅用真实标签样本"。

**核实与实施**：真实工具链回归复现了 test 从 40 行被增广成 60 行。新旧推断来源标记贯穿 prepare 和训练缓存，不能当候选特征；新切分只对真实样本抽样，推断行强制 train，直接训练/调参及早停路径亦受约束。训练指标、校准、分群与报告排除推断标签；治理 evidence 不允许推断风险成员冒充原始真实 holdout，明确拒绝该输入。四条 parceling/fuzzy × 既有/新随机切分完整工具链（含实际 LR 与 Excel）验证 holdout 数量、KS/AUC 及报告口径。11 项新增回归与扩展检查合计 178 个不同测试通过，Ruff/diff 检查通过。

**边界**：本项修的是推断行进入评估的污染；拒绝推断工具估计默认坏率/分箱参数时仍使用传入的已批准样本。如果该输入混入 holdout，仍有参数拟合泄漏风险，需后续增加训练范围绑定；不能据此声称整个拒绝推断流程已无数据泄漏。

**P1-6 拟合范围补验（2026-12-02）**。在 `42de06fd` 的直接 ToolRunner 入口，已有分区的批准坏率、分数方向检验和模糊分箱只使用训练分区的已观察批准行。硬标签按分区独立排序。固定 40 条训练批准记录，只翻转 40 条 test/OOT 标签，修前拟合批准坏率从 12.5% 变为 62.5%，默认拒绝坏率从 18.75% 变为 93.75%。修后两次分别固定为 25% 和 37.5%。增删留出拒绝记录、改变其评分也不改变训练行的推断标签和权重。显式 60% 的假设保留；训练批准行全好而模型无法估计逐箱比例时，使用显式假设。

兼容入口保留原分区的所有拒绝行。准备训练时仍会拒绝带留出推断标签的输入。正式审阅入口在明确选择排除未观察留出拒绝样本后，可直接完成两种推断、数据准备和训练。历史无分区输入沿用全部已观察批准样本，该场景无法证明独立留出。冻结候选新增专项 13 项、两种正式链路及旧无分区入口 3 项通过。当前工作树另有 17 项拟合范围与 CV 推断成员回归通过，其中 CV 专项来自此前未提交的分支复核。记录见本机 `.omc/eval-artifacts/current-plan/p1-reject-fit-20261202/`。

### P2：安全和可靠性

#### ✅ P2-1 Host 和 Origin 校验（2026-11-12）

**为什么**：`marvis/app.py:560-689` 的本地访问守卫只看对端是不是回环地址。没设本地 token 时，用户浏览器里的任意网页可以对多段表单端点发跨站 POST（`routers/materials.py:61`、`validation_batches.py:80`、`scans.py:137`、`data.py:169,498`），DNS 重绑定也可以读接口。

**怎么改**：在守卫最前面加两条检查。

1. `Host` 头必须是 `127.0.0.1[:端口]`、`localhost[:端口]`、`[::1][:端口]` 或环境变量 `MARVIS_ALLOWED_HOSTS` 里列出的值，否则 421。
2. 非 GET/HEAD/OPTIONS 请求：有 `Origin` 头时，它的主机和端口必须等于 `Host`（或在允许列表里），否则 403。没有 `Origin` 头的放行（命令行工具和测试客户端不带）。

**验收**：`Host: evil.example` 被拒；带 `Origin: https://evil.example` 的表单 POST 被拒；页面自身的请求正常；`TestClient` 默认的 `Host: testserver` 需要在测试夹具里加入允许列表，注意这会碰到很多现有测试，先跑一遍看范围。

**实施与验证**：访问守卫在分配本地身份前校验 Host/Origin，默认只接受三种回环主机；`MARVIS_ALLOWED_HOSTS` 接受逗号分隔的精确主机，可选端口，不支持通配符。显式允许列表不绕过原有 token/可信代理/远程只读权限。拒绝多重 Host/Origin、userinfo、错误端口、opaque origin 和伪装域名；按有效端口比较同源。`testserver` 仅通过测试夹具显式允许。12 项缺口回归改前失败，修复后新测试及全部应用安全回归共 62 项通过；Ruff/diff 检查通过。部署变量已补入 runbook。

#### ✅ P2-2 API key 落盘（2026-11-12）

`marvis/llm_settings.py:117-122`：改成先写同目录临时文件（创建时权限 0600），再 `os.replace` 原子替换；已有文件启动时修正权限为 0600。可以照 `marvis/routers/plugins.py` 里插件管理 token 的写法。Windows 上 `chmod` 基本无效，测试按平台跳过权限断言。

**验证**：新文件从创建开始为 0600，完整写入、flush/fsync 后再原子替换；失败时保留旧文件字节并清理临时文件。应用启动及读取旧文件时只修正权限、不改配置内容。3 个改前失败的存储回归修复后通过，另补启动检查；设置、存储及预算共 29 项通过，Ruff/diff 检查通过。Windows 跳过 POSIX 权限位断言。

#### ✅ P2-3 Notebook 隔离能力披露、人工信任与 macOS CI（2026-12-02）

**为什么**：沙箱和"Notebook 不能反调接口"只在 darwin 实现（`marvis/local_execution.py:100-102`、`marvis/local_peer.py:125`、`marvis/plugins/native_isolation.py:97`），但仓库有 Windows 安装包工作流。

**怎么改**（按成本从低到高，至少做前两条）：

1. 启动时探测隔离能力，没有沙箱时在健康检查接口和任务创建界面明确显示"当前平台不隔离 Notebook，仅运行你信任的 Notebook"。
2. 没有沙箱时，执行 Notebook 前要求一次显式确认（每个任务一次），确认记录进审计。
3. CI 加一个 macOS 任务，只跑约 22 个带 darwin `skipif` 的测试。
4. Linux 上用 `bubblewrap` 或 `unshare` 做网络隔离（可选，另立设计）。

**最低两项实施（2026-11-12）**：启动时探测当前执行能力，健康检查、首页创建流程及高级创建弹窗披露网络与文件系统边界。无网络隔离模式执行 v1 Notebook 前必须人工确认；确认绑定任务与 Notebook SHA256，写入与审计同一事务，文件内容改变后需重新确认。手动/API/Agent 执行均有后端门控，AUTO 只能等待；命令行须显式传 `--trust-notebook`。v2 仅读取 Notebook 元数据，不引入执行确认。

**验证**：信任门、Agent/API 251 项通过；Pipeline/执行环境/CLI 88 项通过（1 项 PMML runtime 未运行）；前端/模式/schema/原生网络边界 94 项通过，语言专项 40 项通过。末次可见性与异常处理后专项 11 项通过。实际本地临时工作区验证手动及 Agent 面板、未勾选禁用、人工确认审计、Notebook 改动失效，以及中英文往返；Ruff、JS 语法和 diff 检查通过。证据保存在 `.omc/eval-artifacts/p2-notebook-trust-*` 与 `output/playwright/p2-notebook-*.png`。

**追加复核（2026-11-13）**：当前 `.github/workflows/ci.yml` 已有 `macos_native_isolation` 阻断任务，覆盖 Notebook、原生子进程、网络与 API 反调边界，并上传诊断；此前“macOS CI 未做”的记录已过时。本机按该任务的同一测试选择执行，73 项通过、44 项不在选择范围、零跳过，用时 91.36 秒。证据见 `.omc/eval-artifacts/current-plan/layering-20261113/marvis-native-isolation-20261113.*`。远端 CI 尚未执行验证，不将本机通过写成远端通过。

**远端验收（2026-12-02）**。独立验收分支首轮受测提交 `ca46bc1e`，产品代码对应 `a82c2932`。GitHub 托管 macOS runner 执行了选中的全部 73 项，0 项跳过、44 项未被选择，用例用时 201.87 秒。JUnit 的零跳过检查与任务本身均通过。Linux 的可选隔离后端与 Windows 隔离后端仍在本项范围之外。[macOS 隔离任务](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46834829933/job/143300591836)

#### ✅ P2-4 资源上限（2026-11-12）

- Notebook 子进程内存上限：`marvis/execution_environment.py:30-35` 默认 None。改成默认取物理内存的一半，可配置；`marvis/plugins/subprocess_worker.py:995` 的 rlimit 里加 `RLIMIT_AS`（macOS 上不可靠，改用 `marvis/resource_monitor.py` 已有的进程树监控按 RSS 超限终止）。
- 材料上传单文件上限：`marvis/routers/materials.py:46-57` 边读边计数，超过上限（默认 2GB，可配置）即中止并删除半截文件，返回 413。

**实施与偏差说明**：Notebook 的新默认值统一用于执行环境、API 请求和 PipelineSettings，为物理内存一半；显式已保存的 None/0 关闭设置保持有效，缺字段使用新默认。沿用实际进程树 RSS 超限终止。没有重新启用 RLIMIT_AS：当前代码和已有回归明确记录该虚拟内存限额曾破坏 Linux JVM/Scipy 导入，不能为了满足旧计划字面恢复已修缺陷。通用材料上传按块计数、写入前检查单文件 2 GiB（`MARVIS_MAX_MATERIAL_FILE_BYTES` 可配），超限或取消清理本次半截文件与新目录。验证批次原有文件/总量上限保持。

**验证**：3 项新增回归改前失败；相关执行环境/API/CLI 用例 130 项先通过，剩余清理测试发现应用会保留既有 validation-batches 目录，改为验证只删除本次目录并保留其他文件后，专项 4 项通过。既有 Notebook RSS 超限终止回归 1 项通过；相关 Ruff/diff 检查通过。通用上传限额位于 UploadFile 读取层，不宣称它限制了框架 multipart 解析前的临时缓冲。

#### ✅ P2-5 记忆整理线程（2026-11-12）

`marvis/agent_memory/consolidation.py:42`（节流检查）和 `:88`（起线程）之间没有锁，并发请求可以各起一个线程。改成模块级 `threading.Lock` 保护"检查并登记"，并用一个最大并发为 1 的执行器；已有整理在跑时新请求直接返回"已在进行"。

**验证**：以工作区数据库路径与类别登记排队/执行中的任务，hook 和手动整理共享同一个单线程执行器；重复请求返回 `already_running`。16 个并发事件和手动/后台竞争测试在改动前均失败，修复后仅执行一次；执行失败、提交失败都会释放占位，允许后续重试。记忆整理、捕获 hook、HTTP 与 V2 接线四组测试 69 项通过；补充提交失败恢复用例后整理测试 8 项通过，Ruff 通过。该锁保护同一应用进程内的线程，不宣称跨进程调度协调。

#### ✅ P2-6 无版本的附属表并入迁移链（2026-11-12）

约 30 张表用 `CREATE TABLE IF NOT EXISTS` 且没有版本：`marvis/agent_memory_schema.py`（5）、`marvis/institution/schema.py`（12）、`marvis/risk_context/source_schema.py`（4）、`marvis/reference_decision/schema.py`（3）、`marvis/plugins/capability_versions.py`（6）。以后加列没有升级路径。

**怎么改**：每个附属 schema 模块暴露 `SCHEMA_VERSION` 和 `migrate(conn, from_version)`；在 `marvis/db_schema.py::init_db` 的迁移链末尾统一调用，各自的版本记在一张 `schema_components(name, version)` 表里。第一次迁移只登记当前版本，不改结构。照 `marvis/operations/schema.py` 现有的 `operations_schema_meta` 做法即可。

**验收**：全新工作区和从 V3.0.1 升级的工作区，表结构一致；降级保护仍然有效。

**实施与验证**：五个组件各自声明版本和迁移，统一写入 `schema_components`；首次初始化只补已有 DDL 与登记，不改既有记录。主库与组件在一次事务中升级，读写前均检查所有已知及未知组件，拒绝未来版本；兼容初始化入口不能绕过该检查。移除 `executescript` 的隐式提交，按完整 SQL 语句执行，保留触发器。15 项新增测试先红后绿，相关数据库、记忆、机构、source/reference、capability/plugin 回归共 327 项通过；Ruff/diff 检查通过。只操作测试数据库，尚未升级真实业务工作区。

#### ✅ P2-7 空输出不算成功（2026-11-12）

`marvis/orchestrator/executor.py` 的 `output = result.output or {}` 把空结果当成功存下来，凭据检查只覆盖 `CANONICAL_RESULT_TOOLS`。改成：工具在 manifest 里声明的输出 schema 不接受空对象时，空输出记为失败，错误码 `tool_empty_output`；不自动重放已返回成功的工具，也不按 skip 策略假装完成。

**核对与验证**：当前内置 manifest 共 156 个工具均有顶层必填输出字段；外部插件仍允许声明合法空对象。生产 ToolRunner 本来已有完整输出 schema 校验，本项补上执行器接收自定义 runner / sub-agent 结果后的空输出边界。6 个回归用例改前全部误记为完成，改后 fail/retry/skip 三种策略都保留失败 ledger、无成功输出和完成 hook；合法空对象与零值仍可成功。`tests/test_orch_executor.py` 74 项通过，Ruff 通过。原计划中的 `plugins/executor.py` 路径已更正。

#### ✅ P2-8 静默吞异常（2026-11-12）

Agent 运行时范围内 238 处 `except Exception`，其中 40 处是 `pass` 或 `continue`。找法：

```bash
grep -rnE -A1 'except (Exception|BaseException)' --include='*.py' marvis/agent marvis/orchestrator marvis/plugins marvis/agent_memory | grep -E -B1 '^\S+-[0-9]+-\s+(pass|continue)$'
```

逐个分三类处理：确实可以忽略的，加一行说明为什么并记 debug 日志；应该让用户知道的，改成带原因码的消息；掩盖了真实故障的，去掉捕获。优先处理这四处：`plugins/executor.py:1389`（hook 分发）、`:1368`（`_no_progress` 探测出错时返回 False，等于"有进展"，方向反了）、`:825`（预检当建议）、`agent/plan_recovery.py:93,131`（恢复收尾出错即跳过）。

**复核与实施**：当前执行器和恢复模块实际位于 `orchestrator/`。AST 枚举本范围内捕获 Exception/BaseException 后直接 pass/continue 的处理器共 17 处；6 处已通过用户展示、拒绝报告或日志明确反馈，保留；其余 11 处按用途处理。预检异常记 `preflight_check_failed`、不执行工具也不按 skip/retry 假装成功；失败历史不可读时停止自动重规划；执行账本恢复失败立即上抛，禁止继续确认结果；已落盘状态后的通知 hook 失败只记脱敏原因码，不撤销取消动作。进度文件、历史问答、记忆审计、修复剩余项保留合理降级并加诊断。NumPy 不存在仍允许纯 Python 工具，已安装但设种子失败不再忽略。取消状态写回失败时会明确提示用户“已发送停止请求，但任务状态更新失败”，不虚报已停止。

**验证**：8 项故障注入测试改前失败；执行器 81 项、恢复/重试安全/工作流修复/Agent API 208 项、插件运行/分层模块 89 项通过（另有 3 项含 PMML 名称的用例未选入本轮），相关 Ruff/diff 检查通过。本项没有删除其余正常的异常边界。

#### ✅ P2-9 流中途超时不重复输出（2026-11-12）

`marvis/llm_client.py` 的 `except TimeoutError` 分支：重试条件加上 `not delta_fired["value"]`，和旁边 `OSError` 分支一致。已经向界面推过内容后超时，按"流中断"报错，不重试。

**验证**：`test_interruption_after_on_delta_is_not_retried[TimeoutError]` 改动前失败（发生一次重试并返回 `timeout`）；改动后网络中断和超时两种情况都只调用一次、只显示一次增量，并记录 `stream_interrupted`。`tests/test_llm_client.py` 全部 58 项通过，Ruff 和 `git diff --check` 通过。未发出任何增量的超时继续保留原有重试行为。

### P3：做减法

**顺序很重要**：T0 → T1 → S1-S6 → M1-M4 → 分层修复 → M5-M7 → H1/H2。减法清单本身在第 5.2 节，这里只写做法。

#### ✅ T0 测试提速（2026-11-11 实测；最先做，后面每一项都要反复跑测试）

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

**实施记录（2026-11-12）**：T0-1 的 `--jobs N`、按文件耗时配平、选择器/affected 兼容、失败退出与分组日志已实现。并行回归测试先失败后通过；实跑 `--jobs 2` 的两组共 30 项通过，包含故意失败的行为测试也验证整体返回非零。对隔离快照 `42f5df6b` 实跑 `--fast --jobs 8`：17,050 passed、8 skipped、2 setup errors，八组各 28:05–29:40。两错误均来自 weighted archive 对搬迁辅助模块的遗漏 alias 导入，修复后对应文件 4 项全过。耗时已实际满足 40 分钟目标；本次完整快照仍有错误，不能记为全绿，也不能代表随后开发改动的最终全量验收。日志与汇总保存在本机 `.omc/eval-artifacts/current-plan/t0-fast8-42f5df6b/`；测试专用 detached worktree 已移除。

**完整快速检查补测（2026-11-13，冻结 `0a5d5850`）**：`scripts/check --fast --jobs 8` 保留 heavy，收集 20,298 项 / 1,006 文件，全部恰好分配一次，没有遗漏、重复或跨组拆文件。总墙钟 **27 分 29 秒**，八组 pytest 耗时 **1397.61–1601.61 秒（约 23 分 18 秒–26 分 42 秒）**；Ruff/JS/diff 前置门通过。原始结果为 **20,255 passed / 16 failed / 19 setup errors / 8 skipped**，整体退出 1：满足 40 分钟耗时目标，但不能标成完整全绿。此快照不包含随后 T1/F1 的提交。

已对这些失败逐项诊断并做定向回归：PSI v2 缺失桶、监控缺失率项、U5 交付投影、profit.v2 违约时点导致少收利息的旧预期；测试 `monkeypatch.undo()` 撤掉 Host fixture、模块级 TestClient 早于函数级 allowlist 的配置问题；CLI/Notebook 信任前置条件、前端 async 导航/消息提交 helper/阶段摘要的测试夹具，以及单轮预算转发遗漏的 LLM 出站清单。保留产品 Host/Notebook 信任、预算与确定性公式，利润期待用独立手算更新。修复提交 `d9a11c0b`、`c74037bf`；Candidate Lab 消息幂等字段旧断言已由 T1 `5bdb2c15` 覆盖。原 16+19 项逐节点的定向通过映射及日志见 `.omc/eval-artifacts/current-plan/t0-fast8-0a5d5850/`；定向修复不改写冻结全量的失败结果，也不等于修复后完整全量验收。远端 CI 仍未运行，T0 整体保留未闭合。

T0-2 已改为按文件配平；同一文件的全部参数化测试固定属于同一片，marker 筛选不改变归属。完整覆盖与唯一归属、并行检查及既有 affected/bandit 回归共 78 项通过；后补的空组防漏回归所在并行测试文件 15 项通过。远端 CI 尚未运行，片间耗时差和合计机器时间保留待验收。

T0-3 已完成：三个 fixture 在共享 plugin 注册，重型构建延迟加载，消费者测试函数和装饰器未变。改动前 `--setup-plan` 与真实运行都复现重复 SETUP；改后四个文件 `62 passed in 355.42s`，`core_originals` 及 normal/refit 的五个参数组合各 SETUP 一次。共享只在同一个 pytest 进程内成立；跨进程不共享带绝对路径的工作区产物。日志和统计保存在本机 `.omc/eval-artifacts/t0-shared-fixtures/`。

全量收集另发现 `test_runtime_recovery_followups.py` 使用不带 `tests.` 前缀的旧辅助函数导入；已改为从共享构建模块导入，同样保留原测试断言。

T0-4 已接入仅日常 affected 排除的 `heavy` 层。487 条历史记录对应当前 489 个参数用例；同一源码的 CI fast 收集前后均为 17,356 项，集合一致，daily 保留 16,867 项。按历史耗时加总预计减少 45.88%，不是两遍全量实跑的耗时结论。`--affected-full` 与 CI fast 保留这些用例，故意失败能使串行/并行命令失败。

T0-5 首 10 个慢文件实测：509 项前后均通过，测试源码字节、断言 AST 和 nodeid 不变；合计测试耗时 2,162.970 → 1,775.080 秒（降低 17.93%）。共享仅限九个目标模块内经过真实校验的内置 Plugin 声明，每次核对当前文件字节并返回深拷贝；工作区、数据库、训练、工具和报告仍逐测试独立。Report tools 未用该共享准备，397.345 → 406.705 秒，无改善。Agent API 原含 6 个信任门 fixture 失败的测量不计入比较，已按当前同源码补跑无缓存绿色对照。

| 首批文件 | 用例 | 改前秒 | 改后秒 |
|---|---:|---:|---:|
| Strategy Agent | 41 | 434.083 | 382.913 |
| Report tools | 55 | 397.345 | 406.705 |
| Fold tuning | 15 | 200.318 | 193.118 |
| Holdout | 43 | 198.327 | 145.219 |
| Modeling API | 48 | 184.812 | 127.812 |
| Agent API | 142 | 172.533 | 51.677 |
| Native recovery | 27 | 137.831 | 94.309 |
| Strategy request | 32 | 152.115 | 116.558 |
| Report turn | 54 | 149.886 | 147.514 |
| Feature | 52 | 135.720 | 109.255 |

支持回归 62 项、真实 Plugin loader/manifest 53 项及语法/Ruff/diff 检查通过。机器汇总、逐文件日志和源码一致性证据在 `.omc/eval-artifacts/t0-heavy-fixtures/`。这些是本机单轮文件计时；远端 CI 配平与最终完整源码全量验收仍待完成。

**八组快速测试复测（2026-12-02）**。冻结工作树 `73af4b25` 的 1,127 个测试文件共收集 37,866 项，分组核对未发现遗漏、重复或拆散同一文件。结果为 37,685 通过、173 失败、8 跳过。扣除主机休眠后，完整命令用时 3,102.402 秒，超过 2,400 秒目标。修复后在开发工作树按 173 个原始用例 ID 复跑，173 项均通过（131.00 秒）。下一次完整快速测试将验证修复后的通过数和用时，远端 CI 分片耗时仍待验收。完整 XML、失败清单和复跑记录见 `.omc/eval-artifacts/current-plan/t0-fast8-20261201/`。

连续创建两个临时工作区的剖析显示，13 个随包 Plugin 的 schema 被检查 1,280 次。`5f221053` 仅在文件字节与已通过检查的版本相同时复用该项校验，每个调用方仍从本次读取的内容创建独立声明。相同工作负载降至 320 次，外部 Plugin 保持逐次校验。加载器、API、工作进程等 60 项通过。在隔离副本中固定三个文件、66 个用例，原版、扩大测试 fixture 缓存、仅采用真实加载器三组均通过，整次用时分别为 271.077、173.234 和 172.831 秒。证据见 `.omc/eval-artifacts/current-plan/t0-startup-20261202/` 与 `t0-fast8-20261201/fixtures/results.json`。

**T0-1 本机完整快速门禁通过（2026-12-02）**。在冻结提交 `5f221053` 首次实跑 1,810.742 秒，37,858 通过、1 失败、8 跳过。失败用例发现 M5 评测封装的 `ObservedClient.complete` 缺少出站清单登记。核对调用点并更新清单后，两条快照之间仅该清单有差异。冻结提交 `afe8b5d5` 的 `scripts/check --fast --jobs 8` 以 0 退出，总墙钟 **1,850.925 秒（30 分 50.925 秒）**。37,867 个唯一用例来自 1,124 个文件；37,859 通过、8 跳过、0 失败或错误。两次收集清单与各组清单逐项相同，最终八份 JUnit 各自与分配清单精确匹配。第 6 组最慢（1,747.382 秒），第 8 组最快（1,308.966 秒），JUnit 组间差 438.416 秒。前轮唯一清单失败和 12 月 1 日的 173 个失败用例均按原用例 ID 匹配通过。8 个跳过均为须显式配置工作区的 DeepSeek 在线用例（意图 2、授权 5、HTTP 样本绑定 1）。此前故意失败测试已验证整体非零退出。

T0-4 在同一轮 JUnit 上的全量用例耗时合计 12,582.439 秒。日常选择包含 37,378 项，计 6,896.447 秒，排除的 489 个 heavy 用例占 45.19%（5,685.992 秒）。这是同轮用例计时之和，独立日常命令的墙钟尚无本轮测量。T0-2 的远端 CI 最大／最小分片差与合计机器时间仍待远端实跑。后续 M7 等变更的全量结果须按其自己的提交记录。两轮原始日志见本机 `.omc/eval-artifacts/current-plan/t0-fast8-20261202-final/` 与 `.omc/eval-artifacts/current-plan/t0-fast8-afe8b5d5/`；后者的 `junit-audit.json` 保存每组结果、8 个跳过 ID 与原因，`prior-failure-reconciliation.json` 和 `clean-pair.json` 保存旧失败逐项复核。

**T0-2 远端 Linux 实测（2026-12-02）**。按 GitHub Actions 八个 `Run fast-test shard` 步骤的起止时间计算，排除安装与排队。每一轮的八个快速分片均通过。

| 受测版本 | 八片合计 | 最快 | 最慢 | 极差 |
|---|---:|---:|---:|---:|
| [历史基线](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/42753351122) | 6:14:51 | 32:02 | 1:03:28 | 31:26 |
| [首轮，产品 `a82c2932`](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46834829933) | 4:57:57 | 28:26 | 44:40 | 16:14 |
| [第二轮，产品 `fb9defd0`](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46847674048) | 5:16:33 | 30:39 | 51:47 | 21:08 |
| [第三轮，产品 `a760c738`](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46859801774) | 4:52:57 | 26:52 | 43:26 | 16:34 |
| [第四轮，产品 `a163e130`](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46898594404) | 4:50:20 | 29:57 | 40:52 | 10:55 |
| [第五轮，产品 `33ec8dff`](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46908091748) | 4:52:07 | 24:58 | 49:08 | 24:10 |

首轮总耗时比基线下降 20.51%，第二轮下降 15.55%。两轮极差均超过 15 分钟。第二轮使用 1,124 个文件的 Linux 估算权重，实际分配牵涉跨文件共享夹具，其实测极差高于静态预测。两轮日志都记录到分片 3 和 4 分别创建同一组 session 级真实归档。分片配平继续验收。

首轮另外有安全、浏览器和 Linux PMML 作业失败。修补依赖并通过静态检查、修正检查器夹具和合成 Notebook 信任步骤后，第二轮全部必跑作业及聚合检查通过，其中 Ubuntu 浏览器 166 项通过，PMML/JVM 185 项通过、5 项跳过。两轮均在独立验收分支执行，未发布产品。

第三轮全部必跑作业通过。归档消费者合并至第 4 片后，一个文件的准备时间为 362.148 秒，另一个消费者的准备时间降至 0.005 秒。八片合计用时较历史基线减少 21.85%，极差仍超出门槛 94 秒。按第三轮逐文件实测，第四轮将一个主要耗时在测试本体的文件从第 6 片移到第 2 片，另登记两个新增文件的原有归属。1,126 个文件中只有上述一个发生实际迁移。

第四轮八个快速分片的测试步骤从第 1 片到第 8 片依次耗时 1,945、2,217、2,199、2,105、2,387、2,452、2,318、1,797 秒。合计 17,420 秒，比历史基线 22,491 秒减少 22.55%。极差 655 秒，低于 900 秒门槛，T0-2 两项验收均已达到。此轮整体 CI 因一条独立浏览器用例失败。Chromium 复现显示，测试在页面启动、原消息挂载前读取滚动位置，读到 0；页面完成恢复后实际位置为已保存的 140 像素。修正等待时点后保留原 3 像素容差，该模块本机 Chromium 6 项全部通过。

**第五轮复验**。Ubuntu 浏览器作业 167 项全部通过。快速测试沿用第四轮的 1,126 个文件及其分配，37,838 项通过。八片累计 17,527 秒，极差 1,450 秒，较 15 分钟目标多 550 秒。第四轮与第五轮的极差分别为 655 秒和 1,450 秒，两次均达到累计机器时间下降目标，只有第四轮同时达到极差目标。

第 2 片有 60 个源码相同、可比较的测试文件，其中 59 个在第五轮变慢；第 8 片有 64 个，其中 62 个变快。两轮累计仅差 107 秒，日志不足以核实具体机器原因。用两轮逐文件耗时选择的三文件调配方案，预计能改善这两轮，但在第三轮数据的留出回放中，极差从约 699 秒扩大到 1,163 秒。保留第四轮实测达标的分配，后续判读 CI 耗时同时保留复测波动。

**独立验收分支最终状态（2026-12-03）**。第五轮覆盖产品提交 `33ec8dff`，八个 Linux 快速分片与浏览器作业通过。GitHub 在首次运行与一次定点重试中均未分配到 macOS arm64 runner，原生隔离作业两次取消，执行步骤数均为 0，依赖它的聚合检查失败。第四轮实际执行的 macOS 原生隔离作业已通过。第五轮的状态及平台原因见[定点重试作业](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46908091748/job/143594328686)，第四轮结果见[原生隔离作业](https://github.com/eddyzzl/marvis-risk-agent/actions/runs/46898594404/job/143521640808)。P0-1c 与 M5 此后的开发整合由本地快测和托管路由评测覆盖。

**T0-4 独立日常命令首测（2026-12-02）**。在同一冻结提交 `afe8b5d5` 上实跑 `scripts/check --affected --jobs 8`。37,370 项通过、8 项跳过，省去的恰好是清单中的 489 项。墙钟从 1,850.925 秒降至 1,241.620 秒。按约定的用例耗时合计，12,582.439 秒降至 8,061.322 秒，下降 **35.93%**，距离 40% 目标还差 511.859 秒。单次全量内按标签估算会高估收益。例如归档测试移除 5 个重用例后，8 个保留用例承担了创建同一组归档的成本，该文件实省 2.764 秒。逐用例及文件对照见本机 `.omc/eval-artifacts/current-plan/t0-daily8-afe8b5d5/`。

**T0-4 归档复用对照与日常清单决定（2026-12-02）**。隔离候选 `b4df7210` 在同一次命令的并行进程间复用相同的只读归档，每个消费者拥有独立副本。全量和日常均通过，选中用例、八组分配及 8 个跳过原因均与前测一致。累计用例耗时分别为 12,130.703 与 8,011.343 秒，下降 33.96%。日常墙钟从旧版 1,241.620 秒增至 1,262.266 秒，因此保留此候选作为对照。逐项记录见本机 `.omc/eval-artifacts/current-plan/t0-daily8-archive-reuse-20261202/acceptance.json`。负责人授权按实测选择日常分层。更新清单时保留历史 489 个实际成员，再纳入两次全量和一次独立日常中均通过、且每次都至少耗时 5 秒的 62 个用例；CI 与完整快测继续执行全部成员。更新后的降幅以同一提交的独立实跑结果验收。

**T0-4 同提交双跑验收通过（2026-12-02）**。冻结提交 `07ca0645`（开发分支对应 `033d15da`）分别运行完整快测与日常快测。完整快测 37,884 项通过、8 项跳过，用例耗时合计 12,296.797 秒。日常快测 37,333 项通过、8 项跳过，用例耗时合计 7,142.325 秒，下降 **41.92%**。命令墙钟从 1,804.276 秒降到 1,144.642 秒，下降 36.56%。两次跳过的是相同的 8 个在线用例，日常排除的精确集合为旧清单 489 项加本次 62 项。按 CI 快速分片配置实际收集的八片并集为 37,892 项，逐项等于父提交的完整快测集合。新旧版本无标记筛选的收集集合也完全一致，均为 38,662 项。JUnit、逐项对账及集合哈希见本机 `.omc/eval-artifacts/current-plan/t0-daily-heavy-refresh-20261202/`。

#### ✅ T1 测试解耦（2026-11-13，源码代理减少目标与关键消费者通过）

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

**首批实施（2026-11-12，T1 未整体完成）**：移除 `api.py` 仅供测试的再导出/转发，测试直接从实际服务模块导入；删除 4 个只验证别名身份的测试，原 HTTP/流式/取消/报告行为断言保留。首轮 247 项通过，10 项失败中 9 项来自并行接入的 Notebook 信任门；另 1 项发现新增上传和重试错误绕过了已有错误工厂，已修复，专项 21 项通过。Notebook 相关失败待修复后复测，不能把首轮当作全绿。

前端先删除 32 条重复源码/语法断言，默认报告字段、确认按钮、图表有无/顺序改验实际输出，图表测试直接导入完整生产模块，并补鼠标悬停读数检查。文件全量 253 项通过；在临时副本分别破坏报告默认值、确认文案、图表显示、最近点读数，4 个变异均被保留的行为断言检出。CSS/HTML 样式约束及其他文件尚未完成分类；没有宣称已达源码断言减少 80% 的目标。

第二批移除 58 条 JS 源码代理，新增 8 项创建重开/预填、composer、错误无障碍状态、恢复过滤与刷新、记忆变更、澄清表单等消费者行为测试；合跑 259 项通过，最终专项 8 项通过。隔离副本的 5 个实质变异（保留旧输入、恢复后遗漏失败过滤、错误 aria 降级、idle 不终止、记忆置信度变更不刷新）全部被检出。U3/U4 的 24 条旧 CSS 锁定也已移除，由两项各自的真实 DOM 与样式验收接替。前一批 Notebook 信任导致的 API 失败已修复，当前 Agent/API/信任门 251 项全部通过。全库仍在按源码与运行输出分开分类，不以删除有价值的视觉/打包契约凑 80%。

第三批把批次文件剩余 52 条 JS 源码代理全部改为真实消费者覆盖，新增 7 项批次删除、模型投影、计数、创建、父任务轮询及错误恢复测试；移除 68 条重复的历史 cachebuster 否定和已被 F12 覆盖的主题实现断言，仍保留正向打包/结构合同。新消费者先发现批次恢复提示的四字段签名与实际六字段签名不一致，修复后最终组合 351 项通过。10 个隔离副本故障注入全部被检出，Ruff/JS/diff 通过。当时 AST 统计规则识别的前端源码代理子集：基线 `c07ba2e6` 为 JS 451 / CSS 1,029 / HTML 782（合计 2,262），第三批后为 305 / 1,007 / 710（合计 2,022）；该规则后来发现漏追容器副作用，修正统计见下。旧 grep 约 1,715 的统计也不能作为统一分母，尚未达到减少 80% 的目标。

第四批（2026-11-13）从筛选表/门、材料选择与报告下载三组移除 219 条 JS 源码代理（166 / 27 / 26），其中 156 条已有或补上消费者行为覆盖，63 条仅锁定实现；原 CSS 50 条、HTML 3 条合同保留。新增 20 个消费者与完整 Chromium 页面用例，验证提交进度/失败恢复、实际筛选门操作、材料推荐与手选优先级、PMML 变更及过期响应、上传补充材料，以及普通/多报告和部署路径下的真实下载；最终组合 82 项通过，24/24 隔离变异均检出，Ruff/diff 通过。测试文件净增 157 行，不宣称删代理能降低行数或耗时。沿用第三批旧统计规则的可比子集为 JS 86 / CSS 1,007 / HTML 710，共 1,803，较同规则基线 2,262 减少 20.29%，不能称完整总量。文件哈希、分类、测试和变异证据索引见 `.omc/eval-artifacts/t1-js-audit/screen_material_report_handoff.json`；受控 API 与 DOM 验证不等于真实后端业务验收。

**统计修正（2026-11-13）**：复查发现旧扫描器没有追踪 `_css_rule` 中 `rules.append(css[...])` 等容器写入传播。补齐同一追踪规则并重算基线后，已识别基线为 JS 451 / CSS 1,503 / HTML 782，共 2,736；当前为 JS 86 / CSS 1,479 / HTML 710，共 2,275，减少 461（16.85%）。219 条本批 JS 删除和测试/变异结果不受影响；后续必须沿用修正后的同规则基线，不能混用分母或把有价值的视觉/打包合同当成无效代理删除。T1 的 80% 整体验收仍未完成。机器明细见 `.omc/eval-artifacts/t1-js-audit/remaining_container_aware_{working,baseline,newly_detected}.json`。

第五批（2026-11-13，`5bdb2c15`）移除 27 条 JS 实现锁定、13 条已确认的 CSS/HTML 纯实现锁定，以及 8 条首页输入源码代理；5 条 Candidate Lab 单向依赖约束保留。新增 5 项真实 Chromium 首页消费者，覆盖 OOT 0.35、负责人显式覆盖/记忆/模板传递、monthly PSI 最终创建请求、同名材料与不支持请求提示。两组合共 104 项通过，12/12 隔离变异检出（包括最终创建弹窗丢失负责人），Ruff/diff 通过。测试净增 48 行；不宣称提速或行数下降。修正后的同规则全量仍为 JS 51 / CSS 1,468 / HTML 708，共 2,227，较 2,736 基线减少 509（18.60%），80% 目标继续未完成。证据：`.omc/eval-artifacts/t1-js-audit/lock_home_handoff.json`、`lock_home_final_container_aware.json`。

**第六批与 T1 验收（2026-11-13）**：逐项分类 `test_frontend_static_v2.py` 的 1,722 条 CSS/HTML 源码代理，527 条迁移到真实浏览器消费者、1,157 条仅锁定选择器/序列化/固定像素写法或重复实现而删除，38 条未充分替代的视觉或打包合同保留。另有 37 条旧扫描器未识别的 token 断言单独登记，不计入降幅。五个混合测试的 Node 调用及真实运行输出断言 AST 保持不变。沿同一修正口径，剩余 JS 50 / CSS 277 / HTML 215，共 **542 / 2,736，减少 80.19%**；其中本批退役 1,684 条，另 1 条 JS 变化来自 F2。

37 项新增实际 DOM/CSS 消费者覆盖创建材料/表单、设置、侧栏、长文本、结果/产物、记忆、宠物、确认弹窗、键盘焦点与重试控件。七类独立页面故障（溢出、标题换行、嵌套滚动、助手卡边框、弹窗越界、确认宿主丢失、下载 hover 对比度下降）均被相同消费者检出。CI 的现有 browser job 已追加该文件；与旧 smoke 合跑 **47 项通过，71.62 秒**，保留 `static_v2` **148 项通过**。旧搜索测试的 `innerText` 换行在冻结 `9e9f0084` 与当前各六场景一致，改验完整 `textContent` 与 head/tail 实际同一行几何，未改布局。打包测试中五项通过，另一个准确检测出并发 F4 新增样式尚未加入预期清单，由 F4 单独同步复验；没有删除该护栏。

逐节点分类、源码与运行 AST、故障负控、截图、CI 同款日志和哈希清单归档于 `.omc/eval-artifacts/current-plan/t1-css-html-migration-20261113/`。本轮使用生产前端与合成 API，达到 T1 的删代理及关键流程行为覆盖目标；不代表真实后端业务、全部设计或远端 CI 验收，也不宣称测试提速。剩余有价值的契约继续保留。

#### ✅ S1-S6 低风险删除与保留项复核（2026-11-13）

**S1 已按复核范围完成（2026-11-12）**：只移除未接入的 `decision_twin/counterfactual.py`（857 行）及其自包含 10 项测试（389 行），能力表同步移除该未接入核心描述。现有 Champion/Challenger/反事实 comparison/replay 路径未删除，133 项现存 Decision Twin 回归及 Ruff/diff 通过。

原清单另外 8 项保留：`sample_data.py` 被 `scripts/ks_baseline.py` 使用；`kernel_probe.py` 是 Windows 安装器的 `-m` 入口；`runtime_archive_online.py` 与 `runtime_archive_strategy.py` 由 formal adapters 动态装载；`runtime_cases.py` 提供独立 CLI 且供 38 个跨域测试使用；`db.py`、`drafts/language.py` 是明确兼容再导出；`data/sampler.py` 尚在约定的兼容周期。不能把静态 import 零入边当作删除依据。原 1.9K 估计不成立。

**S2 已按复核范围完成（2026-11-12）**：移除 8 个文件中 10 个无调用函数及专用 import/export，净减 247 行；不以旧行号误删仍活跃的阶段回调，保留两层明确声明兼容的自动报告入口。全部保留函数的 AST 未变。直接策略/批次/报告回归 161 项通过、1 项暴露 P1 采纳输出 schema 缺口；该缺口经单独补修后 typed adoption 24 项通过。另 31 项 Agent API 回归、Ruff/diff 与入口/manifest/字符串引用核对通过。未删除测试。`compose_batch_report_conclusions` 与 v2 candidate fragments helper 作为新出现的孤立项另记，不自动扩大删除范围。

每个单独提交。S1、S2 删之前再用下面两条命令确认零引用（含字符串引用和 manifest）：

```bash
grep -rn "<模块或函数名>" marvis scripts pyproject.toml --include='*.py' --include='*.json' --include='*.toml'
grep -rn "<模块或函数名>" tests
```

S4（统一 `_canonical_json` / `_sha256`）是这一组里唯一会影响数据的：统一前先写一个对照测试，对每个旧副本和新实现喂同一批样例（含中文、浮点、嵌套、None、NaN），断言输出字节完全一致。`ensure_ascii`、`sort_keys`、`separators`、`allow_nan` 任何一个参数不同的副本单独处理，不要强行合并，否则已有产物的哈希会全部失配。

**S4 及重叠的 S3 序列化 helper 切片（2026-11-13）**：69 个策略模块共用有限 JSON、文本/字节哈希和重复键检查；三种哈希入参及调用方领域校验、异常翻译保持分开。137 份冻结旧函数与 `865d6638` 原源一致，132 个 helper 改为共用实现，所有非 helper AST 未变；69 处 JSON 的四项参数全部相同。2,878 项差分验证字节、返回类型、异常类型/文本/cause 和关键字兼容，包含中文、浮点、嵌套、NaN/Inf、递归及代理码点。76 文件产物回归为 1,638 通过、5 失败；5 个失败均为加权评分卡 `count=5.2` 被旧整数合同拒绝，隔离加载重构前全部模块后同样复现，作为 P1 集成缺口单独修复。Ruff/diff 通过。该提交只证明本序列化切片兼容，不代表 S3 全部 49 组、S1-S6 或最终全量验收完成。审计和 A/B 证据在 `/tmp/marvis-s3s4-delivery.md`、`/tmp/marvis-s3s4-audit.json` 与 `/tmp/marvis-s3s4-baseline-rerun.log`。

上述 S4 原始审计、差分与 A/B 日志已复制归档到 `.omc/eval-artifacts/current-plan/s3s4-20261113/` 并保存 SHA256 清单；5 个前置加权评分卡失败经独立 P1 补修全部转绿，见 P1-3。不能把定向补修结果改写为当时 76 文件全绿。

**S3/S4 剩余共享 helper 复核完成（2026-11-13）**：在 57 个模块中将 44 组、141 个 helper 收敛到 `_shared.py`，保留不同文本/缺失值/整数类型、领域异常和调用方编码器。141 份冻结旧源与 `8e9fe971` AST 一致，57 个模块的非 helper AST 和参数名未变；最终 helper/序列化差分 13,874 项通过，19 文件真实消费者回归 468 项通过（837.99 秒），受影响 Ruff/diff 通过。包含新共享模块后，生产代码净减 128 行。

原“49 组 / 783 行”没有保存逐项清单；本轮独立重建 66 组，相同 AST 中排除 17 个两行函数后得到 49 组，但无法证明这就是原选择规则，重算冗余行数为 736。重建的 49 组中，39 组本轮共享、3 组已由 S4 共享、3 组已委托严格 JSON 解析；1 组 runtime 适配、1 组产物地址规则和 2 组业务计算保留。完整候选和保留理由、差分及消费者日志、60 个自有文件 SHA256 见 `.omc/eval-artifacts/current-plan/s3-final-20261113/`。本项按当前逐项复核范围闭合；M1 的非同构函数与 S6 仍单独待做，不把旧估算当成实测结果。

**S5 复核完成，保留包装（2026-11-13）**：67 个 manifest 工具中找到 46 个短包装候选；41 个注入 strategy runtime，另 5 个承担参数规范化、modeling runtime 或延迟导入。全部目标需要 `(inputs, ctx, runtime)`，当前 subprocess worker 只传 `(inputs, ctx)`。46/46 转发检查验证 runtime/context/output identity；直接替换的 46 项全部失败（43 项缺 runtime，3 项 lazy target 没有导出）。真实 ToolRunner 原诊断入口成功且保持 evidence-only，临时 manifest 改指 `run_diagnose_time_leakage` 后缺 runtime 失败。原“低风险删除 0.4K”前提撤回，保留全部包装，不为减行修改 runner 或 manifest。审计/真实 worker/转发验证及哈希清单：`.omc/eval-artifacts/current-plan/s5-20261113/`。

**S6 按复核范围完成（2026-11-13）**：重建候选后，在 13 个样式文件删除 101 条规则涉及的 111 个无入口选择器分支，净减 557 行；保留 4 个动态生成的 `data-workspace-state-*` 类及 9 条混合函数选择器规则，避免改变仍有效分支的优先级。108 个翻译候选中，仅删除 29 个已用历史生产者删除记录核实的旧界面 key，其他 79 个包含后端、动态组合或证据不足的候选保留。3 个脚本都有 spec、文档或测试入口，全部保留，不沿用原估计作为完成数。

样式打包/界面语言/原生弹窗/工作流错误/平台标签定向 **25 项通过、1 个 opt-in 浏览器用例跳过**；随后当前生产级样式与真实桌面 DOM 的 **37 项浏览器消费者全部通过（56.40 秒）**，含浅深主题、各界面、负控与产物。JS 语法与 diff 检查通过。逐规则/逐 key 来源、保留理由、删除前源码、14 文件哈希及验证证据位于 `.omc/eval-artifacts/current-plan/s6-20261113/`。本项只删除已证明无入口的样式/翻译，不承诺原列出的全部候选都应删除。

#### ✅ M1-M7、H1-H2（M5 双档托管比较与本地整合通过）

按第 5.2 节表里的"前提"逐个确认后再动。两点补充：

- **M5（意图判定收敛）必须等 P0-1b 有基线之后做**，每合并一套机制就重跑基线，三个比率不能变差。
- **H1（投影层复验塌缩）先写设计**：画出每个产物从生成到被消费经过了哪些校验、哪一步是真正的信任边界（建议定为"从磁盘或数据库加载时"），再决定删哪些。没有这张图不要动。

**M1 首批两个语义族完成（2026-11-15）**：13 个原样小写 SHA-256 校验器共用原有谓词，仍显式传入各自正则和领域异常；四个样本／项目文本校验器共用独立的非空、无首尾空白、无 NUL 谓词，保留短路顺序、Unicode 原形和返回对象。原有签名、异常文本／cause、字符串子类副作用不变；不把 NFC 规范化、大小写转换、数值范围或键集合校验混进本批。

冻结差分连同现有 S3 契约 **12,332 passed / 7.58s**，包含八类真实构造产物的 bytes/hash 对照；13 个产物消费者文件 **252 passed / 71.10s**。17 个冻结函数匹配改前源码，711 个非目标函数及其他非目标顶层 AST 未变，仅增加共享 imports。受影响 Ruff/diff 通过，证据 `.omc/eval-artifacts/current-plan/m1-families-ab-20261115/`。生产净减 **4 行**，价值是消除重复实现；当前四类同名函数库存只有 1,109 行，撤回未经证实的 5–8K 预估。其他文本、数值、键集合语义族仍待复核，M1 不标整体完成；这些是本地契约与合成产物验证。

**M1 字段错误装配两族完成（2026-11-16）**：12 个 `_exact_fields` 只将已经排序的 missing/unsupported 列表交给两个固定格式 helper；各自 Mapping/string-key 守卫、set 次数、eq/ne gate、sort/str 顺序及领域 raise 保留。不以一次缓存集合替换多次读取，也不删 M2 已证明必要的输入边界。生产 13 文件净减 **28 行**；550 个非目标函数和其他非目标顶层 AST 完全不变。

K1 新差分／产物对照 **245 passed / 15.00s**，原共享契约和五消费者 **12,420 passed / 183.77s**；K2 新检查 **343 passed / 6.92s**，七消费者 **150 passed / 69.50s**。共 588 个新检查包含自定义 Mapping、比较/格式化/排序副作用、异常属性/cause、11 条真实本地合成产物构造或落盘路径及一条 provenance 对照；相同输入的返回、完整 bytes/hash/登记均一致。Ruff/diff 通过，原 A+B/S3 冻结夹具保留。证据 `.omc/eval-artifacts/current-plan/m1-field-messages-20261116/`。数值和文本候选继续按独立契约处理，M1 尚未整体完成；本地合成检查不等于历史业务验收。

**M1 数值／文本语义族完成（2026-11-16）**：29 个局部适配器接入现有语义族，25 个生产文件净增 **38 行**（141 增／103 删）。strict-int 与 Integral、原对象返回与转换后 int、NUL 接受规则、`string`／`text` 异常分别保持，不以同名合并不同合同。初版共享 helper 加 `error=` 会改变 S3 直接别名签名，负控已复现；最终保留原双参入口，由同族私有 core 接领域异常工厂，未修改旧冻结夹具。

最终 **1,989** 新契约／合成产物检查、**2,992** 定向 S3 检查（34 个实际受影响别名）和 **601** 消费者通过，分别报告不混合计数。29 个适配器展开后的谓词、短路、转换/strip 次数和返回 AST 保持；1,239 个非目标函数不变，H1 四个并行函数单独核对保持。25 条真实本地合成产物路径完整 bytes/hash 一致，覆盖生成、加载、登记与重放；缺失 decoder 覆盖曾被检测并补齐，不把未触发 helper 的产物测试计入证据。Ruff/diff 通过，27 文件最终哈希和独立补丁核对通过。

M1 按“先确认同合同再归并”闭合：六个 canonical/允许 NUL、四个 stripped/允许 NUL/`string` 错误、两个允许原文空白、单独 NUL 诊断、NFC/身份控制字符及有业务上界的 helper 保留各自边界；四个 Real→float 候选也不为小规模重复再引入新接口。没有声称所有同名函数消失或达到原 5–8K 估计。原 A/B、字段族的减行与本批增行分别记录，收益是共享已证明相同的实现与保留兼容。详细逐项保留理由、冻结源码、失败与最终日志见 `.omc/eval-artifacts/current-plan/m1-numeric-text-20261116/DELIVERY.md`；不代表历史业务验收、CI 或发布。

**M2 前提复核完成，保留校验（2026-11-13）**：重建 28 个 `_validate_inputs`（strategy 26、modeling 2）。12 个在持久化来源重放、producer-run 认证、Agent presenter、报告 HTTP 服务或工具内部派生请求中使用，未经过对应 ToolRunner 的输入 schema；其余 16 个仍有直接 Python 工具/测试入口。33 个工具／分支的合成基线均被 manifest 与本地校验接受，1,451 个纯输入变体证明 None 规范化、Python int 与 JSON Schema integer、自动续树额外九个字段等语义差异；32/33 顶层键集合相同不能证明所有入口已受保护。

本轮 **0 项可直接删除**，撤回原 0.5–0.8K 减行估计，保留全部现有边界。16 个“需先适配”只是未来证明义务，不为减行新增运行时分发重构，也不把直接 validator 接受误报为完整工具接受。逐项调用证据、源函数哈希、分类和语义探针位于 `.omc/eval-artifacts/current-plan/m2-20261113/`；未执行工具副作用或修改产品代码，diff 检查通过。此项按前提复核闭合，不声称执行了原删除方案。

**M3 完成（2026-11-15）**：新剪枝统一生成 v2，支持原始树、旧 v1 和 v2 父链；生产 v1 writer 删除，旧 v1 校验／序列化和 28 个读取辅助函数 AST 不变。新增剪枝落盘前按原认证开发样本核对全部可见节点指标、分裂诊断、frontier 路由与守恒；只验证原样证据，不重写指标。原有 v2 父链同输入输出及产物逐字节一致，四份冻结旧产物 bytes/hash/登记不变，读取时不调用 writer 或原样本重放。

169 个不同相关用例分批通过；初轮 51 过／1 个旧 schema 预期失败，消费者轮 78 过／17 个旧夹具或协议预期失败，保留旧 v1 reader 夹具并修正仅新写入的预期后定向重跑通过，未把初轮记成全绿。四次真实 ToolRunner 调用通过，CandidateLab API 返回并展示全部七个新旧修订；浏览器载体使用该真实 API 快照与生产 renderer，八张树卡（含原始树）的节点和可用操作逐项一致。13 个受影响 Python 文件 Ruff 与 diff 通过，证据 `.omc/eval-artifacts/current-plan/m3-20261113/RESULT.md`。

明确版本边界：新 v2 投影只含可见节点（示例 7→5），历史 v1 仍含标记隐藏的旧拓扑；可见集合、frontier 与指标一致，不声称 v1 和新 v2 整份 payload 相同。验证不代表真实业务剪枝上线或完整生产流程。

**M4 前提复核完成，保留兼容链（2026-11-15）**：native 支持更多样本定义，不能无条件替代旧 Workflow／Tool、产物身份和执行语义。20 份冻结源码／测试及副本哈希未变，46 项现有兼容用例通过（18.63 秒）。同一实际合成数据源的六个 membership mask 和内容摘要相同，但 sample/bundle hash、登记 ID、kind/origin、legacy_mapping/source_binding 及执行引用不同，专用 loader 相互拒绝；通用 current/historical dispatcher 保留双路认证。

实际反例还包括：同一 tradeoff 请求未给方向时，旧 V1 锚点要求确认，native 使用冻结 higher_is_riskier 后成功；旧开发锚点为两人时，加入排除一人的请求在旧链拒绝，在 native 新请求接受为一人。workspace revision 前移后两条 current loader 均拒绝，historical 均还原原 bundle。不能借迁移静默放宽旧约束或改写历史证据。

静态库存为 296 imports、406 可解析调用、54 字面量入口；45 是可解析导入调用的外部 Python 文件，三类合并为 59 个，符号注册、动态加载和 JSON manifest 另核对，未枚举用户安装 Workflow。当前 Agent 消费支持 native；退役阻塞来自兼容语义而非普遍缺少 native 支持。native 仍调用旧命名模块的 42 个共享 helper 共 135 次，不能整模块删除。撤回 1–3K 减行估计，按前提复核闭合；未改产品／测试，diff 通过。完整矩阵、反例与来源哈希见 `.omc/eval-artifacts/current-plan/m4-20261115/SUMMARY.md`，不宣称 native 替换已实现。

**M7 领域模块迁移第一批（2026-11-16，继续开发中）**：在已删除 16 个薄转发的基础上，五个模块接管执行环境配置、结构化结果表格、吉祥物状态／拖动、侧栏折叠与任务状态解释；各自拥有可变状态，通过命名 live input 与跨域回调连接，未引入测试专用生产 fallback。app 本批移出约 1,400 行，尚未成为纯 composition/bootstrap，不将搬迁视为整体完成。

分阶段冻结源码与依赖：表格 72 组新旧输出逐字节一致；最新状态模块 42 个搬迁函数和 467 个保留函数 AST 经验证，只有 7 个明确的依赖替换／冗余 guard 删除。实际模块 fixture 替换对应源码切片。Stage04 的 105 个其他消费者与 26 个 static_v2 case 通过，5 个真实 Chromium 运行／失败计划／侧栏明暗场景通过；前阶段测试另见归档，不相加夸大覆盖。测试暴露的漏 import 已修复，直接 app no-undef、模块 ESLint、JS 语法、typecheck、受影响 Ruff/diff 通过。

HTML 门禁 144 文件／3,673 条目／2,092 审阅记录，零 pending/错误；67 个精确 expression/owner 记录按调用来源复核，其余 2,025 保留。factory 解构使保守依赖扩张，新增既有依赖均与之前审阅快照逐字节相同。证据见 `.omc/eval-artifacts/current-plan/m7-domain-modules-20261116/`。M7 与 F9 的其余 guard 消除继续开发；未运行远端 CI、未作生产或业务验收。

**M7 任务列表模块迁移第二批（2026-11-23）**：任务标签、列表偏好与数据投影、按键复用 DOM 渲染分别由三个真实模块持有；app 从 9,415 行降至 8,918 行。28 个搬迁函数、437 个保留函数 AST 与冻结旧实现一致，两个偏好调用改为显式模型访问；240 组投影逐字节一致，5 个旧偏好恢复案例一致。66 项消费者、147 项 static_v2、3 项实际桌面 Chromium 场景通过。初轮 3 处测试夹具未同步既有 CSP nonce／语言与品牌就绪状态的问题已修复，原失败日志保留。ESLint、app no-undef、typecheck、语法、受影响 Ruff/diff 与 HTML 门禁通过；67 个精确表达式审阅记录随调用位置重新核对。证据与源码哈希：`.omc/eval-artifacts/current-plan/m7-stage05-20261123/`。本批未使 app 达到纯组装入口，M7/F9 继续开发；未运行远端 CI 或生产验收。

**M7 动作反馈模块迁移第三批（2026-11-23）**：动作反馈的渲染签名、临时状态覆盖及头像状态改由 `action-feedback` 模块持有，四个命名输入衔接原调用；app 从 8,918 行降至 8,695 行。11 个搬迁函数、426 个其余函数 AST 与冻结旧实现一致，仅两个原函数替换为显式状态访问；新模块启用 `@ts-check`。242 项消费者与 4 项真实桌面 Chromium 检查通过；迁移中旧夹具缺任务 ID／既有依赖的问题已修复并保留失败日志。HTML 门禁 148 文件／3,674 条目／2,092 审阅零待审或错误，63 个精确记录复核、2,029 保留。ESLint、typecheck、app no-undef、语法、受影响 Ruff/diff 通过。证据：`.omc/eval-artifacts/current-plan/m7-stage06-20261123/`。输入框等剩余状态／编排继续迁移，M7/F9 尚未整体完成。

**M7 输入框偏好迁移第四批（2026-11-23）**：两个模块分别持有模型／推理强度／执行模式偏好及其渲染、首页同步、确认和事件绑定；app 从 8,695 行降至 8,295 行。28 个搬迁函数、7 个事件节点按记录的所有权替换核对 AST，399 个保留函数不变，批次函数仅改为显式偏好赋值。187 项消费者、4 项真实桌面 Chromium 检查通过；测试夹具的初轮失败及修复保留。另含诊断计划概览结构化表格显示修复，独立 Chromium 1 项通过，不据此宣称诊断执行链路已完成。

HTML 门禁 150 文件／3,674 条目／2,092 审阅零待审或错误；127 条精确记录重绑、1,965 条保留，4 个合同复核、44 个合同引用同步。ESLint、app no-undef、typecheck、语法、受影响 Ruff/diff 通过，11 份交付源码哈希核实。证据：`.omc/eval-artifacts/current-plan/m7-stage07-20261123/`。M7/F9 仍继续开发，未进行远端 CI 或生产验收。

**M7 大模型设置迁移第五批（2026-11-23）**：设置列表、加载状态、编辑位置及七个事件由真实 `llm-settings` 模块持有，app 从 8,296 行降至 8,018 行。16 个搬迁函数、380 个其余函数、752 个保留顶层节点经 AST 对照，另四个函数仅改为显式设置 getter；保存前捕获任务、空密钥保留和失败回滚合同保持。212 项消费者通过；六个桌面 Chromium 场景通过，其中设置场景修正旧夹具对隐藏按钮及 CSP 不允许的字符串等待后单独复验，初轮失败记录保留。

HTML 门禁 152 文件／3,686 条目／2,101 审阅零待审或错误；62 条精确记录重审、2,039 条保留。ESLint、app no-undef、typecheck、语法、受影响 Ruff/diff 通过，九份交付源码哈希核实。证据：`.omc/eval-artifacts/current-plan/m7-stage08-20261123/`。M7/F9 仍继续开发；本批是本地等价迁移，未运行远端 CI 或生产验收。

**M7 工作台滚动与确认控件（2026-12-01，本地提交 `bbf3375c`、`9654764d`）**。结果区模块接管滚动位置恢复、跟随新消息及折叠事件。对话控件在点击时捕获当前任务，统一登记事件并移除 30 个单纯转发的函数，其中 9 个已无调用。滚动回归首轮 190 项通过，两份旧浏览器夹具修正后单独复跑通过，真实明暗主题及工作台检查 3 项通过。对话控件相关 145 项检查、13 项桌面 Chromium 用例通过。两次改动各自核查 HTML 审阅清单，最终 168 个文件、3,775 项插值均已分类，无待审或失效记录。详见 `.omc/eval-artifacts/current-plan/m7-scroll-20261201/` 与 `m7-gates-20261201/`。剩余入口业务逻辑继续分批迁移。

**M7 设置对话框迁移（2026-12-01）**。设置模块接管导航、搜索、刷新、记忆策略、扩展面板的挂载及对话框事件，工作台入口由 7,611 行降至 7,227 行。入口烟测沿实际 ES module 依赖图核验文件是否可访问。桌面明暗两种主题均通过模型编辑、搜索、插件列表，以及 Workflow 模板和能力档位刷新验证；后两项点击后均核对实际 HTTP 响应与完成状态。相关消费者 175 项通过；设置和输入框浏览器用例 6 项通过，扩展刷新加强后的两项另行通过。类型检查、受影响 ESLint/Ruff、入口未定义名称检查、6,197 项文案清单与 HTML 门禁通过；169 文件、3,775 项插值，零待审、诊断及失效记录。证据位于 `.omc/eval-artifacts/current-plan/m7-settings-20261201/`。同期策略首页浏览器检查发现已有表单使初始 DOM 达到 5,149／5,144 个节点，F8 的 5,000 节点上限需要复验。

**M7 工作流检查面板（2026-12-02，本地提交 `32c56e2f`）**。13 类面板统一登记可见性、任务选择与计划回调，工作台入口由 7,227 行降至 6,959 行。98 个冻结场景核对顺序、接收方和回调参数。前端广查首轮 1,038 项通过，两处沿用旧入口的测试夹具修正后分别通过。16 个桌面场景首轮 15 项通过，手动贷后预警在页面启动时超时，单独复跑通过。提交版本与现场版本的 HTML 门禁均无待审项。证据在 `.omc/eval-artifacts/current-plan/m7-inspectors-20261201/`。

**M7 打分与一致性面板（2026-12-02，`62bf62e6`）**。PMML 打分、Notebook 分数比较及其任务缓存迁入同一模块，入口从 6,959 行降至 6,722 行。与冻结实现比较的 252 个渲染、缓存和任务切换检查一致，189 项消费者检查和 5 项桌面 Chromium 用例通过。提交版及现场工作树均通过 3,778 项 HTML 插值检查。记录见 `.omc/eval-artifacts/current-plan/m7-scoring-20261202/`。

**M7 报告编辑、验证字段、批次审查与删除（2026-12-02）**。报告文案编辑和焦点保持迁入对话工作区模块（`8ad54fdd`），173 项消费者及 7 项桌面 Chromium 用例通过。字段合同渲染、批次自动审查及任务删除随后迁入各自模块（`52a85469`），入口从 6,436 行降至 5,941 行。249 项消费者、最终 4 项导航和 2 项批次 Chromium 回归通过。删除专项还验证了从侧栏预览删除范围、取消、再确认以及清除选中任务后的 URL。插值门禁在提交版覆盖 175 个文件、3,778 项表达式。证据在 `.omc/eval-artifacts/current-plan/m7-editor-20261202/`、`m7-validation-composition-20261202/` 和 `m7-task-deletion-20261202/`。

**M7 工作台入口迁移（2026-12-02，至 `20ada30f`）**。入口从 5,941 行减至 4,160 行。以下结果均来自本机冻结代码或桌面 Chromium。

| 本地提交 | 已迁移的工作流 | 集成验证 |
|---|---|---|
| `d2e78ec4` | 输入合同提交与复核、效果指标预览、Agent 打字机 | 320 个指标状态与旧实现一致，256 项消费者和 5 项浏览器检查通过 |
| `7f06b4ca` | 材料扫描与 Notebook 步骤、键盘／点击步骤导航、记忆与草稿控件 | 324 个渲染状态一致，210 项消费者首轮通过，3 个旧夹具修复后复验通过，11 项浏览器检查通过 |
| `13ea0828` | 首页及高级设置创建任务、首条指令、增量消息与轮询、单模型及批次报告确认、消息正文格式 | 474 个格式／渲染观察点一致，350 项消费者通过、6 项跳过，11 项浏览器检查通过。首页创建另有 432 个冻结场景，覆盖创建失败、材料取消和任务切换 |
| `20ada30f` | 对话附件与报告下载、消息卡片、手动验证与报告操作 | 112 份冻结输出逐字节一致，261 项消费者和 15 项浏览器检查通过。提交版本及现场版本均检查了 190 个前端文件、3,778 项 HTML 插值，待审、诊断和失效记录均为零 |

证据位于 `.omc/eval-artifacts/current-plan/` 下的 `m7-metrics-actions-20261202`、`m7-scan-stepper-20261202`、`m7-message-format-20261202` 和 `m7-conversation-render-20261202`。入口仍含工作流渲染、执行和任务切换逻辑，M7 保持进行中。

**M7 任务切换、步骤栏和轮询（2026-12-02，至 `6f1ea38f`）**。入口由 4,160 行降至 2,690 行。任务切换后，轮询和异步操作按任务及选中子模型校验响应归属。步骤栏仅在内容或状态变化时重绘，运行图标的动画相位不会单独触发节点替换。

| 本地提交 | 改动 | 本地验证 |
|---|---|---|
| `50939a24` | 验证步骤状态与动画、Agent 执行和延迟响应 | 250 项消费者检查、12 项桌面 Chromium 检查通过 |
| `016dc986` | 任务导航、未保存修改、浏览器历史记录和对话输入事件 | 405 个冻结场景的事件顺序与会话状态一致。集成检查 215 项通过、6 项跳过，另有 10 项桌面 Chromium 检查通过 |
| `6f1ea38f` | 时间线快照、父子任务切换与进度轮询 | 集成检查首轮 251 项通过，5 项旧夹具失败。修正后对应文件 10 项全部通过。另有 13 项桌面 Chromium 检查通过，提交及现场版本均通过 200 个文件、3,778 项 HTML 插值检查 |

日志分别位于 `.omc/eval-artifacts/current-plan/` 下的 `m7-rail-execution-20261202`、`m7-composer-nav-20261202` 和 `m7-timeline-progress-20261202`。会话渲染、操作反馈及若干启动绑定仍在迁移。

**M7 会话、手动操作与任务导航（2026-12-02）**。从 `6f1ea38f` 的 2,690 行到 `26d8f042` 的 981 行，工作台入口依次移出了会话 DOM 更新、手动验证、任务状态与显示设置，以及跨任务导航和工作流面板。切换任务后，迟到的响应要同时满足当前任务、视图和计划版本的条件才能更新界面。

| 本地提交 | 直接验证 |
|---|---|
| `73c1d7d6` | 336 个冻结会话结构签名一致。247 项消费者和 19 项桌面 Chromium 检查通过。 |
| `d46c3017` | 1,080 个手动门状态对照一致。274 项消费者通过，另一个测试对旧入口取源码片段失败，改用实际模块后通过。16 项桌面 Chromium 检查通过。 |
| `05ddac11` | 242 项消费者及 17 项桌面 Chromium 检查通过，覆盖空对话、批次操作与显示设置。 |
| `26d8f042` | 261 项消费者及 54 项桌面 Chromium 检查通过。业务合同保存后另验 32 项消费者、4 项桌面场景及任务切换后的延迟响应。HTML 门禁覆盖 217 个文件、3,778 项表达式。 |

`200a5054` 将隐藏页面等待统一到轮询模块，由任务快照模块负责发起目录打开请求。79 项消费者、4 项桌面检查通过。记录分别见本机 `.omc/eval-artifacts/current-plan/` 下的 `m7-manual-shell-20261202`、`m7-conversation-controls-20261202`、`m7-integration-workspaces-20261202`、`m7-final-adapters-20261202`。各组可有相同用例。

**M7 工作台入口本地验收完成（2026-12-02，`a82c2932`）**。首页任务启动模块负责提交与错误提示，侧栏的预览和无障碍名称共用负责人标签。原审计统计的其实是入口与其他文件之间的 55 个同名函数，其中 41 个直调导入函数、6 个直调控制器、8 个含有多步操作。按原统计方法在 `c07ba2e6` 重建名单，53 个顶层与 2 个嵌套声明均已移出入口。最终 `app.js` 963 行，唯一具名顶层函数将提前注册的消费者接到随后创建的会话视图。55 个函数的原位置、用途与现有归属见本机 `.omc/eval-artifacts/current-plan/m7-forwarder-audit-20261202/functions-a82c2932.md`。

冻结版本 `26d8f042` 收集前端消费者 1,744 项。首轮 1,493 通过、3 个依赖旧源码位置的断言失败、248 个可选浏览器用例跳过。测试修复 `a9f1a3e9` 改验控制器的强制重绘、结构化卡片流更新和只读确认门，所属文件 17/17 通过。CI 清单的 40 个 Chromium 文件单独启用后 166/166 通过，其中包含前述跳过用例中的 164 项。收集与执行逐项对账见 `.omc/eval-artifacts/current-plan/m7-final-front-26d8f042/reconciled.json`。

最终产品提交另有 76 项受影响的集成检查通过，正式静态门禁通过。原生双标签页的首次 60 秒检查中，浏览器在约 26 秒后产生了提前可见事件，该次未满足隐藏时长；100 毫秒场景通过。用最终产品单独复跑 60 秒场景，实测页面持续隐藏 60.015 秒，期间 API 请求为 0，回到页面后 0.040 秒恢复轮询。实际源码载入哈希一致。日志见 `.omc/eval-artifacts/current-plan/m7-launch-integration-20261202/`。远端 CI 使用独立分支，另记其实际结果。

**M7 补充桌面回归（2026-12-02）**。首轮 CI 的 166 项浏览器测试中，深色检查器用例在语言刷新后收到了夹具未约束的其他可用动作。固定测试任务的可用操作后，实际 Chromium 验证单一动作直达、多动作展开，以及操作归零时的焦点恢复。另在产品版本 `a82c2932` 上实跑 CI 清单外的 80 项无头浏览器检查，首轮 71 项通过，9 项修正测试夹具后逐项通过，覆盖 CSP 下的主题首帧、延迟加载的能力控件、双语记忆来源和键盘调整侧栏。逐项记录见本机 `.omc/eval-artifacts/current-plan/m7-extra-browser-a82c2932/reconciled.json`。

**M5 真实入口评测护栏与隔离候选（2026-11-16，未切换路由）**：新增 54 条合成用例（11 actionable／43 non-actionable），通过实际 legacy validation HTTP、PlanDriver.resume、`/plans`、受限 SubAgentDispatcher 和 strategy HTTP→dispatch→compiler→项目上下文模板，观测真实计划持久化、确认、来源消息绑定及执行尝试；执行器在业务工具运行前截断。停止操作必须观察同一 active job 的取消标志，空回调负控不能过关。策略当前仅覆盖项目上下文，未覆盖其余候选／参数门，不替代原 204 条评测。

严格比较器要求报告 schema、模型身份、语料哈希、用例顺序／分组／分母完整一致，基础设施和 harness 错误为零；停滞、误路由、误触发三个计数不得增加，同时限制分组误路由／误触发。现有 v6 和上一接受候选分别作为比较输入。最终 40 项入口／比较器检查和 1 项审阅期间来源变化消费者通过（22.64 秒），集合与之前 36／17 项重叠，不相加。六个 live 文件与冻结最终哈希一致，Ruff/diff 通过。

两档托管模型的首次 54 用例尝试均有 **19 个连接错误、0 个 harness 错误**，报告全部保留，不能作有效基线。DNS 可解析但 TLS 握手失败，未修改凭据、代理或模型设置。中性合同／parse-repair／独立 pass／无内容诊断抽取已在独立候选验证：适配器 790→284 行，原函数 AST 与 8 份有效 prompt 哈希保持；385 项初轮及 346 项最终定向检查通过（互有重叠）。候选补丁尚未应用。恢复可用 preimage 基线并通过两档 204＋8 风险边界＋54 实际入口的严格门禁后才切换；其余机制收敛仍待开发。完整来源、失败尝试、逐例 journal、候选补丁和边界说明见 `.omc/eval-artifacts/current-plan/m5-intent-kernel-20261116/DELIVERY.md`。**M5 未完成，不以本地差分代替托管评测或生产验收。**

**M5 六套意图机制隔离候选（2026-12-02）**。候选 `ddbf5d61` 已覆盖通用双遍意图、验证／确认门、工作流选择及策略请求的实际调用方；具体工作流仍绑定已登记的身份与参数。修正提示词版本后的冻结快照 364 项通过，上一候选 329 项入口检查通过；两个集合有重叠。12 月 2 日的无凭据连通测试再次在 TLS 握手阶段失败（curl 35，HTTP 000），没有取得新托管模型报告。主工作树保留既有路由，切换仍须两档模型在相同语料上满足停滞率、误路由率和误动作率门槛。详见 `.omc/eval-artifacts/current-plan/m5-current-20261201/DELIVERY.md`。

**P0-1c 与 M5 联合候选（2026-12-02）**。隔离分支 `codex/risk-switch-m5-integration` 的 `af41f0d7` 在公共路由器完成两遍复核后，由风险分析入口核对改选证据。整合了当前评测调用清单。路由、真实本地 HTTP、双遍协议、出站清单和策略回归共 516 项通过。使用固定模拟回复，204 条基线、8 条风险边界与 10 条现入口语料逐项与旧实现一致。记录见本机 `.omc/eval-artifacts/current-plan/m5-risk-switch-integration-20261202/`。开发分支继续使用已验路由，两档模型的实际停滞率、误路由率和误动作率仍待托管复测。

**P0-1c／M5 托管连接恢复与首轮对照（2026-12-02）**。使用工作区原有的 Pro 和 Flash 配置。最初候选 `af41f0d7` 在两档上均误拦了“换一下，直接做终值不良吧”。修订版 `6b7958b3` 在两档的 8 条边界上均正确改选 2 条、保持 6 条。54 条实际入口语料以干净的 `a760c738` 为同期对照。11 条应动作请求中，两档均维持 1 条停滞、零误路由。43 条应保持请求中，Pro 误动作由 20 降为 1，Flash 由 19 降为 0。该套件只记录计划与执行器入口，业务工具在边界处截断。

204 条完整路由语料中，Flash 停滞 4/144、误路由 0/144、误动作 0/60，通过严格对照。Pro 分别为 6/144、1/144、1/60。它把候选 cutoff 比较错认成对已有数据的问数，也把合表发现阶段的纯致谢认作继续已有步骤。两处分组回归触发门禁，`6b7958b3` 保留为未通过的联合候选。上述报告的基础设施及评测器错误均为零。逐例记录见本机 `.omc/eval-artifacts/current-plan/m5-hosted-20261202-recovered/`。

**P0-1c／M5 双档托管结果与整合回归（2026-12-02）**。后续候选 `3fa10a85` 的 204 条比较中 Pro 达标，Flash 有 6/144 条应动作请求停滞，超出 v6 的 5 条。明确双评分数矩阵与换入换出策略的任务说明后，冻结 `d6ad48a2` 通过两档完整比较。204 条中，Pro 停滞 5/144、误路由 0/144、误动作 1/60，Flash 分别为 3/144、0/144、0/60。Pro 的一条误动作在旧版与 v6 均出现，两档均满足原有比较门槛。8 条改选边界两档均正确改选 2 条、保持 6 条。54 条实际入口两档均对 11 条应动作和 43 条应保持请求做出预期响应。六份正式报告均无基础设施及评测器错误。

较早候选 `3fa10a85` 本机全量快测共 38,291 项，38,198 通过、79 失败、6 条初始化错误、8 跳过。问题集中在旧路由对照、策略协议及归档测试夹具，以及报告先问原因再明确要求重写的路径。已为这些路径修补产品与对照测试，正在单独验证整合候选。

**P0-1c／M5 开发验收完成（2026-12-02）**。冻结 `987ce133` 的 38,295 个选中用例与八组最终 JUnit 逐项匹配，38,287 通过、8 个在线用例按配置跳过，耗时 28 分 58.982 秒。9 条受影响的验证 HTTP 入口在 Pro 与 Flash 上均正确动作 4 条、保持 5 条，逐例与 `d6ad48a2` 一致。

另以已有草稿的合成任务，通过真实本机 HTTP 和 SQLite 检查重写作业。初测两档均误拦了先问旧稿情况、再明确要求重写的请求。`deea778c` 为报告草稿阶段补充了准确的操作说明。同一组 4 条指令在两档均通过，明确重写各创建 1 个作业，纯提问、暂缓及附条件的 6 次请求均保留原稿。业务生成在回调处截断。20 组已登记授权用途和阶段组合对照中，仅报告重新起草的操作说明发生变化。改动后 72 项定向测试通过，另有 3 项针对双遍实际入参的 HTTP 断言通过。独立副本上，合入既有本地分派改动后的 118 项兼容测试通过。

本地开发分支已整合 `b8251a86`，与报告专项 `deea778c` 的产品代码相同。204／8／54 的完整双档结果归属 `d6ad48a2`，全量快测归属 `987ce133`。原始报告、对照哈希与逐例结果见本机 `.omc/eval-artifacts/current-plan/m5-hosted-20261202-recovered/`。本次记录覆盖托管模型合成语料与本地软件验收，真实机构业务效果需相应样本验证。

**H1 ImpactCube 报告投影首片完成（2026-11-15）**：先完成信任边界设计 `docs/superpowers/specs/2026-11-13-authenticated-projection-boundaries.md`。一次报告读取内由原 loader 认证并保有不可变快照，只有同一会话登记的 receipt 可跳过相同 cube 的重复域校验；公开 Binding 入口仍完整复核。跨来源关系、当前版本、两次锁内来源复核、输出检查和回滚保持。会话在渲染／发布前关闭，不做跨请求缓存。

冻结差分覆盖 native、legacy、无 cube 的报告，投影 JSON、四份发布产物哈希、异常及 cause 一致；原有 182 个顶层函数中 178 个 AST 不变，四个改动只接入捕获／投影路径，原检查顺序有 AST 对照。首轮完整发布／绑定 61 项、修前 session 9 项通过。独立复核发现前置 deepcopy 会让深层合法 JSON 提前触发 RecursionError，已改成不增加递归边界的容器复制；修后 session 与绑定 **16 项通过**，三类既有字段组合与冻结旧 loader 的错误链一致。各集合有重叠，不累加为全量结果。Ruff/diff 通过，证据与最终五文件哈希在 `.omc/eval-artifacts/current-plan/h1-impact-cube-20261113/`。

确定性收益为加载＋投影的完整 cube 校验 **9→7**，源读取仍 2 次、读取字节不变。修前窄阶段内存采样显示临时快照增加约 0.863MB／0.379MB；耗时两类案例方向相反，**不声称端到端提速或内存下降**。Candidate Lab 与其他来源族尚未重构，H1 整体仍未完成。独立复核续跑被自动审核拦截，原探针未继续；已取得的问题由作者针对性修复，根代理复核现有证据。

**H1 项目上下文报告投影完成（2026-11-16）**：在同一请求内由原 current loader 捕获 SQLite 私有记录、验证过的原始字节及全部 live refs，再登记深度不可变项目上下文快照。公开 Binding 入口仍完整校验；快路径只接受同一会话真实登记的 receipt，不接受直接构造、复制／序列化、其他会话或已关闭会话。报告 exact planned revision 比对、样本／池组合检查、两次发布锁内复核、输出检查和回滚均保留。现有 cube receipt 路径继续兼容，无 cube 的旧 PoolImpact 报告也使用项目上下文快路径。

冻结旧加载器的合法返回与 bytes/hash/kind/origin/provenance/symlink 错误类型、文本及 cause 相同；原 28 处调用和 4 个 raise 在捕获 helper 中保留。四个生产文件的 257 个非目标顶层定义 AST 不变。新 session 契约与原上下文／报告消费者合计 **59 passed / 116.93s**；native、legacy、PoolImpact 投影 JSON 保持一致，返回值／旧 Binding 变异不能影响内部快照，渲染后及产物登记后篡改上下文都拒绝并回滚。初轮 9 过／3 失败是新增测试预期了错误异常类，保留生产原领域异常后修正测试；未改旧入口异常合同。Ruff/diff 通过。

最小合成项目上下文“加载＋一次投影”深校验 **6→4**、canonical serializer **3→2**，读取仍 **1 次／7,821 bytes**。本机五次暖运行中位数 12.71→10.53ms，单次 tracemalloc 峰值 1,084,246→1,085,493 bytes；只是该合成窄阶段观测，未宣称端到端加速或内存下降。冻结原文件／函数、计数脚本、测试日志和最终源码位于 `.omc/eval-artifacts/current-plan/h1-project-context-20261116/`。样本、池、其他报告来源及 Candidate Lab 仍按各自认证／组合边界推进，H1 未整体闭合。

**H1 报告与候选实验室的复验收敛完成（本地软件，2026-12-01）**。在 ImpactCube 和项目上下文两项基础上，候选实验室同一请求的相同已读取来源复用原字节，重复计算文件哈希从 7 次降至 4 次；原生加权评分卡的分带深校验从 9 次降至 8 次，截点从 4 次降至 3 次。两份夹具的投影、键顺序及工作台状态戳与冻结实现一致，183 项相关回归通过。提交 `765d002a`。

报告侧逐项处置 12 类来源。带候选稳定性的合成报告中，样本深校验 4→1 次，池深校验 9→1 次，池编译 3→1 次。15 次投影或预检对照一致，实际报告 Tool 发布的 JSON、Markdown、XLSX、DOCX 均逐字节一致。来源与规则搜索 98 项、报告工具与发布 79 项、池和编译 80 项、最终发布及锁内检查 4 项分别通过，集合有重叠。独立装入的父池、样本、训练、向量仍核验各自内容和配对；当前登记、发布锁内的两次来源检查及失败回滚继续生效。提交 `0ac21b03`。逐来源说明见[投影边界设计](../superpowers/specs/2026-11-13-authenticated-projection-boundaries.md)，原始测量及日志见 `.omc/eval-artifacts/current-plan/h1-candidate-lab-20261201/`、`h1-report-families-20261201/`。耗时、内存和哈希次数限于该本机夹具。

**H2 声明生成完成（2026-11-16）**：当前库存实际为 74 个模块中的 **191 个 schema 字符串赋值＋2 个别名**，以及 67 工具的 134 份输入／输出 schema。`contracts/versions.json` 单一维护 182 个不同 schema ID 和既有 Python 名称映射；开发时只生成指定赋值的字符串表达式，保持原 import 图、别名及领域函数。17 个有明确共享语义的 fragment 与 `manifest.source.json` 管理手写差异，展开为运行时原本读取的独立 `manifest.json`，无新增 runtime registry。普通 JSON Schema `$ref` 及封闭键／nullable／required／顺序／界限原样保留，不做 overlay 或默认字段填充。

首次生成全部 74 个 Python 源文件逐字节不变；manifest 仅规范排版，**整份解析 JSON、全部 134 schema、工具策略与副作用元数据均相同**。实际 builtin 存储比较和 ToolRunner manifest receipt hash 不变。生成器拒绝重复 JSON key、非有限值、未知／循环引用、新增未登记版本、别名来源漂移及无效运行时 schema；`scripts/check` 默认执行 `--check`，明确 `--skip-contracts` 可用于隔离的工具测试。源码被手改、生成物缺失或未同步时会失败；应用启动和公开安装包不执行生成器。

契约／manifest 消费者 **69 passed / 4.93s**；接入默认门禁后，生成器及 affected/parallel/bandit/cache/heavy 等脚本消费者 **113 passed / 27.10s**（两集合重叠，不累加）。后者六个 SyntaxWarning 来自原有两个前端测试的转义字符串，不是本次失败。实际本地 gate、受影响 Ruff、shell syntax、diff 通过。测试覆盖全部现有 Python 常量实际导入、真实 plugin loader、schema 拒绝、独立输出树、UTF-8 定向更新、CLI 可重建／幂等及 shell 失败传播。

manifest 手工作者源 **17,368→11,950 行**；另有 496 行统一版本目录，生成的 runtime manifest 为 12,668 行。仓库同时保留来源和生成物，**不声称总仓库行数减少**。本项不改变领域计算或历史产物，也不把 producer version 和其他版本字面量混为 schema。设计与维护规则见 `docs/superpowers/specs/2026-11-16-strategy-contract-generation.md` 和 `marvis/packs/strategy/contracts/README.md`；冻结原 manifest／74 源文件、前后合同／receipt 对照、命令日志及最终源码见 `.omc/eval-artifacts/current-plan/h2-contract-generation-20261116/`。

**M6 VTG 切片完成（2026-11-13）**：`calculate_vtg_terminal` 从 812 行、McCabe 65 拆为 8 行兼容入口与显式输入、前期/当期、终值、组合和报告阶段；内部编排 38 行、复杂度 2，最大内部函数 89 行、复杂度 12。使用有名领域对象传递数据，不改变公式、校验顺序或错误/警告语义。冻结旧函数与 `a8698d9a` AST 一致；其余 `calculations.py` AST、公共参数完全不变，35 处执行运算表达式归一后无增删。

原有 30 项 VTG 行为在拆分前后通过；最终 **860 份冻结差分 + 115 项报告/API/Excel/安全/记忆/intake 消费者，共 975 项通过（31.74 秒）**，受影响 Ruff/diff 通过。逐字节对照结果 payload、异常及 cause、警告顺序和输入副作用；极端有限输入派生出非有限余额的原有行为也保留，不在结构拆分中夹带业务修法。证据和源码哈希见 `.omc/eval-artifacts/current-plan/m6-vtg-20261113/`。API 使用受控模型回复，非历史业务验收；M6 另外两个入口于下述 2026-11-16 记录完成，M1-M7/H1-H2 不标整体完成。

**M6 Driver 与 HTTP 入口完成（2026-11-16）**：Driver 内部主体 **694→76 行、McCabe 56→8**，按结构化请求、恢复、当前设置回答、上下文、语义、旧命令和默认任务顺序编排，七处重复执行/AUTO 尾部共享。输入载体保留原引用；独立 sentinel 区分未处理与已处理的 None/空字典；语义更新后的 runtime 继续向后传递，registry 仍动态读取。新阶段最长 106 行／最高复杂度 10；原预算和 AUTO 等四函数 AST 不变，未把整个模块的复杂度误报为 10。

HTTP 内部主体 **628→91 行、McCabe 50→14**；15 个新私有阶段最长 91 行／最高复杂度 10。公开路由及幂等 operation、所有其他原函数与 imports AST 不变；141 处原调用、20 个 raise 完整保留。先后顺序仍是输入/早期校验、结构化合同、无模型停止、Driver 转交、旧验证材料/报告、模型选择、重跑、语义授权和对话；缺省/null 目标、消息/作业租约、快照检查与精确报告确认的无模型路径保持。

Driver 最终 **184 差分＋1 真实 Vintage 调度通过（2.59 秒）**；72 个实际消费者初轮 71 过、1 处既有文案顺序断言失败，冻结旧实现同样失败后，保留原409/单次调度/完成断言，把末项改为1:1展示及真实 execute_join 的50→50行证据，单例通过（11.14秒）。HTTP 最终 **72 差分＋10 HTTP/SQLite 消费者通过（10.07 秒）**，各阶段集合有重叠，不累加。两边最终源码合并后再跑 **256 差分＋2 跨层消费者＝258 passed / 11.81s**；Ruff/diff 通过。API/工具用合成材料或受控模型，未跑托管模型、全量、远端 CI 或生产业务验收。全部三个 M6 入口按等价拆分目标闭合，源码、调用/复杂度、旧实现及日志见 `.omc/eval-artifacts/current-plan/m6-agent-entries-20261116/`。

**M7 模块转发首片（2026-11-16）**：删除 `app.js` 的 16 个薄转发，其中 14 个改用原模块的具名导入绑定，两个已无生产引用的转发连同多余导入移除；净减 66 行。逐项核对默认参数、返回值、事件回调和快照回调的单参数调用；保留的 559 个函数及 852 个非 import 顶层节点 AST 完全不变。没有迁移或删减业务逻辑，剩余状态／渲染／事件编排与 F9 fallback 尚待后续切片。

四个现有消费者文件初轮 28 过／2 失败；两失败均在冻结改前源码复现，属于 U1/U2/U10 后遗漏的测试依赖与展示合同。补齐真实导入及当前 typed presentation 夹具后两节点分别通过，保留报告就绪变化触发重建、旧草稿不可操作、平台标签和原始字段保护断言。四个实际浏览器文件 **10 passed / 13.36s**，覆盖证据历史、记忆引用、对话与表单 HTML 边界；浏览器 API 使用合成材料，不代表业务验收。

HTML 门禁仍为 139 模块／3,673 点，未决／诊断／失效记录均为 0。95 条应用表达式在函数／表达式 AST 和唯一依赖文件差分核对后重新绑定；删除的快照函数调用审查换成一条明确回调引用审查，保留输入合同。其余 1,996 条审查未改。Node syntax、受影响 Ruff、opt-in TypeScript、diff 通过；证据见 `.omc/eval-artifacts/current-plan/m7-direct-imports-20261116/`。本片不代表 M7 或 F9 整体闭合。

#### ✅ 分层修复（2026-11-13，本地代码与回归完成）

- `marvis/llm_client.py:16` 导入 `agent.json_reply`：把 `json_reply.py` 移到 `marvis/` 顶层（如 `marvis/llm_json.py`），`agent/json_reply.py` 留一个再导出，之后逐步改引用。
- `marvis/packs/strategy/asset_stability_report_service.py:12` 导入 `agent.turn_handlers.strategy_candidates` 的私有函数：把那个函数下沉到 `packs/strategy`，agent 侧反过来导入它。
- 加一个导入方向测试防止回退：`packs/` 不得导入 `agent/`、`routers/`；`llm_client` 不得导入 `agent/`。可以用 AST 扫描实现，几十行。

**实施与验证（2026-11-13）**：JSON 解析下沉到 `marvis/llm_json.py`，旧模块保留显式再导出，14 个生产调用方改用底层模块。策略报告的结构化控制、认证证据选择和绑定下沉到 `packs/strategy`；自然语言 Pool 选择留在 Agent，异常类型通过别名保持一致。进一步去除提示词对 Agent 目录的传递依赖，43 个工作流标识共享单一声明，28 份提示词文本哈希完全不变。18 个证据选择函数 AST 不变，runtime 装配和 binder 参数适配单独记录；未减少认证检查。

新增导入方向测试覆盖静态/相对/字面动态导入，并在新进程拦截 Agent/HTTP 层，验证报告 Plugin 与 LLM transport 可以独立导入。报告与编译回归 161 项通过，LLM/JSON/提示词/依赖方向 95 项通过；补充绑定回归最初 8 项因旧 monkeypatch 位置失效而失败，保留断言并同步真实注入位置后，相关 18 项全部通过，另 14 项工作流规格已在该次检查通过。受影响 Ruff 与 diff 检查通过。原始失败、后续通过、AST 对照与源码哈希归档于 `.omc/eval-artifacts/current-plan/layering-20261113/`；这些是定向本地证据，最终全量与远端 CI 仍单独验收。

#### ✅ 前端和国际化（2026-11-15，原因码与翻译护栏完成）

- 5 处自由文本解析改为后端返回原因码：`js/material-binding-dialog.js:43-55`、`js/api.js:29`、`app.js:6107-6114`、`js/v2/model_delivery_panel.js:618-621`、`app.js:10392-10406`。每处先在后端响应里加 `code` 字段，前端改读 `code`，保留旧的文本匹配一个版本作兜底后删除。
- i18n：先加 CI 检查（`scripts/ui_i18n_inventory.py` 已有基础）：界面里出现的中文文案在 `js/i18n-en.js` 里找不到对应 key 即失败；108 个已失配 key 删除。稳定 key 的改造另排。
- 2026-11-12 补充的前端条目单独成节，见 P4 之后的"界面与体验改进点（U1-U17）"和"前端工程改进点（F1-F12）"。

**原因码实施（2026-11-13，与 F4 同批）**：五处消费者优先使用源头生成的机器字段。字典检查在 CSV/XLSX/Parquet 的实际字段、值、PMML、读取上限与空表判断处分配七类 `reason_codes`，API 标注 `reason_codes_version=1`；旧缓存／旧检查对象的文本解码明确标为版本 0。`importance` 仍必填，候选选择和推荐门槛不变。任务忙、确认快照变化、输入合同待确认以及三类模型配置错误，从原判定分支携带 code，经原 HTTP 状态和异常继承链传到前端。模型交付增加 stability/delivery/calibration 的 code/status，策略判断与颜色读取机器字段；保留旧文案字段及一个版本的无 code 回退。用任意译文替换标签不改变业务判断。字典新协议 26 项、已有消费者 175 项通过，后端与前端详见 F4。S6 只删除有来源证据的 29 个旧键，其余候选保留，未按原估计盲删 108 个。

**翻译护栏实施（2026-11-15）**：用 Espree AST 与 HTML 节点替换引号／正则猜测式扫描，新增未翻译或空译文、语法解析失败均使 `scripts/check` 失败；不设置存量缺失豁免。七类首页中英文模板按真实语言分支识别，校验任务键、文件／槽位顺序、原字段角色绑定及英文文字；正则、匹配词、用户输入与 Agent 正文按明确边界排除。修复扫描确认的 33 处词条缺口并补充可选插值变体；三处已有中英文 CSS 伪元素文案统一到词典和 `data-i18n-content`，措辞不变，新增中文 CSS `content` 会失败。

当前库存 **5,661 项、缺失 0**，完整 JS 阶段（语法、ESLint、opt-in 类型、翻译、4 项工具负例）通过；翻译护栏／运行时模板 **13 passed / 2.94s**，既有语言和检查脚本 **83 passed / 17.12s**，原生弹窗语言 **3 passed**，CSS 实际浏览器往返最终 **1 passed / 2.99s**。新增词条时曾触发重复键 lint，及旧英文 CSS 覆盖导致新属性与渲染文本不一致，均在提交前修复并保留失败记录。CI fast shard 补装锁定 Node 工具，浏览器用例纳入现有 CI。证据见 `.omc/eval-artifacts/current-plan/i18n-guard-20261115/`；远端 CI 未运行。源码库存不等于所有动态拼接、后端文案和外部值的运行时语言验收，稳定 key 改造仍另排。

### 2026-11-26 分支复核（`codex/audit-plan-development` 相对 main 的 118 个提交）

三路独立复核（确定性计算、安全可靠性、Agent 路由与新入口），每条问题都读到出口、能便宜复现的都复现了。结论：**确定性 COMMENT、安全无高危、路由 REQUEST CHANGES**。下表是确认的问题和本轮处理：

| 级别 | 问题 | 处理 |
|---|---|---|
| 高 | 有计划在跑或有门在等时，门上回复只要带"标准化/缺失填补/校准/拒绝推断/明细特征"等词，就被新入口关键词截走并 409，门推进不了 | ✅ 已修：`dispatch.py` 新入口关键词分支只在无活动计划、无打开门时生效；带类型请求的拒绝改用 `is_*_start`。回归 `tests/test_gate_reply_routing.py`（修前 5 条失败） |
| 高 | 拒绝推断的推断行进入 CV 调参的留出折，CV test KS 和选参用到推断标签（P1-6 漏了这条路） | ✅ 已修：`tune._cv_fold_layout` 只在已观测行上分折，推断行固定在拟合侧；分组时推断行与留出组重叠直接拒绝。`fold_tuning` 同步。无推断行时与旧分折逐位置一致。`tests/test_cv_inferred_rows.py` |
| 中 | 租约心跳一次失败（SQLite 写锁超时）就永久停止，会重复执行监控期、重复外发通知 | ✅ 已修：只在确认租约丢失时停，其他异常记稳定原因码后下个周期重试。`tests/test_operations_lease_heartbeat.py`（修前 2 条失败） |
| 中 | Notebook 信任检查与读取分两次读文件，检查后被替换的内容可以执行 | ✅ 已修：先把源文件复制一份到平台执行目录，对这份算哈希、也从这份准备执行。回归在 `tests/test_notebook_trust.py`。同目录 `.py` 模块不在哈希范围内，仍是已知限制 |
| 中 | 前端网络出错后保留消息编号，之后发同样的话（如下一个门的"确认"）拿到旧回执、不执行 | ✅ 已修：保留的编号只在 2 分钟重试窗口内复用 |
| 中 | 加权 WOE/ChiMerge 对权重整体尺度敏感：权重归一化成和为 1 时会塌成一箱、IV=0 | ✅ 已按负责人选择实现两种口径。频数权重仍为默认，显式抽样权重经单位缩放检验；实现、Excel 与桌面验收见 P1-3。 |
| 低 | Oracle `call_timeout` 写死 30 秒，与 300 秒查询预算冲突 | ✅ 已修：设置查询预算时同步设置 |
| 低 | 租约时间用字符串比较，微秒为 0 时格式变短，同一秒内顺序颠倒 | ✅ 已修：固定宽度格式 |
| 低 | 调度器吞异常不记日志 | ✅ 已修：记稳定原因码 |
| 低 | M5 提交新增的评测调用点没登记，外呼登记测试在分支头失败 | ✅ 已登记 |
| 低 | 校准 handler 文档字符串写成拒绝推断 | ✅ 已改 |
| 低 | 时间型 OOT 里的推断行被改到训练集，打破"只用开发期训练"的时间边界 | ✅ 已修。已有分区和显式规则保留原成员归属；无法证明早于实际 OOT 起点的推断行会阻止训练，并提示重新准备开发期样本。88 项相关回归、最终定向 16 项通过（集合重叠）。 |
| 低 | 风险分析等材料阶段后来加了 `feature_factory` 意图，P0-1c 的改选基线数字不再对应当前代码 | 🟨 已按当前入口冻结 8 个原例和 2 个复合请求。两档 DeepSeek 各 10 次均遇 TLS 连接失败；尚缺可比较的托管模型结果。 |
| 低 | 改选豁免会接受"改成算利润，另外阈值改成 30"，后半句被静默丢掉 | ✅ 已修。复合请求返回单独改选与修改参数的提示。只含改选的明确请求继续正常处理；见本地提交 440b2e5b。 |
| 低 | 单轮预算在语义路由期间耗尽时，用户原话没写进对话 | ✅ 已修。顶层与专属工作流路由在预算中断时记录本轮用户原话，复用现有消息去重。真实 HTTP 修前缺失用户消息，修后重试返回同一对话和停止回执。路由、预算与去重共 41 项通过。 |
| 低 | `pricing._band_pd` 自身不校验 PD 范围（工具入口已拦） | ✅ 已修。定价内核统一校验完整输入后再按区间计算。5 种非法 PD 在修前均被跳过；19 项定价矩阵与工具测试通过。 |
| 低 | 数仓来源列表每次都对全部来源建连并重新发现表结构 | ✅ 已修。列表只读取已授权的配置，选中一个来源才读取其表结构。接口组 68 项、前端组 3 项及真实 Chromium 1 项通过；未用真实机构数仓连接。 |

另外：分箱诊断这批未提交改动让 HTML 插值门禁处于失败状态（新增的面板回调和规划栏判断没有重新审阅）。本轮逐条核对后按门禁规则更新了记录：表达式和所属函数逐字节不变的只更新依赖哈希；所属函数有改动的（规划栏开始判断、`createPlanRailController` 回调）逐条写明了差异和理由。门禁现在 0 待审、0 错误。

### 2026-12-03 全面复核（V3.1.0 发布前，258 个提交加未提交修复）

五路独立复核对照本文件的原设计查实现，并查 bug：确定性计算与决策经济学、贷后与打分服务、Agent 路由与 AUTO、安全与数据功能、前端与 P3 重构。门禁实跑：HTML 插值 0 待审、翻译库存 0 缺失、ESLint/tsc/bandit 通过，且各有负控。确认的问题和处理：

| 级别 | 问题 | 处理 |
|---|---|---|
| 高 | 折选择调参读训练控制列时不带推断来源列，上一轮的 CV 推断行修复在这条路径上不生效 | ✅ 训练控制和预处理守卫都带上来源列；`tests/test_fold_selection.py` 从会话入口回归 |
| 高 | 实时打分把类型错误的输入（`"abc"`、`True`）当缺失照常出分；`decimals=0` 也能开放实时入口 | ✅ 批量阶段记录比对覆盖的输入范围；单笔拒绝类型错误、未见过的缺失和类别，数值越界照常出分但标注；实时资格要求至少 6 位精度。旧批次没有范围记录时需重跑批量 |
| 中 | 调参的 train KS 和过拟合惩罚仍含推断标签 | ✅ 只用观测行 |
| 中 | AUTO 置信度超出 0–1 时被截成 1.0 | ✅ 超范围转人工 |
| 中 | “改成利润分析”“改成算收益率”在等材料阶段永远改不了，提示还说错原因 | ✅ 接受通用后缀；带第二个修改的说法仍拒绝 |
| 中 | Agent 模式下有待确认合同时，策略请求走词法入口、跳过独立操作复核 | ✅ Agent 模式一律复核；复核失败记稳定原因码 |
| 中 | 服务端回“仍在处理”的消息编号永久保留 | ✅ 16 分钟后失效（失败重试窗口仍为 2 分钟） |
| 中 | 贷后调额情景的 EAD = 额度 × 使用率，忽略已用余额，压到已用余额附近时会报出虚假的损失下降 | ✅ EAD 取 max(已用余额, 额度 × 使用率)；口径写入结果 |
| 中 | 回款率在应收总额口径下分子只算本金 | ✅ 分子跟随应收口径（总额用全部净现金） |
| 中 | 随机试验只要一个单元没成熟，主指标就永远不算，设计里的流失放大失效 | ✅ 按预注册可分析数计算，报告标明“完整样本”假设；非货币主指标在报告中显式标为不支持 |
| 中 | 英文本地化中间件的大小上限被删，大响应整体解析，下载内容可能被改写 | ✅ 恢复 32 MiB 上限，附件不改写 |
| 中 | 频数权重为默认时，均值远小于 1 的权重会静默塌箱 | ✅ 确认门给出改用抽样权重的警告（默认口径不变，按负责人决定） |
| 低 | 价格响应接口把内部异常原文回给前端；Markov 输出 `-0.0`；现金流利润非整数期限抛未分类错误；分群利润把缺失 PD/EAD 当 0；Oracle 超时 setter 先赋值后校验 | ✅ 均已修 |

未修、记录在案的：

- **打分批次绑定 12 小时会话主体**：会话过期后旧批次读取和单笔打分返回 404，弱于规格“按请求编号只读恢复”。需要在单用户模式下把归属改到稳定主体，属于治理模型调整，留待下一版。
- **P4-6 新利润口径是“声明时启用”，不是计划写的“替换”**：静态口径仍是默认；不声明观察期、提前结清率和使用率时无法默认这些值。候选池只有定价类接入新口径。
- **试验表未进迁移链（P2-6）**、**实时打分每次重读整份 PMML**、**价格响应依赖当前时间**：可靠性和性能问题，不影响结果正确性。
- **前端小项**：页面重新可见时全量失效重拉（F1 设计是补一轮）、入口里残留 2 处测试环境判断（F9）、`translate="no"` 里的平台文案漏翻、后退键可能被已删除的任务卡住、切任务的淡出计时器未清。
- **预警行为分未绑定产生它的模型、标签未绑定已登记的逾期窗口**（P4-5 规格第 7 行），目前为用户声明来源。

### P4：补全流程缺口

**启动条件**：P0-1b 基线里目标模型的卡住率可以接受，P1 修完。按下面顺序做，每项都先写一页设计（放 `docs/superpowers/specs/`）。

| # | 做什么 | 关键内容 | 复用什么 |
|---|---|---|---|
| ✅ P4-1（本地软件验收） | 把走不到的工具接进模板 | 20 个 manifest 工具不在任何模板里（如 `modeling.calibrate_model`、`modeling.reject_inference`、`feature.woe_encode_categorical`、`strategy.diagnose_time_leakage`）。先确认每个在对话主路径上是否真的不可达；再决定是加成现有模板的可选步骤，还是新建模板 | `marvis/orchestrator/templates/` |
| ✅ P4-2 | 逐户原因码（本地软件验收完成） | 评分卡：按各特征分值相对中性分的贡献排序取前 N；树模型：SHAP（`shap.TreeExplainer`）。输出进模型报告、打分结果和导出物。原因码文案走数据字典 | `packs/modeling/scoring.py`、数据字典 |
| ✅ P4-3 | 监控可靠化（本地软件与传输验收完成） | 调度从应用内守护线程（`operations/lifecycle.py`）拆成可独立运行的命令 `python -m marvis operations-tick`，由 launchd/cron/任务计划程序驱动；告警加出口（邮件、企业 IM webhook），带重试和送达记录 | `operations/` 现有的 SQLite 租约 |
| ✅ P4-4 | 明细级特征工厂（本地软件验收） | 流水/征信明细 → 按实体与观察点、多个时间窗的七类统计；双时间截断、受治理发布、对话／手动确认、认证下载及显式数据切换已接通。SQL 流式导入与数仓客户端已验；真实数仓、历史可用性与机构业务验收未验 | `risk_context/feature_factory_*.py`、`data/sql_ingest.py`、`agent/feature_factory_setup.py` |
| ✅ P4-5（本地软件验收） | 贷后 | 早期预警（行为评分 + 规则）、调额（提额/降额策略与影响测算）、催收评分卡（滚动率/回款率模型）。三者都是"换标签和样本定义后的建模 + 策略" | 建模、策略、`collection/` |
| ✅ P4-6（本地软件验收） | 闭环决策经济学引擎 | 第 4 节的四步；第 1 步替换 P1-1 的最小修法 | `packs/strategy/profit.py`、`pricing.py`、`typed_backtest.py` |
| ✅ P4-7（本地软件验收） | 打分服务 | 先批量：给定数据集和已登记模型，输出分数和原因码，带一致性校验；再实时：本地 HTTP 服务加载 PMML | `packs/modeling/scoring.py`、`institution_adapters/` |
| — P4-8 | 拨备和资本 | 2026-11-13 项目负责人明确决定两者均不纳入本次范围；不计作已实现能力 | `packs/analysis/loss.py` |

**P4-4 SQL 流式导入与数仓客户端完成（2026-11-25，本地软件验收；特征工厂接入未完成）**：新 SQL 提案移除默认行数截断，采用有界批读取、临时文件及无损 schema 合并后完整写入 Parquet；显式 LIMIT 和旧签名提案预算保留。默认 4 GiB／300 秒，超时、超量、类型不兼容或发布冲突不登记部分结果；登记保留原任务权限、来源复核、CAS 与 blind OOT 边界。Oracle Thin 只读事务和 HiveServer2 HTTPS Basic 客户端采用明确允许表列表；Hive 只读授权由管理员声明，不等于数据库只读事务。安装与配置见 [数仓来源说明](../development/sql-warehouse-sources.md)。

合并 SQL／前端回归 82 项通过；实际 PyHive/Thrift 客户端配合合成 RPC 服务及本地 TLS 的连接器组合 23 项通过；对话／面板／HTTP 15 项通过，新增恶意显示值转义用例通过，末批 split 校验 3 项通过。集合重叠不累加。当前流式源码对 1,000,017／5,000,017 行本地合成 DuckDB 完整落盘并复算聚合一致；单次约 1.30／6.39 秒，进程峰值 RSS 约 176／202 MB，不是生产基准或整个产品恒定内存保证。

真实应用＋隔离 SQLite 工作区＋Chromium 验证手动面板提案/确认/脱敏预览/下载，下载两行内容与完整 SHA-256 一致；中英往返保留用户字段、SQL 和来源名称。Agent 对话任务通过真实 draft API（模型响应为合成夹具）生成卡片，原生确认按钮执行后返回结果卡，重开仍已执行；数据库仅一条 completed 执行。手动模式使用数据工作区面板；直接向手动任务注入对话提案不构成支持的手动入口。修复英文长 SQL 撑宽问题，实际面板 clientWidth=scrollWidth=692。Ruff、ESLint、类型、翻译及 diff 检查通过；HTML 153 文件／3,713 项，零待审或错误，94 条受影响审阅按精确来源差异重新关联。新增独立连接器 CI job，远端尚未执行。

证据在 `.omc/eval-artifacts/current-plan/p4-sql-stream-20261125/`，截图与浏览器脚本在 `output/playwright/sql-stream-20261125/` 和 `output/playwright/sql-conversation-20261125/`。未连接真实 Oracle/Hive、未进行托管模型语义评测或机构业务验收；P4-4 不整体勾选，明细特征工厂受治理发布及 Workflow/UI 接线继续。

**P4-4 明细特征计算内核完成（2026-11-25，仅本地算法与资源验证）**：独立 `detail-feature-factory.v1` 合同冻结实体／观察／事件身份、来源可知时间、时区、金额单位／精度及覆盖声明。分批规范化＋磁盘去重拒绝重复 ID、浮点金额与不明确时间；保留字符串和整数实体区别。DuckDB 在 `(观察点−窗口, 观察点]` 且 `known_at <= 观察点` 下计算 7/30/90/180/360 天七类统计，保留观察表全部原列与顺序；覆盖不足、缺金额／去重字段、无事件及零分母分别给状态。占比分母为最大所选窗口，增长率基期为前一相邻等长窗口。旧事件回放合同与预算未改。

合同、输入、聚合和旧事件回归 **85 项通过**，含独立逐观察点基准、相同口径的旧事件 count/sum/distinct 对照、精确大金额、跨批次重复、列名冲突、空表、超限、原生查询中断、写入／最终替换故障；失败保留旧产物并清理暂存。真实运行 **1,000,001 条合成明细 × 1,000 个观察样本**，五窗口七类结果与独立基准逐项一致，单次内核约 6.61 秒，进程峰值 RSS 383,942,656 字节，采样峰值暂存 35,378,661 字节；不构成生产性能承诺，RSS 含夹具／导入，磁盘采样可能漏掉瞬时峰值，DuckDB buffer 预算不是进程 RSS 上限。Ruff 与 diff 检查通过。证据 `.omc/eval-artifacts/current-plan/p4-feature-factory-20261125/`。

内核仅接受调用方已认证的私有快照路径，本身不实施任务授权或数据登记；来源历史可用性仍为 `retrospective_declared`／`unverified`。下述服务承担治理；服务与 Tool／Workflow 的阶段验收分别记录，普通对话与手动入口尚未完成，不能把此内核或内部服务当作用户可用的特征工厂。

**P4-4 特征工厂受治理发布服务完成（2026-11-25，本地内部服务验证）**：`feature_factory_service.py` 生成不可修改且签名的确认提案，绑定当前会话、任务、双数据 ID／哈希／行数／schema 摘要／目标字段、计算合同、资源预算与工作区版本；确认有效期 900 秒。执行前和提交事务内重新检查权限、来源与工作区，并沿用机构资源授权、盲测开发者／冻结／分区保护。计算读取经过哈希验证的私有副本；输出宽表、签名计算口径、数据登记、两份 artifact、完成凭据和审计同一工作单元提交。默认不切换活动数据，观察表目标字段明确继承，不自动猜标签或提高成熟度。

执行占用先持久化；并发相同请求只计算一次，失败或失联占用不自动重算。重启后只读恢复提案、状态和已认证结果，完成重试复核产物／数据身份而不重算；`running` 表示持久化占用，不是进程存活证明。为登记画像单独采用有界抽样，避免旧 5,001–200,000 行路径整表读取；6,001 行实际服务用例禁止 `read_frame` 仍完成登记。来源副本预算与内核暂存预算分别有界，不声称整个调用只有 4 GiB 总磁盘占用。

本批合同／输入／内核／服务／机构权限和盲测保护合并 **73 项通过（集合包含前批用例，不累加）**，覆盖撤权、跨任务、陈旧确认、源／结果篡改、审计后漂移、登记／审计故障回滚、占用身份变化、文件及目录符号链接、过期提案和错误计算行数；原生身份／盲测 API 建立夹具，特征工厂本身尚无 HTTP 或浏览器入口。受影响 Ruff 与 diff 检查通过，1 条既有 Starlette／anyio deprecation warning。记录见同目录 `service-tests.log`；这批未重复百万条内核测量或 SQL 检查，未改其源码。下一步接入受信 Tool／Workflow、同合同的对话／手动审阅和下载，并完成真实应用链路验收。

**P4-4 特征工厂受信 Tool／Workflow 接入（2026-11-25）**：`feature.build_detail_features` 仅接受服务器签发的请求 ID 和确认哈希，由 `detail_feature_factory` 模板进入人工确认步骤；调用参数不能指定执行者、文件路径或聚合 SQL。工具根据服务器保存的原生调用、计划／步骤状态与签名提案确定执行身份，直接调用工具不能绕过确认。结果与绑定调用的原生回执同事务发布；另一次已确认调用复用相同结果并保存自己的回执，不再次计算。回传丢失后只读核对原回执、数据登记及两份产物，再恢复工作流；篡改或权限撤销不能恢复成功。

原生链路、服务、机构／盲测保护、既有事件回放／恢复／读取权限、feature pack 和 manifest 合并 **189 项通过**；进一步将回传丢失用例改为重新创建应用后恢复，**4 项通过**（属于前述集合，不累加）。覆盖未经确认拒绝、他人／撤权读取拒绝、同请求两次调用只计算一次、query-only 核对不写库、宽表／证据／回执篡改和回执文件故障整体回滚。新增合同字段同时暴露规划器把 `historical_*` 属性误当历史上下文裁剪的问题；现将工具目录交由专属压缩逻辑，完整 schema 不进入通用上下文删减，小窗口仍明确拒绝发送。合同完整性与小窗口拒绝针对性 **29 项通过**，修复后模板／规划器合并复验 **131 项通过**（集合重叠不累加）。受影响 Ruff 与 diff 检查通过。记录见同目录 `native-tests.log`、`native-restart-tests.log`、`native-budget-fix-tests.log` 和 `native-template-final-tests.log`；既有 Starlette／anyio deprecation warning 保留。

此阶段只覆盖通用计划 HTTP→确认→独立工具进程→结果／恢复；创建特征口径提案仍是内部服务。普通中文意图、口径澄清、对话／手动审阅面板、结果卡片、受权下载及真实浏览器验收继续开发，P4-4 保持未完成。

**P4-4 用户入口与本地软件验收完成（2026-11-25，接续上述阶段）**：普通中文完整口径与手动表单进入相同的签名提案、`detail_feature_factory` Workflow 和原生 Tool；缺少两表身份、实体／时间／金额／覆盖口径则澄清，不推断业务含义。Agent 模式保留独立双遍意图核对。对话审阅表显示双来源版本、字段映射、窗口／占比／增长率／缺失规则、未核实历史声明和执行预算；开始后仍需确认计算步骤。完成消息显示确定性可用性统计，并提供请求绑定的宽表与签名口径下载。下载重新核对当前权限、完成凭据、登记和两份产物；完整副本通过哈希校验后才响应，复制途中撤权也拒绝返回。通用 artifact 下载不能绕过该域权限。

生成结果保持非活动状态。「选择为活动数据」仅填入数据工作区草稿，用户检查并保存后才按既有版本校验切换；未保存编辑、工作区漂移或异步旧任务回包不会覆盖当前选择。新增表单与结果卡沿用平台翻译，用户数据名、字段名与输入值不翻译。

合并回归 **124 项通过**（新入口／下载／状态控制、既有模型诊断入口与状态、语义路由），之后补充复制中途撤权 **1 项通过**、六类任务入口 **6 项通过**；没有声称一次合并跑过 131 项。六类任务检查同时修复了风险分析初始语义分支遗漏特征工厂的问题，保留独立双遍核对及确认前零执行；改后风险语义回归 **31 项通过**（与 124 项集合重叠，不累加）。实际桌面 Chromium 分别从手动表单及 Agent 中文对话完成确认、生成、下载与重新打开；两条链路各仅一次计算，完整下载哈希与服务器产物一致，5 个原字段和 35 对特征／状态字段保留，手动路径显式保存后才切换数据，Agent 路径仍非活动。缺口径阻断和中英文往返通过。这里使用合成本地语义通道，不代表托管模型准确率验收。

受影响 Ruff、JS 语法、JS 类型检查、翻译清单和 diff 检查通过；HTML 插值逐项审阅后 155 文件／3,727 表达式，无待审、诊断或失效记录。保留 1 条既有 Starlette／anyio deprecation warning；浏览器仅有未绑定生产身份的既有 `/production-governance/me` 403，无页面脚本异常。证据见 `.omc/eval-artifacts/current-plan/p4-feature-factory-20261125/intake-tests.log`、`intake-browser-summary.md` 及 `output/playwright/feature-factory-20261125/`。此前 SQL／百万条内核／服务／原生恢复分层证据仍按上文记录，不累加为单次测试、不重复测量未改路径。P4-4 软件实现范围现已闭合；真实 Oracle／Hive／PostgreSQL 连接、来源历史可用性和机构业务验收仍未完成，不因此宣布整体开发计划或生产验收完成。

**P4-1 三项诊断入口完成（2026-11-23，本地软件验收；本项其余工具继续开发）**：时间泄漏、两总体选择差异、分群差异证据通过三个受信模板进入原确定性 Tool。中文请求先绑定任务内数据版本与明确业务声明，审阅确认后执行，结果回到当前对话；明确否定、提问、引用、缺口径、跨任务来源和数据变化不产生诊断证据。Agent 模式保留独立双遍语义授权，通用 strategy 入口限制不变。三模板 validated 开始按钮使用既有带 CAS 的会话启动，修复手动按钮虽执行完成但不生成结果消息的问题；其他模板与 confirmed 恢复路径保持兼容。

原诊断工作流 46 项、补充 Agent 授权与拒绝 5 项、相关算法／H2／通用入口 69 项、前端路由与历史兼容 22 项通过；14 个独立本地 HTTP 场景通过。三模板分别在 Agent 与手动模式完成六个真实 Chromium→HTTP→ToolRunner→对话结果链路，各只执行一次，最终无页面／控制台错误；Agent 语义路由及软审阅响应使用合成夹具，不能替代真实托管模型语义评测。受影响 Ruff／JS／diff 通过，HTML 门禁在本批 150 文件／3,675 项冻结快照零待审或错误；随后并行原因码卡片需要独立合并复验。25 份源哈希核实，证据 `.omc/eval-artifacts/current-plan/p4-diagnostics-20261123/`。

业务声明仍为 unverified、标签成熟度 unknown、结果 evidence_only；不推出无泄漏、偏差已校正、公平／合规通过或生产验收。早期 UI 额外记录了策略工作台 draft 的 409 证据版本冲突，本批未修改其快照并发机制，不将后续无错误当作该问题已修复。原始可达性盘点及剩余逐工具处置见 `docs/superpowers/specs/2026-11-13-tool-workflow-reachability.md`，P4-1 不标整体完成。

**P4-1 两项模型诊断入口完成（2026-11-25，本地软件验收；整体仍继续）**：`analysis.feature_csi_trend` 和 `modeling.segment_value_evaluation` 经两个固定模板接入结构化请求、限定中文命令、Agent/手动模型诊断面板及对话结果。冻结实验/模型生产回执、文件、基准、任务内数据和月份/分区成员及工作区版本，确认前后复验。CSI 支持原实验单表月份列或有相同认证冻结预处理的逐月多表，保留全部所选特征、全缺失/小样本/空月份；任意同名原始表不能冒充可比输入。分群只用原实验 test/OOT，明确 1坏0好及观察标签来源，拒绝已标识推断标签，缺失/合并小群和不可算指标分别显示。声明仍为 unverified、成熟度 unknown、结果 evidence_only。

逐月多表真实 HTTP 验收发现一个训练基准缺陷：常量/重复值特征的重复分位边界使整份基准被丢弃。已与既有 development refit 口径一致去重，常量/全缺失保留一个非缺失箱和缺失箱；连续特征旧边界不变，历史模型不重建。两个训练回归先失败后通过，原逐月失败也已通过；常量单箱 CSI 不辨别箱内数值变化，使用限制见可达性文档。

2026-11-25 最终诊断/基准/监控/趋势消费者 **66 passed／237.58 秒**，受影响 Ruff/diff 通过。2026-11-24 四个实际 Chromium→本地 HTTP→真实 ToolRunner 场景（Agent/手动 × 两工具）通过，含中英往返与结果重开不重复执行；三项面板状态消费者覆盖旧任务迟到响应、请求已处理但计划读取失败及字段转义。修复缺失英文 48 条，库存 **5,729/5,729**；HTML **153 文件/3,711 条目，零待审/诊断/失效记录**；ESLint/typecheck 通过。32 份此前验证源码与暂停快照逐字节一致，复用此前 UI/静态检查，不把这些集合相加。浏览器合成身份既有治理接口 403 单独记录；语义/critic 回复为受控夹具。证据与交付源码清单：`.omc/eval-artifacts/current-plan/p4-g-diagnostics-20261125/`，此前 UI/语言证据在同级 `p4-g-diagnostics-20261124/`。六类预处理和其他逐工具处置仍待推进，P4-1 不整体勾选；未运行远端 CI、真实托管模型、历史业务或生产验收。

**P4-1 六类预处理后端链路推进（2026-11-25，自然语言与手动面板尚未闭合）**：数值／类别 WOE、One-hot、标准化、缺失填补、截尾加入六个固定模板。数据处理、特征分析、建模任务的结构化消息请求进入普通 PlanDriver 审阅、开始和独立人工确认，再执行真实 ToolRunner；不会自动切换活动数据。审阅绑定数据字节、工作区版本、训练成员、方法参数及上游参数证据，计划发布和产物提交前复核；旧直接工具调用保留既有合同。

只用明确训练成员拟合，评估分区取值也必须完整声明；全量拟合需单独声明探索用途。新审阅填补流程固定所选列的缺失指示列，不让评估分区决定列结构；既有调用默认行为保留。WOE 明确观察标签来源（仍未核实）及缺失处理：排除仅作用于标签统计，无监督分箱边界仍保留全部拟合特征分布。新增列名冲突拒绝。上游全量探索、未认证参数链或重新划分后进入评估集的旧拟合成员均拒绝，不能借新请求洗掉既有拟合历史。顺序使用上一步结果数据时，累积参数链可在原数据上重放。

相关预处理／参数回放／特征工具／时间约束／模板回归 **208 passed／453.30 秒**（最终上游审阅强化前），强化后新链路 **40 passed／122.32 秒**；另有真实跨任务来源和审阅发布期间换源 **2 passed／6.28 秒**，消息幂等性消费者 **15 passed／11.49 秒**，208 与 40 有重叠，分开记录不混加；受影响 Ruff/diff 通过。此前三项上游参数误标负控先复现失败，再完成修复。证据 `.omc/eval-artifacts/current-plan/p4-preprocessing-20261125/`。本批尚未完成自然语言编译、手动面板和真实浏览器验收，故六项不标为产品入口闭合，P4-1 继续；未运行远端 CI、真实托管模型、历史业务或生产验收。

**P4-1 六类预处理用户入口完成（2026-11-25，本地软件验收，接续上述后端阶段）**：数值／类别 WOE、One-hot、标准化、缺失填补、截尾现可在数据处理、特征分析和建模任务中，通过限定中文命令或「更多操作 → 特征预处理」发起同一审阅计划。必须明确数据、特征、拟合分区和方法；WOE 还需明确观察标签来源、编码和缺失处理，全量探索需单独声明。Agent 模式保留独立双遍意图核对；缺项、否定、提问与不一致授权不创建计划。这里的中文编译是操作首句加分号字段的受限入口，不宣称任意自然语言覆盖。

手动表单展示六种操作各自参数；提交绑定工作区版本，异步旧任务回包不会覆盖当前视图，已处理但计划读取失败会阻止重复提交并提示刷新。中英文往返保留用户字段和输入值。结果回到既有对话表格并可下载；浏览器验收发现缺少活动数据切换入口，现由面板选定数据后显式「选择为活动数据…」，先复核来源哈希和工作区版本，只生成草稿，用户保存后才切换。未保存编辑、来源变化和旧任务回包阻断选择。浏览器发现的复选框尺寸问题已局部修复。

本批自然／结构化入口、语义路由及相邻面板合并回归 **123 passed／129.62 秒**；最终新增数据选择保护后面板 **8 passed／0.73 秒**（其中 6 项与 123 重叠，不累加为单次运行）。此前 22 项自然入口和 6 项面板检查是前置运行，未重复计数。实际桌面 Chromium 1440×1000 在隔离工作区完成手动表单及 Agent 中文对话两条标准化链路：审阅、开始、确认、真实 ToolRunner、结果下载、刷新；每任务只有一次成功执行。两份下载哈希逐字节一致，10 行及原类别列保留，训练 8 行拟合使 OOT 值按同一参数变换；手动选择在保存前数据库不变，保存后才活动，Agent 结果仍非活动。六操作的字段显隐及中英往返已检查；六操作真实执行由 HTTP 测试覆盖，不声称六种均完成浏览器执行。

受影响 Ruff、JS 语法／ESLint／类型检查、翻译清单 **5,849/5,849** 与 diff 通过；HTML **156 文件／3,740 条目**，零待审、诊断或失效记录，未弱化扫描器或合同。浏览器仅有未绑定生产身份的既有治理接口 403，无页面脚本异常或错误覆盖层。浏览器证据、下载和执行证明位于 `/tmp/marvis-preprocessing-browser/`；HTML 与前置回归证据在 `.omc/eval-artifacts/current-plan/p4-preprocessing-20261125/`。临时浏览器和合成服务已关闭；语义通道为合成夹具，真实托管模型、远端 CI、历史业务和生产验收仍未完成。仅关闭这六项本地产品入口；P4-1 的其他工具处置及整个开发计划继续。

**P4-1 拒绝推断用户入口完成（2026-11-25，本地软件验收）**：建模任务可通过限定中文命令或「更多操作 → 拒绝推断」发起同一固定模板，审阅、开始并确认后执行真实 ToolRunner。显式声明通过／拒绝编码、观察标签及来源、训练／评估分区、坏率／权重、评分方向或无评分口径；不按列名猜编码，不用默认坏率。Agent 自然入口保留独立双遍语义核对，缺项、否定、混合动作、不一致授权均不能发起执行。

推断只作用于训练分区；原始标签和其他源字段保留，另存推断目标、权重、来源及逐行位置。评估中已观察通过样本原样保留，未观察拒绝样本须明确同意排除。硬标签分配可按评分排序或显式来源顺序，模糊扩增可按评分分箱或明确统一概率；实际加权推断坏率单独回显，不保证等于假设，不声称选择偏差已纠正或模型已改善。来源声明仍未核实，历史可用性未建立。

审阅绑定来源字节、工作区版本、推断定义与上游预处理，发布／登记前复核；失败回滚。行复制／重排保留认证来源映射、参数回放与已知时间依赖；推断训练成员独立留证，后续重新划分不能把参与推断的成员转为评估。未观察标签仍不能作为观察验证证据；已知未来拟合输入继续被拦截，未知标签时点不升级为已核实。原直接 Tool 调用保留兼容合同。

最终后端、入口、上游预处理与时点／评估隔离回归 **101 passed／301.03 秒**，前端状态、邻接面板、模板与 catalog **114 passed／61.61 秒**；前置消费者 **129 passed／155.32 秒**，这些集合分层记录，不混加。浏览器 1440×1000 在隔离合成工作区完成手动硬标签分配和 Agent 中文模糊扩增两条真实 HTTP→ToolRunner→下载→刷新链路；分别 38／48 行，均保留 8 行观察评估、排除 2 行未观察评估拒绝，每任务一次成功执行。两份下载核对登记哈希及原字段，原数据不变；结果初始均非活动，Agent 面板显式选择时数据库不变，保存后才切换。中英往返保留用户输入，截图已检查。语义路由使用合成响应，不代表真实托管模型效果。

受影响 Ruff、JS 语法／ESLint／类型检查、翻译清单 **5,886/5,886** 与 diff 通过；HTML **157 文件／3,749 条目**，零待审、诊断或失效记录。浏览器仅出现未绑定生产身份的既有治理接口 403，无页面脚本异常；临时服务／浏览器已关闭。回归与源码证据见 `.omc/eval-artifacts/current-plan/p4-reject-inference-20261125/`，浏览器、下载和执行证明见 `/tmp/marvis-reject-browser/`。P4-1 其他工具处置和全部开发计划继续，未运行远端 CI、历史业务或生产验收。

**P4-1 模型校准入口完成（2026-11-25，本地软件验收）**：新增 `reviewed_model_calibration` 固定模板，建模任务可通过限定中文或手动表单发起；均先审阅、开始，再独立确认更新。Agent 中文入口仍需路由与复核双遍一致；不会由模型补默认拟合分区、标签来源或更新授权。绑定模型生产收据／文件／元数据、原训练数据、校准数据、工作区版本及完整口径，执行与发布前再次复核，变化或写入故障回滚模型参数和文件。旧直接 Tool 合同保留。

Sigmoid／保序校准支持显式分离分区评估或显式拟合同样本评估；缺失标签只能拒绝或明确排除，拒绝已标识推断标签、非 0/1 标签、非有限／非概率分数、样本不足及单类样本。校准拟合只用声明的拟合成员，改变评估标签不会改变校准器。原始输入回放冻结预处理与已认证模型特征空间均受核验，两者指标相同；重复应用预处理或缺字段拒绝。Brier／ECE、可靠性分箱、拟合与评估样本数进入对话，样本分离不证明原模型训练独立性，标签来源／成熟度仍未验证。本次更新当前模型校准参数；原模型文件、源数据和 PMML 不变，不声称 PMML 含校准。

同时修复校准后监控的分数口径：内部重评分与训练基准均使用原模型未校准分数；已校准模型拒绝无法证明口径的外部预评分列，要求提供原始数据。旧未校准模型的预评分路径仍可用，但明确记录口径未核实、是否校准未知，不把外部列伪称已认证原模型分数。

校准核心与旧校准消费者 **22 passed／116.14 秒**，补充原始输入回放 **1 passed／10.85 秒**；监控／来源冻结／HTTP／面板最终组合 **46 passed／228.72 秒**；末项预评分口径变更的定向 **2 passed／18.78 秒**；模板／语义路由／展示消费者 **143 passed／51.85 秒**。各集合有重叠，不混加。首次失败包括未登记语义意图、监控新增输出字段未声明、测试夹具使用错误的标准化方法名和浏览器选择器；修复后定向通过，原日志保留。

实际 Chromium 1440×1000 完成手动 Sigmoid／分离样本与 Agent 保序／同样本两条 localhost HTTP→审阅→开始→独立确认→真实 ToolRunner→结果→刷新链路；每次拟合、评估各 40 行，刷新后各仍仅执行一次。原模型和源数据逐字节不变；表单中英往返保留用户声明，初轮复选框尺寸过大已修成 16×16，并通过 DOM 尺寸复验。最终两条浏览器检查 **2 passed／35.13 秒**，语义及 critic/summary 为合成响应，不代表真实模型或业务结论。既有未绑定生产身份的治理读取 403 单独保留，无页面脚本错误。

受影响 Ruff、JS 语法／ESLint／项目配置的类型检查、翻译清单 **5,918/5,918**、diff 通过；HTML **158 文件／3,761 条目**，零待审、诊断和失效记录。新增浏览器用例加入既有 CI 选择，未运行远端 CI。证据 `.omc/eval-artifacts/current-plan/p4-calibration-20261125/`；最终截图与 HTTP 收据 `/tmp/marvis-calibration-browser-final/`。P4-1 仍未整体完成，下一项为有来源的坏定义建议与业务上下文绑定；全部开发计划继续，未推送或发布。

**P4-1 有来源的坏定义建议入口完成（2026-11-25，本地软件验收）**：新增 `reviewed_bad_definition` 固定模板及限定中文／手动表单入口，数据处理、特征分析、建模、策略、Vintage 任务可引用本任务已完成的滚动率步骤与准确输出版本。核验执行记录、原数据字节／登记、CSV／Markdown 产物及工作区版本，再从同一认证数据计算明确的 `MOB m → m+1` 配对；原全期相邻观测矩阵不冒充指定账龄结论。明确声明数值账龄列、来源、首桶为好且其余逾期状态从轻到重、回滚阈值、最小实际转移数和候选用途，不由模型补假设。

分别展示实际转移数、计数／起始余额分母、缺一期／缺状态排除数和回到更好状态比例。无分母、小样本、等于阈值和无候选各自保留；不得跨缺期配对，加权溢出拒绝。确认后只生成候选，不修改标签、活动数据或业务口径；采用仍走现有标签构造的完整语义确认。来源声明仍为 unverified，标签成熟度 unknown，单月观测不证明永久不再回好。旧自由矩阵 Tool 调用保持兼容，新分支拒绝混入自由矩阵。

新入口／旧标签与滚动率回归 **122 passed／157.25 秒**；补充真实跨任务、发布期间漂移、余额溢出及模板／语义／结果消费者 **146 passed／60.60 秒**；最后结构化请求否定／混合指令定向 **4 passed／19.23 秒**（与主组有重叠，不混加）。Agent／手动实际 Chromium → HTTP → 审阅 → 开始 → 独立确认 → ToolRunner → 结果／重开 **2 passed／48.47 秒**，每任务一次执行；页面状态完成，M1 回滚比例 0.5、M2 候选与手算一致，原数据及工作区不变，零页面脚本错误和 HTTP 错误。双遍语义与 critic／summary 为合成夹具，非托管模型验收。首轮测试发现并修复结构化请求附带“不要生成”仍可建审阅的问题；其余测试夹具错误与失败日志保留。

受影响 Ruff、JS 语法／ESLint／配置内类型检查、翻译清单 **5,941/5,941** 与 diff 通过；HTML **159 文件／3,771 条目**，零待审、诊断和失效记录。保留原扫描器和合同；58 条旧应用调用按完整差分核对，2 处新选项组合逐值转义。浏览器用例加入现有 CI 选择，未运行远端 CI。证据 `.omc/eval-artifacts/current-plan/p4-bad-definition-20261125/`，最终浏览器收据和截图 `/tmp/marvis-bad-definition-browser-final/`。累计 14 项新入口本地闭合；业务上下文绑定及重叠工具处置继续，P4-1 和全部计划未整体完成。未推送或发布，不作历史业务／生产验收声明。

**P4-1 独立业务上下文入口完成（2026-11-25，本地软件验收）**：`strategy_bind_business_context` 固定模板通过策略任务结构化请求、限定中文及「更多操作 → 业务上下文」进入原 PlanDriver／ToolRunner。用户明确选择本任务原生 V2 样本包及准确内容版本，平台从生产登记补齐成员和设计完整引用并重放认证；失效或非当前工作区版本不列入选项。业务线、决策环节、总体、责任来源、风险分区、声明标签来源及用途确认由用户提供；未提供项不从模型或文件推断。切换样本清空旧声明，空分区不可提交。

计划审阅和原 manifest 的独立人工决策门均保留；准备、发布审阅事务和执行时复核来源。缺参、否定、混合指令、跨任务、内容变化、工作区过期、取消和新请求误入旧确认门均不写绑定。可选标签生产收据须覆盖准确成员；无收据的 observed 仍显示“用户声明／观察标签来源未获认证”，有收据只认证与登记标签生产者的成员一致性，不升级为外部真实标签或因果证据。结果在对话流展示声明、样本完整引用和产物；只保存不可变声明，不改变数据、标签、指标，也不自动采纳模型或策略。

入口／来源／前端状态 **29 passed／100.61 秒**，包含真实标签收据完整覆盖与缺成员拒绝；最后错误提示恢复消费者 **5 passed／0.54 秒**（与主组有重叠，不相加）。旧业务生产者／策略诊断／开始路由 **73 passed／191.89 秒**；模板／语义路由／展示消费者 **143 passed／52.39 秒**。Agent 与手动两条实际 Chromium 1440×1000 → localhost HTTP → 审阅 → 开始 → 独立确认 → ToolRunner → 结果／重开通过，每任务一次执行、一个新业务声明产物，源数据与工作区版本不变。表单中英往返保留用户值；修复分区选项漏译、布局及字段补齐后旧错误残留。最终浏览器 **2 passed／57.02 秒**，零页面脚本或 HTTP 错误；目录／编译器与末项入口定向 **97 passed／28.07 秒**（与前述入口组有重叠）。受影响 Ruff／JS／ESLint／配置内类型检查、翻译清单 **5,973/5,973**、生成合同零漂移与 diff 通过；HTML **160 文件／3,771 条目**，零待审、诊断及失效记录。语义双遍及 critic／summary 为合成夹具，不是托管模型或历史业务验收。

浏览器用例加入现有 CI 选择，未运行远端 CI。证据 `.omc/eval-artifacts/current-plan/p4-business-context-20261125/`，最终浏览器收据和截图 `/tmp/marvis-business-context-browser-delivery/`。累计 15 项新入口本地闭合，余下 9 项重叠能力继续逐工具确认复用或差异接线；P4-1 和全部开发计划仍未整体完成，未推送或发布。

**P4-1 九项重叠能力复核（2026-11-25）**：Excel 导入、字段信息和字段对齐复用现有上传／数据工作区／JOIN 诊断入口，不新增重复模板。读取当前实际调用链，确认 `ingest_sheet`、登记列画像及 `ColumnAligner.propose_keys` 的复用；任务所属预览、脱敏、内容漂移拒绝、多 sheet 事务、JOIN 独立确认与真实下载分别验证。

其余六项不能用现有通用能力直接结项：格式清理缺字符串操作；独立去重缺“仅删完全重复、保留同键冲突”的语义；单变量分箱缺方法／单调配置入口；PSI 缺显式任意两总体入口；相关诊断缺独立 Spearman 入口；日期衍生虽共用 recipe 核且有 slots API，尚缺可用的日期请求／手动入口。逐项差异、最小设计及验收写入 `docs/superpowers/specs/2026-11-13-tool-workflow-reachability.md` 末节；下一项先补现有受治理加工的格式／去重差异。

HTTP 复用检查 **22 passed／7.74 秒**；API／前端消费者首轮 **20 passed、1 failed／13.64 秒**，失败仅为 JOIN 完成文案旧词序。测试改验 1:1 提示及实际下载 Parquet 的 50 行、原标签和逐户 balance 对应，原产品逻辑不变；最终该对话场景 **1 passed／11.35 秒**，含实际执行、下载竞态、重开恢复和内容漂移拒绝。集合有重叠，不混加；受影响 Ruff/diff 通过。本轮未修改 UI，也未新增浏览器验收。证据 `.omc/eval-artifacts/current-plan/p4-overlap-20261125/`。当前原 24 项为 **15 新入口＋3 复用处置＋6 待实现/验收**；P4-1 仍未整体完成，未推送或发布。

**P4-1 格式清理与保留冲突去重差异闭合（2026-11-26，本地软件验收）**：复用 `dataset_transform`／`data_ops.transform_dataset`，增加 Unicode 首尾空白、大小写三种固定字符串操作，以及“按全部字段仅删完全重复行，再按指定键报告并保留冲突”的操作。逐列保留非空数／变更数，去重保留原始顺序、NULL 与同键异值记录；报告安全删除数、冲突组／行／字段及缺失键组数，不在消息或审计中写原始冲突键值。旧显式 cast 与排序选行去重保持原合同，不将自动日期猜测或默认 first/last 混入新操作。

限定中英文请求先展示来源版本与有序步骤，再由用户开始后经原 Validator／ToolRunner 生成不可变新数据、血缘与证据并切换活动数据；取消、来源／工作区变化及发布审阅时换源不能写结果，原数据字节保留。手动模式补「更多操作 → 数据清理」选择面板，数据处理、特征分析、建模、策略四类任务的真实 HTTP 均已通过。手动开始按钮复用带版本确认的对话通道；Agent 保留双遍语义核对。新增表格使用平台标签提示，字段名与用户请求不随中英切换改写；流程完成明确不等于冲突解决。

相关加工与旧行为回归 **94 passed／54.77 秒**；最终换源、前端状态／启动绑定／渲染 **31 passed／21.95 秒**；四类任务 HTTP、取消／换源／否定和发布回滚 **9 passed／28.62 秒**。集合重叠不混加。最终真实桌面浏览器 **2 passed／42.12 秒**，零页面／HTTP／控制台异常；受影响 Ruff／JS／ESLint／配置内类型检查、翻译 **5,995/5,995**、diff 通过，HTML **161 文件／3,771 条目** 零待审／诊断／失效记录。详细证据见 `.omc/eval-artifacts/current-plan/p4-cleanup-20261125/DELIVERY.md`；包括审阅前零执行、实际工具／下载数据、来源保留、冲突可见、中英往返及刷新后一次执行。浏览器语义和总结为合成夹具，不是托管模型准确率或业务验收。CI 选择已加入浏览器用例，未运行远端 CI。原 24 项现为 **15 新入口＋3 复用处置＋2 差异闭合＋4 待实现/验收**；余下单变量分箱、两总体 PSI、独立相关诊断及日期衍生入口继续，P4-1 与全部计划未整体完成，未推送或发布。

**P4-1 三项独立特征诊断完成（2026-11-26，本地软件验收；日期衍生入口仍未做）**：单变量分箱（开发人员先完成，本轮复核并修接线）、任意两总体 PSI、独立相关性诊断三项共用一套受治理入口：同一请求合同（按 `operation` 区分）、同一对话意图 `feature_diagnostic`、同一来源与成员认证（`marvis/feature/diagnostic_review.py`），各自一个固定模板和一个手动面板。都是只读诊断，不生成新数据、不改参数。

- **两总体 PSI**（`feature_diagnostic_compute_psi`）：基准和比较人群都必须按"字段 + 原值列表"显式声明，声明的取值必须在数据里出现（不做模糊匹配）；两组成员完全相同直接拒绝，不再出现"全集比全集 PSI=0"的假稳定。分箱按基准人群等频切、缺失独立成箱，口径与平台 `feature_psi` 一致，分箱明细逐项贡献之和与平台 PSI 相等，否则不发布。任一人群行数低于用户声明的下限、或基准取值不足两类时给"未计算"和原因，不给数字。两组重叠行数单独显示。
- **相关性诊断**（`feature_diagnostic_correlation`）：显式声明 2-50 个数值特征、Pearson 或 Spearman、阈值、最少成对行数，以及"本数据全部行"或一个人群。成对样本不足、一侧为常量时相关系数为空并写原因，不沿用旧矩阵把未知写成 0。VIF 始终是线性回归、只用全部特征都不缺失的行，完整行不足时为空（旧 `vif()` 在没有完整行时会返回 0.0，本入口在调用前拦下）。不删除任何字段。
- 限定中文：`发起两总体PSI；数据：…；特征：…；基准人群字段：…；基准人群取值：…；比较人群字段：…；比较人群取值：…；分箱数：…；每个人群最少行数：…`，`发起相关性诊断；数据：…；特征：a、b；相关方法：斯皮尔曼；相关阈值：0.8；最少成对行数：3；样本范围：全部行`。缺项、未知字段、否定、提问一律不建计划，不填默认值。带类型的请求，正文的诊断类型必须和开始口令一致。
- 测试：核心计算（手算 PSI、Pearson/Spearman 差异、空相关、VIF 口径）、真实 HTTP 审阅→开始→工具（三类任务、来源/工作区变化、否定、参数篡改、跨诊断复用审阅）、限定中文编译，以及 4 个真实 Chromium 场景（手动/Agent × PSI/相关性，含中英往返、刷新后不重复执行、零页面/HTTP/控制台异常）。浏览器用例已加入 CI 列表，未跑远端 CI。

**P4-1 三项诊断补验（2026-12-01，本地软件验收）**：在当前工作树重新执行单变量分箱、任意两总体 PSI、独立相关性诊断的完整入口检查，核心/HTTP/状态 **141 passed**，原特征/模板/语义路由 **191 passed**。修正审阅卡片未应用显示口径的问题，混合键值表只翻译明确标记的平台单元格，用户字段与标签来源保持原文；相应表格消费者最终 **80 passed**，三类任务的最终 HTTP 与表格消费者 **88 passed**（集合重叠，不合并计数）。六条实际 Chromium（手动/Agent × 三种诊断，1440×1000）通过，覆盖中英审阅与结果、一次真实执行、刷新恢复、源数据和工作区不变，零页面/HTTP/控制台异常。语义路由与总结使用合成夹具，不代表托管模型准确率。受影响 Ruff、JS/ESLint、项目配置的类型检查、翻译清单与 diff 通过；HTML 163 文件/3,771 条目，零待审、诊断或失效记录。证据与截图已保存在 `.omc/eval-artifacts/current-plan/p4-feature-diagnostics-20261201/DELIVERY.md`。

原 24 项处置现为 **15 新入口＋3 复用＋5 差异闭合＋1 日期衍生待实现/验收**；P4-1 及完整开发计划继续，未推送、发布或运行远端 CI。日期衍生按 `docs/superpowers/specs/2026-12-01-reviewed-date-derivation.md` 推进：显式解析格式、无效日期处理及参考时间，另存不可变新数据，选择并保存后才切换活动数据。现有月份算法为整日差除以 30.436875 后向下取整，须明确披露，不冒充日历完整月差。设计文档不是实现验收。

**P4-1 日期衍生与逐工具处置完成（2026-12-01）**。手动与 Agent 入口均可审阅并执行月份提取、日期差和月数派生。解析格式、无效值处理、输出名与参考日期由用户指定。月份差采用整日差除以 30.436875 后向下取整。结果卡提供新数据及冻结参数，两条桌面流程均验证下载、重放、刷新后只执行一次，以及选择并保存才切换活动数据。自定义输出名保留上游已知时间依赖。

核心与兼容用例 38 项、HTTP 15 项、导出相关组 39 项、真实 Chromium 2 项通过，各组有重叠。HTML 164 文件、3,773 项，零待审或错误。原审计的 24 项现为 15 项新增入口、3 项复用、6 项差异已补齐。语义响应用合成夹具，历史可得性和机构业务效果须另行验证。原始结果及截图见 `.omc/eval-artifacts/current-plan/p4-date-derivation-20261201/`。

**P4-2 逐户原因码完成（2026-11-23，本地软件验收）**：二分类评分卡按中性 WOE=0 分值贡献、LightGBM／XGBoost／CatBoost 按 Tree SHAP 原始 margin 提取不利 Top N；校验完整贡献加参考值与实际预测一致，保留其余贡献和及残差。打分和解释共用一次冻结预处理后的矩阵，模型身份绑定实际加载的文件快照；已处理报告不二次回放。字典 importance 仍必填，未知类别与缺失分开，缺安全文案明确标记，不让 Agent 编写逐户原因。

评分 Parquet、报告逐户表及 CSV／Excel 导出读取同一证据；JSON 保留数据、模型、预处理与字典哈希。来源哈希＋原行序不依赖重复索引；过滤推断标签后保留源位置。原报告 score 不匹配实际模型分时保留原分数、撤除归因；校准后分数与未校准解释分开标示。新增产物与评分／单份报告审计同事务发布，失败保留原产物；任务下载核验哈希。三个报告模板显式取 Top 3，对话展示摘要与可点击下载，用户标签不随中英切换被翻译。使用说明见 `docs/model-reason-codes.md`。

主定向 **92 项通过／85.31 秒**；后续多模型／显示本地化 **3 项通过**，未知类别与缺失区分补修后输入／纯核 **58 项通过**，新增写产物权限声明后 manifest／真实评分报告再验 **3 项通过**。原评分／报告／预处理／下载消费者首次 **117 过、2 个旧夹具外键错误**；修为创建前固定测试任务 ID 后相关特征／回放 **72 项通过**，未关闭外键约束。消息消费者 **24 项**、表格与语言消费者 **94 项**通过；这些集合重叠，不相加。真实评分卡／XGBoost经过 ToolRunner、Parquet／CSV／Excel／报告回读、任务 API 下载逐字节核对；校准与不支持模型、字典归属、列冲突、前后发布失败回滚均覆盖。前端 **7 项通过（含 3 个实际桌面 Chromium 场景、9 次夹具下载与中英往返）**，旧下载／语言／折叠消费者 **21 项通过**；浏览器下载响应为合成载体，后端授权与真实文件由独立 API 检查证明。

受影响 Ruff、JS语法、ESLint、typecheck、翻译库存 5,680／5,680、diff 通过；HTML 全树 151 文件／3,686 点／2,101 审阅，零待审、诊断或失效记录，139 条原记录精确复核迁移、9 条新增、1,953 条保留。SHAP 依赖最小加锁，Intel macOS 单独使用 NumPy<2.4，15 组 marker／12 组 wheel 验证通过；安装时意外覆盖的 sklearn 已恢复原 1.9.0，前后旧包版本／来源不变，仅新增 SHAP／slicer，恢复证据保留。完整来源哈希、成功／失败日志及依赖记录：`.omc/eval-artifacts/current-plan/p4-reasons-20261123/`。

不支持的模型／方向明确不可用；解释不是审批、因果、公平或合规结论。超大样本沿用任务资源与独立 Excel 导出行列限制，不声称常量内存流式 SHAP；实时 PMML 仍归 P4-7。未运行远端 CI、未发布或作历史／机构生产验收。

**P4-3 独立调度命令完成（2026-11-16）**：`python -m marvis operations-tick --workspace <既有目录>` 在独立进程运行一次有界调度与通知重试，不启动 HTTP 或守护调度循环。CLI 与应用共享受信 Tool runtime 装配、治理／执行环境／actor binding 和同一 SQLite 租约。错误输出仅稳定代码，JSON 仅计数，路径拼错不会创建空工作区；发生执行或通知失败返回非零。

`serve --operations-scheduler external` 明确关闭应用内监控循环，保留默认 embedded 兼容模式。实际桌面对话框显示外部调度模式，不把本机循环状态、旧巡检时间或旧错误当作外部进程证据。31 项命令／独立监控检查通过（22.39 秒），包含真实 ToolRunner 与 SQLite 产物、停止进程后补投通知、既有租约不抢占；50 项相关监控／通知／应用消费者通过（41.00 秒），1 项真实 Chromium 中英往返通过（5.71 秒），截图已检查。上述集合有重叠，不相加。JS语法／ESLint／typecheck、受影响 Ruff/diff 通过；HTML guard 144文件／3,674条目／2,092审阅，零待审/错误，74条精确owner/expression仅更新经过复核的状态显示依赖。

运行说明见 `docs/operations-worker.md`，归档 `.omc/eval-artifacts/current-plan/p4-operations-tick-20261116/`。没有安装或启用任何真实 cron/launchd/Windows计划任务，没有向外部发送通知；SMTP／企业IM适配器与外部收据仍继续开发，P4-3整体未完成。

**P4-3 外发通知完成（2026-11-23，本地软件验收）**：显式工作区配置支持验证证书的 SMTP TLS／STARTTLS、飞书文本机器人及通用 HTTPS webhook。只发送现有脱敏通知白名单；URL／凭据只从环境引用读取，禁重定向与隐式代理，错误账本只写稳定代码。应用与独立命令共用租约续期、每通道重试及不可变回执；先保证应用内通知可用，一个坏通道不阻断健康通道。首次尝试冻结目标，旧通知不能随配置改变重新绑定，首次无法解析的目标也不自动重绑；新通知可采用修好后的配置。

独立审查发现并修复三处边界：全量端点解析阻断健康通道、最终重试崩溃遗留 sending、失租后仍开始下一通道。过期 attempt 结束为 unknown，迟到确认独立留痕且不恢复租约；已确认通道重试跳过。operations v3→v4 升级原子回滚，旧 DDL 保留；角色保护的周期 API 返回送达尝试与回执。首次尝试前尚未绑定目标的通知使用该次运行配置，不承诺通知创建时已冻结路由。

最终通知／TLS传输／迁移组 **39 passed / 10.77s**，随后补充失效租约不能冻结目标的 **2 项通过**；既有调度／通知／仓库／API／独立命令等 **63 passed / 88.37s**，与前组重叠，不相加。真实本地 SMTPS、HTTPS 拒收后重试、重定向拒绝，以及独立 CLI 子进程发送→授权 API 读回执均通过。新子进程测试初轮缺必填重试配置失败，已修复夹具并保留原日志；受影响 Ruff/diff 通过。证据及源码哈希在 `.omc/eval-artifacts/current-plan/p4-outbound-20261123/`，配置与协议边界见 `docs/operations-worker.md` 和 `docs/superpowers/specs/2026-11-23-operations-outbound-delivery.md`。

上述确认仅表示 SMTP 服务器或 webhook 服务接受，不是最终收件或人工已读；崩溃后的重试可能重复投递。没有向真实收件人发消息、没有安装系统定时任务，未验证外部供应商账号／机构生产环境；飞书签名校验型机器人尚未配置支持。P4-3 的本地软件能力闭合，实际投产另行配置验收。

**P4-5 贷后三项本地软件验收（2026-12-01）**。预警按账户与观察时点汇总评分阈值及行为规则的命中、未命中、未知状态，评估只计入截至指定日期已成熟且可知的标签。调额按已审阅规则顺序和已用余额下限，逐币种比较同一批账户的额度与可用余额；提供完整 PD、LGD 和使用率时另出情景风险。两者均将逐户明细存为任务产物，对话只呈现汇总。

催收评分卡分别支持滚动恶化概率、达到回款目标的概率和连续本金净回款率。分期冻结观察窗口、标签截止和账户成员；净回款引用原生账本收据并扣除冲正。训练期拟合的变换、模型和分段保持冻结，验证和 OOT 分期报告模型表现及排除原因。登记模型、评估报告与逐户评分同事务发布；评分原因和模型方向随结果留存。普通 Agent 可按已登记的催收口径材料发起，手动面板可选择各期队列和特征来源。两条入口都要求明确开始和确认。

预警、调额及催收共 **8 条真实桌面 Chromium 流程**通过，覆盖各项的手动和 Agent 入口、三种催收目标的手动训练、下载、刷新和中英切换。催收页面验证 6 个 OOT 评估样本及 6 个应用评分。预警和调额核验实际逐户文件分别含 6 行、4 行；两个 HTTP 入口核对三件套下载与另一 maker 的权限。相关组包括催收建模/结果口径 18 项、预警调额入口与表格展示 86 项、来源权限/产物/原生执行 72 项通过，集合重叠。HTML 检查 166 个文件、3,775 项，零待审或错误。证据归档于 `.omc/eval-artifacts/current-plan/p4-5-post-loan-20261201/`。账户和模型评估数据均为合成样本，Agent 的语义响应使用夹具。真实账户效果、外部评分来源、历史可得性与机构生产使用尚待独立验收。

**P4-6 四步本地软件验收（2026-12-01）**。按期利润 `profit.v3` 采用等额本金摊还、违约停息、提前结清和资金占用。启用时需声明 PD 观察月数、提前结清概率及使用率。历史计算仍按其版本回放。策略请求、cutoff、定价矩阵、影响立方体、候选池和测算采用同一逐期口径。报价响应从登记的报价样本估计提款概率和已提款户使用率，在已观察报价范围内测算；这属于观察性估计。

实验登记冻结资格、分配单位、组别比例、样本量、功效和停止规则，经独立复核后发放逐户分流回执。反馈用实际执行及资金来源与回执对账，展示各组覆盖。完整性条件满足后计算预注册指标，同时可将带来源的结果登记为下一轮数据。在双臂联验中，每臂 2 个随机单位，冻结实收利润分别为 200 分、140 分，人均差为 −30 分；资金来源尚未关闭时没有发布差额。下载的下一轮 Parquet 与登记哈希相符，策略退役后仍可读取原分配回执。

现金流、响应和调用入口相关 64 项、请求编译与定价组 97 项、联合链路及兼容组 40 项分别通过，集合有重叠。运行入口见 [操作手册](../runbook.md)，可重现用例为 `tests/test_closed_loop_decision_economics.py`。本地单生产槽分批激活两份获批策略，测试时钟推进观察窗，账务及样本均为合成。真实业务中的分流执行、观察期成熟、外部资金对账及总体效果须独立验收。

**P4-7 本机评分服务验收（2026-12-01，提交 `f2501f74`）**。批量请求绑定任务内已登记的二分类模型、原生生产凭据、PMML 和数据版本，每行输出原生分、指定 PMML 分、匹配结果及可用的原因码。批次和逐行文件可按权限恢复。同批次全部匹配、选择正类概率且 PMML 可以独立评分时，开放本地单笔预测。接口及范围见 [模型评分与原因码](../model-reason-codes.md)。

本机两个独立 CLI 进程完成了真实 HTTP 验证。两次并发提交均成功且只登记一份批次。合成评分卡 240 行均达到六位小数一致，最大绝对差 8.33×10⁻¹⁶。移开原始 PMML、结束首进程并冷启动后，下载文件逐字节一致，冻结 PMML 仍能处理单笔请求。4 项 HTTP/JVM 回归和 24 项迁移与兼容回归通过。证据在 `.omc/eval-artifacts/current-plan/p4-7-scoring-20261201/`。机构接入、真实模型覆盖和生产吞吐尚待验收。

### 界面与体验改进点（2026-11-12 补充，U1-U17）

**方法**：把真实工作区的数据库和小文件复制到 `.omc/frontend-review-ws`（不含大数据文件，不含大模型配置，所以不会发起任何模型调用），用 `main` 的代码起服务，在 1440×900 下逐屏截图看了首页、五类任务（Agent 建模、Agent 验证两个、Agent 特征分析、手动策略）、只看结果、检查器、任务信息浮层、悬停卡、删除确认、监控通知、设置菜单、系统设置四页，以及深色模式。截图 45 张和截图脚本在 `.omc/artifacts/frontend-review-2026-11-12/`（含真实任务内容，只留在本机，不入库）。

三点限制：

- 看的是 7–9 月的历史任务。卡片、表格、步骤栏的画法是当前代码的；对话里的文字是当时生成的，当前版本生成的可能已经不同。涉及文字内容的条目，我在当前代码里确认过还有对应字符串的才写 [已核实]，其余标 [历史内容]。
- 副本里没有大文件，所以"读取失败""产物卡没出现"这类现象可能是副本造成的，都单独注明了。
- 没有配置大模型，没能看到一轮正在进行的对话、确认门的可操作状态和流式输出。这部分要等 P0-1b 一起看。

**做得好的，建议保持** [实测]：首页的构图和七个工作流图标是一套语言；深色模式和浅色一致，没有发现漏改的颜色；Agent 的长段解读（总体判断、压力测试风险）的加粗、分点、编号排版清楚；PMML 打分测试卡是键值卡的好样板；报告文案卡、删除确认弹窗、任务悬停卡都干净。下面的条目里有好几处，做法就是"向这几个样板看齐"。

**一览**：

| # | 位置 | 问题 | 建议排在 |
|---|---|---|---|
| U1 | 结果卡片 | 表格里直接出现 Python 字典原文、16 位小数、本机绝对路径、哈希和内部工具名 | 先做 |
| U2 | 对话流 | 同一份结果连着显示两遍，样式和宽度都不一样 | 先做 |
| U3 | 步骤栏 | 完成的步骤加了删除线；文字被硬切；完成信息重复三层 | 先做 |
| U4 | 侧栏 | 任务名只看得到前 10 个字，十几个任务看起来一样；当前任务不在可见范围（做法已定：中间省略） | 先做 |
| U5 | 状态 | 模型验证批次仍显示"需复核"，D-11 没有覆盖到批次（已在真实工作区确认） | 先做 |
| U6 | 结果卡片 | 每张卡都带筛选框和"N 行 · M 列"；表格右侧被切掉没有提示 | 其次 |
| U7 | 对话流 | 一个建模任务的对话有 43 屏高，打开时停在第一条消息（做法已定：折叠成一行，打开停在交付卡） | 其次 |
| U8 | 对话流 | 阶段标题叠三层；同一条失败提示连发三次 | 其次 |
| U9 | 文字内容 | 对话里出现工具名、状态码、32 位任务号；建模任务里说"继续验证" | 其次 |
| U10 | 记忆引用 | "本次参考的历史记忆"整段挂在每条回复下面，里面是内部键 | 其次 |
| U11 | 策略工作台 | 原生下拉框、红色虚线框、同一个错误显示两处、英文原文、中英混排的标题 | 其次 |
| U12 | 首页和输入框 | 示例句被切掉一半；首页和任务页的输入框底栏排法不一样；"高"看不出是什么 | 其次 |
| U13 | 监控通知 | 点开先看到"绑定当前会话身份"表单和红字"后台状态未知"（做法已定：单人时自动绑定配置人员） | 其次 |
| U14 | 检查器 | 名字看不出用途；打开只有一项 | 随手 |
| U15 | 系统设置 | 同一句说明重复三层；"点击下方"但按钮在右上；插件说明是英文 | 随手 |
| U16 | 下载卡 | 每行的标签和按钮文字重复 | 随手 |
| U17 | 任务信息浮层 | 两句话意思重复；写着"查看右侧报告"；显示本机绝对路径 | 随手 |

#### ✅ U1 结果卡片里的原始数据（2026-11-15）

**现象** [实测，Agent 建模任务]：

- "最优超参""候选实验"这类卡片，单元格里是 `{'max_iter': 1000, 'solver': 'lbfgs', …}` 这样的字典原文；指标是 `'train_auc': 0.7474226804123711`。卡片是三列键值布局，这些内容被挤成又窄又高的一条，一张卡占一屏多。
- "模型交付"表里，产物一列是 `<本机绝对路径>/workspace/tasks/<任务号>/modeling_artifacts/artifact_<哈希>.monitoring_policy.md`，行名是 `export_pmml`、`handoff_to_validation`、`create_challenger_backtest`，状态一列有的是红色的"未通过"标签，有的是英文 `succeeded`，值是 32 位哈希。
- "算法可用性"表的说明列是 ``recipe target family does not match `binary` ``；"建模规格"里选择指标一格是整句英文。这两处当前代码已有中文标签表（`marvis/agent/presenters/display_labels.py`），新任务可能已经是中文 [历史内容，新任务未验证]。
- 策略任务的表头是 `rule_id`、`entry_id`，单元格是 `candidate-rule-075fafe9…` 这样的长编号。

`DESIGN.md` 明确写了"不把 JSON 作为默认的用户可见结果"。业务人员看不懂这些，也不需要看。

**做法**：

1. 后端的展示层给每个单元格带类型，前端按类型画，不再把值直接转成字符串。先定 6 种：数字（按列给小数位，默认 4 位）、状态（统一成一种标签，文字走标签表）、文件（只显示文件名，带下载或打开）、编号（显示前 8 位，可复制全文）、键值组（画成卡片里的小键值表）、文本。
2. 前端 `js/v2/workflow_widgets.js` 和 `js/metric-tables.js` 遇到没带类型的旧数据时兜底：值是对象或看起来像字典字符串的，折叠成"查看明细"，不直接铺开。
3. 键值卡里超过约 40 个字符的值独占一行，不放进三列格子。
4. 表头和行名一律走标签表；没有标签的工具名不出现在卡片里，放进"查看明细"。

**验收**：

- 用现有 e2e 建模任务的产物渲染一遍：页面上不出现花括号字典、超过 6 位小数的数字、以 `/` 开头的绝对路径、不带"复制"的 32 位十六进制串。把这四条写成一个渲染测试。
- 同一张"最优超参"卡，改动前后的高度各截一张图。

**实施与验证**：新增六类单元格展示契约，原始行列与展示标签分开保存；历史消息只在读取时补齐，不改写存储。文件展示真实文件名并复用任务授权下载，编号缩写并可复制；键值组分项排版，超出展示上限仍可查看完整明细，旧字典默认折叠。动态分组列、特征名、字段引用和区间通过明确来源保护，中英文切换及英文 API 均不改写用户数据。文件下载沿用认证和完整性检查，并保持代理部署路径。

独立复核发现并修复了原始字段误判、截断明细不可访问、旧区间误折叠、用户名称误加推荐标记，以及显示舍入影响 PSI 风险分级的问题；分级、阈值与色带使用原始数值，仅文字采用展示精度。最终相关后端 **79 passed / 3.76s**；前端单元、指标和驱动表格专项 **31 passed / 3.28s**，既有消费者修复后 **181 passed / 18.97s**（这些运行有重叠，不相加）。实际 Chromium 浅深色 **2 passed / 5.25s**，原表格控件与宽度专项合计 **4 passed / 8.67s**；确认四项可见内容约束、复制全文、带认证的下载、中英文往返与用户字段原样保留。

使用原评审的合成建模任务，冻结改动前资产与同一份历史产物，最优超参卡高度 **906.28 → 704px**；已检查同卡及完整页面截图。补修嵌套表格网格的最小宽度，避免展开后超出内容列。证据归档在 `.omc/eval-artifacts/current-plan/u1-u7-20261115/`；验证为本地 API 与实际产品 DOM，不代表真实模型、业务材料或发布验收。

#### ✅ U2 同一份结果显示两遍（2026-11-15）

**现象** [实测，Agent 验证任务]：开"只看结果"后最明显。"材料识别"先以旧的证据区样式出现（绿色标签一排，下面五行灰底条，左右撑满对话区），紧接着又以结果卡片样式出现一遍（灰色卡片，缩进到头像列之后），内容一字不差。旧样式那一段比消息和卡片左右各宽出约 43 像素，UI-17 要解决的"左右留白不对称"在这里又出现了。

**做法**：验证任务的证据区（`renderScanResult`、`renderValidationResult` 等，`app.js:5104` 起）和结果卡片（`js/result-cards.js`）是两套画法。每个阶段只保留结果卡片这一种，旧的证据区只在手动模式的文档画布里用。对话区里所有块共用一个内容宽度。

**验收**：Agent 验证任务从头滚到尾，每个阶段的结果只出现一次；任意一块内容的左右边界和消息文字的左右边界对齐（用 DOM 量，不靠目测）。

**实施与验证**：Agent 模式中的材料识别与评分证据采用统一结果卡外壳，指标卡沿用现有渲染器；三类区域与消息正文左右边界差均小于 1px。保留唯一的实时字段确认和 Notebook 信任控件，手动模式仍用原文档画布。重跑后的旧证据默认折叠，只读且无重复 id；同一指令的独立重跑分别保留，乐观消息只与其服务端替代记录合并。消息与新证据同一轮刷新时先保存旧证据；重载历史不会用最新证据伪造过去快照（旧记录正文仍保留）。

U2/U8 最终主回归 **20 passed / 13.69s**，包含 5 个真实 Chromium 场景、4 个隔离消费者、3 个既有增量渲染场景和 8 个 T1 消费者。补充中英文往返 **4 passed**，另 1 项因测试服务仍返回旧消息而失败；修复测试服务记录后该项 **1 passed / 3.03s**。DOM 几何、原始消息不变、实际控件提交、浅深色截图和日志见 `.omc/eval-artifacts/current-plan/u2-u8-20261115/`；已查看浅色正常与深色新结果界面。已加入浏览器 CI 清单，远端 CI 未运行。

#### ✅ U3 步骤栏（2026-11-12）

**现象** [实测]：

- 完成的子步骤同时有绿色对勾、加粗和删除线（`css/execution-workspace.css:1075` 等）。删除线通常表示"取消了"或"作废了"，而且划掉之后字更难认。
- 右侧文字被硬切，没有省略号：`划分tain、test、oot 5 cells · 4`、`RMC_SCORE_FN 全量打分 1 c`。
- 单位是英文 `cells`，单数也写成 `1 cells`（`app.js:4205`）。
- "完成"说了三遍：顶部"全部完成 / 4 步完成"、每个阶段"阶段任务 · 3/3 完成"、每一行的对勾。
- 建模任务的阶段说明是"切分样本、选择建模规格、特征筛选等 5 个子任务"，下面紧跟着就是这 5 个子任务的列表。

**做法**：去掉删除线和加粗，完成的步骤只用对勾加次要文字色。步骤名单行省略，耗时靠右对齐固定宽度。`cells` 改成"N 格"或干脆只留耗时。全部完成后阶段行不再写"3/3 完成"，折叠成一行；阶段说明里重复子任务名的那句删掉。

**验收**：三类任务（验证、建模、策略）的步骤栏在完成状态下各截一张，没有删除线，没有被切掉半个字的行，没有英文单位。

**实施与验证**：验证与计划阶段统一用阶段标题直接展开/收起，完成默认折叠，用户已选择的展开状态在任务内保留。子步骤去掉完成/跳过删除线和加粗，标题单行省略并带完整 title，耗时定宽靠右；中文 `N 格`，英文按单复数显示 cell/cells。删除 N/N 完成与重复列子任务名的说明。真实 Chromium 6 项通过（验证/建模/策略、耗时刷新节点稳定、展开跨语言保留），相关静态/行为 11 项及 Ruff/JS/diff 通过。1600×1000 三类截图已检查，保存在 `/tmp/marvis-u3-rail/`；采用完整产品页面与受控 API，只证明前端呈现和交互，不代表各 workflow 的业务验收。

#### ✅ U4 侧栏任务名（2026-11-12）

**现象** [实测]：

- 默认宽度下任务名只显示约 10 个字符。多模型批次的名字都是"日期 + 模型验证批次 + 个数"，于是侧栏里连着七行都是"2026-08-19 模型…"，要逐个悬停才能分清。e2e 任务也一样，全是"UIE2E-20260729…"。
- 名字右边给悬停才出现的删除按钮留了位置，平时空着。鼠标移上去时名字还会再缩短两三个字。
- 用链接或刷新进入任务后，侧栏停在列表顶部，选中的那一行不在可见范围里，看不出自己在哪个任务。

**做法**：

1. 删除按钮不占位，悬停时盖在状态点的位置上（UI-12 当时是让出位置，这里改成复用同一个位置）。名字因此多出约 4 个字。
2. 选中任务变化后，把那一行滚到可见范围（`scrollIntoView({ block: "nearest" })`）。
3. 名字放不下时从中间省略，头尾都留着（2026-11-12 定，用户交给我定）：`2026-08-19 模…(2个模型)`、`UIE2E-2026…METHODS-B`。名字本身一个字不改，批次命名规则和"侧栏与中间任务名一致"都不动，只是省略的位置从末尾换到中间。访达对长文件名也是这么做的。实现上把名字拆成两段：前段可收缩、带省略号，后段固定取最后 6 个字符、不收缩；放得下时两段连在一起，看不出拆过。
4. 同一天再建一个同名批次时，新批次的名字末尾加序号（`2026-08-19 模型验证批次 (2个模型) · 2`），这样尾部也能分开。只对新建的任务生效，旧任务不改名。

没有采用的做法：侧栏省掉年份（侧栏和中间的名字会不一样，违反已定口径）；改成两行（已定只显示一行）。

**验收**：默认宽度下，同一天的"2 个模型"批次和"1 个模型"批次在侧栏里能直接分清；任务名显示的头尾合计不少于 14 个字符；刷新后选中行可见；悬停时名字不再变短；侧栏拉宽到名字放得下时不出现省略号。

**实施与验证**：任务名拆成可省略前段与末尾 6 个字符，完整文本、hover 和中间标题保持一致；删除按钮复用状态点的 24px 区域。选择变化时滚动到可见范围，轮询不抢回手动滚动位置。批次编号在同一数据库写锁内生成，新增同名批次得到 ` · 2`、` · 3`，旧名不变，列表/详情/批次计数刷新保留序号。并发创建及存储/API 一致性通过；相关前后端最终 102 项通过，批次仓储与并发创建专项亦通过；首轮唯一失败的旧 Host 预期已同步为拒绝不可信请求。真实 1440×1000 Chromium 验证单行头尾不少于 14 字符、不同模型数可区分、悬停宽度不变、刷新选中行可见和拉宽后无省略；截图在 `/tmp/marvis-u4-ui/`。使用产品页面和受控响应，证明界面呈现，不代表真实业务流程验收。

#### ✅ U5 当前批次交付与风险标色已验收，两行历史 Excel 存在差异

**现象**：副本里看到旧验证任务显示"需复核"、首页"接着做"被它们占满。2026-11-12 用真实工作区（`v3.0.1-local` 启动项，只读浏览）复查，结论分两半 [实测]：

- **单个验证任务：D-11 已经生效，副本里的现象是副本造成的。** `marvis/api_task_payloads.py` 的 `task_payload` 里，`legacy_validation_delivery_complete` 成立时把 `review_required` 显示成"已完成"，条件之一是报告文件存在。副本没有复制超过 1 MB 的文件，报告不在，所以没生效。真实工作区里同一个任务接口返回 `succeeded`。
- **模型验证批次：D-11 没有覆盖到。** 真实工作区里 3 个批次（09-07、08-20、08-19 各一个）接口仍返回 `review_required`，说明是"批次模型验证已完成，存在需人工复核的模型"，侧栏归在"需要你"里，首页"接着做"的三条就是它们。批次状态由子任务汇总而来（`marvis/validation_batch_runner.py:615, 682, 1045`），汇总时仍把子任务的 `review_required` 当成"需复核"；前端 `js/task-status.js:280` 的汇总也是"有一个需复核就整体需复核"。

**做法**：

1. 批次汇总按 D-11 的口径走：子任务报告都已生成，批次就是"已完成"。子任务里的模型风险（分数一致性需复核等）只在批次汇总 Excel、各模型报告和结果卡片里标红。
2. 新批次在 `validation_batch_runner.py` 汇总时不再产出 `review_required`。
3. 旧批次和单个任务一样在展示层映射（照 `legacy_validation_delivery_complete` 的写法加一个批次版），不改库里的历史状态。
4. 前端 `task-status.js` 的批次汇总规则同步：子任务的 `review_required` 在报告已生成时按"已完成"参与汇总。

**验收**：真实工作区里那 3 个批次显示"已完成"、不在"需要你"分组、不出现在首页"接着做"；批次里各模型的风险提示仍在汇总 Excel 和结果卡片里标红；失败和待确认的批次显示不变。

**实施与验证**：现存新批次 runner 已将成功交付记为 `succeeded`，`manual_review` 继续只表达模型风险；失败项仍保留失败/部分失败。本次补齐历史批次的只读完成投影：检查子任务、报告与汇总文件、待确认状态和运行状态，再传递明确的 `delivery_complete`。旧批次仅有 `word_conclusion_generated` 的兼容路径还要求批次生成标记、完整结论及晚于生成消息的有效报告，不接受普通待确认草稿；不改历史库或风险结论。显式文件缺失时，即使模型旧状态是 succeeded，其标签也显示未完成。131 项相关回归通过，标签补修先红后绿，最终相关 33 项通过。真实工作区 3 批只读投影均为 succeeded，库内仍为 review_required、5 个模型的 manual_review 不变。

实际 1440×1000 Chromium 页面用真实 FastAPI GET 路由生成的临时合成工作区 payload 验证：已交付批次移出“需要你”和“接着做”、状态与模型标签完成、风险结论保留；待确认/缺报告/失败仍为待确认/需复核/部分失败。1 条完整旅程通过，页面/控制台错误及写请求均为零，前后任务/批次/消息记录不变；Ruff/JS/diff 通过。截图与结构证据在 `/tmp/marvis-u5-ui/`。未重启或升级真实工作区服务，真实数据仅做只读 API 投影核对，不把夹具页面宣称为线上部署验收。

**压力测试风险标色复核（2026-12-02）**。对三批五个模型的冻结结果逐项核对。22 组压力场景中，后端将 2 个 KS 和 8 个 PSI 判为高风险。原结果卡正确标红这些值，同时把另外 6 个 KS 和 7 个 PSI 错标为高风险。提交 `0ee8d56a` 让结果卡按各指标已记录的压力测试等级显示颜色。使用相同输入在 Chromium 复测，10 个高风险值全部标红，两类误标均降至零。相关回归 33 项通过，集成后的 HTML 插值门禁通过 3,778 项。

三份历史汇总 Excel 中，3 个模型显示高风险并标红，另一个批次的 2 个模型显示低风险并标绿。五个模型的存档风险字段均为高风险。将对应字段交给当前 Excel 导出器，在临时目录生成的五行均为高风险红色。原始数据库、三份工作簿及五份结果文件前后哈希一致。现有材料无法追溯那两行旧结果的生成原因。去标识计数与门禁输出位于本机 `.omc/eval-artifacts/current-plan/u5-stress-tones-20261202/`。

#### ✅ U6 卡片上的控件（2026-11-15）

**现象** [实测]：每张表格卡的标题栏都有一个"筛选当前组件…"输入框、一行"15 行 · 3 列"和一个折叠箭头，6 行的键值卡也有。筛选框是灰色实心块，看起来像禁用的按钮。"N 行 · M 列"对用户没有用。超宽的表格右侧直接被卡片边缘切掉（"需模型风险复核后再交…"），看不出还能横向滚动。表格第二列有一层浅蓝底色，看不出表示什么。

**做法**：行数少于 20 的卡不显示筛选框；多于 20 行的把筛选收成一个图标，点了再展开。去掉行列数。超宽表格固定首列，右边缘留半列可见，让人知道可以滚。去掉那层列底色，或者只在排序列上用。

**验收**：建模任务里的卡片标题栏只剩标题和折叠箭头；超宽表格横向滚动时首列不动。

**实施与验收**：20 行及以下不显示筛选；超过 20 行仅显示筛选图标，展开后聚焦输入框，收起时清空筛选并恢复全部行。普通表和键值列表共用过滤行为。卡片与折叠摘要去掉行列数；移除隔列底色和鼠标整列高亮，保留行悬停。宽表首列固定、其他列可横向滚动，默认视口保留右侧不完整列作为继续滚动提示。

原有表格／结果卡 65 项通过，实际桌面浅深主题各一条旅程通过：19／20／21 行阈值、筛选聚焦、单行匹配／21 行恢复、键值列表过滤均核实。宽表 1,400 像素、视口 792 像素，右侧列露出约 66%；横滚 250 像素后首列 x 坐标仍为 316。相邻列背景相同；折叠／筛选前后截图已检查。受影响 Ruff、JS/diff 通过，浏览器用例加入现有 CI 选择；采用真实产品 DOM／模块与合成消息，不代表业务材料验收。日志、截图与来源快照见 `.omc/eval-artifacts/current-plan/u6-20261115/`。

#### ✅ U7 长对话（2026-12-02，负责人确认保留正文展开）

**现象** [实测]：Agent 建模任务的对话区有 38,834 像素高，约 43 屏；手动策略任务 15,879 像素。所有卡片默认展开。打开一个已完成的任务，停在第一条消息，要看结论得一直往下滚，或者去点步骤栏。"只看结果"能少一些，但卡片本身仍然是全展开的。

**做法**（2026-11-12 用户定：两处都做）：

1. **已完成步骤的卡片默认收成一行。** 一行里是标题加两三个关键数字（如"切分样本　训练 288 · 测试 105 · OOT 87"），点一下展开成现在的完整卡片，再点收起。保持展开的有三种：最近一步的卡片、需要用户操作的卡片（确认门、报告文案）、交付和下载卡。
2. **第一次打开已完成的任务时，停在最后一张交付或报告卡上。** 之后再打开按记住的位置（`marvis_result_scroll_positions` 已有）。进行中的任务不变，仍然跟着最新消息。

细节：

- 每类卡片的"关键数字"由后端展示层给出（和 U1 的单元格类型一起做），前端不从表格内容里自己挑。没有给摘要的卡片只显示标题和行数。
- 用户手动展开或收起过的卡片，在这个任务里记住，刷新后不变（存在浏览器本地，和滚动位置放一起）。
- 步骤栏点某一步跳到对应卡片时，自动把那张卡展开。
- "只看结果"模式下同样默认折叠。
- Agent 的文字消息不折叠，只折叠卡片。

**验收**：

- 原目标为同一建模任务从 43 屏降至 10 屏以内。2026-12-02 最终验收采用保留 Agent 正文展开的实测值 13.49 屏。
- 首次打开已完成任务，视口里能看到交付或报告卡；第二次打开回到上次的位置。
- 正在执行的任务：最新一步的卡片是展开的，上一步完成后自动收成一行。
- 手动展开一张卡后刷新页面，它仍然是展开的。
- 从步骤栏跳转到一张折叠的卡：卡片展开并滚到可见位置。

**实施与验证**：完成步骤的表格、旧建模设置、特征筛选与候选比较卡默认折叠；最终交付、下载、最新结果及活动确认控件保留展开。标准模型验证的材料、打分和指标卡也按实际收据与步骤状态处理。摘要只使用后端提供的数值；没有摘要时使用标题及结构行数。任务内手动选择持久化，步骤栏跳转展开目标，首次打开已完成任务定位最后交付，已有滚动位置优先。卡片移动、替换和切换模式时保留原控件与监听，并清除空折叠容器；Agent 正文不折叠。

最终折叠策略／载体 **9 passed / 5.51s**，实际应用与既有验证卡片回归 **11 passed / 16.71s**；覆盖浅深色、手动模式、正在运行的步骤、刷新恢复、步骤跳转、结果筛选、模型验证确认控件及原有对齐。曾出现验证卡片被包装后丢失 43px 留白的回归，已恢复原有几何和卡片样式，原断言保持不变。

**高度验收完成（2026-12-02）**。负责人选择保留 Agent 正文展开，并接受 11 月 15 日的同任务测量。历史合成建模任务在 1440×900 视口下，从 39,018 px（43.40 屏）降至 12,130 px（13.49 屏），高度减少 68.91%。首次定位交付卡、滚动 160 px 后刷新恢复位置、手动展开后刷新恢复均已验证。测量使用相同历史产物的受控响应，默认视图的前后读数见 `.omc/eval-artifacts/current-plan/u1-u7-20261115/marvis-u7-historical-20261115-214848/comparison.json`。

#### ✅ U8 重复的标题和重复的消息（2026-11-15）

**现象**：

- 标题叠三层 [实测]："材料识别（历史）"（小灰字）、"材料识别"（粗体）、"识别到 4 个材料文件。"三行说的是一件事。"总体判断"也是小字一遍、粗体一遍。
- 同一条失败提示连发三次 [历史内容]：特征分析任务里"重规划未成功（重规划预算用尽或指令无法执行）…"连同下面整段记忆引用原样出现了三遍，每次都是用户重发同一句话之后。这句话当前代码里已经搜不到，但"同样的失败不重复刷屏"的规则值得确认还在。

**做法**：阶段标签和卡片标题只留一个；计数并进标题（"材料识别 · 4 个文件"）。连续两条内容相同的 Agent 消息合并成一条并标注次数。

**实施与验证**：阶段与文件数合为一个标题，历史卡也仅保留一行标题。只合并相邻且正文、阶段、审计 metadata 相同的普通 Agent 消息，显示次数；用户消息、工具输出、结果、流式消息、确认卡和不同审计上下文均打断分组。中间消息修订后可拆开，存储消息与时间线来源不删改。验证及证据同 U2。

#### ✅ U9 对话里的内部词（2026-11-16）

**现象**：对话正文里有工具名和状态码。当前代码里仍能搜到的 [已核实]：

- "我将以信贷风控模型验证专家身份启动…"（`marvis/agent/service.py`），开场白是角色设定，不是用户要的信息。
- "计划已全部完成"前面带表情符号 ✅（`marvis/agent/plan_message_composer.py`），产品里别处都用图标。策略任务每做一次操作就发一条，一屏里出现三次。
- "Pool revision artifact: strategy-pool-c1c7e…json"、"snapshot hash" 加 64 位哈希（`marvis/agent/presenters/strategy_pool.py`）。
- "是否继续执行【…】？…请明确回复'继续'"（`marvis/agent/validation_stages.py:1189`）：每个阶段让用户打一次字，而不是给一个按钮。一个验证任务里出现了 4 次。

只在历史任务里看到、当前代码未确认的 [历史内容]：`scan_materials`、`pending_confirmation（revision 1）`、`woe_encode_categorical`、把 15 个算法代码全列在一句话里、建模任务里出现"需要继续验证时可以重新发送指令"。

**做法**：

1. 给"用户可见的平台文案"加一个测试：平台模板生成的消息正文里不出现下划线连接的标识符、32 位以上的十六进制串、表情符号；这些内容只允许出现在代码样式的明细里。模型自己写的话不在这个测试范围内。
2. 开场白删掉角色设定那句，直接说要做什么。
3. 需要用户确认的地方一律给按钮（快捷回复已有），文案不再写"请回复某个词"。
4. 各工作流的通用提示按任务类型取词，不在建模任务里说"验证"。

**实施与验证**：验证启动直接说明检查材料；通用离线提示按任务类型取词。计划完成、取消、失败、AUTO 与策略池消息去掉平台装饰符号，工具标识、原始错误、原因码和完整哈希保留在代码样式或结构化明细。下载标签改为业务动作，产物路径、字节、版本和治理状态不变；候选月度稳定性使用业务样本量表述。已有继续、取消后恢复、逐表去重和条件修复控件承担确认，字段表单提示指向实际按钮；输入字段已确认时不再展示字段确认提示。用户名称、字段、原值、LLM 正文及历史存储消息不改写。

JOIN 三项警告原先被 AUTO 从符号和中文读取。现在在原有三个判定分支生成 `join-warning.v1`，消费者以结构化标记与原历史文本条件取 OR；八种组合、混合依赖、无效版本和原表格风险值均有对照，原 red/severe flags 与停止行为不变。AUTO 强制停止保留原 action/reason，并用仅平台生成、模型解析器不能伪造的展示标记区分业务说明和技术明细；此项没有放宽人工授权或自动决策门槛。类型不一致只指向既有条件修复，未新增无条件确认路径。

已命名的平台生产者正文 guard 覆盖启动与通用回退、计划概览/确认/完成/失败/取消、验证继续、策略池变更/物化/影响/稳定性、JOIN 和 AUTO；代码明细与链接目标排除，链接文字仍检查。它不是任意历史消息或模型文字的全库过滤器。首批合并相关 **846 项通过（218.90 秒）**；最后稳定性/AUTO 批次 **208 项通过（46.87 秒）**，新增文案与既有控件分别 **33 项、8 项通过**，集合有重叠不累加。八项中修正一个旧夹具事后 SQL 改 task 主键导致的 FK 错误，改为创建时固定身份，未关闭约束。批次前端相关初轮 29 项、最后受影响文件 16 项通过，翻译库存 5,676 项、缺失 0。

真实临时应用在 CSP 下核对 Pool 正文/技术明细、已登记合成产物的下载字节及取消后快捷回复：仅一个恢复 POST，页面/控制台/CSP 错误为零，**1 项通过（7.79 秒）**；批次现有载体另 **1 项通过（6.92 秒）**。截图已检查，新平台文案用例加入既有 CI 选择。浏览器用最小替代 Driver 避免训练，只证明呈现、下载和提交路径，不代表真实模型执行或业务验收。受影响 Ruff、JS 语法/ESLint、翻译与 diff 通过，证据 `.omc/eval-artifacts/current-plan/u9-20261116/`；远端 CI 未运行。

#### ✅ U10 记忆引用（2026-11-15）

**现象**：特征分析任务里，每条 Agent 回复下面都挂着一整段"本次参考的历史记忆"，三条记忆全文展开，内容是 `feature:target=y, medium` 和 32 位任务号，下面还有一个"引用记忆 3"的小标签。这个标题在当前代码里还在（`marvis/agent/turn_handlers/shared.py`）[已核实]；是否仍然默认展开没有验证。

`AGENTS.md` 的口径是记忆体现在回复里，引用放在可展开的地方，不做常驻的记忆块。

**做法**：正文里只留那个"引用记忆 3"标签，点开才看到明细；明细里用任务名和日期，不用任务号和内部键。

**实施与验证**：新回复不再追加记忆全文；旧回复仅在正文附录与其 metadata 逐字对应时隐藏该平台附录，保留其余 Agent 文字与所有存储记录。默认折叠的引用显示类别、来源任务名、日期、置信度和用途；来源名称沿用任务读权限，查不到或无权读取时显示通用说明，不暴露名称与任务日期。原始引用 id 保留在 metadata 与详情入口，未改变确定性指标或审计事件。

修复了从引用打开详情时列表请求覆盖详情的竞态。最终 **18 passed / 9.12s**，覆盖真实消息 API、拒绝/再授权与响应内缓存、实际前端渲染、异步详情、中英文往返、浅深色及原节点内容刷新；此前后端相关 **60 passed / 39.65s**，补充记忆锚点相关 **13 passed / 3.05s**。证据存于 `.omc/eval-artifacts/current-plan/u10-20261115/`，已查看浅色展开与深色折叠截图。浏览器用例加入 CI；远端 CI 未运行。

#### ✅ U11 策略工作台（2026-11-15）

**现象** [实测，手动策略任务]：

- "字段显示""工作阶段"是浏览器原生样式的下拉框，其中一个横向撑满 850 像素；全站其他下拉都是胶囊样式。
- 读取失败时，同一个错误显示两处：面板顶部一行红字，下面又一张红色虚线边框的卡片。卡片里的说明是英文原文 `strategy candidate lab evidence verification failed`。`DESIGN.md` 不允许装饰性的彩色边框。（2026-11-12 复查：这次的读取失败是副本造成的，任务产物里记的是真实工作区的绝对路径；真实工作区里同一个接口正常返回。这里说的是失败时的画法，真实失败时仍会这样显示。）
- 标题下面有一句说明"策略候选分析：从项目背景开始，按阶段查找操作。已有候选可直接查看证据、比较或加入策略池。"，属于 UI-16 要删的那一类。
- 标题中英混排："受认证候选与 Strategy Pool""独立候选稳定性 · validation / OOT"。
- 面板下方的消息没有头像、字号比 Agent 对话小一档，和上面的面板、别的任务都不是一套。
- 步骤栏一直是三条灰色骨架，没有变成步骤，也没有变成"加载失败"（副本造成的，同上；但加载失败时骨架不会自己消失，这一点仍要改）。

**做法**：下拉换成站内统一的控件；错误只显示一处，用和别处一样的错误卡（`js/v2/workflow_error_card.js`），文字走错误码表（见 F4）；删掉说明句；标题统一成中文（"策略池""验证集 / OOT"）；骨架超过 10 秒换成"没有加载出来"加重试。

**实施与验证**：字段显示与工作阶段使用站内胶囊下拉，内容宽度自适应并保留统一箭头；删掉重复说明，平台标题与策略池文案统一，字段名与真实数据不改。候选读取失败由服务端返回明确错误码，前端只显示一张通用错误卡，技术详情默认折叠、不回显原始服务器路径；保留已加载证据。手动分析保留分析段落结构，正文使用与对话一致的阅读字号。计划首次读取设置 10 秒期限，失败后骨架消失并提供一次手动重试。

最终 **105 项前端消费者通过（10.33 秒）**，两个候选证据拒绝 API 用例通过（5.06 秒）；真实 Chromium **4 项通过（16.49 秒）**，覆盖浅深色、下拉操作、单卡错误及中英文往返、10 秒超时与一次 GET 重试、失败期间已有输入保留。初次浏览器检查发现旧背景样式覆盖下拉箭头，以及动态面板顺序使新增字号选择器未生效，已修复并复测。ESLint、选定模块类型检查、翻译库存零缺失、受影响 Ruff 与 diff 通过。截图已检查，证据 `.omc/eval-artifacts/current-plan/u11-20261115/`；浏览器用例已接入 CI，未运行远端 CI。

#### ✅ U12 首页和输入框（2026-11-15）

**现象** [实测]：

- 输入框上方的示例句是横排一行，最后一个总是被切掉一半（"做一…""通过率 60% 以上，坏账 5% 以内的准…"），没有可以滚动的提示。
- 首页输入框底栏是"添加文件｜默认权限、未配置大模型、高"，任务页是"默认权限｜配置大模型、未配置大模型、高"。"默认权限"一个靠右一个靠左；任务页多一个"配置大模型"按钮，首页没有。
- 没配模型时"未配置大模型"是灰色下拉，像是禁用状态，而它其实是这时候最该点的东西。
- "高"旁边是一个灯泡图标，不点开看不出是推理强度。
- 在首页点"新建任务"，只有示例句换了一批，看不出按钮做了什么。

**做法**：示例句只显示放得下的整句，放不下的不显示（每次本来就是随机几个）。两处输入框底栏用同一个组件、同一个顺序。没配模型时那个位置只放一个"配置大模型"按钮，配好之后才变成模型下拉。"高"改成"强度 高"或换一个能看懂的图标。在首页点"新建任务"时让输入框获得焦点并轻闪一下。

**实施与验证**：首页和任务页从同一份惰性模板挂载权限、模型、强度控件，原偏好持久化、双向同步和 AUTO 确认保持；附件入口在权限之前，发送按钮在最后。没有启用模型时只显示可点击的配置按钮，两个入口直达模型引擎；保存后自动切换模型下拉。新建任务聚焦当前输入框并短暂闪动，已有输入和材料保留，减少动态效果偏好下不闪动。示例根据容器实际宽度、字体和语言只显示完整句子，缩放时重新测量，不再横向截断或拦截滚轮。

真实 Chromium 浅深色、中英文及 768／1024／1280／1440／1920 宽度验证通过，含设置入口、模拟持久化保存、双向强度同步、AUTO 取消及用户自定义模型名保留。初轮发现模型名“模型开发”会随界面语言被翻译，已为两处模型选项保留用户文本。26 项新用例和设置／窗口消费者、54 项相关行为回归通过；既有视觉组初轮 36 过／1 个无 app 初始化的旧夹具失败，改为实际挂载共享模板后该项通过，保留其余初始文档合同。JS 语法、ESLint、逐文件类型检查、翻译库存 5,664 项、受影响 Ruff／diff 均通过。证据 `.omc/eval-artifacts/current-plan/u12-20261115/`；模型保存使用合成接口，未调用外部模型或声称真实提供商验收。

#### ✅ U13 监控通知（2026-11-13，本机真实应用验收）

**现象** [实测]：点左下角"监控通知"，打开一个几乎占满屏幕的弹窗，里面是一张"绑定当前会话身份"的小表单（姓名、角色），上面一行红字"后台状态未知"，前面还有一个孤立的圆点。角色是原生下拉。用户想看通知，得到的是一张不知道为什么要填的表。

**做法**（2026-11-12 定，用户交给我定）：

1. 工作区里还没有任何人绑定过身份时，第一次打开"监控通知"自动把当前会话绑定成配置人员，直接显示通知列表。名字取最近用过的负责人名（浏览器里已存的 `marvis_last_validator`），没有就用"本机用户"。
2. 只自动绑定配置人员这一个角色，不自动给复核人员和管理员。复核仍然要换一个身份来做，D-9 的"制单 → 复核 → 管理员"分离不受影响。
3. 工作区里已经有人绑定过身份的，不自动绑定，仍然显示表单，因为这说明已经是多人在用。
4. 绑定表单挪到"监控配置"页里，作为"切换身份"，需要时才打开。
5. 没有身份时不显示红字"后台状态未知"；孤立的圆点去掉；角色下拉换成站内统一的控件；弹窗大小跟内容走。
6. 自动绑定之后，启动时 `/api/production-governance/me` 那条 403 也随之消失（F7 第 3 条）。

**验收**：

- 全新工作区点"监控通知"：直接看到通知列表（或空状态），没有表单；身份记录里有一条配置人员，来源标明是自动绑定。
- 已有身份记录的工作区、换一个浏览器会话打开：仍然显示绑定表单。
- 自动绑定的身份去做复核动作：被拒绝，提示需要复核人员身份。

**实施与验收（2026-11-13）**：新增只读会话状态接口，未绑定身份返回正常状态；仅第一次打开通知且工作区从未绑定身份时，带工作区授权调用服务端固定 maker 的首用入口。`BEGIN IMMEDIATE` 将历史身份检查、写入与审计放在同一事务；两个首用会话竞争仅一个成功，撤销身份不会重新开放自动绑定，机构身份模式禁止该入口，前端不能指定 role 或 principal_id。审计记录 `source=first_use_auto`。已有会话保持身份不变，另一浏览器会话进入“监控配置”的人工表单；已绑定会话的“切换身份”说明使用另一浏览器会话，以保持原有身份不可改和制单/复核分离。角色改成站内样式的单选控件，无身份不显示后台异常状态。

API/轮询/UI 首轮定向 46 项通过，补充首用/并发失效/迟到响应后 Node 最终 24 项通过，机构 HTTP 边界 1 项通过。真实 Chromium + 临时工作区 + SQLite 验证首用姓名、自动审计、重开幂等、第二会话人工复核人员、权限按钮及中英文往返；最终浏览器与 Node 组合 25 项通过，另一次原轮询切换浏览器用例通过。自动 maker 的复核请求被拒绝。弹窗空状态实测 960×296.375，无 pageerror，身份请求没有匿名 403；个人姓名在语言切换中保持不变。最初发现 auto 高度仍撑满与角色文本无法单独翻译，已修复并保留原失败日志。受影响 Ruff、JS/diff 通过，证据与源码哈希归档 `.omc/eval-artifacts/current-plan/u13-20261113/`。未修改真实工作区数据库。

#### ✅ U14 检查器（2026-11-13）

**现象** [实测]：顶栏按钮叫"检查器"，点开是标题"检查器"、一句说明"这项任务的治理与扩展项"、一行折叠项"定时分析与反馈处置"。名字看不出里面是什么，多数任务里只有一项。

**做法**：只有一项时按钮直接叫那一项的名字并直接打开它；没有内容时不显示按钮；有多项时改个能看懂的名字（比如"更多操作"）。说明句删掉。

**实施与验收**：入口随当前可见面板命名：零项隐藏、单项显示具体名称并直接展开内容、多项显示“更多操作”；删除浮层说明句与其专属样式。名称来自平台面板声明，随中英文更新，不解析业务自由文本。注意事项计数只取可见面板，隐藏的旧合同不产生提醒。Escape/外部点击关闭与焦点归还保留，语言切换与面板重绘保持内容可达。

生产控制器行为 8 项和实际桌面文档浅深主题 Chromium 2 项通过；覆盖 0/1/多项、直接展开、英文标题及 aria、键盘/外部关闭。首轮测试夹具在语言切换后的异步任务重读重新显示其他真实面板，已改为等待本次 HTTP 刷新后再设置合成适用性；未为测试改变产品刷新流程。截图已检查，证据在 `.omc/eval-artifacts/current-plan/u14-20261113/`，场景使用合成 API 资料；未提交调度或审批动作。受影响语法、Ruff、diff 通过，新浏览器用例加入现有 CI 选择，远端未运行。

#### ✅ U15 系统设置（2026-11-15）

**现象** [实测]：

- "模型引擎"页：页标题下一句说明，卡片标题"模型连接"下又一段更长的说明，意思相同；空状态写"点击下方『添加模型』"，而按钮在右上方。
- "插件"页：内置包的说明是英文（"Deterministic bucket-flow, migration, …"），和中文界面混在一起；"Sample Runtime Pack"是冒烟测试用的包，也列给用户看。
- 导航里"签名与版本""身份与资源授权""跨实例交接""决策服务与发布"是管理员才懂的词，和"模型引擎""记忆"混排在一起。

**做法**：每页只留一句说明或不留；空状态文案改成"还没有配置模型"，旁边直接放按钮。内置包的说明补中文，测试包对普通用户隐藏。导航分成"常用"和"管理"两组，管理那组默认收起。

**实施与验收**：模型页保留一条说明，空状态直接提供相邻的“添加模型”；模型保存后空状态消失，顶部添加入口恢复。导航分“常用”和默认收起的“管理”，搜索临时展开匹配组、清空后恢复；搜索期间主动选中管理项则保持展开，确保当前项仍可见。12 个正式内置包提供平台中文名称／说明，英文可往返；冒烟包只在普通 UI 隐藏，完整注册数据和工具不变。外部插件名称／说明及用户模型名／URL 不翻译。

Plugin 与原生弹窗 9 项、既有设置视觉 3 项通过；真实产品桌面 DOM 的浅深主题两条浏览器旅程通过，最后补充“搜索→选管理项→清空”后两项再次通过（6.36 秒）。覆盖空模型添加／模拟保存、管理键盘操作、无匹配恢复、全部内置说明中英切换、用户名称原文和工具展开。截图发现全局 details 样式叠加出两个箭头，已消除并加 computed style／几何检查。Ruff、JS/diff 通过，浏览器用例加入现有 CI；截图及最终来源快照在 `.omc/eval-artifacts/current-plan/u15-20261115/`。HTTP 使用合成数据，未调用真实模型或提交管理操作，远端 CI 未执行。

#### ✅ U16 下载卡（2026-11-15，本地应用与下载验收）

**现象** [实测]："已生成 6 份分析报告"卡片里每行是"lr　下载 lr 模型报告"，左边的标签和按钮里的字重复，六个按钮右对齐、长短不一。卡片宽度（约 580）比上下的表格卡（约 795）窄一截。

**做法**：每行左边写模型名，右边是同样宽度的"下载"按钮；卡片宽度和其他卡一致。超过 4 份时加一个"全部下载"。

**实施与验收**：下载卡左侧显示模型名，右侧统一“下载”；按钮等宽并贴齐卡片内右缘，卡片与相邻表格同宽。超过四份提供“全部下载”，只接收当前任务的报告 ID，复用单份下载的注册产物／固定输出校验和快照；任一报告不合格即拒绝整包，不接受客户端路径。用户模型名保留原文，平台按钮随语言切换。

API／安全边界／渲染首轮 24 项通过；真实临时应用、SQLite 与合成工作簿的 1／4／5 份 × 中英文六项浏览器旅程通过，补充深色五份一项通过。卡片和表格实测均宽 868 像素，按钮均宽 132 像素；单份及 ZIP 文件内容与源文件逐字节一致。另两项 101 份报告边界通过，移除原先任意 100 份限制，仍逐项核验当前任务来源。截图曾发现单份按钮落在卡片中部，补显式网格列并增加内右缘检查后修复；原失败记录保留。Ruff、JS 语法与 diff 通过，浏览器用例加入现有 CI 选择，远端未执行。证据归档 `.omc/eval-artifacts/current-plan/u16-20261115/`；这是本地下载/UI 验收，不是模型生成或真实业务验收。

#### ✅ U17 任务信息浮层（2026-11-15，含原生 Finder 验收）

**现象** [实测]：点任务名旁的箭头，浮层第一行是"验证已完成，需复核报告。· 全部流程已完成，请查看右侧报告并进行人工复核。"两句意思重复，而且改版后右侧已经没有报告了。"材料目录"显示本机绝对路径，被截断。

**做法**：只留一句状态；路径只显示最后两级目录，悬停看全路径，旁边放"在访达中显示"。

**实施与验证（2026-11-15）**：完成状态只显示一句；材料目录仅展示最后两级，完整路径保留于悬停和复制，原名在中英文切换中不变。本机 Mac 页面显示“在访达中显示”，服务端只取任务已保存目录，以固定 argv 调用 Finder；远程、代理、机构身份和非 Mac 不提供或拒绝该动作，缺失目录返回可读原因。任务切换和重复点击有保护。

首轮 18 项、最终受影响 24 项定向检查通过（重叠集合不累加）；真实本地应用的浅深主题各一项 Chromium 旅程通过，验证单句状态、完整路径保留、按钮布局、单次请求和语言往返，实际原生命令在这些用例中由记录器替代。截图等待浮层动画完成并检查按钮未被裁切。Ruff、JS 和 diff 通过，浏览器用例加入现有 CI 选择。证据归档 `.omc/eval-artifacts/current-plan/u17-20261115/`。

**原生补验**：首次因 Mac 锁定未能验收。用户解锁后，在独立合成工作区的真实产品页面点击“在访达中显示”，未替换原生命令，接口返回 200；随即读取 Finder 原生界面，窗口为“材料目录”，`Finder验收目录` 处于选中状态，状态栏为“选择了 1 项（共 1 项）”，路径栏与该任务目录一致。页面错误为零，结果存于同目录 `native-acceptance.json`。由此关闭原生验收缺口；未访问或更改真实业务材料。

### 前端工程改进点（2026-11-12 补充，F1-F12）

**方法**：读 `marvis/static/` 的源码并做了写法统计；另外在本机起了 `main` 的服务（工作区 `.omc/main-preview-ws`，3 个任务，没有配置大模型），用浏览器实测了首页和一个"排队中"的 2 模型验证批次。和本文件前面几节不同，这一节的数字有一部分是实际跑出来的，标 **[实测]**；只读代码得出的标 **[已核实]**；没有验证的标 **[推测]**。没有改任何代码，没有跑测试，没有测英文界面和长对话。

界面和体验方面的问题在上一节（U1-U17），这一节只讲工程和性能。和已有条目的关系：`app.js` 迁模块（M7）、删无引用 CSS 和失配 i18n key（S6）、源码字符串断言（T1）、5 处自由文本解析和 i18n 检查（上面"前端和国际化"）已经在计划里，这里不重复，只在相关项里注明依赖。

**现状里做得好的，不用动** [已核实]：静态资源带内容哈希并长期缓存；`!important` 全站只有 16 处；颜色基本都走令牌（3,515 次 `var(--…)`）；弹窗用原生 `<dialog>`；按钮都有可读名字、没有重复 id、图片都有 `alt`；`prefers-reduced-motion` 有 28 处处理；请求有取消和"过期响应丢弃"机制（`task-request-scope.js`）。

**一览**（按建议顺序）：

| # | 问题 | 依据 | 建议排在 |
|---|---|---|---|
| F1 | 任务运行中每秒约 4.5 个请求，内容不变也照发，页面在后台也不停 | 实测 | 先做 |
| F2 | 每次渲染把整段对话序列化一遍；来一条新消息就重建整条时间线 | 已核实 | 先做 |
| F3 | 窗口变窄后布局坏掉；1024–1100 宽时任务名只剩日期 | 实测 | 先做 |
| F4 | 错误码和 JSON 原文直接显示给用户；没有全局兜底；断网没有提示 | 已核实 | 先做 |
| F5 | 浏览器的后退键不能回到上一个任务或首页 | 已核实 | 其次 |
| F6 | 没配大模型的排队任务，中间区域整片空白 | 实测 | 其次 |
| F7 | 首屏 166 个请求、不压缩；启动就拉设置面板的数据；每次加载一条 403 | 实测 | 其次 |
| F8 | 首页 10,237 个 DOM 节点，95% 在隐藏容器里 | 实测 | 其次 |
| F9 | 没有 lint、类型检查和格式化；`scripts/check` 对 JS 只查语法 | 已核实 | 和 T1/M7 一起 |
| F10 | 271 处 `innerHTML` 全靠手工转义，没有 CSP 兜底 | 已核实，未发现实际漏洞 | 和 P2 一起 |
| F11 | 字号 86% 写死像素值，没有走已有的字号令牌 | 已核实 | 随手 |
| F12 | 10 个输入控件没有可读标签；主题不默认跟随系统（已定：默认跟随） | 实测 | 随手 |

#### ✅ F1 运行中的轮询（2026-11-13，本地实现与验收）

**为什么** [实测]：打开那个排队中的批次后放着不动，54 秒内发了 245 个请求（每秒 4.5 个）。每轮 7 个接口各发一次，35 轮返回的内容完全一样：

| 接口 | 响应大小 |
|---|---|
| `/api/tasks` | 1.3 KB |
| `/api/tasks/{id}` | 1.8 KB |
| `/api/tasks/{id}/agent/messages` | 65 B |
| `/api/tasks/{id}/evidence` | 0.4 KB |
| `/api/tasks/{id}/report-fields` | 5.2 KB |
| `/api/tasks/{id}/validation-input-contract` | 48 B |
| `/api/validation-batches/{id}` | 3.3 KB |

`pollValidationProgress`（`app.js:9393`）每秒一轮，最长跑 1 小时（`app.js:9404`）；每轮串行调 `refreshTasks`、`loadTaskEvidence`、`loadAgentMessages` 等，然后跑 `renderChangedValidationViews` 里的 19 个渲染函数。全站没有任何 `visibilitychange` / `document.hidden` 的处理，页面切到后台也照发 [已核实]。Agent 回复期间另有一条 180 毫秒一次的消息轮询（`app.js:746`）。

后端是同步处理请求的，这些轮询和真正干活的请求抢同一个线程池。P0-1b 用真实本地模型跑的时候，这部分开销会叠加上去 [推测：没有量过占用]。

**改哪里、怎么改**：

1. 后端加一个轻量的"任务变化摘要"接口，例如 `GET /api/tasks/{id}/pulse`，返回任务状态、活动作业、最后一条消息 id 和各资源的版本号（或更新时间）。只读已有的列，不组装大对象。
2. 前端每轮只发这一个请求；哪个资源的版本号变了才去拉对应的完整接口。`/api/tasks` 列表同理，只在任务状态变化时刷新。
3. 页面隐藏时停止轮询，重新可见时立刻补一轮。放在 `js/polling.js`，`pollValidationProgress` 和 `pollAgentMessagesUntilSettled` 共用。
4. 内容连续不变时把间隔从 1 秒逐步放到 3–5 秒（Agent 消息轮询已有这个退避，照搬到任务轮询）。
5. 不做 SSE。更彻底，但现在一轮对话是一个同步请求（见 P0-4b），改推送要动后端的执行模型，收益和风险不成比例。

**怎么验收**：

- 同一个排队批次放 60 秒：请求数从 245 降到 60 以内，且任务状态变化后 2 秒内界面跟上。
- 页面切到后台 60 秒：0 个请求；切回来 1 秒内补发。
- 运行中的任务每一步的状态、步骤栏、对话的刷新时机和现在一致（用现有的 Playwright 冒烟和 `test_agent_poll_backoff_frontend.py` 回归）。

**实施与验收（2026-11-13，`7411ee3d`）**：新增 `GET /api/tasks/{id}/pulse`，返回父任务/选中模型与九类资源的 opaque 版本；完整接口只在版本变化时读取，多个轮询入口共用一次摘要读取。消息表没有可靠的更新时间，故原“只读已有列”方案修正为正式 **49 迁移**安装写侧 revision/触发器，GET 本身不写入、不读取消息或报告全文。覆盖同长度正文/metadata 改写、plan 恢复的 gate、repair 状态、子模型合同/计划/交付、文件同大小保留 mtime 的替换，以及任务共享/撤销/到期；批次读取全部 child id，现有 API/DB 硬上限为 10。机构与 Blind OOT 检查保留；403/404 重新读取受权限过滤的列表。

页面隐藏后暂停任务、Agent 和全局 inbox 轮询；恢复时立即补读，短暂隐藏同样适用。终态下最后一次完整资源读取失败仍会重试，不提前确认版本或停止。安静时从 1 秒退避至 **1.5 秒**，未采用原提议的 3–5 秒：没有推送时，后者与“状态变化 2 秒内显示”直接冲突。

| 验证 | 实测结果 |
|---|---|
| 运行批次静置 60.005 秒（含已注册 maker 的全局通知） | **44 次 API 请求**：40 pulse + 4 inbox |
| 原生 Chromium 标签页切到后台 60.009 秒 | **0 次 API 请求**，实际 `document.hidden=true` |
| 切回原生标签页 | **14.53 ms** 补 pulse |
| 子模型待确认且无 active job，短隐藏约 129 ms | 0 次请求，恢复 **14.56 ms** 补 pulse |
| 同长度消息改写与模型状态变化 | **1.288 秒**内显示；跨模型/任务的迟到响应不串台 |

后端 pulse/依赖差分 **25 项**通过，schema/历史升级/U5 交付定向 **32 项**通过；先前仓储 **161 项**通过、5 项 evidence 消费者通过。前端组合 **359 项**通过，随后权限分支及相关轮询 **26 项**通过（含 3 个新增分支）；六个行为故障注入全部被检出，另一个仅删除重复过期保护的变异未改变行为，单独保留记录。Chromium 两项主流程及两项原生切页用例通过，页面无脚本错误，最终短流程重新核对消息/切换；5 个实际加载 JS 响应的 SHA256 与提交一致。使用真实 app、1440×1000 桌面与合成 API/身份夹具，后端另以真实临时 HTTP/SQLite/文件测试验证；不把这些等同于生产或真实业务任务验收。Browser skill 不可用，使用现有 Playwright；原生切页使用自有临时 Chromium profile，关闭 Playwright 默认 focus emulation 后观察真实可见性，未覆盖 `document.hidden` 或合成事件。自有浏览器已关闭。

本地 TestClient 的 1 MB 消息用例与 10 child 批次各 100 次，响应均 **453 B**，P95 分别 **20.04 / 21.01 ms**；这不是生产吞吐估计。Ruff、全部受影响 JS 语法和 diff 检查通过。证据及源码/产物哈希清单：`.omc/eval-artifacts/current-plan/f1-20261113/manifest.json`；未升级真实工作区 DB、重启用户服务或发布。

#### ✅ F2 对话渲染（2026-11-13，尾部追加与接收修订缓存）

**为什么** [已核实]：`renderAgentConversation`（`app.js:6394`）每次被调用都执行 `JSON.stringify({ messages: taskSession.messages, … })`（`app.js:6491`）来判断要不要重画，也就是把整段对话历史（含每条消息的全部 metadata）序列化一遍。审计时它在每轮轮询及每次打字机动画（12 毫秒一次）之后都会被调到；F1 已把轮询重绘收窄到资源变化，打字机渲染仍待优化。审计时旁边的 `agentMessagePollSignature` 只取长度和末尾 96 个字符；2026-11-13 的 F1 已用服务端修订号替换并删除该轮询指纹。渲染层的整段序列化仍待本项处理，不能再复用已经删除且会漏掉同长度中段改写的旧指纹。

结构有变化时（来了新消息、某个确认门状态变了）走 `clearAgentStageMessages()` + `renderAgentTimeline()`，整条时间线重建。只有纯文字增量才走原地更新的快路径。

长对话下会不会卡没有测过 [推测]。评测第 1 轮记录过对话区闪烁，原因是同一类问题。

**改哪里、怎么改**：

1. 接收消息时更新并缓存可靠的内容/metadata 修订标识，渲染时组合修订标识、打字机位置和确认门可操作状态；不在每次渲染时序列化全文，也不能只靠内容长度和尾部判断变化。覆盖同长度中段修订、记忆引用和确认门 metadata 单独更新。
2. 时间线改成按消息 id 做增量：新消息只追加节点，变化的消息只替换自己的节点，没变的不动。先只做"尾部追加"这一种最常见的情况，其余情况仍走整体重建。
3. 冻结的历史运行快照（`freezeAgentSectionSnapshotsForReruns`）保持现状，不在这一项里动。

**怎么验收**：

- 造一个 200 条消息的会话（node 行为测试里直接构造 `taskSession.messages`）：追加一条消息时，已有消息的 DOM 节点保持同一个对象（用节点引用断言），不重新触发入场动画。
- 同一个会话里一次渲染调用的耗时，改动前后各量一次，写进提交说明。
- 草稿编辑中的输入框在新消息到达后内容和光标不丢。

**实施与验收（2026-11-13）**：接收消息时精确比较完整 content/metadata 并缓存修订号；渲染只组合修订号、打字机位置和门/报告可操作状态。安全尾部追加保持原节点，旧 metadata、阶段位置、rerun 或上下文变化仍走完整重建；历史冻结快照函数与 `8e9fe971` 逐字一致。浏览器使用实际应用和 200 条合成消息，追加第 201 条时旧节点 200/200 保留、动画不重新开始，报告草稿同一输入节点、内容、焦点和选择区 [2,6] 不丢；同长度中段改写、记忆来源和确认门 metadata 更新均可见。

同一 1440×1000 Chromium 测量，单次追加 render 为 3.40 → 1.50 ms，30 次未变 render 中位数 1.20 → 0.80 ms；仅局部合成样本，排除消息接收和网络，不代表生产吞吐。相关回归 101 项通过、6 项 opt-in 浏览器跳过；冻结/typing 11 项通过，显式启用的 Chromium 16 项通过（共 128 项通过）。6 类隔离变异全部检出。复查额外修复保留校准图节点后的重复鼠标事件绑定，新增真实事件读数断言，最终增量专项 5 项通过。受影响 Ruff、6 个 JS 语法与 diff 通过。旧 F1 会话重试测试的异步夹具问题在重构前也复现，保留原断言并等待请求真正发出后取引用。源哈希、原始测量/日志、截图及变异证据：`.omc/eval-artifacts/current-plan/f2-20261113/`。

#### ✅ F3 窄窗口布局（2026-11-15）

**为什么** [实测]：

- 768 宽：左栏变成整行堆在最上面；中间区域只有 452 像素宽，右边 40% 空着；步骤栏掉到输入框下面；左栏的收起按钮压在任务名上。
- 1024–1100 宽：顶栏任务名被截成"2026-11-10 …"，模型切换器只露出一个半；顶栏折成两行。
- 1440 宽正常。

CSS 里有 12 种不同的断点宽度（600、640、720、760、860、900、920、980、1000、1100、1180 和 `min-width: 861`），是改版前后几轮叠加出来的，没有统一的定义 [已核实]。笔记本上把窗口分屏到一半（720 左右）就会碰到。

**改哪里、怎么改**：

1. 先定一个最小支持宽度，建议 1024。低于它时不再换成堆叠布局，而是自动收起左栏和步骤栏（两者已有收起状态），中间区域占满。
2. 1024–1280 之间：左栏默认收起成图标条，或者步骤栏默认收起，二选一，保证中间区域不小于 560。
3. 断点收敛成 2–3 个，写成注释约定放在 `css/workbench-shell.css` 顶部；其余文件里的零散断点逐个并过去或删掉。
4. 顶栏任务名给一个最小宽度，空间不够时先收模型切换器（它本来就能横向滑动）。

**怎么验收**：768、1024、1100、1280、1440、1920 六个宽度，浅色和深色各截一张：没有横向滚动条，没有控件互相遮挡，任务名至少能看到日期后面的类型。加进 Playwright 冒烟。

**实施与验证**：视口断点统一为 640 / 1023 / 1280（容器查询单独保留）。低于 1024 时两侧自动收起，需要时以浮层打开；1024–1280 默认收起左栏，手动打开后步骤栏改为浮层；更宽时恢复用户选择。自动调整不写入布局偏好，缩放保留输入和焦点。顶栏保持单行，先压缩可横向滚动的模型列表，任务名保留日期与类型。

本地 Chromium 六种宽度 × 两种主题、跨 1023/1024 与 1280/1281 缩放、浮层关闭和焦点返回、设置弹窗三个宽度 × 两种主题，加上已有 Chrome 控件消费者，共 **28 passed / 26.47s**。12 张截图及 DOM 几何记录存于 `.omc/eval-artifacts/current-plan/f3-20261115/`；已人工查看 768 浅色及 1024 深色。初次边界测试暴露 1023 顶栏换行，修复后上述验证通过。已加入现有浏览器 CI 清单，远端 CI 尚未运行。

#### ✅ F4 错误呈现（2026-11-13，本地 API 与真实浏览器验收）

**为什么** [已核实]：

- 多个面板把后端错误码原样显示给用户：`js/institution_panel.js:60`、`js/instance_sync_panel.js:65,71`、`js/contract-form.js:186`、`js/collection-workspace-controller.js:16-17`、`js/institution-adapter-panel.js:27`。用户看到的是 `blind_oot_budget_prevents_task_deletion` 这样的字符串。
- `formatErrorDetail`（`js/api.js:45`）遇到对象型的 `detail` 直接 `JSON.stringify`，JSON 原文进了 `error.message`。
- 没有 `unhandledrejection` / `error` 的全局处理。没被接住的异常只在控制台里，界面上什么都不发生。
- `fetch` 没有超时；没有断网或服务停掉的提示。服务没起来时，用户看到的是按钮点了没反应。
- 13 处静默的 `.catch(() => {})`。报告草稿保存那几处有自己的状态提示，不算问题；其余（`app.js:1167-1168, 5524`、`js/operations-controller.js:272`、`js/v2/plan_rail_controller.js:506` 等）要逐个看。

**改哪里、怎么改**：

1. `js/api.js` 加 `describeError(error)`：有 `detail.next_action` 用它；有 `detail.code` 查"错误码 → 文案"表（文案走 `t()`）；查不到显示一句通用的话，错误码放进可展开的详情。所有面板改调它，不再自己拼。
2. 错误码表从后端现有的错误码里收集（`grep -rn "code=" marvis --include='*.py'` 起步），先覆盖用户实际能触发的。和"5 处自由文本解析改原因码"是同一件事的两头，一起做。
3. 加全局 `unhandledrejection` 处理：弹一条"操作没有完成"的提示，并把错误写进控制台。`AbortError` 不提示。
4. 连续 2 次请求因网络失败时，在顶栏显示"连接已断开，正在重试"，恢复后自动消失。

**怎么验收**：

- 行为测试：给 `describeError` 喂有 `next_action`、有已知码、有未知码、对象型 detail、纯文本五种错误，输出里都不出现下划线连接的错误码和花括号。
- 停掉服务后点任何按钮：2 秒内出现断连提示；重启服务后提示消失，不用刷新页面。
- 英文界面下同一批错误显示英文。

**实施与验收**：集中错误映射覆盖 53 个码；`next_action` 优先，其次已知码，未知码／对象正文回落到通用提示，机器码和 HTTP 状态放在折叠详情。全局 error/unhandledrejection 提示忽略 AbortError，控制台仅记录异常名称和脱敏诊断。原静默入口逐项接入提示，报告草稿保留自身保存状态。连续网络失败显示顶栏提示，只重试只读健康检查，页面隐藏暂停；未自动重放提交操作。读取默认 30 秒，写入/下载 16 分钟，对话按已配置整轮模型预算加缓冲，调用方取消信号保留。独立复核发现原统一 30 秒会截断正常慢回复，改后实际 31 秒 POST 成功且只发送一次。

实际临时工作区与本地服务停启验证：断连提示 **0.030 秒**内出现，重启后无需刷新即恢复；未知错误可展开、53 个映射有英文、英文状态新建的错误切回中文正常，输入值与可访问名称保留。生产 PlanRailController 的迟到 schema 失败保留输入节点、焦点和值，显示重试提示，不额外重复请求。最终核心 27 项、两项真实 Chromium 测试通过；两项浏览器用例已加入现有 CI 选择，远端未执行。

后端首批 76 项通过；8 文件集成首轮为 872 通过／31 失败，失败来自测试更新 task 主键后破坏既有 pulse 外键，HEAD 原模块亦复现。夹具改为 INSERT 前指定 id，保留 FK 与原创建逻辑，覆盖全部失败的定向 42 项通过；最终协议与 HTTP 44 项通过。前端 120 文件首轮为 858 通过／10 失败／123 跳过；实际模块的新导入与请求截止计时器使旧夹具失配，另一个旧源码代理已由 F2 改动过时。修复夹具并用真实消息消费者替代代理后，受影响组合 **186 项通过**。这些集合重叠，不累加，也不改写首次全量结果。受影响 Ruff、全部变动 JS 语法和 diff 检查通过，日志、截图、来源哈希与独立复核归档 `.omc/eval-artifacts/current-plan/f4-20261113/`；这是本地产品/API 验收，不代表真实业务全流程或远端 CI。

#### ✅ F5 后退键（2026-11-13）

**为什么** [已核实]：选中任务时地址栏会带上 `?task=…`，但全站只用了 `replaceState`（`js/validation-batch.js:223`），没有 `pushState`，也没有监听 `popstate`。用户从任务 A 点到任务 B 再按后退，会直接离开应用。

**怎么改**：用户主动切换任务、回首页时用 `pushState`；轮询和自动跳转仍用 `replaceState`。监听 `popstate`，按地址栏里的任务 id 走现有的 `requestTaskSelection`。批次里切换模型（`item=`）算不算一步历史，建议不算。

**怎么验收**：首页 → 任务 A → 任务 B，连按两次后退依次回到 A 和首页，再按前进回到 A；刷新后停在当前任务。

**实施与验证**：接受用户切换任务或回首页后才新增浏览历史，轮询和批次模型切换替换当前记录；前进/后退复用任务选择和未保存数据确认。取消后退时回到原历史位置，不覆盖上一条记录；离开数据任务去首页或非数据任务也经过同一保护。返回任意批次会恢复该历史条目的模型选择。300 项相关回归通过，包含 4 项历史控制器测试及 3 条实际 Chromium 旅程：首页→A→B→后退 A→首页→前进 A→刷新、同任务不增记录、未保存取消/放弃、批次模型恢复。1440×1000 完整产品页面零页面异常与控制台错误，主标题/加载完成/URL/草稿均验证；Ruff/3 JS 语法/diff 通过。截图位于 `/tmp/marvis-f5-ui/`，API 为合成夹具，未据此宣称真实后端业务验收。

#### ✅ F6 空任务的中间区域（2026-11-15）

**为什么** [实测]：没有配置大模型时打开排队中的批次，中间整片空白，状态写着"排队中"，没有任何内容说明在等什么。唯一的线索是输入框底栏里一个小的"配置大模型"按钮。

**怎么改**：对话区为空且任务不能自己往下走时，在对话流里放一张动作卡（复用 `conversation-action-cards.js`），只写卡在哪和一个按钮，例如"还没有配置大模型"加"去配置"。不加说明段落。能自己往下走的任务不显示。先列出所有"会停住但对话区为空"的状态（没配模型、没选材料、等待排队），每种一张卡。

**怎么验收**：三种停住的状态各有一张卡，按钮点下去直接到对应的设置位置；配置完成后卡片自动消失、任务继续。

**实施与验证**：复用对话动作卡，显示未配置大模型、验证材料未选齐、批次尚未开始三类明确状态；另为无自动启动条件的空任务提供聚焦输入框的指令入口。只依据已加载的消息、配置与任务字段；正在运行、有服务端任务、已有对话、已完成或手动任务不显示阻塞提示。消息是否已加载由任务会话持有，切换任务／模型会清空，迟到响应不能恢复旧状态。

配置按钮直达模型引擎，保存后同一空验证任务使用原 Agent 发送入口；材料按钮使用原选择对话框与确认后继续流程，批次按钮复用原串行执行器和并发保护。已有输入不被配置完成覆盖，未编造消息或修改任务审计。最终真实 Chromium **3 passed / 5.85s**，验证浅深色、配置保存、材料确认和批次继续，每次操作各只有一次执行请求；纯状态用例覆盖未加载、迟到响应、已有消息、活动任务和完成状态。会话／批次／时间线相关 **31 passed / 63.20s**。初轮暴露已有 Node 夹具缺少模板 DOM 与首页宽度、旧重跑 helper 的依赖，已补齐夹具；浏览器夹具补全空对话与增量消息响应后通过，未为测试增加生产 fallback。

ESLint、选定类型检查、翻译零缺失、受影响 Ruff、JS 语法与 diff 通过。已检查截图，证据 `.omc/eval-artifacts/current-plan/f6-20261115/`；已接入浏览器 CI，未运行远端 CI或真实模型。

#### ✅ F7 首屏加载（2026-11-15）

**为什么** [实测，本机回环]：

- 首页 166 个请求：124 个 JS（2.8 MB）、26 个 CSS（0.58 MB）、4 张图、12 个接口。都没有压缩。
- 首次绘制 1.29 秒。JS 模块到 0.71 秒下载完，之后才发出第一个接口请求，再等接口回来才显示（`body.app-booting` 到 `finishAppBoot` 才去掉）。
- 启动时就拉了设置面板才用的数据：`/api/plugins/governance`、`/api/plugins`、`/api/skills`、`/api/capability-tiers`、`/api/settings/execution-environment/options`（531 毫秒，最慢）、`/api/institution/status`（发了两次）。
- `/api/production-governance/me` 每次加载都返回 403，控制台一条红色报错。
- `js/i18n-en.js`（503 KB）在中文界面下也加载。全站没有一处动态 `import()`。
- `brand/marvis-logo.png` 189 KB、`marvis-home-hero.png` 139 KB，实际显示尺寸很小。

本机回环上这些不明显。但 `js/api.js` 里专门处理了 JupyterHub `/proxy/<port>/` 的部署方式，那种情况下是走网络的。

**怎么改**（不引入打包器，保持现在的 ES Modules 方案）：

1. 设置面板的 6 个接口改成打开设置时再拉；`/api/institution/status` 去重。
2. 首屏只等 `/api/tasks` 和品牌配置，其余接口回来后再补画。
3. `/me` 对没有身份的本地用户返回 200 加空身份，或者前端把这个 403 当成正常状态，不再进控制台。
4. `i18n-en.js` 改成只在英文界面时动态加载。
5. 后端加 `GZipMiddleware`（只对 `/static/` 和 JSON）。
6. 两张品牌图换成 WebP 并缩到显示尺寸的 2 倍。

**怎么验收**：首页请求里不再出现第 1 条列的接口；中文界面不请求 `i18n-en.js`；控制台没有报错；首次绘制时间改动前后各量 5 次取中位数，写进提交说明。

**实施与验证**：设置专用控制器延后到对应面板第一次打开，复用构造时的初始请求；后续刷新重新读取，未增加身份缓存。扩展面板延后挂载，执行环境扫描不再占用首页。首次显示等待语言就绪、任务列表与品牌配置；模型连接后台加载，任务证据随后补齐。任务访问代次与 Agent 操作版本阻止迟到启动流程覆盖新选择、新消息或触发其他任务继续。`/me` 的旧问题已由既有 `/session` 入口消除，保留严格权限边界。

英文词典使用动态 import、并发去重及语言选择代次。实测发现浏览器缓存失败 import，已给失败后的重试使用独立查询 URL；保留原语言与偏好并给出可重试提示。保存英文的初始应用会发送一次仅重画事件，修复例句宽度按中文计算后溢出的回归，任务列表仍只请求一次。两张品牌图从原 PNG 确定性缩放并无损编码为 WebP：logo **189,185→7,046 B / 80×80**，首页图 **138,938→49,228 B / 232×232**；原图及自定义品牌保持兼容。后端仅压缩静态文本资源与普通 JSON，保留下载、Range、流式刷新、认证、缓存与条件请求语义。

真实 `create_app` + 临时 SQLite 工作区 + Chromium 1440×1000，前后各 5 个独立浏览器上下文、关闭 HTTP 缓存，同一热服务／浏览器进程与本机回环：FCP 中位数 **1116→892 ms（−20.1%）**，应用显示 **1099.10→870.20 ms**；首次背景绘制 **196→184 ms**。请求 **182→174**，首页 API 仅会话、品牌、模型连接、任务列表四类，中文不请求英文词典；165 个响应 gzip、9 个保持原编码，五次首页均无页面／控制台错误。源码哈希在每个测量组内一致。

压缩／品牌／应用安全 **76 passed / 80.08s**；最终启动与输入区实际 Chromium **9 passed / 25.73s**，此前设置、空任务与前后退 **13 passed / 33.93s**；核心消费者 **15 passed / 1.21s**，设置组件 **23 passed / 2.74s**；异步语言专项 6 项及相关 locale 消费者通过，组间有重叠。初轮新浏览器夹具的隐藏设置入口、旧输入框 id 和手动任务模式已修正；功能回归与性能计时分开运行。ESLint、选定类型检查、Ruff、语法、diff 与翻译清单 **5677 / 零缺失**通过。已检查浅色中文和深色英文初始截图，新用例加入现有浏览器 CI。证据 `.omc/eval-artifacts/current-plan/f7-20261115/`；均为本地验证，未据此宣称网络部署、远端 CI 或真实模型验收。

#### ✅ F8 隐藏的 DOM（2026-11-15）

**为什么** [实测]：首页有 10,237 个 DOM 节点，其中 9,712 个（95%）在隐藏的容器或没打开的弹窗里。`index.html` 有 3,989 行，系统设置、治理面板、各工作流的设置面板全部写死在里面。CSS 里有 81 处 `:has()` 和 169 条以 `body` 状态开头的选择器，每次切换 `body` 上的类都要对这一万个节点重新匹配 [推测：没有量过样式重算耗时]。

**怎么改**：先量再动。用浏览器性能面板录一次"切换任务"和"收起侧栏"，看样式重算占多少。占比明显的话，把系统设置弹窗（`governanceSettingsDialog`，`index.html:585-942`）和监控通知弹窗的内容移进 `<template>`，第一次打开时再挂载。这两块最大，也最独立。依赖 DOM id 的测试要同步改，所以排在 T1 之后。

**怎么验收**：首页 DOM 节点数降到 5,000 以内；打开设置的行为不变；录制的两个操作的样式重算耗时有改动前后的数字。

**实施与验证**：F7 已把设置扩展延后构造；复测剩余首页有 7,369 个已挂载节点，其中策略表单占 3,622 个，而监控弹窗只有 29 个。按包含文本／注释的更严格口径，把策略工作台表单移入模板，第一次选择策略任务才移动原节点并初始化服务端草稿控制器；后续折叠、切换不重建控件。历史映射也延后初始化，修复浏览器发现的空节点启动阻断。英文首次挂载与语言往返的检查另发现阶段编号、操作计数被通用词条部分匹配，已补精确译文，用户输入保持原样。

同一真实临时应用与 Chromium 1440×1000、原测量脚本、前后各五次：首页已挂载节点 **7,369→3,751（−49.1%）**；不计 document 根节点和模板 fragment，计入文本与注释。任务切换样式重算中位数 **5.165→4.316 ms**，收起侧栏 **6.340→5.205 ms**；Layout 分别 **1.557→1.538 ms**、**3.364→3.357 ms**。这是操作窗口内 CDP 累计差值，包含后台工作，不证明样式重算是主要瓶颈。FCP 此轮 **892→936 ms**、应用显示 **870.20→917.10 ms**，不声称 F8 进一步加快首屏；请求仍 174 个。

五次首页无页面／控制台错误，源码组内哈希无变化。前后交互夹具均有相同六次未扫描验证任务的 contract 404，保留在原始数据中，不改夹具以美化计时。独立完整页面功能用例 zh/en **2 passed / 7.98s**，验证首次挂载、设置独立、历史映射、保存一次、控件身份、快捷定位、刷新还原和语言往返；原策略恢复浏览器 **3 passed / 15.78s**，相关控制器 **52 passed / 4.50s**。功能夹具节点数为 3800/3795，与真实应用性能样本分别报告。ESLint、选定类型、Ruff、语法、翻译与 diff 通过；新浏览器用例加入 CI，证据 `.omc/eval-artifacts/current-plan/f8-20261115/`。未运行远端 CI 或真实模型业务流程。

**F8 预处理表单回归修复（2026-12-01）**。新增工作流后，中英文首页首次加载分别达到 5,149 和 5,144 个 DOM 节点，超过 5,000 的上限。预处理表单现保存在 HTML 模板内，首次选中数据 JOIN、特征分析或建模任务时再挂载。挂载后使用原控制器处理数据版本、任务切换、计划与确认。相同桌面检查实测首页分别降至 **4,825 和 4,820**。两种语言的策略页草稿、跳转与刷新，以及手动和 Agent 的日期衍生、结果下载、显式选择数据四条 Chromium 场景通过；受影响回归 193 项通过。HTML 清单 169 文件、3,775 项，全部通过；原测量与逐页记录见 `.omc/eval-artifacts/current-plan/f8-preprocessing-20261201/`。本次复验测量节点数，历史样式重算计时见上文。

#### ✅ F9 工程护栏（2026-12-01，模块门禁与测试专用回退清理完成）

**为什么** [已核实]：仓库里没有 ESLint、没有类型检查、没有格式化配置；`scripts/check` 对 JS 只跑 `node --check`（语法）。5.8 万行 JS 里拼错变量名、引用未定义的函数，要到运行时才知道。`app.js` 里有 34 处 `typeof X === "function"` 的判断，注释写明是为了让"按源码片段执行的测试"能跑（如 `app.js:9464`），生产代码在迁就测试的写法。

**怎么改**：

1. 加 ESLint，只开会抓真问题的规则：`no-undef`、`no-unused-vars`、`no-dupe-keys`、`no-unreachable`。先对 `js/` 下的模块开，`app.js` 等 M7 迁完再开。只作为开发依赖，不进安装包。
2. 加 `jsconfig.json`，对新写和改过的模块逐个加 `// @ts-check`，不要求一次全开。
3. T1 把源码片段测试换成行为测试之后，删掉那 34 处 `typeof` 判断。

**怎么验收**：`scripts/check` 里 ESLint 通过；故意引用一个未定义的变量，检查失败。

**基础门禁实施与验证**：130 个 `js/` 模块开启四项 ESLint 规则，不设存量豁免；仅 `_` 前缀明确表示有意未用的绑定。Node 24 与开发依赖版本锁定，`scripts/check`、quality／manual full CI 接入语法、lint、逐文件类型检查与工具负例。`checkJs=false`，`@ts-check` 按模块启用，当前提交尚未给生产模块开启类型检查，不宣称全前端已类型化。实际隔离构建的 wheel 1,247 项均不含 npm 工具、根目录开发配置或依赖，正常前端资产保留。

初次扫描定位 11 个实质问题，已修复：图表悬停／键盘读数缺失的 `sharedLabels`、三个重复键（凭据和脱敏字段共用 `token` 按字段路径区分）、七处未使用绑定。55 项既有消费者通过，实际浏览器验证同源分箱／独立分箱的鼠标与键盘读数，以及两个 token 字段的标签和输入类型，最终 1 项通过；初次浏览器夹具误把表单返回对象当 DOM 已修，失败记录保留。检查脚本相关 84 项和四项 Node 护栏行为通过，未定义变量／其他三条规则及启用类型检查后的错误均能失败；`scripts/check` 的 JS 阶段、受影响 Ruff／语法／diff 通过。浏览器用例加入 CI 选择，本地结果不代表远端 CI 已运行。证据见 `.omc/eval-artifacts/current-plan/f9-20261115/`。

**剩余边界**：当前 `app.js` 实际有 38 处函数类型判断，历史的 34 已漂移。其中五处为真实浏览器能力检测，保留；11 处静态导入函数判断及其他本地绑定仍有片段测试耦合，清点见同目录 `TYPEOF-AUDIT.md`，随 M7／剩余测试迁移删除，不按历史数字机械删除。

**F9 工作台入口复核（2026-12-01）**。当前 11 处内部依赖判断已移除，渲染和刷新直接使用实际绑定。`app.js` 保留 `moveBefore` 和 `requestAnimationFrame` 两处浏览器能力检测。结构化候选的回归实际渲染下拉项并核对业务文字。ESLint 的四项错误负例通过；语法、受影响 Ruff、工作树及提交版本的 HTML 检查通过。ESLint 已用于模块，入口文件在 M7 完成后纳入同一门禁。

前端消费者首轮 1,024 通过、16 失败、1 跳过。修正片段夹具、分箱处理器导入和脚本标签预期后，16 项均通过。受影响文件复跑 240 通过、2 项因重复声明失败，收窄夹具作用域后该文件 6 项全过。桌面 Chromium 首轮 11 通过、1 项等待脚本触发 CSP；改为等待实际流式文本后该项通过。逐次运行及检查记录见 `.omc/eval-artifacts/current-plan/f9-20261201/`。

**F9 入口门禁完成（2026-12-02）**。提交 `2a44f0f8` 将 `marvis/static/app.js` 加入模块使用的四条 ESLint 规则，同时更新 npm 命令和 `scripts/check`。在入口和模块中分别引入未定义变量，两次都以 `no-undef` 失败。集成工作树通过正式 JS 门禁的全部阶段，包括类型检查、HTML 插值、翻译清单和 4 项工具负例。日志见本机 `.omc/eval-artifacts/current-plan/m7-entry-gate-20261202/integrated-command.log`。

#### ✅ F10 转义和 CSP（2026-11-16，本地门禁与相关浏览器验收完成）

**为什么** [已核实]：JS 里有 271 处 `innerHTML` 赋值和 7 处 `insertAdjacentHTML`，靠 803 处手工调用 `escapeHtml` 保证安全。进入这些模板的内容包括模型生成的文字、用户上传文件的文件名和列名。漏一处就是一个注入点，而后端没有发 `Content-Security-Policy`，`index.html` 里还有 5 段内联脚本。这次没有逐处核对，没有发现实际漏洞。

**怎么改**：

1. 写一个扫描脚本（或 ESLint 自定义规则）：`innerHTML` 模板字符串里的 `${…}`，表达式不是 `escapeHtml(…)`、不是已知返回安全 HTML 的渲染函数、也不是数字的，一律列出来。先跑一遍看有多少，逐个确认。
2. 后端给页面响应加 CSP：`script-src 'self'` 加每次请求生成的 nonce，5 段内联脚本带上 nonce；`object-src 'none'`；`base-uri 'self'`。
3. 归到 P2 一起做（和 P2-1 的 Host/Origin 校验是同一类）。

**怎么验收**：扫描脚本进 `scripts/check`，新增未转义的插值会失败；带 CSP 后全部 Playwright 冒烟通过，控制台没有 CSP 违规。

**已实施与验证**：工作台 HTML 每次响应生成独立 nonce，固定模板的五段内联脚本、import map 和两个外部脚本带该 nonce；响应使用 `script-src 'self' 'nonce-…'; object-src 'none'; base-uri 'self'` 与 `Cache-Control: no-store`。替换发生在品牌和凭据内容注入之前，用户文字不会被授予 nonce；已有认证 `Vary` 保留，其他 JSON、静态资源、下载和预览响应不扩大套用此页面策略。

显示层先完成五处窄加固：数据条颜色只取现有三种值；本地趋势 SVG 的信任标记改为模块私有 WeakSet，JSON 标记不能自称本地 HTML；报告展开属性规范为布尔值；手动分析缺省绑定已有安全 Markdown renderer；任务图标附加 class 编码。现有调用路径未证实可达注入，以上按防御加固报告，不把候选问题计作已确认漏洞。

真实应用 CSP／动态英文加载／设置交互验证通过，四项负控分别阻断缺失或错误 nonce 的脚本、事件属性和外站 base。两个实际渲染器浏览器用例保留原始文字、数值和本地 SVG，展开技术详情后无注入节点、事件属性、页面错误或正常流 CSP 违规；截图已检查。当前 CI 选择的 **25 个浏览器文件、125 项测试通过（232.66 秒）**，三个新用例已加入同一选择。CSP 下发现的旧等待字符串改为原条件函数，未加入 `unsafe-eval` 或绕过策略；另修复一次设置刷新导致脱离 DOM 的样式读取及两个过时的源码片段夹具，原行为断言保留。失败和修复后的原始日志均留存。

CSP／应用安全专项 20 项通过；显示层消费者 48 项、对话新边界 4 项及图标／受影响夹具专项通过，测试组有重叠，不合并计数。选定 ESLint、类型、Python Ruff、JS 语法与 diff 检查通过。证据见 `.omc/eval-artifacts/current-plan/f10-csp-20261116/`；这是本地验证，远端 CI 未运行。

**后续表单加固（2026-11-16）**：七个表单／展示模块的 27 个普通值插值补齐编码，覆盖字段名、类型、选项、动作、版本、金额精度及表单标识；合法 `extra` 属性片段和完整 HTML body 继续按明确调用合同传递。没有改变治理、提交或数值规则。直接异常参数负例在旧源码为 10 失败／3 通过，不能据此认定严格 API 已存在可达漏洞；首批加固与既有消费者 85 项通过，补充三个模块后的相关消费者 45 项通过。真实 Chromium／CSP 表单载体完成字段编辑、选项选择和可选经济表单启用／填写／禁用，1 项通过（2.91 秒）；原值保持为文本，合法控件保留，无注入节点、事件属性、页面／控制台／CSP 错误。新增用例纳入既有 CI 选择，受影响 lint／语法／diff 通过，证据 `.omc/eval-artifacts/current-plan/f10-forms-20261116/`。

**扫描门禁闭合（2026-11-16）**：`scripts/check_html_interpolation.mjs` 已接入 `scripts/check` 与既有 CI 静态检查，也可用 `npm run check:html`。实际解析 139 个 JS 模块、3,673 个检查点（含 310 个显式调用合同检查），未决／解析诊断／失效审查均为 0。2,092 条逐表达式审查记录与 45 个有限输入合同绑定真实词法定义、上下文、表达式／函数／文件及递归引用依赖摘要；其余 1,581 点由有限规则或组合证明覆盖。自动证明与人工记录原始计数有 118 点交集，上述分类按互斥口径列示，不相加重复计算。新增、变更、逃逸回调及 namespace／动态／star 导入无法沿用旧调用假设；条件正文必须引用仍有效的调用合同。无当前调用的导出 helper 仍可用正文所依赖的合同约束首个未来调用。

Guard 机制 **69 项通过（16.30 秒）**，覆盖 shadow／重赋值 encoder、全局数值内建修改、URL／CSS／结构上下文、审查失效、调用与回调绕行及合同删除。独立全仓副本只新增一个攻击探针模块，既有记录仍全部有效，但新增 8 个未决插值／调用和 1 个 opaque-import 诊断使真实门禁退出 1；没有执行应用 JS。完整 node syntax、受影响工具与全部模块 ESLint、opt-in TypeScript、4 项工具负例、翻译库存 5,677／5,677 和 diff 通过；Python 受影响 Ruff 通过。维护方法见 `scripts/html-interpolation/README.md`，禁止批量刷新未复核摘要。

本轮继续补齐策略计数／修订、实例版本、盲 OOT 选项／特征数、历史回放 kind 和监控样本数的输出编码；工作台摘要默认回调改用原有 encoder。批量验证链接另有可复现的规范化缺陷：`/javascript:…` 去斜杠后会变成 scheme，伪规范化对象还能绕开入口处理；现于同一 URL helper 和五处最终 href 边界验证，保持 HTTP(S)、人工复核 query 和反向代理下载。消费者分组为策略 11 项、控制器 31 项、监控 12 项、批次 17 项通过，不重跑已通过组来凑总数。真实 CSP 载体分别完成策略选择／冻结／测量／报告／合法下载（1 项，3.33 秒）及批次链接（1 项，2.76 秒）；后者 76 个危险输出无链接、30 个正常链接的浏览器解析保持代理路径，均无注入／页面／控制台／CSP 错误。两用例加入既有 CI 选择。

证据 `.omc/eval-artifacts/current-plan/f10-interpolation-guard-20261116/` 保存精确源码、记录、门禁和负控日志、浏览器 JSON／截图及 SHA-256。先前 125 项全浏览器结果属于 CSP 首片时间点；本轮用相应新增窄用例验收最新变更，最终全量仍随 T0 收口。此有限源检查、人工证明与 CSP 不能替代一般 JS 数据流分析或后端权限／真实业务验收；未运行远端 CI，也不宣称 API 已存在可达攻击。

#### ✅ F11 字号和断点令牌（2026-11-15）

**为什么** [已核实]：732 处 `font-size` 里约 630 处写死像素值（12px 378 处、13px 115 处、14px 50 处、12.5px 28 处），用 `--fs-*` 令牌的只有约 100 处。以后想整体调字号要改几百处。另有 13.5px 3 处、11.5px 1 处不在 `DESIGN.md` 定的档位里（12 / 12.5 / 13 / 14 / 14.5 / 15 / 17 / 20 / 24）。圆角的情况好得多，大部分已经走令牌。

**怎么改**：先只做替换，不改视觉。写死的值换成同值的令牌；12.5 和 14.5 是定好的档位，保留。不在档位里的 4 处并到相邻档（并之前截图对照）。断点见 F3。

**怎么验收**：替换前后主要页面截图逐像素对比无差异（那 4 处除外，单独列出来）；`grep -c "font-size: [0-9]"` 降到 50 以内。

**实施与验证**：25 个 CSS 文件中 589 处字号改用同值令牌，逆向恢复数值后除下列四处外与冻结原文一致。四处单独规范化：品牌副标题 11.5→12px，任务名称、侧栏底部操作及工作流卡片标题 13.5→14px；浅深色截图与计算字号均已核对。剩余数字字号声明 15 处（含 0 和 em），特殊用途像素值保留；断点已在 F3 统一。

首页、任务、创建、记忆、插件和指标表的浅深色共 12 对最终冷加载截图，同值替换前后逐像素差异为 0。首轮热替换及单次冷加载出现过微小栅格差异；固定的重复原样加载对照在两个深色设置页也出现 1 像素波动，最终固定第二次原样加载与第三次替换加载比较通过，未放宽差异阈值。四处规范化的视觉变化另存。37 项真实 Chromium 页面行为回归通过（52.99 秒），diff 检查通过。证据、原始 CSS、控制组及失败记录见 `.omc/eval-artifacts/current-plan/f11-20261115/`，不代表远端 CI 已验收。

#### ✅ F12 无障碍和主题的小项（2026-11-12）

[实测]：

- 10 个输入控件没有 `label`、`aria-label` 或 `aria-labelledby`：`agentComposerInput`、`materialUploadInput`、`riskMaterialUploadInput`、`homeComposerRoleFileInput`、`modelSampleWeightCol`、`modelOotKsMin`、`createTaskTier`，以及三个只有 `name` 的 `mode`、`kind`、`target`。各补一个 `aria-label`（不加可见文字）。
- 主题默认跟随系统（2026-11-12 用户定）。现在 `js/theme.js` 的默认值是 `light`，而且每次启动都会把当前值写进 `localStorage`（`applyTheme` 里的 `setItem`），所以没选过主题的用户浏览器里也存着 `light`，分不出是默认值还是用户选的。改法：
  1. `restoreTheme` 的默认值从 `light` 改成 `system`；`createThemeController` 里两个初始值同步改。
  2. 只有用户在设置里选了主题才写 `localStorage`，启动时不写。
  3. 已经存着 `light` 的老用户：加一个只跑一次的迁移，把存量的 `light` 当成"没选过"清掉（深色和跟随系统是用户主动选的，保留）。代价是主动选过浅色、而系统是深色的用户会被切到深色一次，要重选一下；这类用户应该很少。
  4. `index.html` 里 `<body data-theme="light">` 是写死的，深色系统下首屏会先闪一下浅色。在 `<head>` 已有的那段内联脚本里按存储值和系统设置提前设好 `data-theme`。

  验收：全新浏览器、系统深色时打开是深色，且首屏没有浅色闪烁；系统切换浅深，界面跟着变；在设置里选了浅色后不再跟随；老用户存量的 `light` 升级后跟随系统。

**实施与验证**：默认跟随系统，只有用户主动选择才持久化主题；一次迁移清除旧的默认浅色，保留主动深色/跟随系统，显式重选浅色后不再迁移。首屏在样式加载前确定根元素主题和背景，body 同步继承；10 个控件补齐可访问名称及英文翻译。10 项 Node 行为先红后绿；最终与 7 项真实 Chromium 合跑 17 项通过，补充治理面板/原生国际化 6 项通过。1440×1000 完整产品页面验证五种启动状态、前四帧无浅色闪烁、系统跟随、显式选择/刷新及 10 个标签中英往返；无相关 JS/控制台错误。截图已检查，位于 `/tmp/marvis-f12.dq2Fbz/`。Ruff、JS 语法与 diff 检查通过；采用受控 API，不代表真实业务流程验收。

**F12 追加可访问性修复（2026-11-13，T1 实际载体发现）**：产物下载浮层的后置 CSS 覆盖使文字使用全局 accent，浅色 hover 对比度 4.05，深色普通/hover 为 4.25/3.35，低于 4.5。仅为该浮层操作文字增加浅/深专用 token，修后浅色普通/hover 7.04/6.08，深色 7.47/5.89；按钮始终 74.75×30，图标、布局未改。浏览器 computed style/合成背景测量与浅深截图见 `.omc/eval-artifacts/current-plan/artifact-contrast-20261113/`。该项为视觉缺陷修复，单独提交，不计作 T1 的无行为变化删断言。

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
- 前端两节（2026-11-12）：没有配置大模型，所以没有看到进行中的对话、可操作的确认门和流式输出；没有看英文界面、多模型批次的模型切换器、数据处理和风险分析两类任务、新建任务的高级设置弹窗；没有量颜色对比度；长对话是否卡顿没有测。U5 和 U11 已于 2026-11-12 在真实工作区复查，结论写在各条里。

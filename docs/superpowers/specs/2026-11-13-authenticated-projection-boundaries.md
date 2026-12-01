# H1：已认证投影值的信任边界

初稿于 2026-11-13 完成。ImpactCube 和项目上下文的报告试点记录在开发计划中，Candidate Lab 的实施与测量见本文末节。权威任务：[代码审计与开发计划 §5.2 / P3 H1](../../reviews/2026-11-10-code-only-audit-and-plan.md)。审计工作树为 `codex/audit-plan-development`；以下以函数名定位当前代码，不把变动中的行号当合同。

## 核心设计（一页）

**只塌缩同一已认证、深度不可变值上的重复结构／哈希／谱系校验。加载新来源、组合不同证据、判断“当前”、提交写入各自仍有边界。** “加载时验一次”应解释为“一次读取会话内，同一内容和依赖版本验一次”，不是产物生成后永久可信。生成器的确定性计算、持久化校验与重新加载校验不互相替代。

当前 `StrategyProjectContextArtifactBinding`、`StrategyCandidatePoolArtifactBinding`、`StrategyImpactCubeArtifactBinding` 等虽是 `frozen=True`，内部 `revision/pool/cube/provenance` 仍是可变字典；构造器也可被直接调用。`report_bundle_adapters` 因此仍需防御伪造或加载后变异。Candidate Lab 已有请求内 `raw_cache`、`verified_cache`、谱系重放缓存；值仍是可变字典，键主要是 `(artifact_id, content_hash)`。这两种现状都不能直接升级为“认证凭证”。

```mermaid
flowchart TD
  G[确定性生成器：领域计算与输出合同] --> P[文件 + 注册表 + 领域修订/审计持久化]
  P --> L[加载边界：任务与工作区、记录、路径、有限字节、哈希、版本、领域及来源重放]
  U[外部 ref / 普通 dict / 旧 Binding / 跨进程序列化] --> L
  L --> A[请求内认证会话：不可变快照 + 依赖身份 + 私有登记]
  A --> C[组合边界：样本/池/分区/模型/目标与生命周期兼容]
  C --> V[纯投影：表格、字段、来源清单；返回独立 JSON]
  V --> UI[Candidate Lab API / Workbench]
  V --> R[报告合同与渲染]
  R --> W[写入边界：BEGIN IMMEDIATE 下来源/当前头复核]
  P --> W
  W --> O[输出登记、幂等/CAS、审计、提交前来源及输出字节复核]
  O --> P
```

设计包含三个窄接口，不再向现有字典加 `authenticated: true`：

1. **`ProjectionReadSession.authenticate(ref, policy)`**：调用该产物现有权威 loader，保留其全部领域、版本、来源重放和审计检查；以受控读取捕获的字节及会话独占的记录副本为验证输入，验证后冻结为深度不可变的投影值。不能先验证外部可变字典、再复制它。认证对象由会话内部登记，投影器校验其会话归属与登记身份，不能只做 `isinstance`。不接受调用方自报“已验证”，不以对象自己的哈希证明来源。
2. **`bind_report_sources(session, ...)` / `bind_candidate_source(session, ...)`**：执行组合约束，产出不可变组合值。单个合法产物不自动适用于另一个合法样本、池或模型。只可复用依赖集合、版本和 policy 全部相同的组合结果。
3. **`project(authenticated_value)`**：只读取认证值，不重新解析／规范化／编译同一 payload；输出全新的 JSON 树，不把内部列表、字典、DataFrame/数组或来源记录的可变引用交给消费者。展示预算、字段选择、缺失状态和 evidence-only 语义仍属于投影合同。

认证值最少携带：会话身份；任务；DB、tasks/datasets 根与读取模式；产物 kind/origin/path/id、原始字节 hash、完整注册表记录及 provenance 指纹；schema/producer/验证策略版本；样本与 workspace revision/generation、语义映射、池 revision/hash、训练/向量等**本产物实际需要的**依赖身份。缺字段必须按该版本的合同处理，不填默认版本。认证期间记录与字节须一致；缓存命中还须匹配消费者的期望 ref、完整记录指纹与 policy，不能仅匹配 id/hash。读完后只承诺这份已捕获证据。新请求、新 ref、依赖/模式/版本变化均重新认证，首批不做跨请求缓存。

兼容入口 `build_strategy_report_bundle_source_inputs(...)` 继续接受旧 Binding 并执行现有防御；新的内部快路径只接收会话登记值。普通 dict、直接构造的 dataclass、反序列化对象都走旧完整检查或权威加载路径，不能通过“转换类型”获得信任。会话只约束受信平台代码之间的数据流，不声称抵抗已能任意执行平台 Python 的恶意代码。

**不可删的三类复核**：① 不同产物的组合关系；② 当前头、注册表、文件或上游资料可能改变时的外部状态复核；③ 报告发布锁内及提交前复核、输出检查与回滚。SQLite 写锁不锁文件系统。Candidate Lab 的历史展示、当前样本选择、`freshness`、工作台 `evidence_stamp` 与写操作资格各有含义；认证历史证据不意味着它仍可用于当前写入，也不新增目前没有的全请求跨表线性一致性承诺。

## 追溯矩阵：现有代码如何进入与离开边界

表中的“加载”不是统一强度的现成认证 API：有完整运行时 loader，也有投影文件内的 record/bytes/domain 重放。实施时必须逐项保持原检查，不能把后者仅换成 JSON Schema 校验。模块简称均指 `marvis/packs/strategy/` 下的文件；建模证据另外注明。

### 报告来源

主链：[report_bundle_tools.py](../../../marvis/packs/strategy/report_bundle_tools.py) `run_build_strategy_report_bundle_v2 → _load_sources → build_strategy_report_bundle_source_inputs → build_strategy_report_bundle → render_strategy_report_bundle → _publish_report`。来源选择也经 [report_source_binding.py](../../../marvis/packs/strategy/report_source_binding.py) / [report_source_selection.py](../../../marvis/packs/strategy/report_source_selection.py) 调用兼容性检查，不能只改发布工具的一条调用链。

| 产物 / 生成与持久化入口 | 磁盘/DB 加载认证 | adapter 中现有复验与组合事实 | H1 处理 |
|---|---|---|---|
| 项目上下文：`project_context_tools.run_materialize_project_context` | `load_current_strategy_project_context_artifact`：事务内 current 修订、注册表/文件、live refs | `_authenticated_project_context` 校验 revision、task、canonical hash | 同值结构/hash 可移至认证；current/live refs 在后续发布仍核对 |
| SampleDesign V2：`sample_design_v2_tools.run_materialize_sample_design_v2`；native 对应入口 | `load_any_strategy_sample_design_v2_artifacts` 分流 legacy/native；membership、bundle 与源数据绑定；另有 historical loader | `_authenticated_sample_design`；`resolve_strategy_sample_design_v2_source_mode`；后续 `_require_sample_identity` | 保留源模式及 current/historical policy；不可把 native 与 legacy identity 互换 |
| Candidate Pool：`pool_tools.run_add/remove/set/reorder/compile...` | `load_current_strategy_candidate_pool_artifact` / revision loader；DB snapshot、文件、编译结果和条目来源谱系 | `_authenticated_candidate_pool` 重新 validate/compile/hash；要求 draft/unvalidated | 可复用已认证的不可变 pool+compiled；当前头与来源谱系变动复核保留 |
| Pool validation：`pool_validation_tools.run_measure_strategy_pool_validation` | `load_strategy_pool_validation_artifacts`，绑定选定 sample/pool | `_authenticated_pool_validations`、`_require_pool_validation_provenance*`、`_require_pool_validation_identity`；validation/oot 不重复且最多两份 | 单值结构/hash 可塌缩；分区、精确 pool/sample/dataset/target/fields/development lineage 与 requirements 组合关系保留 |
| Candidate stability：`candidate_stability_tools.run_measure_candidate_monthly_stability` | `load_candidate_stability_artifact` | `validate_candidate_stability_report_compatibility` → `_authenticated_candidate_stability` / provenance / identity；匹配 pool entry 与 frozen refs | 单值认证可复用；候选、pool entry、样本兼容继续验证 |
| Pool stability：`pool_stability_tools.run_measure_strategy_pool_stability` | `load_strategy_pool_stability_artifact`，含 producer run/provenance | `_authenticated_pool_stability`、`_require_pool_stability_identity` 关联报告的精确 ImpactCube | 不允许以 legacy PoolImpact 替代；producer run/审计真实性留在 loader，cube 组合检查保留 |
| Voting search：`voting_candidate_search_tools.run_search_voting_candidates` | current/historical search loader，连同 pool development execution | `_authenticated_voting_candidate_search` 还会重复认证嵌套 pool/sample；核对 requirements、target、数据/工作区、开发分区 | 嵌套同值复验是候选塌缩点；精确 pool/sample/requirements 组合不删 |
| Cross matrix / Cross rule search：各 `*_search_tools.run_search_*` | 各 `load_*_search_artifact` 及样本执行绑定 | `_authenticated_cross_candidate_search` / `_authenticated_cross_rule_search` 校验 sample、target、workspace、人数及 provenance | 同值认证可合并；聚合搜索证据不产生“已选入当前池”结论 |
| Legacy PoolImpact：`pool_impact_tools.run_measure_pool_impact` | current/historical loader；assessment、pool、dataset 等来源 | `_authenticated_pool_impact` + `_require_pool_impact_identity`；development/backtested/unvalidated | 保持回退规则和生命周期；新 cube 优先时不认证无用 legacy 输入的现有行为保持 |
| ImpactCube：`impact_cube_tools.run_measure_strategy_impact_cube` | [impact_cube_binding.py](../../../marvis/packs/strategy/impact_cube_binding.py) `load_strategy_impact_cube_artifact`：record、有限文件、canonical bytes、producer/provenance、measurement audit | `_authenticated_impact_cube` 复用 binding validator；`_require_impact_cube_identity` 对 pool/sample/requirements 等 | 首批适合试点：同值验证与组合验证有清晰分界；审计与写入复核不删 |
| 模型证据：`model_evidence_tools.run_materialize_model_evidence_v2` | `load_strategy_model_evidence_v2_artifact` | `_authenticated_model_evidence` 将 sample 传入领域 validator 与 canonical serializer | 认证 proof 必须绑定该 sample，不能用“模型已验”跳过 sample 匹配 |
| 训练/评分：`packs/modeling/evidence_tools.run_train_model_with_evidence_v2`；`score_evidence_tools.run_materialize_model_score_evidence_v2` | training evidence + model binary；score envelope + vector + training，均有 current/historical loader | `_effective_training_binding`、`_authenticated_training_evidence`、`_authenticated_score_evidence` 与 `_require_sample_identity` | 保留精确 training/vector/sample 配对；投影值不能暴露可变向量；权重口径继续来自冻结训练证据 |

这些来源进入 [report_bundle_adapters.py](../../../marvis/packs/strategy/report_bundle_adapters.py) 后形成七个 section 与四类 source inventory。`_require_same_task`、生命周期投影、来源引用、字段 availability 和表格预算不因“认证过”消失。`asset_stability_report.add_asset_stability_report_evidence` 是后接的独立来源边界，首批不改；它在 `_revalidate_sources` 中的复核继续执行。

报告发布 `BEGIN IMMEDIATE` 后 `_revalidate_sources` 调用每种 `require_*_binding_on_connection`，并重新认证 strategy materialization/lifecycle；输出登记、revision CAS、audit 写入之后再次 `_revalidate_sources`，再核对每份输出文件，最后 commit。**这两次重读外部世界不归入 H1 的“重复纯校验”删除清单。** 后续若要减少其中内部重算，必须仍读取并比较同等来源/字节/依赖证据，另给竞态证明。

### Candidate Lab 来源与消费

[candidate_lab_projection.py](../../../marvis/packs/strategy/candidate_lab_projection.py) `build_strategy_candidate_lab_projection` 每次创建 `_ProjectionContext`。基础读取是 `_candidate_record_window / _require_record_identity → _read_candidate_record / _require_source_artifact → _read_record_bytes → _read_regular_file`：任务、稳定 ID、kind/origin、目录/文件名、字节 hash、路径约束、非符号链接普通文件、读取前后状态与单文件/合计预算。后续才做版本、领域、canonical bytes 和来源关系认证。

| 产物 / 生成入口 | 本文件内加载／认证与依赖 | 消费及保留义务 |
|---|---|---|
| 单变量：`tools.tool_analyze_univariate_candidates`；精炼资产：`candidate_asset_tools.run_refine_univariate_candidate` | `_verified_univariate_source` / `_verified_univariate_asset_fragment`；report parser、版本映射、identity/provenance；精炼资产重放父报告 | 候选历史、pool source；可共享不可变证据，producer/schema 对照和父报告必须保留 |
| Cross matrix 与 cell selection：`tools.tool_build_cross_matrix_candidate`；`cross_matrix_cell_selection_tools.run_materialize_cross_matrix_cell_selection` | `_verified_cross_matrix_source` → 单变量父源；`_verified_cross_matrix_selection_fragment` 重放选择、parent/hash/provenance | 矩阵展示、pool fragment；保留来源选择与执行片段相等关系 |
| Automatic tree 与 leaf selection：`automatic_tree_tools.run_build_automatic_tree_candidate`；`automatic_tree_leaf_tools.run_materialize_automatic_tree_leaf_fragment` | `_verified_automatic_tree_source` / `_verified_automatic_tree_selection_fragment`；tree validator、source provenance、leaf 重放 | 可合并相同 tree 的重复结构验证；leaf 条件和源树的关系不删 |
| Interactive tree revision、split search、frontier/group selection：对应 `interactive_tree*_tools.run_*` | `_project_interactive_tree_revisions` / `_project_interactive_tree_split_search` 调用权威 loader；`_verified_interactive_tree_selection_fragment` / group 由 revision builder 重建 | 保留旧 revision 版本、分支/父修订、选择与执行片段；不能以新版本重写旧字节后称原证据 |
| Cross search / threshold-rule search / rule candidate：各 search tool 的生成、选择入口 | `_project_cross_search` / `_project_cross_rule_search` / `_load_cross_rule_candidate_binding` 调用权威 loader；pool fragment 另复用 rule candidate | 保留搜索与被选候选的精确依赖；展示搜索不证明选中 |
| Scorecard band / cutoff：`scorecard_candidate_tools.run_build_scorecard_band_asset` / `run_materialize_scorecard_cutoff_selection` | `_verified_scorecard_band_source` 同时执行本地 direct-source 检查和 `load_scorecard_band_asset_artifact` 权威重放；cutoff 绑定 band | 有明确重复候选，但须逐字段证明 loader 覆盖 `_verify_scorecard_direct_sources` 的 membership/training/score/vector/path/provenance 后才合并；保留加权 count 的既有合同 |
| Voting candidate / search：`voting_candidate_tools.run_build_voting_candidate`；search tool | `_verified_voting_candidate_fragment` 重放 parent pool 与条目；`_project_voting_search` 使用 historical loader | 嵌套 scorecard requirements、投票顺序、父池身份、循环检测与资源上限保留 |
| Pool current 与历史 snapshot：`pool_tools.run_*` | `_project_current_pools` 比较 DB pool、注册表 hash、磁盘 canonical snapshot、provenance；`_verify_pool_entries_against_sources` 比对 source/rule_id/execution；历史 `_verified_pool_snapshot_record` | 已有按 revision/hash 的单请求谱系重用；不得把历史缓存当 current-head 资格 |
| Project context、active sample、最新 impact/stability/validation | 各 `_project_current/_project_active/_project_latest_*`：上下文及 sample 用权威 loader；PoolImpact 用 historical loader，cube 用 binding loader；stability/validation 使用 record authenticator | 后两者的展示认证不等于 current runtime 来源重放；保留样本 eligibility、latest 策略、`_pool_identity_freshness` 与 corrupt fail-closed |
| Strategy 历史/本地 champion、report revision | `_authenticate_strategy_snapshot` 比较 snapshot/metadata/spec hash；report 经 `StrategyReportRepository.get_by_id` 的读边界，再匹配 JSON artifact | 保留任务、版本、materialization、局部采纳生命周期；报告输出文件/注册表认证仍由 repository 负责 |
| Evidence drawer、field labels、active plan/open gate | `_build_evidence_drawer` 与辅助读取；`_require_projection_payload_budget` 限制最终响应 | 敏感数据裁剪、公开字段白名单、计数/截断与当前操作状态保留，不能直接暴露认证 payload |

消费端是 [strategy_candidate_lab 路由](../../../marvis/routers/strategy_candidate_lab.py) 和 [strategy_workbench.service.authenticated_evidence](../../../marvis/strategy_workbench/service.py)。后者在投影前后比较 `evidence_stamp`；该检查不能用请求内 cache 命中代替。API JSON 与前端消费结果不携带后端写入授权，客户端回传 ref 必须重新进后端边界。

## 可塌缩与保留的判定

| 条件 | 决策 / 理由 |
|---|---|
| 同一会话登记值、深度不可变、同一 schema/policy/依赖；再次 validate/canonical/hash/compile | 可塌缩；hash 使用加载时核验的原始 canonical bytes，不重编码来“修复”输入 |
| `_authenticated_voting_candidate_search` 再认证已经使用的同一 pool/sample；Candidate Lab 同一父源从历史和池重复到达 | 可用认证图去重；仍检查每条新组合边与消费者 capability |
| 只有 dict、frozen dataclass、相同 id/hash 或 provenance 自述 | 不足；保留现有完整检查，或重新从权威来源加载；缓存不得只按内容 hash 跨 task/workspace 复用 |
| 载荷内部结构合法，但 sample、target、partition、workspace generation、semantic mapping、pool revision、训练/向量不同 | 保留关系检查；合法证据拼接仍可能产生错误结论 |
| DB/current head、注册表 provenance、物理文件、上游资料或生命周期可能在两步之间变化 | 保留 fresh recheck；旧值可表示历史观察，不能代替当前状态 |
| 新请求/进程、序列化、旧产物/版本、current↔historical 或 native↔legacy 切换 | 重新认证并按原版本 policy 处理；不存在通用“已认证”布尔值 |
| 读取与发布中的并发、路径/符号链接替换、输出文件写后变更、回滚 | 保留原防护和检查顺序；数据库事务不覆盖文件变更 |
| 列表窗口、单产物/累计字节、递归循环、表格/最终响应预算 | 保留；避免提取公共 loader 后绕过本来在深读之前的限制 |

## 最小实施顺序与验收

1. **冻结两条调用链基线**：为上表逐入口保存源函数/fixture 哈希与结果；确认 direct-call、来源选择、发布、API、工作台消费者。列出每个拟删除检查在新认证层的唯一 owner，未映射的检查保留。不能以函数同名、测试数量或大文件行数证明重复。
2. **只增加会话和不可变值**：以 ImpactCube 的单值认证为首个切片；旧入口保持原行为，新快路径尚不删代码。认证值无公开可变内部引用；直接构造、替换字段、复制/反序列化的值不能取得会话登记。组合对象携带全部依赖 receipt，退出请求即不再被后续请求接受。
3. **报告纯投影试点**：迁移 cube 的重复结构/hash 检查，保留 `_require_impact_cube_identity` 与全部写入复核。逐步扩展 project/sample/pool，再做需要精确模型和 requirements 配对的家族。任何异常顺序、类型、文本或 cause 差异先归因，不借减法静默改合同。
4. **Candidate Lab 试点**：先替换已经存在的请求内缓存值与完整身份登记；以同一父源在候选历史和 pool 两次到达为样本。之后逐字段对照 scorecard 本地检查与权威 loader，只有覆盖与预算等价均证明后才删重叠检查。不要直接把所有 `_verified_*` 替换为泛型 loader。
5. **按产物切片验收并停止**：每个切片通过以下差分与攻击变异，再检查实际减少的深验证/编译次数、磁盘读取次数、字节峰值和耗时；不得为了“验一次”放松判错或扩大读取范围。报告发布与 UI/工作台行为分别验收。

| 验收类 | 必须可观察的结果 |
|---|---|
| 冻结差分 | 合法 native/legacy、旧 schema、缺失 optional、current/historical、scorecard 权重、嵌套 voting：旧/新输出 JSON、source refs 顺序、canonical hash、warnings、错误类型/文本/cause、输入副作用一致；渲染产物按现有确定性/规范化合同比较 |
| 内存与伪造 | 改嵌套指标/identity/provenance/list/vector；直接 dataclass 构造、`replace`、复制/反序列化；输入和输出别名修改：不能取得新认证权限，不能改变已认证投影；旧兼容入口继续拒绝原来会拒绝的输入 |
| 身份与组合 | 对 task、DB/root、path、kind/origin、schema/producer、workspace generation、semantic mapping、partition、sample/pool/model/vector/requirements 各做单点替换；含“合法但不相干的另一份证据”；必须按旧边界拒绝 |
| 哈希与来源 | 改 payload 不改 hash；同时重算 payload/self-hash 但不改权威来源；改 registry/provenance/producer-run/audit；修改上游而保留子产物：不能靠自洽哈希通过来源重放 |
| 并发与提交 | 在加载后、锁前、输出登记后、提交前分别切换 current head/DB row/文件/上游；检查原有拒绝与完整回滚；两次 `_revalidate_sources` 和输出复核仍被执行 |
| 文件与资源 | 路径逃逸、父目录/最终文件 symlink、非普通文件、读中替换/截断、超大/重复来源、循环 voting、历史窗口超限、重复 JSON 键、NaN/Inf：保持 fail-closed、读取上限与截止顺序 |
| 请求/兼容 | 下一请求不复用旧 receipt；旧版本可读范围保持；historical 不晋升 current；corrupt 最新证据不悄悄回退到旧证据；API 错误及工作台 stamp 漂移行为不变 |
| 收益 | 同一次请求内相同认证依赖只做一次深验证，组合检查和外部 fresh recheck 不减少；记录测得的读取/验证次数和性能，不预先承诺“数千行”或固定加速比 |

现有种子包括 `tests/test_strategy_report_bundle_adapters.py` 的 forged binding、sample/provenance drift；`tests/test_strategy_report_bundle_tools.py` 的锁内来源/输出变异与回滚；`tests/test_strategy_candidate_lab_api.py` 的来源重放、重复读取、历史窗口与累计预算；以及 pool stability、cross rule、scorecard 各专项。它们提供回归场景，不能替代上述信任边界的逐项证明。

本设计交付只建立减法前提和分步验收，不表示 H1 已实施、生产已验收或已有性能收益。审计时两份目标源码 SHA-256：`report_bundle_adapters.py = 8a654b27e602b0f52fd55d793a2b2fe2059782852dd4c188f4e71053b9a17dfb`；`candidate_lab_projection.py = ba8fa3aec9f7aa4fab52f534945db5ac1fa93d2e5706b30222f732b50bfe2265`。

## Candidate Lab 试点实施记录（2026-12-01）

每次投影独立创建上下文。13 个既有来源加载器按实际执行的加载函数、完整注册表行和所需的上游引用登记；行包含任务、路径、类型、来源工具、创建时间、原始字节哈希和完整 provenance。交互树分支和分组选择还绑定来源与语义资产各自的 ID 和哈希。加载使用所捕获元数据的独立副本，通过后深度冻结结果，再次读取返回独立视图。父子关系、入池规则和执行信息仍逐边比对，工作台仍在投影前后读取当前登记状态。

| 原先的复验 | 本次实现中的唯一负责处 | 继续执行的检查 |
| --- | --- | --- |
| 历史入口和候选池对相同已捕获原始字节再算 SHA-256 | `_read_record_bytes` 在有界物理读取后核对 SHA-256，成功后才按完整登记行保存字节 | 每次按期望来源核对 task/kind/origin/id/hash，首次读取验证路径、文件和剩余字节预算 |
| 分带评分卡先深校验，又在 canonical serializer 内深校验同一规范化对象 | `validated_scorecard_band_asset_bytes` 在同一次完整校验中返回规范化值和用于字节预算的编码 | 原始字节相等、登记路径/来源、直接依赖、权威 loader 重放以及与其返回内容逐项相等 |
| 截点选择先深校验，又在 canonical serializer 内深校验同一规范化对象 | `validated_scorecard_selection_bytes` 返回完整校验的选择和规范化字节 | 原始字节、父分带、业务截点、执行片段和池记录配对 |

同一合成候选出现在历史视图与两个池时，最终 JSON 连同键顺序共 24,144 字节，与冻结实现相同。物理读取均为 4 次、31,519 字节，物理内容哈希从 7 次、66,855 字节降至 4 次、31,519 字节。另一个夹具通过平台训练原生加权评分卡、生成打分向量、分带和截点。其 19,492 字节投影、两种夹具的工作台证据及登记状态戳均相同。评分卡分带与截点的完整领域验证次数分别由 9 次降至 8 次、4 次降至 3 次。临时快照在第一个夹具的单次采样中约多占 78 KiB。以上为本机合成任务测量。请求之外的当前状态、报告发布事务和机构生产行为仍有各自的验证边界。

## 报告来源处置清单（2026-12-01）

报告生成、公开 Binding 投影、Agent 来源预检共享同一套领域校验。此次核对到 12 个来源的 canonical serializer 都会再次调用刚刚执行过的领域 validator。报告在首次完整校验返回规范化结果后，用各来源原有的 JSON 编码器计算登记哈希。单独调用公开 serializer 或传入普通 Binding 时，入口仍执行领域校验。样本、模型、训练及分数向量配对检查使用本次报告选定的确切依赖。

| 来源 | 本次消除的重复操作 | 保留的独立证据与约束 |
| --- | --- | --- |
| 项目上下文、ImpactCube | 沿用已完成的会话凭据。普通 Binding 由兼容入口认证 | 当前修订与 live refs、cube 的测量 run/audit、池和样本配对 |
| SampleDesign V2 | legacy 和 native 模式下，规范化 bundle 的登记哈希沿用首次校验结果；同一报告的候选稳定性复用这份样本 | membership 和 bundle 的精确配对、物理样本模式、development 分区、任务及工作区 |
| 候选池 | 同一规范化池只编译一次；评分卡展示重放其条目谱系；候选稳定性复用已核对的池 | 可执行条件、Voting 可达性、编译设计相等、草稿状态、各条目的来源与执行关系；单独进入编译或评分卡入口时重新验证输入 |
| 池 validation 与 OOT | 按各份证据首次规范化的结果计算登记哈希 | 最多两份、不重复分区、样本、池、执行条件、目标、金额字段、requirements 与 development 谱系 |
| 候选稳定性、池稳定性 | 各自的结构和哈希只运行一次；组合候选稳定性直接使用本报告已验证的两个父来源 | 候选必须对应池条目；池稳定性继续按其绑定的 ImpactCube 重放，核对精确 cube 来源、producer run 和审计 |
| Voting 搜索、评分卡和嵌套使用路径 | 搜索结果、Voting 产物的规范化文档各自编码一次。已编译的当前池直接用于评分卡谱系投影 | 搜索内部的 development 池、样本由独立 loader 装入，按自己的类型、内容和引用核对；每个父池条目、选定截点、使用路径、引用顺序、深度与行数预算仍逐项核对 |
| Cross 搜索、Cross 规则搜索 | 两类搜索结果各自使用同一份已验证的规范化内容核对登记哈希 | 样本、目标、工作区语义、development 人数和缺失标签；通过平台生成二维规则搜索后，另行加载原生样本及搜索，经过报告预检入口 |
| Legacy PoolImpact | 已验证 assessment 直接编码 | 仅在未选择 cube 时进入；development、backtested、unvalidated 状态以及准确池、样本绑定 |
| 模型证据 V2、训练证据、分数证据 | 三类各自复用基于确切样本或训练/向量参数产生的规范化结果 | 模型与样本、训练和原生模型文件、打分与训练、向量 ID/哈希及行配对；权重口径来自冻结训练证据 |
| 策略生命周期、资产稳定性、发布 | 这些入口读取的状态有独立含义，保持现有流程 | publication 的两次锁内来源复核、每份输出文件检查、revision CAS 和失败回滚；Candidate Lab 工作台的前后状态戳亦独立核对 |

绑定的公开类型包含可变字段。不同 loader 独立返回的父池、样本、训练或向量，即使带相同 ID 和文件哈希，也只在该来源当前的完整校验及组合检查后使用。此处保留这些核对。单次报告已经验证的同一个规范化父值可直接用于后续投影，外部调用者不能通过参数声明已完成验证。

12 个正向用例触发 15 次冻结／当前报告投影或预检对照，JSON 的字节及顺序相同。独立从实际报告 Tool 两次生成同一版报告，JSON、Markdown、XLSX、DOCX 四份输出分别为 114,479、99,758、42,295、52,701 字节，四份均与冻结投影的输出逐字节一致。带模型、训练、打分和候选稳定性的合成报告，样本深校验 4→1、候选池深校验 9→1、池编译 3→1，输出 563,009 字节相同。嵌套 Voting 评分卡报告的 681,224 字节相同，仍认证独立父池。两例三次交替暖测中位数分别为 440→266 毫秒、285→257 毫秒，tracemalloc 峰值分别为 3,422,655→3,409,793 字节和 6,750,742→6,746,133 字节。测量限于本机纯投影阶段。完整实验的调用计数、产物 SHA-256 及运行日志归档在 `.omc/eval-artifacts/current-plan/h1-report-families-20261201/`。

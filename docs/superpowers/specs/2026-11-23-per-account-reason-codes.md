# P4-2：逐户原因码实施设计

状态：本地软件验收完成；计算、评分／报告／导出、任务下载与对话载体已验证。设计于 2026-11-23 核查现有代码后制定。需求来源：`docs/reviews/2026-11-10-code-only-audit-and-plan.md:956`。目标是同一次确定性计算供模型报告、逐户评分结果、CSV/XLSX 导出使用；原因码解释模型相对参考值的贡献，不自行推导拒绝决策、业务阈值或合规结论。

## 计算与结果合同

- **评分卡**：复用冻结 WOE、系数、`factor/offset`。中性参考明确为每特征 `WOE=0`，不是最大分箱、训练均值或业务及格线。`p_j=-factor*coef_j*WOE_j`，中性分 `p_j0=0`，不利贡献 `a_j=p_j0-p_j`；只对 `a_j>0` 降序取 Top N，同值按冻结特征顺序稳定排序，不足 N 不补虚假原因。保留正负完整贡献、基准分 `offset-factor*intercept`；验证 `基准分+Σp_j=逐户原始评分卡分`。截距不作为特征原因。
- **树模型**：本轮完整支持现有二分类 `lgb/xgb/catboost` 的 sklearn 包装与已支持的原生 Booster。统一使用 `shap.TreeExplainer(model, model_output="raw", feature_perturbation="tree_path_dependent")`，不开 approximate；固定模型、库版本、正类与实际评分使用的树范围（含 early stopping）。逐模型适配 raw margin，并验证 `expected_value+ΣSHAP=margin`、逆链接后等于 scorer 的**未校准 PD**。不把 margin 贡献叫概率百分点，不把原始解释叫校准后贡献。正确归一化单输出/双输出形状，按已验证坏类贡献正值取 Top N；回归、多分类、LR/MLP、混合 ensemble 明确返回 `unsupported_model`，不冒充 SHAP 或借全局重要性填充。
- **统一证据**：新增 `modeling.reason_codes.v1` DTO：源数据/模型/字典/预处理内容哈希、方法与版本、输出尺度、参考值、方向、正类、行序绑定、N、数值容差与残差、状态、每条 `{rank, feature, source_feature, reason_code, reason_text, contribution, adverse_contribution, missing_state}`。Top N 外保留 `other_contribution_sum`，重构检验使用全量贡献；数值容差是实现校验参数，不能借它设置业务风险线。N 是显式正整数参数，不从 LLM 或样本表现推断。

## 方向、字典与异常

评分分与 PD 分开：前者 `higher_is_better`，后者 `higher_is_riskier`；方向/坏类未知或与模型不符，保留可用分数并标记解释不可用，不能从 AUC、列名或系数正负猜测。原始新数据只重放一次冻结预处理；报告中的已处理数据不再重放。解释须与被解释分数使用相同的矩阵、行序、特征序和树范围。

字典现只有业务名称/含义等展示字段，新增独立、严格的原因文案读取器，支持可选 `reason_code`、`reason_text_adverse`、`reason_text_missing`；不得放松既有 `importance` 必填合同。仅已观测值使用 `reason_text_adverse`；缺失/插补优先采用显式缺失文案，未知类别与缺失来源不明的值不冒充已知取值。有含义而无安全专用文案时仅套确定性模板「{含义}使模型风险高于参考水平」，不编造“逾期过多”等阈值含义，也不把插补收入写成“收入偏低”。无安全字典文案时保留原始特征名、贡献与 `dictionary_missing`。重复/冲突映射明确报错，字典内容与版本随产物冻结；逐户数据和原始值不送入 LLM。

缺失值沿用真实 scorer 的插补、缺失箱/默认 WOE，额外标记 `imputed/missing_bin/default_woe`，不能把缺失一概解释为不利。缺必需输入列拒绝解释；未见类别沿已冻结转换策略处理并标记，禁止额外静默补零。one-hot/WOE/缺失指示列只通过 `preprocessing_steps` 的显式映射归并回源特征，先求贡献和再排序；不靠下划线猜源列，无法追溯时保留模型特征与 `lineage_unavailable`。身份使用源数据哈希与稳定行序，不能依赖可能重复的 DataFrame index。

## 精确切入点与现存缺口

| 位置（当前行号；函数名为稳定入口） | 已有能力 / 本次改动 |
|---|---|
| `packs/modeling/scoring.py:299` `_ModelArtifactScorer`；`:335` `raw_score`；`:433` `scorecard_points`；`feature/preprocessing.py:127` | 评分、校准与可选预处理已存在；增加共用准备矩阵/解释入口，将纯计算放新 `packs/modeling/reason_codes.py`，避免三条出口各算一套。 |
| `packs/modeling/recipes/scorecard.py:80,228`；`feature/encode.py:54` | 已保存基准分、WOE、每箱系数与分值；缺逐户分解与中性参考标识。直接复用现模型，不重新分箱/训练。 |
| `packs/modeling/artifact.py:231` `load_model`；`contracts.py:97` `ModelArtifact`；`pyproject.toml` / `uv.lock` | 已能加载三类树与评分卡，保存方向；无 SHAP 依赖/解释版本。加入经本机 Python 3.13 与项目树版本矩阵验证的 SHAP 依赖并锁定，不先写未经验证的版本号。 |
| `data/data_dictionary.py:76`；`packs/modeling/report_compute.py:301` | 两种宽松展示读取器不能直接充当原因码权威；新增严格原因映射读取器，复用字典注册与任务归属验证，旧展示读取保持兼容。 |
| `packs/modeling/monitor_tools.py:74` `tool_score_dataset`；`:247` 列冲突检查；`packs/modeling/manifest.json:4056` | 已注册评分 Parquet 并原子发布审计；新增解释参数/状态和扁平 Top N 标量列（代码、文案、特征、贡献），检查列名冲突；评分与解释证据同一 UoW 发布。旧调用行为兼容。 |
| `packs/modeling/report_tools.py:115,863`；`output/model_report.py:30,52`；`orchestrator/templates/modeling.py:138,470,811` | 已有报告评分、Excel payload 与三个报告模板出口；新增原因码摘要/逐户表及显式不可用状态，模板传字典与 N。现有输入 `score` 会让非评分卡报告提前返回，必须另行核对其与 artifact 实算分一致；不一致则拒绝将解释贴到该分数。报告只渲染结构化结果。 |
| `data/dataset_export.py:154`；`packs/data_ops/tools.py:1071`；`packs/modeling/delivery_tools.py:125,2047` | 已有安全 CSV/XLSX 内核、转义和行列上限，但 data_ops 工具限定 active dataset，不能直接套到建模评分产物。为建模结果增加有任务归属、哈希和 UoW 的导出适配，复用内核；PMML 本身不宣称带 SHAP；评分和报告的独立 JSON 证据携带版本化解释合同、字典内容哈希与导出索引。 |

表内路径均相对 `marvis/`，`pyproject.toml`、`uv.lock` 为仓库根路径。报告/评分输出/导出消费同一个解释证据；不能仅把数据放在 Parquet 就声称 CSV/XLSX 和模型报告已完成。报告超 Excel 工作表行限按表分片；独立 XLSX 导出沿用平台行列限制并在超限时明确失败，CSV 可导出全量，不静默截断。计算沿用既有任务资源限制，不宣称已实现常量内存流式 SHAP；汇总最多送不含逐户信息的统计到 Agent。

## 实施顺序与验收

1. 先做纯计算、严格字典、版本化 DTO 与评分卡手算例，再接三种真实树模型；独立完成数值恒等式、方向/正类/缺失/未知类别/特征排序/空数据/重复 index/Top N 不足与并列测试。SHAP 不可用、模型不支持或加和失败必须显式状态；要求解释的调用不能把缺解释产物报成完整成功。
2. 接评分工具、报告 DTO/模板、建模导出适配及 manifest；一次执行贯通「真实小模型 → 原始新数据重放 → 评分与原因码 → Excel 报告 → CSV/XLSX 回读」，逐行对比原因、顺序、贡献、字典文案与源哈希。模型报告已有分数、校准模型和 early stopping 各有反例，验证不会解释另一种分数。
3. 复用并扩展 `tests/test_modeling_scoring.py`、`tests/test_modeling_report.py`、`tests/test_derived_preprocessing_replay.py`、`tests/test_dataset_export.py`，新建纯解释测试；增加字典冲突、未知方向、列覆盖、文本公式注入、事务失败回滚和原始分数/指标不变断言。报告需检查实际 workbook，导出需实际回读；真实库测试不能全部用 SHAP 替身替代。通过这些才关闭 P4-2，实时服务仍属于 P4-7。

SHAP 官方依据（本日核查）：[TreeExplainer 参数、输出尺度、形状与加和校验](https://shap.readthedocs.io/en/latest/generated/shap.TreeExplainer.html)。`tree_path_dependent` 使用模型路径统计作为参考；`raw` 的单位随模型而异，须由适配器验证；官方加和检验主要针对 margin，因此平台还需自行核对实际 scorer 输出。


## 本地交付（2026-11-23）

实现与边界见 `docs/model-reason-codes.md`；验收计数与限制见总计划 P4-2 实施记录。`.omc/eval-artifacts/current-plan/p4-reasons-20261123/` 保存源码副本/哈希、真实模型与导出回读、任务 API 下载、故障回滚、独立核审查、浏览器及依赖恢复证据。原始失败尝试保留，不将库/夹具修复前的结果改写为通过。未作远端 CI、历史数据接受或生产上线验证。

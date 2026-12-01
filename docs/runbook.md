# MARVIS 本地运行手册（V3.0.1）

MARVIS-Agent 的产品边界是面向数据处理、特征分析、建模、验证、策略、监控和组合分析的本地优先信贷风控智能体。当前 V3.0.1 公开版已经进入多工作流 Agent 平台主线；本手册的直接 CLI 流水线部分仍以模型验证兼容工作流为例，因为它是最稳定、最适合脚本化演示的路径。

## 本地部署要求

- Windows 个人电脑优先使用一键安装包；安装包内置私有 Python runtime 和 Java runtime。
- 源码安装支持 Python 3.11–3.13，推荐新环境使用 Python 3.12。
- 当前验证过的源码安装运行环境为 macOS / Linux。
- 源码安装如需执行 PMML 打分，请安装与 `pypmml` 兼容的 Java Runtime。
- Node.js 只用于前端静态语法检查；运行 Web 服务不依赖前端构建。

## Windows 一键安装

面向没有 Python/Java 的个人 Windows 电脑，默认发布物是：

```text
MARVIS-Setup-<version>-win-x64.exe
```

安装器按当前用户安装到 `%LOCALAPPDATA%\Programs\MARVIS-Agent`，运行数据放在 `%LOCALAPPDATA%\MARVIS-Agent\workspace`，日志放在 `%LOCALAPPDATA%\MARVIS-Agent\logs`。双击桌面或开始菜单里的 `MARVIS-Agent` 后，启动器会设置私有 `JAVA_HOME` 和 `PATH`，执行 `marvis serve --host 127.0.0.1 --port 8000`，并打开浏览器。

构建脚本和安装器模板位于 `packaging/windows/`。Docker 只作为后续服务器或 IT 管理部署选项，不作为个人 Windows 默认入口。

## 从 GitHub 安装

创建环境时不要依赖开发者本机的固定环境名。用户从 GitHub clone 后，在仓库目录内安装。任选 `venv` 或 conda 均可：

```bash
git clone https://github.com/eddyzzl/marvis-risk-agent.git
cd marvis-risk-agent
python -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e ".[dev]"
```

或：

```bash
git clone https://github.com/eddyzzl/marvis-risk-agent.git
cd marvis-risk-agent
conda create -n marvis python=3.12
conda activate marvis
python -m pip install -U pip
python -m pip install -e ".[dev]"
```

## 启动 Web 服务

安装后可直接运行：

```bash
marvis
```

默认等价于：

```bash
marvis serve \
    --host 127.0.0.1 --port 8000 --workspace ./workspace
```

`marvis` 是 V1 为兼容当前验证运行时保留的 Python 模块名。以下旧入口仍可用：

```bash
python -m marvis serve \
    --host 127.0.0.1 --port 8000 --workspace ./workspace
```

```bash
marvis-risk-agent serve \
    --host 127.0.0.1 --port 8000 --workspace ./workspace
```

## 材料目录允许范围

创建任务时，后端只接受位于当前 `workspace` 或当前用户 home 目录下的材料目录。这样可以避免本地服务被误暴露时读取任意路径。

如果 Windows 部署时材料放在 D 盘、外接盘或其他不在 home 下的位置，先设置额外材料根目录再启动：

```powershell
$env:RMC_MATERIAL_ROOTS="D:\model_materials"
marvis serve --host 127.0.0.1 --port 8000 --workspace .\workspace
```

多个根目录可以按系统路径分隔符拼接；Windows 用分号，macOS/Linux/WSL 用冒号。

WSL2 中运行时，页面里的材料目录也要填写 Linux/WSL 路径，例如 `/mnt/c/Users/<you>/Downloads/project`，不要填写 `C:\Users\...`。

## 共享主机部署：JupyterHub / 多用户服务器

MARVIS 的默认信任模型是"回环地址（127.0.0.1）即可信"——这在单人笔记本上成立，但 CLI 本身建议的 JupyterHub 部署方式恰恰是一台**多用户共享服务器**：同一台机器上其他已登录用户的进程同样能连到 `127.0.0.1:8000`，默认会被判定为本地可信客户端，从而获得读取全部借款人明细、删除任务、安装插件（插件在服务账号下执行任意代码）等全部权限。

如果部署在共享主机 / 多账号 Linux 服务器上，按需组合下面的环境变量：

### `MARVIS_LOCAL_TOKEN`：本机私有 API 令牌（推荐，最先配置）

设置后，除静态资源外的本机首页和 API 读取都需要该凭证；所有非安全请求（包括来自 `127.0.0.1` 的请求）还必须在 `X-Marvis-Token` 请求头中带上该值，否则返回 403。未设置时行为不变（当前单人体验不受影响）。

```bash
export MARVIS_LOCAL_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
marvis serve --host 127.0.0.1 --port 8000 --workspace ./workspace
```

浏览器首次打开首页（直连本机或经已配置的可信代理，`GET /`）会收到 HTTP Basic 认证提示；用户名可任意填写，密码填上述令牌。认证成功后，服务端以 `Cache-Control: no-store` 返回页面并注入令牌，前端 `api()` 封装会在同源 API 请求中显式回传 `X-Marvis-Token`。Basic 可验证私有读取；写操作仍绝不只依赖浏览器缓存的 Basic 凭证，避免跨站表单请求滥用。该令牌只在已认证的本机首页或可信代理链路下发；即使同时开启了 `MARVIS_ALLOW_REMOTE_READ`，其他远程客户端也读不到它。

这只是一层轻量防护：任何能读到 `MARVIS_LOCAL_TOKEN` 环境变量，或已持有令牌并完成首页认证的本机用户，仍然可以拿到令牌。真正的隔离需要更彻底的方案（例如监听 Unix domain socket 并设置 0700 权限，目前尚未实现）或系统级用户隔离（容器/虚拟机）。

### `MARVIS_ALLOWED_HOSTS`：显式允许的访问主机

默认仅接受 `localhost`、`127.0.0.1` 和 `[::1]` 的 Host。通过局域网域名、IP 或反向代理访问时，把实际 Host 加入逗号分隔的 `MARVIS_ALLOWED_HOSTS`，例如 `marvis.example:8443,192.168.1.10`。带端口的项只允许该端口；不带端口的项允许该主机的任意端口。不支持通配符。

非 GET/HEAD/OPTIONS 请求若携带 Origin，必须与请求 Host 的主机和有效端口一致，或匹配上述显式列表，否则返回 403；不允许的 Host 返回 421。命令行请求可以不带 Origin。这些检查不会授予本地权限，现有本地令牌、可信代理与远程只读限制仍然生效。

### `MARVIS_ALLOW_REMOTE_READ`：允许非本机客户端只读访问

默认情况下，非本机（非回环地址）客户端只能访问 `/`、`/api/health` 和 `/static/`。设置为 `1`/`true` 后，非本机客户端可以读取任务、数据集等只读 API，但系统设置（`/api/settings*`）、品牌配置（`/api/branding`、`/branding/*`）和 `MARVIS_LOCAL_TOKEN` 本身仍只对直连本机或经 `MARVIS_TRUSTED_PROXY_HOSTS` 且已认证的客户端可见。所有写操作（非 `GET`）无论是否开启该变量，仍只允许直连本机，或经可信代理并显式携带 `MARVIS_LOCAL_TOKEN` 的客户端发起。

```bash
export MARVIS_ALLOW_REMOTE_READ=1
```

### `MARVIS_TRUSTED_PROXY_HOSTS`：反向代理场景下的真实客户端识别

如果通过 JupyterHub 的 `/proxy/<port>/` 或其他同机反向代理访问，直连的 TCP 对端会是代理自身的回环地址，这会让每个远程请求都"看起来"像本机请求。将代理自身的地址加入该变量后，中间件会改为信任 `X-Forwarded-For` 头中的真实客户端地址来做本地/远程判定，避免代理误把所有远程访问放行为本地权限：

```bash
export MARVIS_TRUSTED_PROXY_HOSTS="127.0.0.1"
```

多个可信代理地址用逗号分隔。未在该列表中的回环对端携带的转发头会被直接忽略（fail closed），不会被当作本地请求。与 `MARVIS_LOCAL_TOKEN` 同时设置时，只有经这个可信代理、并且完成 Basic bootstrap 或显式携带 token 的客户端才可使用私有读写工作台；转发地址本身**不会**获得本地权限。代理必须覆盖来自客户端的 `X-Forwarded-For`，并通过 HTTPS 保护 Basic/token 传输。

### 组合建议

- 单人笔记本：通过 localhost 或回环地址访问时，这些变量都不需要设置。
- 团队共享的 JupyterHub 服务器：至少设置 `MARVIS_LOCAL_TOKEN`；如果通过反向代理访问，还需要设置 `MARVIS_TRUSTED_PROXY_HOSTS` 和外部访问域名对应的 `MARVIS_ALLOWED_HOSTS`；`MARVIS_ALLOW_REMOTE_READ` 按是否需要跨机器只读查看再决定。

## 执行与上传资源上限

新工作区的 Notebook 默认以物理内存的一半作为进程树 RSS 上限，可在执行环境中配置 `notebook_memory_limit_mb`；明确保存的 `null` 或 `0` 仍表示关闭该上限。使用实际驻留内存监控，避免 JVM/科学计算库预留虚拟地址空间时被误杀；不能探测物理内存时默认 4096 MB。

通用材料上传接口的单文件默认上限为 2 GiB，可通过正整数环境变量 `MARVIS_MAX_MATERIAL_FILE_BYTES` 调整。超限返回 413，并清理本次新建的上传目录；已有上传不受影响。验证批次继续使用既有 `MARVIS_MAX_CSV_UPLOAD_BYTES`、`MARVIS_MAX_EXCEL_UPLOAD_BYTES` 及请求总量限制。

## 多 worktree / 多版本同时启动

多个 worktree 同时启动时，端口和 workspace 都要分开，避免访问错版本或共用 SQLite/任务产物。profile 会自动选择默认值：

```bash
# 稳定 main 演示
marvis serve --profile main
# http://127.0.0.1:8000, workspace ./workspace-main

# V2 开发或对比
marvis serve --profile v2
# http://127.0.0.1:8200, workspace ./workspace-v2
```

显式参数优先：

```bash
marvis serve --profile v2 --port 8217 --workspace ./custom-workspace
```

## 升级

GitHub clone 安装的用户可以在干净的 `main` 分支运行：

```bash
marvis update
```

该命令会执行：

```text
git fetch origin
git pull --ff-only origin main
python -m pip install -e . --no-deps
```

默认升级只刷新 MARVIS 自身的 editable 安装，不重新解析整个 Python 环境依赖，避免 Windows/Anaconda `base` 中的 Spyder、Streamlit、conda-repo 等包被 pip 连带升级或降级。

如果从 Anaconda/conda `base` 中运行 `marvis update`，命令会自动创建或复用专用 `marvis` 环境，并把安装写到该环境：

```text
conda create -y -n marvis python=3.12 pip
conda run -n marvis python -m pip install -e .
```

更新完成后仍然使用单行命令启动：

```bash
marvis
```

`base` 中的 `marvis` 入口会自动把运行命令代理到专用环境。可用 `marvis update --env-name <name>` 指定其他专用环境名。如果新版本确实新增运行时依赖，请在专用 MARVIS 环境中运行 `marvis update --with-deps`，不要在 `base` 里刷新依赖树。

如果已跟踪文件有未提交改动，升级会被拒绝。先 commit、stash 或备份这些 tracked 改动后再重新运行。未跟踪的本地文件允许保留，除非 Git 判断本次 pull 会覆盖它们。

如果当前旧版本还没有 `marvis update`，第一次升级需要在仓库目录手动执行一次：

```bash
git pull --ff-only origin main
python -m pip install -e . --no-deps
```

如果旧版本安装在 Anaconda `base`，第一次手动升级先只安装轻量 MARVIS 入口，再让 `marvis update` 准备专用环境：

```bash
git pull --ff-only origin main
python -m pip install -e . --no-deps
marvis update
marvis
```

完成后，后续升级可使用 `marvis update`。

## 备份与迁移

所有任务、审计记录、实验与记忆都存放在单个 SQLite 文件（`workspace/marvis.sqlite`，WAL 模式）加上 `workspace/` 下的文件树中。**服务运行时直接 `cp -r workspace/` 是不安全的**：WAL 模式下最近提交的事务可能还没有被 checkpoint 回主数据库文件，naive 拷贝会得到一份「看起来完整、实际缺尾」的数据库副本。

使用内置的备份命令，它通过 SQLite 在线备份 API（`sqlite3.Connection.backup()`）生成一致性快照，可以在服务运行时安全执行：

```bash
marvis backup --workspace ./workspace --out marvis-backup-2026-07-02.tar.gz
```

默认不包含 `workspace/datasets`（体积较大且可从原始文件重新生成）；如需一并备份：

```bash
marvis backup --workspace ./workspace --out full-backup.tar.gz --include-datasets
```

恢复到新目录（目标目录必须为空，否则需要 `--force` 覆盖）：

```bash
marvis restore marvis-backup-2026-07-02.tar.gz --workspace ./workspace-restored
```

恢复后可直接 `marvis serve --workspace ./workspace-restored` 启动；已有的启动期 reconcile 逻辑会像处理一次非正常关机那样清理残留的未完成写入产物。

## 直接 CLI 跑流水线（无需 Web）

```bash
# 1. 在 Web 页面或 API 创建任务，拿到 task_id
# 2. CLI 跑当前内置的模型验证流水线
marvis validate <task_id> \
    --workspace ./workspace
```

兼容入口：`python -m marvis validate <task_id> --workspace ./workspace`。

## 当前内置模型验证流程

1. 创建任务：填写模型名/版本/验证人、material 目录、算法等项目信息
2. 平台 SCAN：识别 notebook、样本、PMML、数据字典
3. 平台 NOTEBOOK：执行 notebook 副本（注入 head + tail cell），提取运行时契约和内存模型分
4. 平台 COMPUTE：用内存模型分与提交 PMML 分数做一致性验证，并计算基本信息、效果、压力测试
5. 平台 ARTIFACTS：写出 `outputs/validation.xlsx` 和 `outputs/validation_report.docx`

## 产出物位置

```text
workspace/tasks/<task_id>/
  execution/
    prepared.ipynb       注入 head + tail cell 后的 notebook 副本
    executed.ipynb       执行完的 notebook
    runtime_contract.json 平台从 notebook 读取的 RMC 契约
    code_model_scores.csv RMC_SCORE_FN 生成的内存模型分
    feature_importance.csv 可选，平台从 RMC_FEATURE_IMPORTANCE 提取
    model_params.json      可选，平台从 RMC_MODEL_PARAMS 提取
    model_meta.json        报告兼容用的特征重要性 + 参数汇总
    notebook_steps.json    Markdown 标题步骤与 cell 执行证据
    notebook.log
  outputs/
    validation.xlsx      带格式的 Excel
    validation_report.docx
  images/                Word 用的 matplotlib PNG
```

## Word 模板位置

`workspace/report_templates/04_贷前评分卡MOB3验证模板_带占位符.docx`

模板里使用 `{{TEXT:key}}` 和 `{{IMAGE:key}}` 占位符，平台会自动替换。

## 真实样例手工验收

样例目录：`/path/to/sample-credit-risk-project`

步骤：
1. 启动平台 (`serve`)
2. 创建任务，source_dir 填上述路径，算法 lgb
3. 触发 validate (Web 上点击或 CLI)
4. 确认 outputs 里两份文件生成
5. 打开 Excel/Word，对比原 `04_验证数据汇总表.xlsx` 与 `04_*验证文档*.docx`，指标一致即通过

## 策略任务中的报价、实验与实收利润

在工作台创建策略任务。下表中的相对路径均以 `/api/tasks/{task_id}` 开头。可在启动后的 `/docs` 查看请求字段。通过 `POST /datasets/upload` 上传报价历史、待报价客群和实验资格表，各保留一份回执中的 `datasets[0].id` 与 `content_hash`。报价和本金使用同一种货币和金额单位，年利率用小数表示，例如 12% 填 0.12。

| 操作 | 本地入口 | 需要留存或核对的证据 |
| --- | --- | --- |
| 拟合报价响应 | `POST /price-response/models` | 传入报价历史的 `source.dataset_id`、`source.content_hash` 和 `training` 配置。保存模型的 `artifact_id`、`artifact_content_hash`、`model_hash`。 |
| 比较额度与报价 | `POST /price-response/scenarios` | 传入上一步的三个模型字段、待报价客群引用、分数与 PD 列、特征可见时间、分数带、额度与年利率网格、逐期利润假设。回执附矩阵和可下载的情景文件。 |
| 登记和复核设计 | `POST /randomized-trials`，再由另一位 checker 调用 `POST /randomized-trials/{trial_id}/approval` | maker 提交两个策略的 ID、版本、DSL 内容哈希及资格表引用。checker 用设计回执的 `design_hash` 和复核理由批准。 |
| 入组和执行 | maker 调用 `POST /randomized-trials/{trial_id}/enroll`，然后 `GET /randomized-trials/{trial_id}/assignments` | 入组须同时提交 `design_hash` 和 `approval_hash`。保存 `membership_hash`。每条分配记录给出决策 ID、组别、策略版本和分配 ID。`GET /randomized-trials/{trial_id}/replay` 可复核分配。 |
| 导入实收并监控 | `POST /randomized-trials/{trial_id}/accounting/import`，再调用同目录下的 `monitor` | 导入任务内已登记的流水 Parquet，提交 `dataset_id`、`dataset_content_hash` 和等于 `membership_hash` 的 `enrollment_hash`。监控请求提交 `enrollment_hash` 和含时区的 `evaluated_at`。 |
| 生成下一轮样本 | `POST /randomized-trials/{trial_id}/accounting/development-dataset` | 复核监控结果后，使用相同的两个监控请求字段。按回执中的 `dataset_id` 从任务数据集中读取或下载，保留 `dataset_content_hash` 和 `snapshot_hash`。 |

**怎样判断一个报价可以进实验**　在报价历史中，每行对应一个真实报价机会，保留观察窗完整且提款为零的记录。填报报价、特征可见及结果可见时间，声明提款观察天数与 train、validation、OOT 各自的观察区间和知识截止。先看 OOT 的成熟数、支持数、分价校准、提款 Brier 分数及已提款户使用率 MAE，再看情景中每个单元的 `response_status`、预期提款笔数、EAD 与利润。该模型在同一客群、同一额度的已观察价格间插值。缺少支持的单元利润为空。观察报价中的提款关联只能用于情景预测。

逐期模型 `profit.v3` 使用 PD 观察月数、月提前结清率和支用本金比例。单独使用利润工具时，已支用余额的比例填 1，授信额度填声明的使用率。响应情景已经按每个报价的预计提款概率和条件使用率计算本金，因此情景接口的利润假设填写 `pd_horizon_months`、`monthly_prepayment_rate`、`term_months`、`lgd`、`funding_rate`、`cost_per_loan` 和 `el_ead_max`。经营费用按预计提款笔数计收。保存用于选定两个定价策略的情景回执，以便复核两组报价的来源。

**实验分母和执行回执**　资格表使用唯一的决策 ID、脱敏主体键（64 位小写十六进制）、是否符合资格、是否为主记录和资格可见时间。同一符合资格主体恰有一条主记录，重复决策同组，按主记录计量。设计中预注册挑战者比例、功效、双侧显著性、最小可检测效应、流失率及固定样本停止规则。若比较确认利润，主指标填 `realized_profit_minor`，类型填 `continuous`、单位填 `minor_units`。同时登记标准差来源、币种、最小货币单位的小数位数、预期流水来源，并使主指标与记账观察天数一致。人数不足时，可查看设计的 `sample_plan.arms`，重新准备合格人群并登记新设计。

本地参考执行需要独立的发布批准、安装与激活。使用该成员的 `decision_id` 作为 `POST /api/reference-decision/decisions` 的 `request_id`，提供对应的已激活生产槽包哈希、决策节点和特征，保存输出哈希。本地生产槽同时只有一个已激活包。按登记组核对包版本后再执行，并以决策回执确认执行结果。

**怎样读实收结果**　以最小货币单位的非负整数登记流水，例如 CNY 的 `minor_unit_exponent=2` 时 105 表示 1.05 元。事件绑定分配 ID、决策 ID、输出及包哈希。每个声明的来源都须在观察窗结束时为每个主成员出具 `close`，即使该来源当窗没有流水。首次导入资金流水后，回执会返回各版本的 `event_hash`，供生成收齐清单。发生更正后重新出具对应来源的收齐记录。相同截至时间可以回放当时已登记且可见的版本。完整列名、冲正规则和收齐哈希计算见[记账合同](superpowers/specs/2026-12-01-closed-loop-decision-economics.md)。

先看每组 `assigned_units`、`mature_units`、`coverage` 和 `status_counts`。尚未执行、窗口未到期与缺少来源分别可见。未知金额保持空值。确认利润包含实收利费、资金与经营支出、实际核销及核销收回。净现金流另计本金收付。满足固定样本及完整覆盖后，`challenger_minus_champion_primary_mean` 才给出两组人均货币主指标之差。它的单位与主指标一致，平台不据此自动换组或发布。执行证据来自本地参考运行时，机构侧实际执行与账务收齐需与业务记录另行核对。

## 开发人员相关

如果你是建模人员，要让你的 notebook 能被当前模型验证工作流执行，请看 [docs/notebook_contract.md](notebook_contract.md)。

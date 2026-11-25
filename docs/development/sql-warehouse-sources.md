# SQL 流式导入与数仓来源

在任务的数据工作区使用“从 SQL 数据源导入”，或在对话中提出 SQL 导入请求。来源由管理员在应用实际使用的工作区 `sql_sources.json` 配置，账号密码只留在本机；不要将连接信息发到对话、报告或验收记录中。已有来源应逐项合并，不能覆盖整个配置文件。

新提案不再默认限制为 100 万行：读取结果分批落盘，完整写入 Parquet 后才登记为任务数据。确认页显示 4 GiB 和 300 秒预算；显式 `LIMIT` 仍有效。字节预算同时限制解码数据累计量与临时文件峰值，超限整体失败，不发布截断结果。单批默认 8,192 行、最多 64 MiB；单个超大字段可能在预算检查前由驱动分配内存，后续画像也有自己的内存需求，不能据此认为整个产品恒定内存。旧提案继续遵守其签名中的行数预算。

## 安装可选连接器

在应用使用的 Python 环境、已选定的本地源码目录中安装需要的连接器：

```bash
python -m pip install '.[sql-oracle]'
python -m pip install '.[sql-hive]'
```

Oracle 固定使用 python-oracledb 3.4.1 的 Thin 模式；Hive 使用 PyHive 0.7.0 和 thrift 0.22.0，经平台 HTTPS 传输连接 HiveServer2。安装依赖不等于已连接或验收真实数据库。

## Oracle

以下只展示配置格式，地址与环境变量都是占位符。密码环境变量必须由启动 MARVIS 的进程继承，不要把密码写进命令历史。

```json
{
  "warehouse-oracle": {
    "backend": "oracle",
    "host": "warehouse.example.invalid",
    "port": 1521,
    "database": "SERVICE_NAME",
    "user": "READER",
    "password_env": "MARVIS_ORACLE_PASSWORD",
    "allowed_tables": ["RISK.LOANS"]
  }
}
```

也可使用本地 `dsn` 替代 host/port/database。允许表列表中的 Oracle schema 和表名归一为大写，仅支持普通未加引号命名的表；字段名按发现结果保留。Hive 允许表名归一为小写。连接后建立只读事务，仅发现允许表的字段。只支持可直接读取的标量类型；LOB 等不支持的类型应先由管理员提供适合导入的表。NUMBER 以 Decimal 读取，避免金额和大整数先被转成浮点数。

## HiveServer2

```json
{
  "warehouse-hive": {
    "backend": "hive",
    "https_url": "https://warehouse.example.invalid/cliservice/",
    "auth": "basic",
    "user": "reader",
    "password_env": "MARVIS_HIVE_PASSWORD",
    "database": "default",
    "read_only_account": true,
    "allowed_tables": ["risk.loans"]
  }
}
```

此连接路径仅支持 HTTPS Basic；必须验证证书与主机名。使用内部 CA 时添加本地 `tls_ca_file` 路径。不跟随重定向、不继承代理环境变量，不支持在 URL 中填写凭据。Kerberos、裸 TCP、未验证 TLS 均不在此路径内。

`read_only_account: true` 是管理员已配置数据库只读授权的声明，平台无法把它升级为数据库事务保证；确认页会显示该限制。管理员须在 Hive 授权系统中授予只读权限。平台另以允许表列表和受限单表 SELECT 编译限制查询；两者不能替代数据库权限。

## 确认与验收

两类数仓都必须配置 1–128 个 `schema.table`，合计字段数最多 2,048。可添加 `allowed_actor_ids` 限定已登记主体。刷新来源后，先检查表和字段、生成待确认查询，再确认导入；来源、字段或工作区版本改变时旧提案应失效。查询仍限于平台支持的单表投影、聚合、筛选、分组、排序与 LIMIT。

先用独立验收工作区和合成数据检查实际连接、字段类型、完整行数、字节/时间超限、取消和失败清理，核对源库未修改，再做机构授权的业务验收。本地驱动接口检查、模拟数据库测试和本地 TLS 测试均不能证明真实 Oracle/Hive 服务已验收。SQLite 合成流程见 [验收合成材料准备](验收合成材料准备.md)。

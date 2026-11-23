# P4-3 监控外发通知与送达记录

本设计补记独立 `operations-tick` 之后的外发实现与审查决定；不将它描述为实现前的历史记录。监控结果仍由原确定性工具与 SQLite 账本建立，投递失败不能重算或覆盖结果。

## 配置与边界

工作区 `settings/operations-notifications.json` 显式配置至多八个通道；缺文件表示仅应用内通知。支持验证证书的 SMTP TLS／STARTTLS、HTTPS 通用 webhook 和飞书文本机器人。地址、发送方与接收方由本机管理员配置；密码、bearer token、含密钥的 webhook URL 只引用进程环境变量。关闭重定向和隐式环境代理，响应限制 8 KiB，单通道 socket timeout 为 1–10 秒。无真实外发配置或验收授权时仅使用本地合成收件端。

外发仅接受现有 `RedactedNotification` 白名单：随机通知 ID、HMAC 来源 token、风险级别、人工查看提示及禁止自动动作标记。没有客户行、指标、任务名称、文件路径或原始异常。事件仅写稳定错误码；目标只保存工作区密钥生成的 HMAC。凭据轮换不改变目标身份。

## 投递流程

独立进程与应用共用 outbox claim／续租／重试。应用内收件箱先幂等落地，随后逐通道外发；一个通道的准备或传输失败不阻断其他通道。首次尝试冻结通道集合及各自目标，未能解析的目标冻结为 unresolved。后续尝试不得替换目标；修复 unresolved 配置后，由新通知使用新目标，旧通知保留失败事实。首次尝试前尚未绑定目标的通知采用该次运行的配置。

每次新通道尝试在 SQLite 写事务内校验同一通知的有效租约及 token。每通道持久化 attempt，收到协议确认后追加 receipt；重试跳过已确认通道。SMTP Message-ID／webhook Idempotency-Key 在重试间稳定，但远端未必实现去重，不能承诺恰好一次投递。

进程崩溃或最终一次租约过期，将仍在发送的 attempt 结束为 unknown，并保留确认未知的错误码。租约过期后不得开始下一通道。已发出的请求可能迟到返回：保留原 unknown 历史，另记 late_accepted／late_failed；真实迟到确认可以建立 receipt，不能恢复旧租约。

## 数据与查看

operations 自有 schema 从 v3 原子升级至 v4，增加冻结路由、通道尝试、通道回执表及不可变约束。升级失败回滚全部 DDL 和版本，禁止新运行时覆盖未来版本。主应用 schema 版本不混入该组件升级。

原周期详情 API 在既有角色与任务范围检查之后返回通道尝试、回执及审计事件；capabilities 只列通道 ID 与类型。HTTP 2xx、飞书 code=0 和 SMTP 接受分别记录其确认语义，均不等于最终邮箱送达或人工已读。应用收件箱已读仍来自显式人工动作。

协议依据：[Python 3.13 SMTP 客户端](https://docs.python.org/3.13/library/smtplib.html)、[飞书自定义机器人](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)，2026-11-23 核对。飞书实现采用当前 `code` 字段，不以仅有历史 `StatusCode` 字段代替成功确认；签名校验型机器人配置尚未实现。

## 验收

覆盖部分通道失败、重启重试、目标变化／unresolved、拒收、坏响应、凭据异常脱敏、失租、最终崩溃、迟到确认、重复回收及升级回滚。通过本地验证证书的真实 SMTPS／HTTPS、重定向拒绝、独立 CLI 进程和受角色保护的周期 API 检查承载路径。外部服务实际可用性、真实收件人与操作系统调度安装独立验收，不从本地测试推导。

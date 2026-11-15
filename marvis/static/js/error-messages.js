import { t, setLocalizedText } from "./i18n.js";

// Codes are presentation keys, never instructions or substitutes for backend checks.
export const ERROR_MESSAGES = Object.freeze({
  ui_locale_load_failed: "语言资源加载失败，请重新选择语言后重试。",
  strategy_candidate_evidence_invalid: "策略候选证据校验未通过，请重新读取并核对来源。",
  collection_owner_required: "当前身份没有此资源的权限，请联系资源所有者。",
    collection_idempotency_conflict: "该业务编号已登记且内容不同，请核对原记录",
    collection_material_identity_conflict:
      "该导入编号已绑定其他文件或映射，请核对来源或使用新编号",
    collection_case_actor_forbidden: "当前会话不属于这些案件的配置人员",
    collection_material_actor_forbidden: "当前会话没有登记该来源的权限",
    collection_contract_invalid:
      "资料不符合业务合同，请核对必填字段、单位、时点及编号",

  blind_intake_must_precede_development: "该任务已开始开发。请新建空白建模任务，在注册任何开发材料前封存独立 OOT。",
  already_exposed_source_cannot_be_blind: "该原始材料曾进入普通开发路径，不能重新认定为盲 OOT。请使用从未暴露的新独立材料。",
  sealed_holdout_access_forbidden: "材料与已封存 OOT 的受保护身份重合，不能进入普通开发或预览。请使用独立的开发材料。",
  holdout_admission_identity_unverifiable: "当前来源无法在受保护范围内核对身份。为防止封存样本进入开发路径，已停止读取；请提供受支持且可验证的开发材料。",
  prior_exposure_provenance_unknown: "已有公开来源的身份记录不足以排除重合，不能宣称本批次为盲测。请使用可核对且从未暴露的新独立材料。",
  holdout_identity_already_reserved: "该材料或批次已封存。请打开原任务，原批次的评估次数不能重置。",
  native_model_receipt_missing_or_invalid: "模型缺少有效的原生训练证据。请在本任务使用内置训练工具生成模型后再冻结。",
  blind_development_requires_train_test_only: "开发材料只能包含 train/test。请移除 OOT 行，并保持独立封存材料不进入开发流程。",
  blind_development_requires_train_and_test: "请提供同时包含 train 和 test 的开发材料。",
  blind_development_schema_invalid: "开发材料缺少已声明的目标或切分字段。请检查字段后重新上传。",
  holdout_resource_profile_exceeded: "材料超过当前支持范围：64 MiB 文件、128 MiB 解码大小、100 万行、128 列。请由保管人员准备新的独立批次。",
  holdout_upload_too_large: "文件超过当前封存大小上限。请由保管人员准备符合支持范围的新批次。",
  holdout_role_forbidden: "当前身份缺少有效权限。请先绑定工作区身份，再由保管人员确认分工。",
  holdout_scope_forbidden: "当前身份未绑定此批次。请切换至该批次已指定的工作区身份。",
  holdout_evaluation_busy_or_recovery_required: "评估已预留或中断，次数不会因重复点击而增加。请刷新状态；中断时由保管人员审批安全恢复。",
  holdout_cannot_repeat_sample_read: "封存数据已读取，禁止重新评估。仅可恢复已保存且签名有效的结果；若无结果，本批次保持中断状态。",
  holdout_evaluation_failed_recovery_required: "评估中断，评估次数仍被保留。请由保管人员查看可用恢复动作。",
  final_model_freeze_immutable: "已冻结另一个最终模型，不能替换。请继续原模型的独立评估。",
  holdout_freeze_binding_failed: "模型冻结版本已变化。请刷新状态后继续。",
  holdout_result_integrity_failed: "结果完整性检查失败。请保留现场并联系保管人员；不可重新读取封存数据。",

  active_driver_job: "这个任务正在执行另一步，请等它结束。",
  confirmation_snapshot_stale: "确认内容已变化，请刷新并重新核对。",
  validation_input_contract_requires_confirmation: "请先确认上面的验证字段，再运行。",
  llm_no_enabled_model: "请先在设置中配置至少一个启用的大模型。",
  llm_selected_model_unavailable: "当前选择的模型不可用，请重新选择或到设置中检查配置。",
  llm_model_configuration_incomplete: "当前选择的模型缺少 API Base URL 或模型名，请到设置中补全配置。",
  blind_oot_budget_prevents_task_deletion: "此任务已使用盲测预算，需保留审计记录，不能删除。",
  blind_task_uses_custody_entry_points: "请通过盲测托管入口操作此任务。",
  identity_resource_forbidden: "当前身份没有此资源的权限，请联系资源所有者。",
  identity_execution_surface_unsupported: "当前身份模式不支持此操作，请使用受治理的执行入口。",
  identity_unregistered_file_forbidden: "请先登记材料，再通过任务读取。",
  session_identity_required: "请先绑定当前会话身份。",
  host_not_allowed: "此访问地址未获允许，请使用配置的服务地址。",
  origin_not_allowed: "此页面来源未获允许，请从服务首页重新打开。",
  task_not_found: "任务不存在或已被删除，请刷新任务列表。",
  dataset_not_found: "数据集不存在，请重新选择已登记的数据。",
  sync_native_source_changed: "来源版本已变化，请重新生成交接文件。",
  sync_native_readback_changed: "接收的资源已变化，请重新核对版本。",
  sync_signature_invalid: "交接文件的签名未通过校验，请重新获取原文件。",
  sync_material_contract: "交接材料不完整，请检查文件后重新选择。",
  collection_batch_not_found: "催收批次不存在，请刷新后重新选择。",
  collection_batch_integrity_failed: "批次证据校验未通过，请重新读取并核对来源。",
  collection_batch_actor_forbidden: "当前身份不能操作此催收批次，请核对权限。",
  collection_future_knowledge_cutoff: "信息截止时间不能晚于当前时间，请修改后重试。",
  request_timeout: "请求等待超时，请查看当前状态后重试。",
  network_unavailable: "无法连接服务，请检查服务和网络连接。",
  invalid_response: "服务返回了无法读取的内容，请稍后重试。",
  desktop_reveal_unavailable: "请在运行 MARVIS 的 Mac 上直接打开本地页面后重试。",
  task_source_directory_unavailable: "材料目录已不存在，请核对任务路径。",
  desktop_reveal_failed: "无法打开访达，请复制材料目录路径后手动打开。",
});

const GENERIC = "操作没有完成，请核对当前状态后重试。";
const CODE = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/;

export function errorCode(error) {
  const detail = error?.detail ?? error?.payload?.detail;
  const candidate = detail?.code ?? error?.code ?? (typeof detail === "string" ? detail : error?.message ?? error);
  return typeof candidate === "string" && CODE.test(candidate.trim()) ? candidate.trim() : "";
}

function readable(value) {
  if (typeof value !== "string") return "";
  const text = value.trim();
  // Do not display raw JSON, HTML error pages, or standalone machine codes.
  if (!text || /[{}]|<\/?(?:html|body|head|!doctype)\b/i.test(text) || CODE.test(text)) return "";
  return text;
}

export function describeError(error, { localize = true } = {}) {
  const translate = localize ? t : (text) => text;
  const detail = error?.detail ?? error?.payload?.detail ?? error;
  const next = readable(detail?.next_action);
  if (next) return translate(next);
  const code = errorCode(error);
  if (code) return translate(ERROR_MESSAGES[code] || GENERIC);
  const values = Array.isArray(detail) ? detail.map((item) => item?.msg) : detail?.problems;
  const messages = Array.isArray(values) ? values.map(readable).filter(Boolean) : [];
  const message = readable(detail?.message) || readable(detail) || messages.join("; ") || readable(error?.message);
  return translate(message || GENERIC);
}

export function errorDiagnostic(error) {
  // Keep credentials, request bodies, arbitrary server objects, and stack data out
  // of both visible diagnostics and automatic console logging.
  const code = errorCode(error);
  const status = Number(error?.status);
  return [code, Number.isInteger(status) && status > 0 ? `HTTP ${status}` : ""].filter(Boolean).join(" · ");
}

export function renderError(container, error) {
  if (!container) return;
  setLocalizedText(container, describeError(error, { localize: false }));
  const diagnostic = errorDiagnostic(error);
  const doc = container.ownerDocument;
  if (!diagnostic || !doc?.createElement || !container.append) return;
  const details = doc.createElement("details");
  details.className = "error-diagnostic";
  const summary = doc.createElement("summary");
  setLocalizedText(summary, "错误详情");
  const code = doc.createElement("code");
  code.setAttribute("translate", "no");
  code.textContent = diagnostic;
  details.append(summary, code);
  container.append(details);
}

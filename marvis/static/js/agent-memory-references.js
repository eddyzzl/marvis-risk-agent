// @ts-check
import { escapeHtml } from "./ui-utils.js";

/** @typedef {{memory_type?: string, recorded_at?: string, source_available?: boolean,
 * has_source?: boolean, source_task_name?: string, source_task_created_at?: string}} ReferenceDisplay */
/** @typedef {{id?: string, memory_id?: string, kind?: string, memory_type?: string,
 * source_task_id?: string, confidence?: string|number, use_reason?: string, reason?: string,
 * support_count?: number, source_memory_ids?: string[], display?: ReferenceDisplay}} MemoryReference */

/** @type {Record<string, string>} */
const MEMORY_LABELS = {
  user_preference: "用户偏好", field_convention: "字段口径", field_profile: "字段口径",
  validation_pitfall: "验证经验", task_experience: "任务经验", model_experience: "模型经验",
  feature_experience: "特征经验", join_experience: "数据关联经验", strategy_experience: "策略经验",
  risk_analysis_experience: "风险分析经验", skill_experience_reserved: "工作流经验",
};
/** @type {Record<string, string>} */
const REASON_LABELS = {
  workflow_insight: "辅助任务解读", gate_memory_anchor: "辅助确认与风险提醒",
  chat: "辅助回答", metrics: "辅助指标解读", report: "辅助报告措辞",
  word_conclusion: "辅助报告措辞", planning: "辅助任务规划",
};

/** @param {unknown} value */
function dateLabel(value) {
  const text = String(value || "");
  return /^\d{4}-\d{2}-\d{2}(?:T|$)/.test(text) ? text.slice(0, 10) : "";
}

/** @param {unknown} value */
function confidenceLabel(value) {
  if (value === undefined || value === null || value === "") return "";
  const named = { high: "高", medium: "中", low: "低", very_low: "很低" }[String(value)];
  if (named) return named;
  const number = Number(value);
  return Number.isFinite(number) ? `${Math.round(number <= 1 ? number * 100 : number)}%` : "";
}

/** @param {MemoryReference[]} references */
export function renderAgentMemoryReferences(references = []) {
  if (!Array.isArray(references) || !references.length) return "";
  const valid = references.filter((reference) => reference && typeof reference === "object");
  if (!valid.length) return "";
  const rows = valid.map((reference) => {
    const display = reference.display || {};
    const id = String(reference.id || reference.memory_id || "");
    const kind = reference.kind === "distillation" ? "distillation" : "raw";
    const type = MEMORY_LABELS[display.memory_type || reference.memory_type || ""] || "历史记忆";
    const name = display.source_available && display.source_task_name ? display.source_task_name : "";
    const title = name || (display.has_source || reference.source_task_id ? "历史任务已不可用" : type);
    const date = dateLabel(name ? display.source_task_created_at : display.recorded_at);
    const confidence = confidenceLabel(reference.confidence);
    const sources = reference.source_memory_ids?.length || 0;
    const reason = REASON_LABELS[reference.use_reason || reference.reason || ""] || "辅助解释";
    const facts = [
      name ? type : "", kind === "distillation" ? "进化沉淀" : "", date,
      sources ? `来源记忆 ${sources}` : "",
      reference.support_count !== undefined ? `支持 ${reference.support_count}` : "",
      confidence ? `置信度 ${confidence}` : "", reason,
    ].filter(Boolean).map((part) => `<span>${escapeHtml(part)}</span>`).join(" · ");
    return `<li class="agent-memory-reference"><span class="agent-memory-reference-main"><strong${name ? ' translate="no"' : ""}>${escapeHtml(title)}</strong><small>${facts}</small></span>${id ? `<button class="agent-memory-reference-action" type="button" data-agent-memory-inline-inspect="${escapeHtml(id)}" data-agent-memory-inline-kind="${kind}">查看</button>` : ""}</li>`;
  }).join("");
  return `<details class="agent-memory-references"><summary>引用记忆 ${valid.length}</summary><ul>${rows}</ul></details>`;
}

/** Remove only the legacy platform appendix exactly backed by its metadata.
 * Stored messages and free-form Agent/user prose remain unchanged.
 * @param {string} content
 * @param {{memory_references?: unknown[], memory_context?: {lines?: unknown[]}}} metadata
 */
export function memoryCitationContent(content, metadata = {}) {
  const lines = metadata.memory_context?.lines;
  if (!metadata.memory_references?.length || !Array.isArray(lines) || !lines.length
    || !lines.every((line) => typeof line === "string")) return content;
  const appendix = "\n\n**本次参考的历史记忆**\n" + lines.map((line) => `- ${line}`).join("\n");
  const position = content.lastIndexOf(appendix);
  if (position < 0) return content;
  const end = position + appendix.length;
  if (end < content.length && !content.slice(end).startsWith("\n\n")) return content;
  return content.slice(0, position) + content.slice(end);
}

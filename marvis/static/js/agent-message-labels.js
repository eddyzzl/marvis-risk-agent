// @ts-check
import { escapeHtml } from "./ui-utils.js";
import { normalizeModelTuningProgress } from "./v2/model_tuning_progress.js";
import { hasReportDraftValues } from "./report-draft-table.js";
import { renderAgentMarkdown } from "./render-agent.js";

/** @param {Record<string, any>} message */
export function agentMessageIsResult(message) {
  if (message?.role !== "assistant") return false;
  const metadata = message?.metadata || {};
  if (Array.isArray(metadata.tables) && metadata.tables.length) return true;
  if (Array.isArray(metadata.report_downloads) && metadata.report_downloads.length) return true;
  if (Array.isArray(metadata.reason_downloads) && metadata.reason_downloads.length) return true;
  if (metadata.report_download?.download_url) return true;
  if (metadata.result_dataset?.dataset_id) return true;
  if (["sql_query_result", "monitoring_schedule_created"].includes(metadata.conversation_action?.kind)) return true;
  if (metadata.model_delivery) return true;
  if (metadata.risk_analysis_report) return true;
  if (metadata.summary_download_url) return true;
  return message?.stage === "word_conclusion_draft" && hasReportDraftValues(metadata.draft_values);
}

export function agentThinkingHtml() {
  return [
    '<span class="agent-thinking" role="status" aria-live="polite">',
    '<span class="agent-thinking-text">正在思考</span>',
    '<span class="agent-thinking-dots" aria-hidden="true"><span></span><span></span><span></span></span>',
    "</span>",
  ].join("");
}

// D6: the avatar replaces the default speaker word; a brand.json validator alias
// and the phase / step / round context stay visible
// ("Agent · 特征 · 筛选特征" -> "特征 · 筛选特征").
/** @param {string} label @param {string} speaker */
export function agentMessageMetaHtml(label, speaker) {
  const text = String(label || "");
  const visible = speaker === "Agent" && text.startsWith("Agent")
    ? text.slice("Agent".length).replace(/^ · /, "")
    : text;
  const parts = visible.split(" · ").map((part, index) => (
    `<span${index === 0 && part === speaker ? ' translate="no"' : ""}>${escapeHtml(part)}</span>`
  ));
  return visible ? `<div class="agent-message-meta">${parts.join(" · ")}</div>` : "";
}

/** @param {unknown} content */
export function formatAgentMessageContent(content, { markdown = false } = {}) {
  if (markdown) return renderAgentMarkdown(content);
  return escapeHtml(content).replaceAll("\n", "<br>");
}


/**
 * @param {{
 *   taskSession: {taskId: string | null, task: {validator?: string} | null},
 *   getValidatorAliases: () => Record<string, string>,
 *   planRailController: {planStep: (metadata: Record<string, any>, taskId: string | null) => Record<string, any> | null},
 * }} options
 */
export function createAgentMessageLabels({ taskSession, getValidatorAliases, planRailController }) {
  /** @param {unknown} validator */
  function agentValidatorAlias(validator) {
    return getValidatorAliases()[String(validator || "").trim()] || "";
  }

  /** @param {unknown} [_stage] */
  function agentStageLabel(_stage) {
    return agentValidatorAlias(taskSession.task?.validator) || "Agent";
  }

  /** @param {Record<string, any>} message */
  function agentMessageMetaLabel(message, labelStage = message?.stage) {
    if (String(message?.metadata?.kind || "") === "tool_progress") {
      const tuningProgress = normalizeModelTuningProgress(message);
      if (tuningProgress) return tuningProgress.statusLabel;
    }
    const pieces = [agentStageLabel(labelStage)];
    const metadata = message?.metadata || {};
    const step = agentMessagePlanStep(metadata);
    const phase = metadata.phase || step?.phase || "";
    const stepTitle = metadata.step_title || step?.title || "";
    const runSeq = Number(metadata.run_seq);
    if (phase) pieces.push(String(phase));
    if (stepTitle) pieces.push(String(stepTitle));
    if (Number.isFinite(runSeq) && runSeq > 0) pieces.push(`第 ${runSeq} 轮`);
    return pieces.filter(Boolean).join(" · ");
  }

  /** @param {Record<string, any>} metadata */
  function agentMessagePlanStep(metadata = {}) {
    return planRailController.planStep(metadata, taskSession.taskId);
  }

  return { agentStageLabel, agentMessageMetaLabel };
}

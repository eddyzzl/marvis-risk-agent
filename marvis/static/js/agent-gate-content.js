// @ts-check
import { escapeHtml } from "./ui-utils.js";
import { driverGateBodyHtml as driverGateBodyHtmlController } from "./v2/driver_manual_analysis.js";
import { renderAdoptionGate as agentMessageAdoptionGateHtml } from "./v2/adoption_gate_controller.js";
import { renderDedupPicker as agentMessageDedupPickerHtml, renderJoinKeyPicker as agentMessageJoinKeyPickerHtml, renderJoinC1Form as agentMessageC1FormHtml } from "./v2/join_gate_controller.js";
import { renderModelingSetupPanel as agentMessageModelingSetupHtml } from "./v2/modeling_setup_panel.js";
import { renderFeatureBinningGate as agentMessageFeatureBinningHtml } from "./v2/feature_binning_gate.js";
import { renderSpecialValueGate as agentMessageSpecialValuesHtml } from "./v2/special_value_gate.js";
import { renderScreenGateTable as agentMessageScreenTableHtml } from "./v2/screen_gate_controller.js";

// Red flags are read from the backend's already-emitted "⚠️" markers for the
// compact task status.  Agent prose itself remains unboxed; structured widgets
// own their individual visual surfaces.
/** @param {Record<string, any>} message */
export function driverGateRedFlags(message) {
  /** @type {string[]} */
  const flags = [];
  const content = String(message?.content || "");
  for (const line of content.split("\n")) {
    const trimmed = line.trim();
    if (trimmed.startsWith("⚠️")) {
      flags.push(trimmed.replace(/^⚠️\s*/, "").replace(/\*\*/g, ""));
    }
  }
  const tables = Array.isArray(message?.metadata?.tables) ? message.metadata.tables : [];
  for (const table of tables) {
    const columns = Array.isArray(table?.columns) ? table.columns : [];
    /** @type {unknown[]} */
    const rows = Array.isArray(table?.rows) ? table.rows : [];
    rows.forEach((row) => {
      const cells = Array.isArray(row) ? row : [row];
      cells.forEach((cell, columnIndex) => {
        if (typeof cell !== "string" || !cell.includes("⚠️")) return;
        const label = columns[columnIndex] ?? "";
        const rowLabel = cells[0] ?? "";
        flags.push(`${escapeHtml(String(rowLabel))} · ${escapeHtml(String(label))}：${escapeHtml(cell.replace(/⚠️/g, "").trim())}`.replace(/^ · /, ""));
      });
    });
  }
  return flags;
}

// UX-2: agent-mode gate widgets reuse the exact renderers + widget/table
// placement manual mode uses (driverGateBodyHtmlController), instead of a
// separate agent-only render branch, so a screening table / dedup picker /
// modeling setup panel / join-C1 form always looks and behaves identically
// in both modes — the controllers underneath (screen_gate_controller.js etc.)
// are already mode-agnostic and post through the same structured
// /agent/messages fields (selection / dedup_strategies / adjust_params /
// expected_step_id). Free text in the composer remains a second channel that
// can advance the same gate (agent mode's LLM-routing value is kept, not
// replaced).
/** @param {{conversationOnly?: boolean}} options */
export function agentGateUsesConversationOnly(options = {}) {
  return options.conversationOnly === true;
}

/** @param {unknown} html */
export function stripGateButtonsHtml(html) {
  // Historical gate widgets remain valuable evidence, but stale continuation
  // buttons must not survive after a newer gate appears. Passive component
  // controls (collapse, local inspection) do not advance the workflow and stay
  // useful. The latest typed gate bypasses this filter and remains actionable.
  return String(html || "").replace(
    /<button\b(?![^>]*\bdata-gate-passive-control\b)[^>]*>[\s\S]*?<\/button>/gi,
    "",
  );
}

/** @param {unknown} content */
export function normalizeAgentConversationGateContent(content) {
  return String(content || "")
    .replace(
      /确认请回复「确认」继续；可直接操作下方控件，或用文字说明要调整的参数。/g,
      "如认可当前结果，可直接用自然语言表达同意并继续；也可直接操作下方控件，或说明具体调整。",
    )
    .replace(
      /确认无误回复「确认」；要改就用下方控件选好角色\/目标列后点「确认角色」。/g,
      "若角色与目标列无误，可直接用自然语言表达同意并继续；如需修改，请直接说明或使用下方控件。",
    )
    .replace(
      /Agent 模式请回复「继续」或「确认」；如需调整，直接用自然语言说明。/g,
      "Agent 模式可直接用自然语言表达同意并继续；如需调整，请说明具体要求。",
    )
    .replace(
      /上一步已完成。请回复「继续」或说明需要调整的内容。/g,
      "上一步已完成。可直接用自然语言表达同意并继续；如需调整，请说明具体要求。",
    )
    .replace(
      /手动模式请点击「开始执行」；Agent 模式请回复「开始」或「继续」。/g,
      "手动模式可点击「开始执行」；Agent 模式可直接用自然语言表达同意并开始执行。",
    )
    .replace(
      /收到。确认当前结果请回复「确认」继续。/g,
      "收到。如认可当前结果，可直接用自然语言表达同意并继续。",
    )
    .replace(
      /无误就回复「确认」，或用下方控件调整后点「确认角色」。/g,
      "若无误，可直接用自然语言表达同意并继续；如需调整，也可使用下方控件。",
    )
    .replace(
      /请查看当前节点并回复「确认」或给出调整指令以继续。/g,
      "请查看当前节点；认可后可直接用自然语言表达同意并继续，或说明具体调整。",
    )
    // D-10: the same hand-offs as the English UI receives them
    // (marvis/ui_locale_messages_en.py).
    .split("To confirm, reply `确认` to continue; you can also use the controls below, or describe the parameters to change.")
    .join("If the current result looks right, just say so in your own words to continue; you can also use the controls below or describe what to change.")
    .split("If correct, reply `确认`; to change, pick the roles/target column below and click “Confirm roles”.")
    .join("If the roles and target column are right, just say so in your own words to continue; to change them, say what to change or use the controls below.")
    .split("In Agent mode reply `继续` or `确认`; to adjust, just describe it in your own words.")
    .join("In Agent mode just say you agree to continue; to adjust, describe what you need.")
    .split("The previous step is done. Reply `继续`, or describe what to adjust.")
    .join("The previous step is done. Just say you agree to continue, or describe what to adjust.")
    .split("In manual mode click “Start”; in Agent mode reply `开始` or `继续`.")
    .join("In manual mode click “Start”; in Agent mode just say you agree to start.")
    .split("Got it. To accept the current result, reply `确认` to continue.")
    .join("Got it. If the current result looks right, just say so in your own words to continue.")
    .split("If correct, reply `确认`, or adjust with the controls below and click “Confirm roles”.")
    .join("If correct, just say so in your own words to continue; you can also adjust with the controls below.")
    .split("Review the current node and reply `确认`, or give an adjustment, to continue.")
    .join("Review the current node; if it looks right, just say so to continue, or describe what to change.");
}

/** @param {(message: Record<string, any>) => string} agentMessageTablesHtml */
export function createAgentGateBodyRenderer(agentMessageTablesHtml) {
  /** @param {Record<string, any>} message @param {boolean} interactive @param {{conversationOnly?: boolean}} options */
  return function agentMessageGateBodyHtml(message, interactive, options = {}) {
    const conversationOnly = agentGateUsesConversationOnly(options);
    const html = driverGateBodyHtmlController(message, {
      renderC1Form: agentMessageC1FormHtml,
      renderDedupPicker: agentMessageDedupPickerHtml,
      renderJoinKeyPicker: agentMessageJoinKeyPickerHtml,
      renderModelingSetup: agentMessageModelingSetupHtml,
      renderScreenTable: agentMessageScreenTableHtml,
      renderTables: agentMessageTablesHtml,
      renderAdoptionGate: agentMessageAdoptionGateHtml,
      renderFeatureBinning: agentMessageFeatureBinningHtml,
      renderSpecialValues: agentMessageSpecialValuesHtml,
    }, { interactive: conversationOnly ? false : interactive });
    return conversationOnly ? stripGateButtonsHtml(html) : html;
  };
}

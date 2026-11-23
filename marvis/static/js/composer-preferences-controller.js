// @ts-check
import { normalizeAgentEffort, normalizeAgentAcceptanceMode } from "./composer-preferences.js";
import { syncComposerModelControl } from "./composer-controls.js";
import { describeError, errorCode } from "./api.js";

const AGENT_NO_ENABLED_MODEL_MESSAGE = "请先在设置中配置并启用大模型，再发送 Agent 消息。";
const AGENT_NO_SELECTED_MODEL_MESSAGE = "请先选择一个可用大模型，再发送 Agent 消息。";
const agentComposerSelectIds = ["agentAcceptanceModeSelect", "agentModelSelect", "agentEffortSelect"];

/** @param {unknown} error */
export function agentModelConfigurationErrorMessage(error) {
  const code = errorCode(error);
  if (["llm_no_enabled_model", "llm_selected_model_unavailable", "llm_model_configuration_incomplete"].includes(code)) return describeError(error, { localize: false });
  if (code) return "";
  // One-version compatibility with plain-text errors from older servers.
  const message = String(/** @type {{message?: unknown} | null} */ (error)?.message || error || "");
  if (!message) return "";
  if (message.includes("请先在设置中配置至少一个启用的大模型")) {
    return AGENT_NO_ENABLED_MODEL_MESSAGE;
  }
  if (message.includes("当前选择的模型不可用")) {
    return "当前选择的模型不可用，请重新选择或到设置中检查配置。";
  }
  if (message.includes("当前选择的模型缺少 API Base URL 或模型名")) {
    return "当前选择的模型缺少 API Base URL 或模型名，请到设置中补全配置。";
  }
  return "";
}

/** @typedef {{model_id: string, display_name?: string, model_name?: string}} EnabledModel */
/**
 * Renders and binds task/home composers around the shared preference owner.
 * @param {{
 *   $: (id: string | undefined) => HTMLElement | null,
 *   taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>,
 *   preferences: ReturnType<typeof import('./composer-preferences.js').createComposerPreferences>,
 *   getLLMSettings: () => {default_model_id?: string, enabled_models?: EnabledModel[]},
 *   feedback: ReturnType<typeof import('./action-feedback.js').createActionFeedback>,
 *   showPlatformConfirm: (options: {title: string, message: string, confirmText: string, cancelText: string}) => Promise<boolean>,
 *   onClearance: FrameRequestCallback,
 * }} options
 */
export function createComposerPreferencesController({ $, taskSession, preferences, getLLMSettings, feedback, showPlatformConfirm, onClearance }) {
  function renderAgentModelOptions() {
    const select = /** @type {HTMLSelectElement} */ ($("agentModelSelect"));
    if (!select) return;
    const enabledModels = getLLMSettings().enabled_models || [];
    const configureModel = $("configureAgentModelButton");
    if (configureModel) configureModel.hidden = enabledModels.length > 0;
    syncComposerModelControl(select, enabledModels.length > 0);
    const preferred = agentPreferredModelId(enabledModels);
    const signature = JSON.stringify({
      default_model_id: getLLMSettings().default_model_id || "",
      models: enabledModels.map((model) => ({
        model_id: model.model_id || "",
        display_name: model.display_name || "",
        model_name: model.model_name || "",
      })),
    });
    if (select.dataset.agentModelOptionsSignature === signature) {
      select.disabled = enabledModels.length === 0;
      const preferredStillAvailable = Array.from(select.options).some((option) => option.value === preferred);
      if (document.activeElement !== select && preferred && preferredStillAvailable && select.value !== preferred) {
        select.value = preferred;
      }
      return;
    }
    select.dataset.agentModelOptionsSignature = signature;
    select.innerHTML = "";
    if (enabledModels.length === 0) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "未配置大模型";
      select.appendChild(option);
      select.disabled = true;
      return;
    }
    select.disabled = false;
    enabledModels.forEach((model) => {
      const option = document.createElement("option");
      option.value = model.model_id;
      option.translate = false;
      option.textContent = model.display_name || model.model_name || model.model_id;
      if (option.value === preferred) option.selected = true;
      select.appendChild(option);
    });
  }

  /** @param {EnabledModel[]} enabledModels */
  function agentPreferredModelId(enabledModels = getLLMSettings().enabled_models || []) {
    const enabledIds = new Set(
      enabledModels
        .map((model) => model.model_id || "")
        .filter(Boolean),
    );
    if (preferences.modelId && enabledIds.has(preferences.modelId)) return preferences.modelId;
    if (getLLMSettings().default_model_id && enabledIds.has(/** @type {string} */ (getLLMSettings().default_model_id))) {
      return getLLMSettings().default_model_id;
    }
    return enabledModels.find((model) => model.model_id)?.model_id || "";
  }

  function setAgentComposerNotice(message = "", kind = "info") {
    const notice = $("agentComposerNotice");
    if (!notice) return;
    if (!message) feedback.clearActionStatusOverride();
    notice.textContent = message || "";
    notice.className = `agent-composer-notice ${message ? kind : ""}`.trim();
    notice.setAttribute("role", kind === "error" ? "alert" : "status");
    notice.setAttribute("aria-live", kind === "error" ? "assertive" : "polite");
    requestAnimationFrame(onClearance);
  }

  function agentModelUnavailableMessage() {
    const enabledModels = getLLMSettings().enabled_models || [];
    if (enabledModels.length === 0) return AGENT_NO_ENABLED_MODEL_MESSAGE;
    const selectedId = /** @type {HTMLSelectElement} */ ($("agentModelSelect"))?.value || "";
    if (!selectedId) return AGENT_NO_SELECTED_MODEL_MESSAGE;
    return "";
  }

  /** @param {string} message */
  function showAgentModelGuidance(message) {
    if (!message) return false;
    setAgentComposerNotice(message, "error");
    feedback.setActionStatusOverride(message, "error");
    (getLLMSettings().enabled_models?.length ? /** @type {HTMLSelectElement} */ ($("agentModelSelect")) : $("configureAgentModelButton"))?.focus();
    return true;
  }

  function renderAgentEffortPreference() {
    const select = /** @type {HTMLSelectElement} */ ($("agentEffortSelect"));
    if (!select) return;
    preferences.effort = normalizeAgentEffort(preferences.effort);
    if (select.value !== preferences.effort) select.value = preferences.effort;
  }

  function renderAgentAcceptanceModePreference() {
    const select = /** @type {HTMLSelectElement} */ ($("agentAcceptanceModeSelect"));
    if (!select) return;
    preferences.acceptanceMode = normalizeAgentAcceptanceMode(preferences.acceptanceMode);
    if (select.value !== preferences.acceptanceMode) select.value = preferences.acceptanceMode;
    const chip = /** @type {HTMLElement | null} */ (select.closest(".agent-composer-acceptance"));
    if (chip) chip.dataset.acceptanceMode = preferences.acceptanceMode;
    // Relabel the auto-accept option per task type so the chip reads naturally for the
    // current flow (自动拼接/分析/建模) instead of always "自动审查".
    const autoOption = select.querySelector('option[value="auto_accept"]');
    if (autoOption) autoOption.textContent = autoAcceptLabel(taskSession.task?.task_type);
  }

  /** @param {string | undefined} taskType */
  function autoAcceptLabel(taskType) {
    switch (taskType) {
      case "data_join":
        return "自动拼接";
      case "feature_analysis":
        return "自动分析";
      case "modeling":
        return "自动建模";
      case "portfolio":
        return "自动组合分析";
      default:
        return "自动审查";
    }
  }

  async function confirmAutoAcceptanceMode() {
    const confirmed = await showPlatformConfirm({
      title: "开启自动审查",
      message: "自动模式仅处理低风险节点；强制业务决策与副作用授权始终需要人工操作。",
      confirmText: "开启",
      cancelText: "取消",
    });
    applyAgentAcceptanceMode(confirmed ? "auto_accept" : "normal");
  }

  /** @param {string} mode */
  function applyAgentAcceptanceMode(mode, { persist = true } = {}) {
    preferences.acceptanceMode = normalizeAgentAcceptanceMode(mode);
    /** @type {HTMLSelectElement} */ ($("agentAcceptanceModeSelect")).value = preferences.acceptanceMode;
    renderAgentAcceptanceModePreference();
    syncHomeComposerChips();
    if (persist) preferences.persistCurrentAgentComposerPreference({ acceptance_mode: preferences.acceptanceMode });
  }

  function blurChipSelectIfFocused() {
    const focused = /** @type {HTMLElement | null} */ (document.activeElement);
    if (!focused) return;
    if (!agentComposerSelectIds.includes(focused.id)) return;
    focused.blur();
  }

  // Mockup home composer (2026-10-19): its chips mirror the task composer's
  // selects in both directions. A pick on the home screen goes through the task
  // composer's own change handler, so it persists as the seed for the new task.
  /** @param {HTMLSelectElement} home */
  function syncHomeComposerChip(home) {
    const source = /** @type {HTMLSelectElement | null} */ ($(home?.dataset?.mirrors || ""));
    if (!home || !source) return;
    const options = [...source.options].map((option) => [option.value, /** @type {string} */ (option.textContent)]);
    const current = [...home.options].map((option) => [option.value, option.textContent]);
    if (JSON.stringify(options) !== JSON.stringify(current)) {
      home.replaceChildren(...options.map(([value, label]) => {
        const option = new Option(label, value);
        if (home.dataset.mirrors === "agentModelSelect" && value) option.translate = false;
        return option;
      }));
    }
    if (home.value !== source.value) home.value = source.value;
    home.disabled = source.disabled;
    if (home.dataset.mirrors === "agentModelSelect") syncComposerModelControl(home, !source.disabled);
    const chip = /** @type {HTMLElement | null} */ (home.closest(".agent-composer-chip"));
    if (chip) {
      chip.hidden = !source.options.length;
      if (chip.classList.contains("agent-composer-acceptance")) chip.dataset.acceptanceMode = source.value;
    }
  }

  function bindHomeComposerChips() {
    /** @type {NodeListOf<HTMLSelectElement>} */ (document.querySelectorAll("#homeComposer select[data-mirrors]")).forEach((home) => {
      const source = /** @type {HTMLSelectElement | null} */ ($(home.dataset.mirrors));
      if (!source) return;
      home.addEventListener("change", () => {
        if (source.value === home.value) return;
        source.value = home.value;
        source.dispatchEvent(new Event("change", { bubbles: true }));
        syncHomeComposerChip(home);
      });
      source.addEventListener("change", () => syncHomeComposerChip(home));
      if (typeof MutationObserver === "function") {
        new MutationObserver(() => syncHomeComposerChip(home)).observe(source, {
          childList: true,
          subtree: true,
          attributes: true,
          attributeFilter: ["disabled"],
        });
      }
      syncHomeComposerChip(home);
    });
  }

  // Programmatic value changes on the task composer fire no event; the home
  // screen re-syncs whenever it is shown.
  function syncHomeComposerChips() {
    /** @type {NodeListOf<HTMLSelectElement>} */ (document.querySelectorAll("#homeComposer select[data-mirrors]")).forEach(syncHomeComposerChip);
  }

  function agentEffort() {
    preferences.effort = normalizeAgentEffort(/** @type {HTMLSelectElement} */ ($("agentEffortSelect"))?.value || preferences.effort);
    return preferences.effort;
  }

  function agentAcceptanceModeValue() {
    preferences.acceptanceMode = normalizeAgentAcceptanceMode(/** @type {HTMLSelectElement} */ ($("agentAcceptanceModeSelect"))?.value || preferences.acceptanceMode);
    return preferences.acceptanceMode;
  }

  function bind() {
    /** @type {HTMLSelectElement} */ ($("agentModelSelect")).onchange = (event) => {
      preferences.modelId = /** @type {HTMLSelectElement} */ (event.target).value;
      setAgentComposerNotice("");
      preferences.persistCurrentAgentComposerPreference({ model_id: preferences.modelId });
      /** @type {HTMLElement} */ (event.target).blur();
    };
    /** @type {HTMLSelectElement} */ ($("agentEffortSelect")).onchange = (event) => {
      preferences.effort = normalizeAgentEffort(/** @type {HTMLSelectElement} */ (event.target).value);
      /** @type {HTMLSelectElement} */ (event.target).value = preferences.effort;
      preferences.persistCurrentAgentComposerPreference({ effort: preferences.effort });
      /** @type {HTMLElement} */ (event.target).blur();
    };
    /** @type {HTMLSelectElement} */ ($("agentAcceptanceModeSelect")).onchange = (event) => {
      const previousMode = preferences.acceptanceMode;
      preferences.acceptanceMode = normalizeAgentAcceptanceMode(/** @type {HTMLSelectElement} */ (event.target).value);
      /** @type {HTMLElement} */ (event.target).blur();
      // Phase 0B: AUTO only operates low-risk nodes.  Mandatory business decisions
      // and effect authorizations always stay with the local human principal.
      // V3 UI-23: switching into AUTO asks first (every task type and the home
      // composer, which mirrors this select); cancel returns to 默认权限.
      if (preferences.acceptanceMode === "auto_accept" && previousMode !== "auto_accept") {
        applyAgentAcceptanceMode(previousMode, { persist: false });
        void confirmAutoAcceptanceMode();
        return;
      }
      applyAgentAcceptanceMode(preferences.acceptanceMode);
    };
    bindHomeComposerChips();
    document.addEventListener(
      "mousedown",
      (event) => {
        const focused = /** @type {HTMLElement | null} */ (document.activeElement);
        if (!focused) return;
        if (!agentComposerSelectIds.includes(focused.id)) return;
        const chip = focused.closest(".agent-composer-chip");
        if (chip && !chip.contains(/** @type {Node | null} */ (event.target))) focused.blur();
      },
      true,
    );
    window.addEventListener("focus", () => {
      setTimeout(blurChipSelectIfFocused, 0);
    });
    for (const id of agentComposerSelectIds) {
      /** @type {HTMLElement} */ ($(id)).addEventListener("keyup", (event) => {
        if (event.key === "Escape") /** @type {HTMLElement} */ (event.currentTarget).blur();
      });
    }
  }

  return {
    renderAgentModelOptions, setAgentComposerNotice, agentModelUnavailableMessage,
    showAgentModelGuidance, renderAgentEffortPreference, renderAgentAcceptanceModePreference,
    syncHomeComposerChips, agentEffort, agentAcceptanceModeValue, bind,
  };
}

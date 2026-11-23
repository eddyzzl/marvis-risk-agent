// @ts-check
import { escapeHtml } from "./ui-utils.js";

/**
 * @typedef {{model_id?: string, display_name?: string, provider?: string, model_name?: string,
 * api_base_url?: string, enabled?: boolean, enable_thinking?: boolean, timeout_seconds?: number,
 * api_key?: string, has_api_key?: boolean}} LLMModel
 */
/** @typedef {{default_model_id: string, models: LLMModel[], enabled_models: LLMModel[]}} LLMSettings */
/**
 * Owns LLM profiles, editor state and the settings controls.
 * @param {{
 *   $: (id: string) => HTMLElement | null,
 *   api: typeof import('./api.js').api,
 *   renderEmptyConversationAction: () => void,
 *   renderAgentModelOptions: () => void,
 *   getBlockedTaskId: () => string | null,
 *   onSettingsSaved: (taskId: string | null) => void,
 *   runAction: (action: () => unknown, options: {actionId: string, busyText: string, taskScoped: boolean}) => unknown,
 * }} options
 */
export function createLLMSettingsController({ $, api, renderEmptyConversationAction, renderAgentModelOptions, getBlockedTaskId, onSettingsSaved, runAction }) {
  /** @type {LLMSettings} */
  let llmSettings = { default_model_id: "", models: [], enabled_models: [] };
  let llmSettingsLoaded = false;
  /** @type {number | null} */
  let llmEditingIndex = null;

  /** @param {string} message */
  function setLLMSettingsStatus(message, kind = "info") {
    const status = $("llmSettingsStatus");
    if (!status) return;
    status.textContent = message;
    status.className = `status ${kind}`.trim();
  }

  /** @param {string} message */
  function setLLMEngineEditStatus(message, kind = "info") {
    const status = $("llmEngineEditStatus");
    if (!status) return;
    status.textContent = message;
    status.className = `status ${kind}`.trim();
  }

  // GAP-8: LLM configuration preflight -- lets the user confirm base_url/model
  // name/api_key actually connect before saving, instead of only discovering a
  // typo once the agent silently degrades mid-conversation.
  /** @param {string} message */
  function setLLMEngineTestResult(message, kind = "info") {
    const status = $("llmEngineTestResult");
    if (!status) return;
    status.textContent = message;
    status.className = `status ${kind}`.trim();
  }

  async function testLLMEngineConnection() {
    const editing = llmEditingIndex !== null ? (llmSettings.models[llmEditingIndex] || {}) : null;
    const apiKey = /** @type {HTMLInputElement} */ ($("llmEngineApiKey")).value.trim();
    /** @type {{api_base_url: string, model_name: string, api_key: string, model_id?: string}} */
    const payload = {
      api_base_url: /** @type {HTMLInputElement} */ ($("llmEngineBaseUrl")).value.trim(),
      model_name: /** @type {HTMLInputElement} */ ($("llmEngineModelName")).value.trim(),
      api_key: apiKey,
    };
    if (!payload.api_base_url || !payload.model_name) {
      return setLLMEngineTestResult("请先填写 API 地址与模型名称。", "error");
    }
    if (!apiKey && editing && editing.has_api_key && editing.model_id) {
      // Key left blank on an edit -- test the already-saved model_id so the
      // stored (masked) api_key is used instead of an empty string.
      payload.model_id = editing.model_id;
    } else if (!apiKey) {
      return setLLMEngineTestResult("请先填写 API 密钥。", "error");
    }
    setLLMEngineTestResult("正在测试连接...");
    try {
      const result = await api("/api/settings/llm/test", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (result.ok) {
        setLLMEngineTestResult(
          `连接成功（${result.latency_ms}ms，模型：${result.model_echo || "-"}）。`,
          "success",
        );
      } else {
        setLLMEngineTestResult(result.error_detail || "连接失败。", "error");
      }
    } catch (error) {
      setLLMEngineTestResult(/** @type {{message?: string}} */ (error).message || "连接测试失败。", "error");
    }
  }

  /** @param {Partial<LLMSettings>} payload @returns {LLMSettings} */
  function normalizeLLMSettings(payload = {}) {
    return {
      default_model_id: payload.default_model_id || "",
      models: Array.isArray(payload.models) ? payload.models : [],
      enabled_models: Array.isArray(payload.enabled_models) ? payload.enabled_models : [],
    };
  }

  function renderLLMSettingsSummary() {
    const models = llmSettings.models || [];
    const systemButton = $("openGovernanceSettingsButton");
    if (models.length === 0) {
      if (systemButton) systemButton.dataset.llmSummary = "未配置";
      return;
    }
    const primary = models.find((model) => model.model_id === llmSettings.default_model_id) || models[0];
    const name = llmModelDisplayName(primary);
    if (systemButton) {
      systemButton.dataset.llmSummary = models.length > 1 ? `${name} 等 ${models.length} 个` : name;
    }
  }

  /** @param {LLMModel} model */
  function llmModelDisplayName(model = {}) {
    return model.display_name || model.model_name || model.model_id || "未命名模型";
  }

  function renderLLMModelProfiles() {
    const list = $("llmModelProfiles");
    if (!list) return;
    const models = llmSettings.models || [];
    const addButton = /** @type {HTMLElement} */ ($("addLLMModelButton"));
    if (addButton) addButton.hidden = models.length === 0;
    if (models.length === 0) {
      list.innerHTML = '<div class="llm-engine-empty"><span>还没有配置模型</span><button type="button" class="button primary" data-add-llm-model>添加模型</button></div>';
      return;
    }
    list.innerHTML = models.map((model, index) => {
      const name = llmModelDisplayName(model);
      const meta = [model.model_name, model.api_base_url].filter(Boolean).join(" · ") || "未填写连接信息";
      return [
        `<div class="llm-engine-item" data-llm-edit="${index}" role="button" tabindex="0">`,
        '<div class="llm-engine-item-info">',
        `<div class="llm-engine-item-name" translate="no">${escapeHtml(name)}</div>`,
        `<div class="llm-engine-item-url"${model.model_name || model.api_base_url ? ' translate="no"' : ""}>${escapeHtml(meta)}</div>`,
        "</div>",
        `<button class="engine-del-btn" type="button" data-llm-remove="${index}" title="删除模型" aria-label="删除模型">×</button>`,
        "</div>",
      ].join("");
    }).join("");
  }

  function collectLLMSettings() {
    const models = (llmSettings.models || []).map((model) => {
      /** @type {LLMModel} */
      const payload = {
        model_id: model.model_id || "",
        display_name: (model.display_name || "").trim(),
        provider: model.provider || "OpenAI Compatible",
        model_name: (model.model_name || "").trim(),
        api_base_url: (model.api_base_url || "").trim(),
        enabled: model.enabled !== false,
        enable_thinking: Boolean(model.enable_thinking),
        timeout_seconds: Number(model.timeout_seconds || 60),
      };
      if (typeof model.api_key === "string" && model.api_key.trim()) {
        payload.api_key = model.api_key.trim();
      } else if (model.has_api_key) {
        payload.has_api_key = true;
      }
      return payload;
    });
    // default_model_id is left for the server to derive — model selection happens
    // in the composer, not here.
    return { default_model_id: "", models };
  }

  async function loadLLMSettings({ silent = false } = {}) {
    try {
      const payload = await api("/api/settings/llm");
      llmSettings = normalizeLLMSettings(payload);
      llmSettingsLoaded = true;
      renderEmptyConversationAction();
      renderLLMModelProfiles();
      renderLLMSettingsSummary();
      renderAgentModelOptions();
      if (!silent) setLLMSettingsStatus("");
    } catch (error) {
      llmSettings = normalizeLLMSettings();
      llmSettingsLoaded = false;
      renderEmptyConversationAction();
      renderLLMModelProfiles();
      renderLLMSettingsSummary();
      renderAgentModelOptions();
      if (!silent) setLLMSettingsStatus(/** @type {{message?: string}} */ (error).message || "大模型配置读取失败。", "error");
    }
  }

  // Persists the current in-memory engine list. Throws on failure so callers can
  // roll back; status reporting is left to the caller's dialog.
  async function saveLLMSettings() {
    const blockedTaskId = getBlockedTaskId();
    const payload = await api("/api/settings/llm", {
      method: "PUT",
      body: JSON.stringify(collectLLMSettings()),
    });
    llmSettings = normalizeLLMSettings(payload);
    llmSettingsLoaded = true;
    renderEmptyConversationAction();
    renderLLMModelProfiles();
    renderLLMSettingsSummary();
    renderAgentModelOptions();
    onSettingsSaved(blockedTaskId);
  }

  function addLLMModelProfile() {
    openLLMEngineEdit(null);
  }

  /** @param {number} index */
  async function removeLLMModelProfile(index) {
    const previous = llmSettings.models || [];
    llmSettings = { ...llmSettings, models: previous.filter((_, i) => i !== index) };
    renderLLMModelProfiles();
    try {
      await saveLLMSettings();
      setLLMSettingsStatus("模型已删除。", "success");
    } catch (error) {
      llmSettings = { ...llmSettings, models: previous };
      renderLLMModelProfiles();
      setLLMSettingsStatus(/** @type {{message?: string}} */ (error).message || "删除失败。", "error");
    }
  }

  /** @param {number | null} index */
  function openLLMEngineEdit(index) {
    llmEditingIndex = index;
    const model = index === null ? {} : (llmSettings.models[index] || {});
    /** @type {HTMLElement} */ ($("llmEngineEditTitle")).textContent = index === null ? "添加模型" : "编辑模型";
    /** @type {HTMLInputElement} */ ($("llmEngineDisplayName")).value = model.display_name || "";
    /** @type {HTMLInputElement} */ ($("llmEngineModelName")).value = model.model_name || "";
    /** @type {HTMLInputElement} */ ($("llmEngineBaseUrl")).value = model.api_base_url || "";
    /** @type {HTMLInputElement} */ ($("llmEngineEnableThinking")).checked = Boolean(model.enable_thinking);
    const keyInput = /** @type {HTMLInputElement} */ ($("llmEngineApiKey"));
    keyInput.value = "";
    keyInput.placeholder = model.has_api_key ? "留空保持不变" : "sk-...";
    setLLMEngineEditStatus("");
    setLLMEngineTestResult("");
    /** @type {HTMLDialogElement} */ ($("llmEngineEditDialog")).showModal();
    /** @type {HTMLInputElement} */ ($("llmEngineDisplayName")).focus();
  }

  function closeLLMEngineEdit() {
    /** @type {HTMLDialogElement} */ ($("llmEngineEditDialog")).close();
    llmEditingIndex = null;
  }

  async function saveLLMEngineEdit() {
    const displayName = /** @type {HTMLInputElement} */ ($("llmEngineDisplayName")).value.trim();
    const modelName = /** @type {HTMLInputElement} */ ($("llmEngineModelName")).value.trim();
    const baseUrl = /** @type {HTMLInputElement} */ ($("llmEngineBaseUrl")).value.trim();
    const apiKey = /** @type {HTMLInputElement} */ ($("llmEngineApiKey")).value.trim();
    const editing = llmEditingIndex !== null ? (llmSettings.models[llmEditingIndex] || {}) : null;
    if (!modelName) return setLLMEngineEditStatus("请填写模型名称。", "error");
    if (!baseUrl) return setLLMEngineEditStatus("请填写 API 地址。", "error");
    if (!apiKey && !(editing && editing.has_api_key)) {
      return setLLMEngineEditStatus("请填写 API 密钥。", "error");
    }

    /** @type {LLMModel} */
    const model = editing
      ? { ...editing }
      : { model_id: "", provider: "OpenAI Compatible", timeout_seconds: 60, enabled: true, has_api_key: false };
    model.display_name = displayName;
    model.model_name = modelName;
    model.api_base_url = baseUrl;
    model.enable_thinking = /** @type {HTMLInputElement} */ ($("llmEngineEnableThinking")).checked;
    if (apiKey) {
      model.api_key = apiKey;
      model.has_api_key = true;
    }

    const previous = llmSettings.models || [];
    const models = editing
      ? previous.map((item, i) => (i === llmEditingIndex ? model : item))
      : [...previous, model];
    llmSettings = { ...llmSettings, models };

    try {
      setLLMEngineEditStatus("正在保存...");
      await saveLLMSettings();
      closeLLMEngineEdit();
      setLLMSettingsStatus("模型已保存。", "success");
    } catch (error) {
      llmSettings = { ...llmSettings, models: previous };
      renderLLMModelProfiles();
      setLLMEngineEditStatus(/** @type {{message?: string}} */ (error).message || "保存失败。", "error");
    }
  }

  function bind() {
    /** @type {HTMLElement} */ ($("addLLMModelButton")).onclick = addLLMModelProfile;
    /** @type {HTMLElement} */ ($("closeLLMEngineEditButton")).onclick = closeLLMEngineEdit;
    /** @type {HTMLElement} */ ($("cancelLLMEngineEditButton")).onclick = closeLLMEngineEdit;
    /** @type {HTMLElement} */ ($("saveLLMEngineEditButton")).onclick = () =>
      runAction(saveLLMEngineEdit, { actionId: "llmSettings", busyText: "正在保存模型...", taskScoped: false });
    /** @type {HTMLElement} */ ($("testLLMEngineConnectionButton")).onclick = testLLMEngineConnection;
    /** @type {HTMLElement} */ ($("llmModelProfiles")).addEventListener("click", (event) => {
      if (/** @type {HTMLElement} */ (event.target).closest("[data-add-llm-model]")) {
        addLLMModelProfile();
        return;
      }
      const removeButton = /** @type {HTMLElement | null} */ (/** @type {HTMLElement} */ (event.target).closest("[data-llm-remove]"));
      if (removeButton) {
        event.preventDefault();
        event.stopPropagation();
        runAction(() => removeLLMModelProfile(Number(removeButton.dataset.llmRemove)), {
          actionId: "llmSettings",
          busyText: "正在删除模型...",
          taskScoped: false,
        });
        return;
      }
      const editItem = /** @type {HTMLElement | null} */ (/** @type {HTMLElement} */ (event.target).closest("[data-llm-edit]"));
      if (editItem) openLLMEngineEdit(Number(editItem.dataset.llmEdit));
    });
    /** @type {HTMLElement} */ ($("llmModelProfiles")).addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const editItem = /** @type {HTMLElement | null} */ (/** @type {HTMLElement} */ (event.target).closest("[data-llm-edit]"));
      if (!editItem) return;
      event.preventDefault();
      openLLMEngineEdit(Number(editItem.dataset.llmEdit));
    });
  }

  return {
    setLLMSettingsStatus, renderLLMSettingsSummary, loadLLMSettings, bind,
    get settings() { return llmSettings; },
    get loaded() { return llmSettingsLoaded; },
  };
}

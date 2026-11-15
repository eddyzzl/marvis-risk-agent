import { defaultExecutionEnvironment } from "./state.js";
import { escapeHtml, fileName } from "./ui-utils.js";

/** Owns saved/pending execution settings and their settings-panel controls. */
export function createExecutionEnvironmentController({ $, api, onSaved }) {
  let executionEnvironmentOptions = [];
  let executionEnvironmentSettings = { ...defaultExecutionEnvironment };

  function setExecutionEnvironmentStatus(message, kind = "info") {
    const status = $("executionEnvironmentStatus");
    if (Array.isArray(message)) {
      status.innerHTML = message.map((part) => `<span>${escapeHtml(part)}</span>`).join(" · ");
    } else {
      status.textContent = message;
    }
    status.className = `status ${kind}`;
  }

  function normalizeExecutionEnvironment(settings = {}) {
    return {
      ...defaultExecutionEnvironment,
      ...(settings || {}),
    };
  }

  function executionEnvironmentSettingsFromOption(option = {}) {
    return {
      execution_mode: option.execution_mode || "jupyter_kernel",
      kernel_name: option.kernel_name || "",
      conda_env_name: option.conda_env_name || "",
      python_executable: option.python_executable || "",
    };
  }

  function executionEnvironmentSettingsMatch(option = {}, settings = {}) {
    const normalized = normalizeExecutionEnvironment(settings);
    if ((option.execution_mode || "") !== normalized.execution_mode) return false;
    if ((option.kernel_name || "") !== (normalized.kernel_name || "")) return false;
    if (normalized.execution_mode === "conda_env") {
      return (option.conda_env_name || "") === (normalized.conda_env_name || "");
    }
    if (normalized.execution_mode === "python_executable") {
      return (option.python_executable || "") === (normalized.python_executable || "");
    }
    return true;
  }

  function executionEnvironmentSettingsLabel(settings = executionEnvironmentSettings, options = executionEnvironmentOptions) {
    const normalized = normalizeExecutionEnvironment(settings);
    const matchedOption = (options || []).find((option) => executionEnvironmentSettingsMatch(option, normalized));
    if (matchedOption?.label) return matchedOption.label;
    if (normalized.execution_mode === "conda_env") {
      return `Conda · ${normalized.conda_env_name || "未选择"}`;
    }
    if (normalized.execution_mode === "python_executable") {
      return `Python · ${fileName(normalized.python_executable) || "未选择"}`;
    }
    return `Jupyter Kernel · ${normalized.kernel_name || "python3"}`;
  }

  function renderExecutionEnvironmentSummary() {
    const label = executionEnvironmentSettingsLabel();
    const systemButton = $("openGovernanceSettingsButton");
    if (systemButton) systemButton.title = `打开系统设置，当前执行环境：${label}`;
  }

  function addExecutionEnvironmentRow(list, option, selected) {
    const settings = executionEnvironmentSettingsFromOption(option);
    const unavailable = option.available === false;
    const row = document.createElement("button");
    row.type = "button";
    row.className = "exec-env-row" + (selected ? " selected" : "");
    row.setAttribute("role", "radio");
    row.setAttribute("aria-checked", selected ? "true" : "false");
    row.tabIndex = -1; // roving tabindex; the active row is promoted after render
    row.disabled = unavailable;
    row.dataset.settings = JSON.stringify(settings);
    const title = option.label || option.id || "未命名环境";
    const subParts = [];
    if (option.note) subParts.push(option.note);
    if (unavailable) subParts.push("不可用");
    const sub = subParts.map((part) => `<span>${escapeHtml(part)}</span>`).join(" · ");
    row.innerHTML =
      '<span class="exec-env-check" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7"></path></svg></span>' +
      '<span class="exec-env-row-text">' +
      `<span class="exec-env-row-title">${escapeHtml(title)}</span>` +
      (sub ? `<span class="exec-env-row-sub">${sub}</span>` : "") +
      "</span>";
    list.appendChild(row);
  }

  function renderExecutionEnvironmentOptions(options = [], settings = {}) {
    executionEnvironmentOptions = Array.isArray(options) ? options : [];
    const list = $("executionEnvironmentList");
    if (!list) return;
    const normalized = normalizeExecutionEnvironment(settings);
    list.innerHTML = "";

    const rows = [];
    let selected = false;
    for (const option of executionEnvironmentOptions) {
      // Only the first match is marked selected, so at most one row is checked.
      const matches = !selected && executionEnvironmentSettingsMatch(option, normalized);
      rows.push({ option, selected: matches });
      selected = selected || matches;
    }

    if (!selected && (normalized.kernel_name || normalized.conda_env_name || normalized.python_executable)) {
      rows.push({
        option: {
          id: "saved-current",
          label: "当前保存配置",
          ...normalized,
          note: "未在本次扫描结果中匹配",
          available: true,
        },
        selected: true,
      });
      selected = true;
    }

    if (rows.length === 0) {
      const empty = document.createElement("div");
      empty.className = "exec-env-empty";
      empty.textContent = "未扫描到可用 Python 环境";
      list.appendChild(empty);
      return;
    }

    if (!selected) {
      const firstAvailable = rows.find((row) => row.option.available !== false);
      if (firstAvailable) firstAvailable.selected = true;
    }

    for (const row of rows) addExecutionEnvironmentRow(list, row.option, row.selected);

    // Promote one row to the group's tab stop (roving tabindex): the selected
    // row, else the first selectable row.
    const focusTarget =
      list.querySelector(".exec-env-row.selected:not(:disabled)") ||
      list.querySelector(".exec-env-row:not(:disabled)");
    if (focusTarget) focusTarget.tabIndex = 0;
  }

  function handleExecutionEnvironmentListKeydown(event) {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const rows = [...$("executionEnvironmentList").querySelectorAll(".exec-env-row:not(:disabled)")];
    if (!rows.length) return;
    event.preventDefault();
    const current = event.target.closest(".exec-env-row");
    let idx = rows.indexOf(current);
    if (event.key === "Home") idx = 0;
    else if (event.key === "End") idx = rows.length - 1;
    else if (event.key === "ArrowDown") idx = idx < 0 ? 0 : (idx + 1) % rows.length;
    else idx = idx < 0 ? rows.length - 1 : (idx - 1 + rows.length) % rows.length;
    const next = rows[idx];
    for (const row of rows) row.tabIndex = row === next ? 0 : -1;
    next.focus();
  }

  function populateExecutionEnvironmentForm(settings = {}, options = executionEnvironmentOptions) {
    const normalized = normalizeExecutionEnvironment(settings);
    executionEnvironmentSettings = normalized;
    renderExecutionEnvironmentOptions(options, normalized);
    renderNotebookMemoryLimitInput(normalized);
    const networkSelect = $("notebookNetworkModeSelect");
    if (networkSelect) networkSelect.value = normalized.notebook_network_mode;
    renderExecutionEnvironmentSummary();
  }

  function renderNotebookMemoryLimitInput(settings = executionEnvironmentSettings) {
    const input = $("notebookMemoryLimitInput");
    if (!input || document.activeElement === input) return; // don't clobber mid-edit
    const limit = settings?.notebook_memory_limit_mb;
    input.value = Number.isFinite(limit) && limit > 0 ? String(limit) : "";
  }

  function handleNotebookNetworkModeChange() {
    const select = $("notebookNetworkModeSelect");
    if (!select || !["trusted_local", "loopback_only"].includes(select.value)) return;
    saveExecutionEnvironmentSettings({ ...executionEnvironmentSettings, notebook_network_mode: select.value });
  }

  function handleNotebookMemoryLimitChange() {
    const input = $("notebookMemoryLimitInput");
    if (!input) return;
    const raw = String(input.value || "").trim();
    let limit = null;
    if (raw !== "") {
      const parsed = Number(raw);
      limit = Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed) : null;
    }
    // No-op if unchanged, so a plain focus/blur doesn't trigger a save round-trip.
    if ((executionEnvironmentSettings?.notebook_memory_limit_mb ?? null) === limit) {
      renderNotebookMemoryLimitInput();
      return;
    }
    saveExecutionEnvironmentSettings({ ...executionEnvironmentSettings, notebook_memory_limit_mb: limit });
  }

  function handleExecutionEnvironmentListClick(event) {
    const row = event.target.closest(".exec-env-row");
    if (!row || row.disabled) return;
    let settings;
    try {
      settings = { ...defaultExecutionEnvironment, ...JSON.parse(row.dataset.settings || "{}") };
    } catch (_) {
      setExecutionEnvironmentStatus("执行环境配置解析失败，请重新扫描后再选择。", "error");
      return;
    }
    // Selecting a kernel must not wipe a configured notebook memory cap.
    settings.notebook_memory_limit_mb = executionEnvironmentSettings?.notebook_memory_limit_mb ?? null;
    settings.notebook_network_mode = executionEnvironmentSettings?.notebook_network_mode ?? "trusted_local";
    settings.worker_isolation_mode = executionEnvironmentSettings?.worker_isolation_mode ?? "trusted_local";
    // Optimistically move the checkmark; saveExecutionEnvironmentSettings reverts on failure.
    for (const item of $("executionEnvironmentList").querySelectorAll(".exec-env-row")) {
      const on = item === row;
      item.classList.toggle("selected", on);
      item.setAttribute("aria-checked", on ? "true" : "false");
    }
    saveExecutionEnvironmentSettings(settings);
  }

  function renderExecutionEnvironmentValidation(validation = {}) {
    if (!validation || Object.keys(validation).length === 0) return;
    const parts = [
      validation.message,
      validation.kernel_name ? `Kernel: ${validation.kernel_name}` : "",
      validation.python_version ? `Python: ${validation.python_version}` : "",
      validation.network_capability?.message || "",
      validation.network_capability?.next_action || "",
    ].filter(Boolean);
    setExecutionEnvironmentStatus(parts.length ? parts : "执行环境已保存。", validation.ok === false ? "error" : "success");
  }

  async function loadExecutionEnvironmentSettings({ silent = false } = {}) {
    try {
      const payload = await api("/api/settings/execution-environment/options");
      populateExecutionEnvironmentForm(payload.settings, payload.options || []);
      if (!silent) {
        renderExecutionEnvironmentValidation(payload.validation);
        if (!payload.validation) setExecutionEnvironmentStatus("执行环境已加载。", "success");
      }
    } catch (error) {
      populateExecutionEnvironmentForm(defaultExecutionEnvironment, []);
      if (!silent) setExecutionEnvironmentStatus(error.message || "执行环境读取失败。", "error");
    }
  }

  async function refreshExecutionEnvironmentOptions() {
    setExecutionEnvironmentStatus("正在扫描 Python 环境...");
    await loadExecutionEnvironmentSettings();
  }

  async function saveExecutionEnvironmentSettings(settings) {
    const list = $("executionEnvironmentList");
    try {
      setExecutionEnvironmentStatus("正在验证并保存环境...");
      if (list) list.classList.add("is-saving");
      const payload = await api("/api/settings/execution-environment", {
        method: "PUT",
        body: JSON.stringify({ ...defaultExecutionEnvironment, ...(settings || {}) }),
      });
      populateExecutionEnvironmentForm(payload.settings, executionEnvironmentOptions);
      await onSaved();
      renderExecutionEnvironmentValidation(payload.validation);
      if (!payload.validation) setExecutionEnvironmentStatus("执行环境已保存。", "success");
    } catch (error) {
      if (error?.detail?.code === "execution_settings_unreadable") {
        // Unreadable settings are repaired in steps: keep each explicit choice
        // (never the placeholder) until every unknown field has been chosen.
        const chosen = Object.fromEntries(Object.entries(settings || {}).filter(([, value]) => value !== "settings_unreadable"));
        executionEnvironmentSettings = { ...executionEnvironmentSettings, ...chosen };
        setExecutionEnvironmentStatus(error.detail.message, "error");
        return;
      }
      // Revert the optimistic checkmark to the last known-good selection.
      populateExecutionEnvironmentForm(executionEnvironmentSettings, executionEnvironmentOptions);
      setExecutionEnvironmentStatus(error.message || "执行环境保存失败。", "error");
    } finally {
      if (list) list.classList.remove("is-saving");
    }
  }

  return {
    setExecutionEnvironmentStatus,
    renderExecutionEnvironmentSummary,
    loadExecutionEnvironmentSettings,
    refreshExecutionEnvironmentOptions,
    saveExecutionEnvironmentSettings,
    handleExecutionEnvironmentListKeydown,
    handleExecutionEnvironmentListClick,
    handleNotebookNetworkModeChange,
    handleNotebookMemoryLimitChange,
    getSettings: () => executionEnvironmentSettings,
    mergeSettings: (settings) => {
      executionEnvironmentSettings = { ...executionEnvironmentSettings, ...settings };
    },
  };
}

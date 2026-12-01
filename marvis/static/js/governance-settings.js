// @ts-check
import { createProductionGovernanceController } from "./production-governance-controller.js";
import { createInstitutionPanel } from "./institution_panel.js";
import { createInstanceSynchronizationPanel } from "./instance_sync_panel.js";
import { createGovernedCapabilitiesPanel } from "./governed_capabilities_panel.js";
import { mountGovernanceExtensionPanels } from "./v2/governance_extensions.js";
import { renderPluginManager } from "./v2/plugin_manager.js";
import { renderSkillManager } from "./v2/skill_manager.js";
import { renderTierSettings } from "./v2/capability.js";
import { createLazyRefreshPanel } from "./lazy-panel.js";
import { reportUiError } from "./ui-feedback.js";
import { api } from "./api.js";

/** @typedef {{title: string, subtitle: string, extensionTitle?: string, extensionDescription?: string}} PanelCopy */
/** @typedef {{load?: boolean, loadMemoryItems?: boolean}} PanelLoadOptions */
/** @type {Record<string, PanelCopy>} */
const governanceSettingsCopy = {
  "signed-capabilities": { title: "签名与版本", subtitle: "核验发布者、确认安装权限，并管理保留版本与回滚。" },
  "institution": { title: "身份与资源授权", subtitle: "配置受信签发方、登录身份，以及按任务和资源授予权限。" },
  "instance-sync": { title: "跨实例交接", subtitle: "核验节点和签名材料，接收准确资源版本并读取原生产物。" },
  "execution-environment": {
    title: "执行环境",
    subtitle: "选择 Notebook 和工具运行使用的 Python 环境。",
  },
  llm: {
    title: "模型引擎",
    subtitle: "配置 Agent 会话可调用的大模型连接信息。",
  },
  production: {title:"决策服务与发布", subtitle:"构建冻结方案，通过独立审批、安装证据和治理指针管理本地决策服务。"},
  "memory-policy": {
    title: "记忆",
    subtitle: "控制 Agent 记忆的引用范围与沉淀规则；下方可查看与管理已积累的记忆。",
  },
  plugins: {
    title: "插件",
    subtitle: "管理可调用工具包，启停插件并查看插件暴露的工具。",
    extensionTitle: "插件",
    extensionDescription: "管理可调用工具包，启停插件并查看插件暴露的工具。",
  },
  workflows: {
    title: "Workflow 模板",
    subtitle: "任务编排模板：内置模板开箱即用，也可以编写自定义模板扩展平台能力。",
    extensionTitle: "Workflow 模板",
    extensionDescription: "任务编排模板：内置模板开箱即用，也可以编写自定义模板扩展平台能力。",
  },
  capabilities: {
    title: "能力档位",
    subtitle: "选择 Agent 自治程度；证据、确认门和安全护栏保持不变。",
    extensionTitle: "能力档位",
    extensionDescription: "选择 Agent 自治程度；证据、确认门和安全护栏保持不变。",
  },
};

/**
 * @param {{
 *   $: typeof import('./ui-utils.js').$, getTaskId: () => string | null,
 *   runAction: (action: () => Promise<unknown>, options: object) => unknown,
 *   showPlatformConfirm: ReturnType<typeof import('./platform-confirm.js').createPlatformConfirmController>['showPlatformConfirm'],
 *   agentMemoryPanel: ReturnType<typeof import('./agent-memory-panel.js').createAgentMemoryPanelController>,
 *   executionEnvironmentController: ReturnType<typeof import('./execution-environment.js').createExecutionEnvironmentController>,
 *   llmSettingsController: ReturnType<typeof import('./llm-settings.js').createLLMSettingsController>,
 *   workerIsolationPanel: {refresh: () => Promise<unknown>}
 * }} dependencies
 */
export function createGovernanceSettings({
  $, getTaskId, runAction, showPlatformConfirm,
  agentMemoryPanel, executionEnvironmentController, llmSettingsController, workerIsolationPanel,
}) {
  const { setExecutionEnvironmentStatus, loadExecutionEnvironmentSettings } = executionEnvironmentController;
  const { setLLMSettingsStatus, loadLLMSettings } = llmSettingsController;

  // These controls belong to the static settings shell. Extension panels mount lazily.
  /** @param {string} id */
  function requiredElement(id) {
    const node = $(id);
    if (!node) throw new Error(`Missing settings control: ${id}`);
    return node;
  }
  const dialog = /** @type {HTMLDialogElement} */ (requiredElement("governanceSettingsDialog"));
  const sidebarSettings = /** @type {HTMLDetailsElement | null} */ ($("sidebarSettings"));
  const productionGovernanceController = createProductionGovernanceController({
    root: requiredElement("productionGovernancePanel"),
    isVisible: () => dialog.open && activeGovernanceNav === "production",
    openIdentity: () => { closeGovernanceSettingsDialog(); requiredElement("operationsOpenButton").click(); },
  });

  const governedCapabilitiesPanel = createLazyRefreshPanel(() => createGovernedCapabilitiesPanel({ container: $("governedCapabilitiesPanel") }));
  const institutionPanel = createLazyRefreshPanel(() => createInstitutionPanel({ container: $("institutionPanel"), onIdentityChange: () => window.location.reload() }));
  const instanceSynchronizationPanel = createLazyRefreshPanel(() => createInstanceSynchronizationPanel({ container: $("instanceSynchronizationPanel"), getTaskId }));

  function openLLMSettingsDialog() {
    setLLMSettingsStatus("正在读取大模型配置...");
    openGovernanceSettingsCenter("llm");
  }

  let activeGovernanceNav = "execution-environment";

  /** @param {string} navKey */
  function governanceNavButton(navKey) {
    return /** @type {HTMLElement | null} */ (document.querySelector(`[data-governance-nav="${navKey}"]`));
  }

  function activeGovernanceButton(navKey = activeGovernanceNav) {
    return governanceNavButton(navKey) || governanceNavButton("execution-environment");
  }

  /** @param {string} navKey @param {HTMLElement | null} button */
  function setGovernanceCopy(navKey, button) {
    const copy = governanceSettingsCopy[navKey] || governanceSettingsCopy["execution-environment"];
    requiredElement("governanceSettingsTitle").textContent = copy.title;
    requiredElement("governanceSettingsSubtitle").textContent = copy.subtitle;
    if (button?.dataset?.extensionView) {
      requiredElement("governanceExtensionTitle").textContent = copy.extensionTitle || copy.title;
      requiredElement("governanceExtensionDescription").textContent = copy.extensionDescription || copy.subtitle;
    }
  }

  // Single, context-aware refresh for the dialog title bar. Only panels that load
  // remote data appear here; execution-environment keeps its own 扫描环境 action.
  /** @type {Record<string, () => unknown>} */
  const governanceRefreshActions = {
    "signed-capabilities": () => governedCapabilitiesPanel.refresh(),
    "institution": () => institutionPanel.refresh(),
    "instance-sync": () => instanceSynchronizationPanel.refresh(),
    production: () => productionGovernanceController.refresh(),
    plugins: () => runGovernanceExtensionAction(refreshGovernancePlugins),
    workflows: () => runGovernanceExtensionAction(refreshGovernanceSkills),
    capabilities: () => runGovernanceExtensionAction(refreshGovernanceCapability),
  };

  function syncGovernanceRefreshButton(navKey = activeGovernanceNav) {
    const button = /** @type {HTMLButtonElement | null} */ ($("governanceRefreshButton"));
    if (!button) return;
    const unavailable = !governanceRefreshActions[navKey];
    button.classList.toggle("is-unavailable", unavailable);
    button.disabled = unavailable;
    button.setAttribute("aria-hidden", unavailable ? "true" : "false");
  }

  function refreshActiveGovernancePanel() {
    const action = governanceRefreshActions[activeGovernanceNav];
    if (!action) return;
    const button = /** @type {HTMLButtonElement | null} */ ($("governanceRefreshButton"));
    if (button) {
      button.classList.add("is-spinning");
      window.setTimeout(() => button.classList.remove("is-spinning"), 700);
    }
    action();
  }

  function setGovernanceSettingsPanel(navKey = "execution-environment") {
    const button = activeGovernanceButton(navKey);
    const group = /** @type {HTMLDetailsElement | null | undefined} */ (button?.closest("details.governance-nav-group"));
    if (group) {
      group.open = true;
      if (Object.hasOwn(group.dataset, "searchOpen")) group.dataset.searchOpen = "true";
    }
    const normalizedNav = button?.dataset?.governanceNav || "execution-environment";
    const panel = button?.dataset?.governancePanel || "execution-environment";
    if (activeGovernanceNav === "production" && normalizedNav !== "production") productionGovernanceController.leave();
    activeGovernanceNav = normalizedNav;
    syncGovernanceRefreshButton(normalizedNav);
    for (const item of document.querySelectorAll("[data-governance-nav]")) {
      const selected = item === button;
      item.classList.toggle("selected", selected);
      item.setAttribute("aria-selected", selected ? "true" : "false");
    }
    for (const section of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[data-governance-panel-content]"))) {
      section.classList.toggle("selected", section.dataset.governancePanelContent === panel);
    }
    dialog.dataset.governanceActive = normalizedNav;
    dialog.dataset.extensionView = button?.dataset?.extensionView || "";
    setGovernanceCopy(normalizedNav, button);
    if (panel === "extensions") {
      mountGovernanceExtensions();
      setGovernanceExtensionStatus("");
    }
  }

  /** @param {string} [navKey] @param {PanelLoadOptions} [options] */
  function refreshGovernancePanel(navKey = activeGovernanceNav, options = {}) {
    if (navKey === "signed-capabilities" && options.load !== false) void governedCapabilitiesPanel.refresh();
    if (navKey === "institution" && options.load !== false) void institutionPanel.refresh().catch(reportUiError);
    if (navKey === "instance-sync" && options.load !== false) void instanceSynchronizationPanel.refresh().catch(reportUiError);
    if (navKey === "execution-environment" && options.load !== false) void workerIsolationPanel.refresh().catch((error) => {
      const message = error?.status === 401 ? "请先登录机构身份，再配置执行环境。"
        : error?.status === 403 ? "当前身份不能配置执行环境，请由管理员处理。" : "执行设置读取失败，请刷新后重试。";
      setExecutionEnvironmentStatus(message, "error");
    });
    if (navKey === "production" && options.load !== false) void productionGovernanceController.refresh();
    const button = activeGovernanceButton(navKey);
    if (button?.dataset?.governancePanel === "execution-environment" && options.load !== false) {
      runAction(loadExecutionEnvironmentSettings, {
        actionId: "executionEnvironment",
        busyText: "正在读取执行环境...",
        taskScoped: false,
      });
    }
    if (button?.dataset?.governancePanel === "llm" && options.load !== false) {
      runAction(loadLLMSettings, { actionId: "llmSettings", busyText: "正在读取大模型配置...", taskScoped: false });
    }
    if (button?.dataset?.governancePanel === "memory-policy" && options.load !== false) {
      runAction(loadMemoryPolicySettings, { actionId: "memoryPolicy", busyText: "正在读取记忆策略...", taskScoped: false });
      // The management workspace is always visible now, so load its records when
      // the panel opens (once) instead of lazily on a fold's toggle event.
      if (options.loadMemoryItems !== false && !agentMemoryPanel.hasItems()) {
        runAction(() => agentMemoryPanel.loadItems(), { actionId: "agentMemory", busyText: "正在读取 Agent 记忆...", taskScoped: false });
      }
    }
  }

  /** @param {string} [navKey] @param {PanelLoadOptions} [options] */
  function openGovernanceSettingsCenter(navKey = "execution-environment", options = {}) {
    closeSidebarSettingsMenu();
    setGovernanceSettingsPanel(navKey);
    if (!dialog.open) {
      dialog.showModal();
    }
    refreshGovernancePanel(navKey, options);
  }

  function closeGovernanceSettingsDialog() {
    dialog.close();
  }

  function closeSidebarSettingsMenu() {
    const settings = sidebarSettings;
    if (!settings) return;
    settings.open = false;
  }

  let sidebarSettingsOpenFrame = 0;

  function scheduleGovernanceSettingsFromSidebar() {
    if (sidebarSettingsOpenFrame || dialog?.open) return;
    sidebarSettingsOpenFrame = window.requestAnimationFrame(() => {
      sidebarSettingsOpenFrame = 0;
      openGovernanceSettingsCenter("execution-environment");
    });
  }

  /** @param {Event} event */
  function handleGovernanceSettingsNavClick(event) {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const viewTab = /** @type {HTMLElement | null} */ (target.closest("[data-agent-memory-view]"));
    if (viewTab) {
      agentMemoryPanel.setViewMode(viewTab.dataset.agentMemoryView, { reload: true });
      return;
    }
    const jump = /** @type {HTMLElement | null} */ (target.closest("[data-governance-jump]"));
    const navKey = jump
      ? jump.dataset.governanceJump
      : target.closest("[data-governance-nav]")?.getAttribute("data-governance-nav");
    if (!navKey) return;
    setGovernanceSettingsPanel(navKey);
    refreshGovernancePanel(navKey);
  }

  /** @param {Event} event */
  function handleGovernanceSettingsSearch(event) {
    const input = /** @type {HTMLInputElement} */ (event.currentTarget);
    const query = input.value.trim().toLowerCase();
    let visibleCount = 0;
    for (const item of document.querySelectorAll("[data-governance-nav]")) {
      const hidden = Boolean(query && !item.textContent.toLowerCase().includes(query));
      item.classList.toggle("hidden", hidden);
      if (!hidden) visibleCount += 1;
    }
    for (const group of document.querySelectorAll(".governance-nav-group")) {
      const visibleItems = group.querySelectorAll("[data-governance-nav]:not(.hidden)");
      group.classList.toggle("hidden", visibleItems.length === 0);
      if (group instanceof HTMLDetailsElement) {
        if (query) {
          if (!Object.hasOwn(group.dataset, "searchOpen")) group.dataset.searchOpen = String(group.open);
          if (visibleItems.length) group.open = true;
        } else if (Object.hasOwn(group.dataset, "searchOpen")) {
          group.open = group.dataset.searchOpen === "true";
          delete group.dataset.searchOpen;
        }
      }
    }
    const empty = $("governanceSettingsNavEmpty");
    if (empty) empty.hidden = visibleCount !== 0;
  }

  function setGovernanceExtensionStatus(message = "", kind = "") {
    const status = $("governanceExtensionStatus");
    if (!status) return;
    status.textContent = message;
    status.className = ["status", kind].filter(Boolean).join(" ");
  }

  function governanceExtensionActions() {
    /** @param {string} message */
    const showExtensionError = (message) => {
      setGovernanceExtensionStatus(message || "操作失败", "error");
    };
    return {
      pluginActions: {
        showError: showExtensionError,
        /** @param {string} name */
        confirmRemove: (name) => showPlatformConfirm({
          title: "移除插件",
          message: `确定移除插件「${name}」？移除后该插件提供的工具将不可用。`,
          confirmText: "移除",
          cancelText: "取消",
          tone: "danger",
        }),
      },
      skillActions: {
        showError: showExtensionError,
      },
      capabilityActions: {
        showError: showExtensionError,
      },
    };
  }

  function mountGovernanceExtensions() {
    const root = $("governanceExtensionMount");
    return root ? mountGovernanceExtensionPanels(root, governanceExtensionActions()) : null;
  }

  async function refreshGovernancePlugins() {
    const mounted = mountGovernanceExtensions();
    if (!mounted) return;
    const actions = governanceExtensionActions();
    setGovernanceExtensionStatus("正在读取插件...");
    await renderPluginManager(mounted.panels.pluginPanel, actions.pluginActions);
    setGovernanceExtensionStatus("插件已更新。", "success");
  }

  async function refreshGovernanceSkills() {
    const mounted = mountGovernanceExtensions();
    if (!mounted) return;
    const actions = governanceExtensionActions();
    setGovernanceExtensionStatus("正在读取 Workflow 模板...");
    await renderSkillManager(mounted.panels.skillPanel, actions.skillActions);
    setGovernanceExtensionStatus("Workflow 模板已更新。", "success");
  }

  async function refreshGovernanceCapability() {
    const mounted = mountGovernanceExtensions();
    if (!mounted) return;
    const actions = governanceExtensionActions();
    setGovernanceExtensionStatus("正在读取能力档位...");
    await renderTierSettings(mounted.panels.capabilityPanel, actions.capabilityActions);
    setGovernanceExtensionStatus("能力档位已更新。", "success");
  }

  /** @param {() => Promise<void>} action */
  function runGovernanceExtensionAction(action) {
    action().catch((error) => {
      setGovernanceExtensionStatus(error?.message || "扩展设置操作失败", "error");
    });
  }

  /** @param {string} message */
  function setMemoryPolicyStatus(message, kind = "info") {
    const status = $("memoryPolicyStatus");
    if (!status) return;
    status.textContent = message || "";
    status.className = `status ${kind}`;
  }

  /** @param {Record<string, boolean>} [settings] */
  function applyMemoryPolicy(settings = {}) {
    for (const input of /** @type {NodeListOf<HTMLInputElement>} */ (document.querySelectorAll(".memory-policy-switch"))) {
      const key = input.dataset.memoryPolicy;
      if (key && key in settings) input.checked = Boolean(settings[key]);
    }
  }

  function collectMemoryPolicy() {
    /** @type {Record<string, boolean>} */
    const out = {};
    for (const input of /** @type {NodeListOf<HTMLInputElement>} */ (document.querySelectorAll(".memory-policy-switch"))) {
      if (input.dataset.memoryPolicy) out[input.dataset.memoryPolicy] = Boolean(input.checked);
    }
    return out;
  }

  async function loadMemoryPolicySettings({ silent = false } = {}) {
    try {
      const payload = await api("/api/settings/memory-policy");
      applyMemoryPolicy(payload.settings || {});
      if (!silent) setMemoryPolicyStatus("");
    } catch (error) {
      if (!silent) setMemoryPolicyStatus((error instanceof Error && error.message) || "记忆策略读取失败。", "error");
    }
  }

  async function saveMemoryPolicySettings() {
    try {
      setMemoryPolicyStatus("正在保存记忆策略...");
      const payload = await api("/api/settings/memory-policy", {
        method: "PUT",
        body: JSON.stringify(collectMemoryPolicy()),
      });
      applyMemoryPolicy(payload.settings || {});
      setMemoryPolicyStatus("记忆策略已保存。", "success");
    } catch (error) {
      setMemoryPolicyStatus((error instanceof Error && error.message) || "记忆策略保存失败。", "error");
      loadMemoryPolicySettings({ silent: true });
    }
  }

  /** @param {Event} event */
  function handleMemoryPolicyChange(event) {
    if (event.target instanceof Element && event.target.closest(".memory-policy-switch")) saveMemoryPolicySettings();
  }

  /** @param {Event} event */
  function closeSidebarSettingsOnOutsideClick(event) {
    const settings = sidebarSettings;
    if (!settings?.open) return;
    const target = event.target;
    if (target instanceof Element && target.closest("#sidebarSettings")) return;
    settings.open = false;
  }

  function openGovernanceSettingsFromSidebar() {
    closeSidebarSettingsMenu();
    scheduleGovernanceSettingsFromSidebar();
  }

  /** @param {Event} event */
  function handleGovernanceSettingsPointerDown(event) {
    event.preventDefault();
    event.stopPropagation();
    closeSidebarSettingsMenu();
    scheduleGovernanceSettingsFromSidebar();
  }

  function bind() {
    requiredElement("configureAgentModelButton").onclick = openLLMSettingsDialog;
    requiredElement("homeConfigureAgentModelButton").onclick = openLLMSettingsDialog;
    requiredElement("createConfigureAgentModelButton").onclick = openLLMSettingsDialog;
    requiredElement("openGovernanceSettingsButton").addEventListener("pointerdown", handleGovernanceSettingsPointerDown, true);
    requiredElement("openGovernanceSettingsButton").onclick = openGovernanceSettingsFromSidebar;
    requiredElement("closeGovernanceSettingsButton").onclick = closeGovernanceSettingsDialog;
    dialog.addEventListener("click", handleGovernanceSettingsNavClick);
    dialog.addEventListener("close", () => productionGovernanceController.leave());
    for (const type of ["click", "submit", "change", "input"]) {
      requiredElement("productionGovernancePanel").addEventListener(type, event => productionGovernanceController.handle(event));
    }
    dialog.addEventListener("change", handleMemoryPolicyChange);
    requiredElement("governanceSettingsSearch").oninput = handleGovernanceSettingsSearch;
    requiredElement("governanceRefreshButton").onclick = refreshActiveGovernancePanel;
  }

  return { open: openGovernanceSettingsCenter, openModelSettings: openLLMSettingsDialog, closeSidebarSettingsOnOutsideClick, bind };
}

import { createValidationStepActions } from "./js/validation-step-actions.js";
import { createDriverAnalysis } from "./js/driver-analysis.js";
import { createTaskListCache } from "./js/task-list-cache.js";
import { createCurrentTaskContext, createCurrentTaskRenderer } from "./js/current-task-context.js";
import { bindWorkbenchDocumentActions } from "./js/workbench-document-actions.js";
import { initializeApp, installWorkbenchLanguage } from "./js/workbench-startup.js";
import { createConversationMessageLayout } from "./js/conversation-message-layout.js";
import { createWorkbenchConversation } from "./js/workbench-conversation.js";
import { createValidationEvidencePresenter, createTaskEvidenceReader } from "./js/validation-evidence.js";
import { createValidationProgress } from "./js/validation-progress.js";
import { createValidationStepRail } from "./js/validation-step-rail.js";
import { createValidationStepModel } from "./js/validation-step-model.js";
import { createAgentMessageRenderer } from "./js/agent-message-renderer.js";
import { createManualValidationActions } from "./js/manual-validation-actions.js";
import { createReportDraftConfirmation } from "./js/report-draft-confirmation.js";
import { createAgentGateBodyRenderer, driverGateRedFlags } from "./js/agent-gate-content.js";
import { createAgentMessageLabels } from "./js/agent-message-labels.js";
import { createValidationScanEvidence } from "./js/validation-scan-evidence.js";
import { createReportDraftWorkspace } from "./js/report-draft-workspace.js";
import { createWorkflowInspectors } from "./js/workflow-inspectors.js";
import { createGovernanceSettings } from "./js/governance-settings.js";
import { bindConversationInteractions, createConversationGateContexts } from "./js/conversation-interactions.js";
import { createResultScrollController } from "./js/result-scroll.js";
import { createLLMSettingsController } from "./js/llm-settings.js";
import { createComposerPreferences } from "./js/composer-preferences.js";
import { createComposerPreferencesController, agentModelConfigurationErrorMessage } from "./js/composer-preferences-controller.js";
import { createActionFeedback, validationBatchErrorTitle } from "./js/action-feedback.js";
import { createTaskDeletionController } from "./js/task-deletion.js";
import { createTaskListController } from "./js/task-list-controller.js";
import { createTaskListModel } from "./js/task-list-model.js";
import { taskDisplayName, reportTitleForTask } from "./js/task-labels.js";
import { createWorkbenchStatus } from "./js/workbench-status.js";
import { createPetCompanion } from "./js/pet-companion.js";
import { createWorkbenchSidebar } from "./js/workbench-sidebar.js";
import { createDriverResultTables } from "./js/driver-result-tables.js";
import { createExecutionEnvironmentController } from "./js/execution-environment.js";
import { mountComposerControls } from "./js/composer-controls.js";
import { createAgentMessageDisplay } from "./js/agent-message-display.js";
import { createAgentEvidenceTimeline } from "./js/agent-evidence-timeline.js";
import { createAgentValidationConversation } from "./js/agent-validation-conversation.js";
import { createBlindOotController } from "./js/blind-oot-controller.js";
import { createCollectionWorkspaceController } from "./js/collection-workspace-controller.js";
import { createBusinessAcceptanceController } from "./js/business-acceptance.js";
import { createOperationsController } from "./js/operations-controller.js";
import { createOperationsExtensionsPanel } from "./js/operations-extensions-panel.js";
import { createHistoricalReplayController } from "./js/historical-replay-controller.js";
import { createWorkerIsolationPanel } from "./js/worker_isolation_panel.js";
import { createNotebookTrustController } from "./js/notebook-trust.js";
import { createRiskContextPanel } from "./js/risk-context-panel.js";
import { createInstitutionAdapterPanel } from "./js/institution-adapter-panel.js";
import { createWorkbenchActivity, createWorkbenchActionRunner, requireTaskId } from "./js/workbench-actions.js";
import { api } from "./js/api.js";
import { installUiFeedback, reportUiError } from "./js/ui-feedback.js";
import { getUiLocale } from "./js/i18n.js";
import { createTaskSession } from "./js/task-session.js";
import {
  createAgentMemoryPanelController,
} from "./js/agent-memory-panel.js";
import { createDraftToolsPanelController } from "./js/draft-tools-panel.js";
import { applyBranding, normalizeBranding } from "./js/branding.js";
import { createCreateTaskDialogController } from "./js/create-task-dialog.js";
import {
  bindDialogBackdropDismissal,
  createMaterialSourceController,
  renderMaterialUploadSelection,
} from "./js/dialogs.js";
import { installFormControlFocusRingGuard } from "./js/focus-ring.js";
import { createLayoutResizeController } from "./js/layout-resize.js";
import { createMaterialBindingDialogController } from "./js/material-binding-dialog.js";
import { createWorkbenchChrome } from "./js/workbench-chrome.js";
import { createWorkbenchViewport } from "./js/workbench-viewport.js";
import { bindSuggestionAccept, suggestionFromPlaceholder } from "./js/composer-suggestion.js";
import { createWorkflowStepNavigation } from "./js/workflow-step-navigation.js";
import { createTaskSelection, createTaskStarter } from "./js/task-creation.js";
import { createTaskNavigation } from "./js/task-navigation.js";
import { createWorkbenchTaskSelection } from "./js/workbench-task-selection.js";
import { createHomeTaskLaunch } from "./js/home-task-launch.js";
import { createHomeComposer } from "./js/home-composer.js";
import { createValidationMetricPreview } from "./js/validation-metric-preview.js";
import { createTaskComposer, agentComposerStopIntent } from "./js/task-composer.js";
import { createAgentTyping } from "./js/agent-typing.js";
import { createPlatformConfirmController } from "./js/platform-confirm.js";
import { createAgentMessageReader } from "./js/agent-message-reader.js";
import { createWorkbenchTaskPulse } from "./js/workbench-task-pulse.js";
import { createProgressPollRegistry, createVisiblePollScheduler } from "./js/polling.js";
import { createConversationArtifacts } from "./js/conversation-artifacts.js";
import { bindTaskRowPreview } from "./js/task-row-preview.js";
import { createValidationScoringEvidence } from "./js/validation-scoring-evidence.js";
import { stepCheckerHtml } from "./js/step-checker.js";
import { createTaskSelectionCache } from "./js/task-selection-cache.js";
import { createWorkbenchTaskView, createProjectedValidationChildLoader } from "./js/workbench-task-projection.js";
import {
  bindTaskSnapshotActions,
} from "./js/task-workspace-view.js";
import { createTaskSearchController } from "./js/task-search.js";
import { createTaskHistoryController } from "./js/task-history.js";
import { defaultTaskType, taskTypeDefinitions, taskTypeDisplayOrder } from "./js/task-types.js";
import { createThemeController } from "./js/theme.js";
import { createComingSoonToastController } from "./js/toast.js";
import { createValidationBatchAutoRun } from "./js/validation-batch-auto-run.js";
import {
  createValidationBatchPanelController,
  isValidationBatchTask,
  parseTaskDeepLink,
  preferredStartupTaskId,
  usesAgentValidationWorkbench,
} from "./js/validation-batch.js";
import { selectedTierStorageKey } from "./js/v2/capability.js";
import { createDataWorkspaceController } from "./js/v2/data_workspace_controller.js";
import { createDataWorkspacePanel } from "./js/v2/data_workspace_panel.js";
import { createSqlImportPanel } from "./js/v2/sql_import_panel.js";
import { createStrategyHistoryMappingPanel } from "./js/v2/strategy_history_mapping_panel.js";
import {
  createLabelingSetupPanel,
} from "./js/v2/labeling_setup_panel.js";
import {
  createPortfolioSetupPanel,
} from "./js/v2/portfolio_setup_panel.js";
import { uploadDataset } from "./js/v2/api_v2.js";
import {
  emptyConversationAction,
  emptyConversationActionHtml,
} from "./js/conversation-action-cards.js";
import { createValidationContractActions } from "./js/validation-contract-actions.js";
import { createValidationContractPanel } from "./js/validation-contract-panel.js";
import { createConversationResultFolds } from "./js/conversation-result-folds.js";
import { createLazyRefreshPanel } from "./js/lazy-panel.js";
import {
  createDriverGateApi,
  reconcileDriverGateSubmissions,
} from "./js/v2/driver_gate_confirm.js";
import {
  createPlanRailController,
  taskUsesPlanRail,
} from "./js/v2/plan_rail_controller.js";
import { createStrategyCandidateLabController } from "./js/v2/strategy_candidate_lab_controller.js";
import { getSelectedTier, onSelectedTierChange } from "./js/v2/state_v2.js";
import {
  createRenderSignatures,
  defaultBranding,
  resultScrollPositionsStorageKey,
  selectedTaskStorageKey,
  terminalTaskStatuses,
  workflowSteps,
} from "./js/state.js";
import {
  $,
  clamp,
  signatureFromParts,
} from "./js/ui-utils.js";

mountComposerControls(document);

const taskSession = createTaskSession();
const { selectTask: setSelectedTask } = taskSession;
const { workbenchTask, workbenchTaskId, isWorkbenchTaskId } = createWorkbenchTaskView(taskSession, usesAgentValidationWorkbench);
const workbenchStatus = createWorkbenchStatus({
  taskSession, workbenchTask, latestOpenGateMessage,
  planStatusSnapshot: (taskId) => planRailController.statusSnapshot(taskId),
  batchPayloadForTask: (taskId) => validationBatchPanelController.batchPayload(taskId),
});
const {
  usesPmmlScoringWorkflow,
  stepWorkflowStage,
  notebookStepsForRail,
  metricStepsForRail,
  taskStopped,
  taskBusyAction,
  taskServerBusyAction,
  selectedTaskIsBusy,
  taskFailureStage,
  taskFailedDuringNotebook,
  actionFailureStatusTitle,
  actionCancelledStatusTitle,
  taskActionStatusSnapshot,
  taskPlanWorkflowStatusSnapshot,
  taskResolvedStatus,
  taskStatusLabel,
  taskStatusTone,
  notebookReproducibilityComplete,
  metricOverviewComplete,
  workflowIndex,
  workflowStepStatus,
  recommendedAction,
  canRunStepAction,
  notebookStepTone,
  notebookStepToneForRail,
} = workbenchStatus;
const {
  blindCustodyOnlyTask, selectedTaskIsAgentMode, selectedTaskIsValidationBatch, selectedTaskIsRiskAnalysisAgent,
  selectedTaskNeedsManualRiskIntake, selectedTaskNeedsDeterministicPortfolioTurn, syncRiskMaterialUploadControl,
} = createCurrentTaskContext({ taskSession, $, taskBusyAction });
const conversationResultFolds = createConversationResultFolds({
  onChange: () => resultScroll.scheduleTaskHeroGlassState(),
});
const resultScroll = createResultScrollController({
  $, taskSession, taskResolvedStatus, selectedTaskIsAgentMode, conversationResultFolds, resultScrollPositionsStorageKey,
});
const {
  loadResultScrollPositions,
  persistResultScrollPositions,
  syncTaskHeroGlassLayout,
  syncAgentComposerClearance,
  prepareResultScrollRestoreForTask,
  beginTaskContentLoad,
  nextAnimationFrame,
  finishTaskContentLoad,
  rememberResultScrollPosition,
  restoreResultScrollPositionAfterRender,
  clearTaskContentLoad,
  requestAgentConversationScrollToLatest,
} = resultScroll;
const actionFeedback = createActionFeedback({
  $, taskSession, status: workbenchStatus, onLayout: syncTaskHeroGlassLayout,
});
const {
  setActionStatus,
  setTaskFailureActionStatus, setWorkspaceActionStatus, restoreValidationBatchActionStatusAfterRecovery,
} = actionFeedback;
const taskRequests = taskSession.requests;
const { renderTables: agentMessageTablesHtml, handleToggle: handleResultTableToggle } = createDriverResultTables({
  getTaskId: workbenchTaskId,
});
const { getTasks, refreshTasks, stampValidationBatchItemCount } = createTaskListCache({
  taskSession, api, taskDisplayName, selectedTaskIsValidationBatch, reconcileDriverGateSubmissions,
  syncSelectedTaskFromCache: () => syncSelectedTaskFromCache(), renderCurrentTask: () => renderCurrentTask(),
  renderTaskList: () => renderTaskList(), ensureActiveTaskProgressPolling: () => ensureActiveTaskProgressPolling(),
});
const initialTaskDeepLink = parseTaskDeepLink(window.location.search);
const taskHistory = createTaskHistoryController({
  windowLike: window,
  navigate: async ({ taskId, itemId }, { isCurrent }) => {
    if (!taskId) return openTaskTypeWelcome({ historyMode: "replace", isCurrent });
    const task = findTaskInCache(taskId);
    if (!task) return false;
    return requestTaskSelection(task, { historyMode: "replace", itemId, isCurrent });
  },
});
const {
  rememberSelectedTaskId, storedSelectedTaskId, restoreSelectedTaskPlaceholder, syncSelectedTaskFromCache, findTaskInCache,
} = createTaskSelectionCache({
  taskSession, getTasks, selectedTaskStorageKey, initialTaskDeepLink, taskHistory,
  getDeepLink: () => parseTaskDeepLink(window.location.search),
  applyAgentTaskComposerPreferences: (id) => applyAgentTaskComposerPreferences(id), prepareResultScrollRestoreForTask,
});
const taskActivities = taskSession.activities;
const { claimBusy, releaseBusy, renderBusyActivity } = createWorkbenchActivity({
  taskActivities, taskSession, isWorkbenchTaskId, setActionStatus,
  renderAgentConversation: () => renderAgentConversation(),
  refreshBusyViews() {
    renderWorkflowStepper();
    historicalReplayController.render();
    riskContextPanel.render();
    institutionAdapterPanel.render();
    operationsExtensionsPanel.render();
    collectionWorkspaceController.render();
    renderPetState();
    updateAgentSendDisabled();
  },
});
const runAction = createWorkbenchActionRunner({
  taskSession, taskRequests, claimBusy, releaseBusy, setActionStatus, actionCancelledStatusTitle, actionFailureStatusTitle,
  refreshTasks: () => refreshTasks(), setMemoryError: (message) => agentMemoryPanel.setStatus(message, "error"),
  setDraftError: (message) => draftToolsPanel.setStatus(message, "error"),
  renderActionError: (id, message) => renderActionError(id, message),
  showComingSoonToast: (message, options) => showComingSoonToast(message, options), setCreateStatus, renderAll,
});


const themeController = createThemeController({
  onChange: () => renderSettingsState(),
});
const executionEnvironmentController = createExecutionEnvironmentController({
  $, api,
  onSaved: async () => {
    await workerIsolationPanel.refresh();
    await notebookTrustController.refresh(workbenchTask(), { force: true });
  },
});
const {
  renderExecutionEnvironmentSummary,
  refreshExecutionEnvironmentOptions,
  handleExecutionEnvironmentListKeydown,
  handleExecutionEnvironmentListClick,
  handleNotebookNetworkModeChange,
  handleNotebookMemoryLimitChange,
} = executionEnvironmentController;
const llmSettingsController = createLLMSettingsController({
  $, api, renderEmptyConversationAction, runAction,
  renderAgentModelOptions: () => renderAgentModelOptions(),
  getBlockedTaskId: () => currentEmptyConversationAction() === "configure" ? workbenchTaskId() : "",
  onSettingsSaved: (blockedTaskId) => {
    if (blockedTaskId && blockedTaskId === workbenchTaskId() && llmSettingsController.settings.enabled_models.length) {
      if (usesAgentValidationWorkbench(taskSession.task)) maybeResumeAgentValidationBatch();
      else if (workbenchTask()?.task_type === "validation" && currentEmptyConversationAction() === "instruction") startEmptyValidation();
    }
  },
});
const { renderLLMSettingsSummary, loadLLMSettings } = llmSettingsController;

const composerPreferences = createComposerPreferences({ taskSession, findTaskInCache });
const { applyAgentTaskComposerPreferences, resetAgentComposerToGlobalDefaults } = composerPreferences;

// Cached render-input signatures so the per-second polling loop can skip
// rewriting DOM regions whose visible inputs have not changed. Reset only
// when task selection, validation run, or filter/sort/search state changes.
const renderSignatures = createRenderSignatures();
const { renderCurrentTask, renderTaskSnapshot, updateWorkspaceGreeting } = createCurrentTaskRenderer({
  $, taskSession, workbenchTask, renderSignatures, taskStopped, taskStatusLabel, taskStatusTone,
  refreshBlindOot: () => blindOotController.refresh(), refreshNotebookTrust: (task, opts) => notebookTrustController.refresh(task, opts),
  taskDisplayName, taskTypeLabel: (type) => taskTypeLabel(type), taskKindIconHtml: (task) => taskKindIconHtml(task),
  setWorkspaceActionStatus, getStatusOverride: () => actionFeedback.currentOverride(),
  setTaskFailureActionStatus, taskActionStatusSnapshot, syncTaskHeroGlassLayout,
});
const { rememberScoreEvidence, renderMetricPreview, renderMetricPreviewEmpty } = createValidationMetricPreview({
  taskSession, renderSignatures, workbenchTask, workbenchTaskId, renderMetricSectionVisibility: () => renderMetricSectionVisibility(),
  taskFailureStage, usesPmmlScoringWorkflow,
});
const {
  resetReproducibilityRenderSignatures, renderScoringEvidenceEmpty,
  renderPmmlScoringEvidence, renderReproducibilityEvidence,
} = createValidationScoringEvidence({
  taskSession, workbenchTaskId, rememberScoreEvidence, usesPmmlScoringWorkflow,
  taskFailureStage, taskFailedDuringNotebook,
});
const agentTyping = createAgentTyping({
  taskSession,
  onTick: () => {
    conversationView.invalidate();
    renderAgentConversation();
  },
});
const { resetAgentTypingState, agentVisibleContent } = agentTyping;
const taskInitialRerunIds = new Map();
const { loadAgentMessages } = createAgentMessageReader({
  api, taskSession, taskInitialRerunIds, workbenchTaskId, isWorkbenchTaskId, findTaskInCache,
  selectedTaskIsAgentMode, taskUsesPlanRail, renderAgentConversation,
});
const applyProjectedValidationChild = createProjectedValidationChildLoader({
  $, api, taskSession, usesAgentValidationWorkbench, isWorkbenchTaskId, resetAgentTypingState,
  beginTaskContentLoad, finishTaskContentLoad, rememberSelectedTaskId, loadTaskEvidence: (...args) => loadTaskEvidence(...args), loadAgentMessages,
  loadReportFields: (id) => loadReportFields(id), renderAll, nextAnimationFrame,
  setReportDraftExpanded: (expanded) => setReportDraftExpanded(expanded),
});
const pollScheduler = createVisiblePollScheduler();
const agentMessageDisplay = createAgentMessageDisplay();
let scanAbortController = null;
const petCompanion = createPetCompanion({
  $, taskSession, taskStopped, selectedTaskIsBusy, latestOpenGateMessage, driverGateRedFlags,
});
const { applyPetPreference, restorePetPreference, restorePetPosition, renderPetState, startPetDrag } = petCompanion;
const {
  applySidebarCollapsed,
  restoreSidebarCollapsed,
  expandSidebarFromBrand,
  handleSidebarBrandKeydown,
  toggleSidebarCollapsed,
} = createWorkbenchSidebar({
  $, petCompanion,
  toggleSidebar: () => workbenchViewport.toggleSidebar(),
});
const platformConfirm = createPlatformConfirmController({ getElementById: $ });
const showPlatformConfirm = platformConfirm.showPlatformConfirm;
const composerPreferenceController = createComposerPreferencesController({
  $, taskSession, preferences: composerPreferences, getLLMSettings: () => llmSettingsController.settings,
  feedback: actionFeedback, showPlatformConfirm, onClearance: syncAgentComposerClearance,
});
const {
  renderAgentModelOptions, setAgentComposerNotice, agentModelUnavailableMessage, showAgentModelGuidance,
  renderAgentEffortPreference, renderAgentAcceptanceModePreference, syncHomeComposerChips,
  agentEffort, agentAcceptanceModeValue,
} = composerPreferenceController;
const bindPlatformConfirmDialog = platformConfirm.bindPlatformConfirmDialog;
const { showComingSoonToast } = createComingSoonToastController({
  body: document.body,
  getElementById: $,
});
const materialSourceController = createMaterialSourceController({
  $,
  onFilesChanged: (files) => renderMaterialUploadSelection({ files, getElementById: $ }),
});
const createTaskDialog = createCreateTaskDialogController({
  $,
  materialSourceController,
  getSelectedTier,
  hasEnabledAgent: () => Boolean(llmSettingsController.settings.enabled_models?.length),
  selectedTierStorageKey,
  onUnavailableTaskType: (message) => {
    showComingSoonToast(message);
    setActionStatus(message, "info", "这个入口会继续展示在任务启动页，但当前不会打开创建弹窗。");
  },
});
const taskListModel = createTaskListModel({
  taskSession, getTasks, status: workbenchStatus, taskTypeDefinition,
});
const { taskTypeLabel, restoreTaskListSettings } = taskListModel;
const deleteTask = createTaskDeletionController({
  api, taskBusyAction, taskServerBusyAction, taskDisplayName, setActionStatus,
  showPlatformConfirm, claimBusy, releaseBusy, renderAll,
  async afterDelete(taskId) {
    if (taskSession.taskId === taskId) {
      setSelectedTask(null);
      rememberSelectedTaskId(null);
    }
    resultScroll.forgetPosition(taskId);
    persistResultScrollPositions();
    await refreshTasks();
    renderStoredStateSummaries();
    await loadReportFields();
  },
});
const taskListController = createTaskListController({
  $, taskSession, getTasks, status: workbenchStatus, model: taskListModel,
  requestTaskSelection: (task, options) => requestTaskSelection(task, options), deleteTask,
  onRenderHome: () => { homeComposer.renderContinue(); syncHomeComposerChips(); },
});
const { renderTaskList, taskKindIconHtml, handleTaskListKeydown } = taskListController;
const materialBindingDialog = createMaterialBindingDialogController({ $, api });
const notebookTrustController = createNotebookTrustController({
  container: $("notebookTrustPanel"), request: api,
  onVisibilityChange: () => updateAgentScanSectionVisibility(),
  onConfirmed: async (task, { continueRun }) => {
    if (!isWorkbenchTaskId(task.id)) return;
    if (continueRun) {
      await runAction(() => task.run_mode === "agent" ? startAgentValidation() : validateCurrentTask());
    } else {
      setActionStatus("Notebook 信任已确认。", "success");
    }
  },
});
// Batch 5 (2026-10-14 redesign, D7 + 5B): the home page creates tasks from one
// sentence through the same create dialog (contract unchanged).
const homeComposer = createHomeComposer({
  $,
  taskTypeDefinitions,
  taskTypeDisplayOrder,
  hasEnabledAgent: () => Boolean(llmSettingsController.settings.enabled_models?.length),
  getTasks: () => [...getTasks()].sort((left, right) => (
    String(right.updated_at || right.created_at || "").localeCompare(String(left.updated_at || left.created_at || ""))
  )),
  statusOf: (task) => taskResolvedStatus(task),
  taskName: (task) => taskDisplayName(task),
  currentStepOf: (task) => homeTaskCurrentStep(task),
  kindIconHtml: (task) => taskKindIconHtml(task),
  openTask: (taskId) => {
    const task = getTasks().find((item) => String(item.id) === String(taskId));
    if (task) void requestTaskSelection(task);
  },
  onCreate: (draft) => homeTaskLaunch.createTaskFromHome(draft),
  onAdvanced: (draft) => homeTaskLaunch.openHomeAdvancedSettings(draft),
  onError: (error) => setActionStatus("任务已创建，但后续步骤失败。", "error", error?.message || "操作失败"),
});

const validationBatchPanelController = createValidationBatchPanelController({
  api,
  getElementById: $,
  getSelectedTask: () => taskSession.task,
  deepLink: initialTaskDeepLink,
  getDeepLink: () => parseTaskDeepLink(window.location.search),
  confirmStart: ({ status, itemCount }) => {
    const continuingAfterContractReview = status === "awaiting_confirmation";
    const continuingPartialBatch = status === "partial_failure";
    return showPlatformConfirm({
      title: continuingAfterContractReview
        ? "确认输入合同并继续？"
        : continuingPartialBatch
          ? "继续模型验证批次？"
          : "启动模型验证批次？",
      message: continuingAfterContractReview
        ? "所有模型输入合同已确认；平台不会自动启动，请确认继续按批次顺序运行。"
        : continuingPartialBatch
          ? "平台会重开失败或未完成项；已通过项及其审计记录会保留。"
          : `平台将按顺序运行 ${itemCount || 0} 个模型；单项失败不会中断其余模型。`,
      confirmText: continuingAfterContractReview ? "确认合同已核对并继续" : "确认启动",
      cancelText: "取消",
    });
  },
  openContract: async ({ parentTaskId, childTaskId, itemId, modelName, modelVersion }) => {
    if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return;
    await loadValidationInputContract(childTaskId, {
      parentTaskId,
      item: { id: itemId, modelName, modelVersion },
      throwOnError: true,
    });
  },
  pollRefresh: (taskId) => refreshTaskPulse(taskId),
  waitForPoll: () => pollScheduler.hidden() ? pollScheduler.wait(0) : Promise.resolve(),
  idlePollIntervalMs: 1500,
  refreshParentTask: async ({ parentTaskId } = {}) => {
    await refreshTasks();
    renderChangedValidationViews();
    if (!parentTaskId || taskSession.taskId !== parentTaskId) return true;
    return taskServerBusyAction(taskSession.task) !== "validation_batch";
  },
  onRecovered: restoreValidationBatchActionStatusAfterRecovery,
  onProjectedChildChange: ({ childTaskId, force } = {}) => {
    if (pollScheduler.hidden()) return;
    void applyProjectedValidationChild(childTaskId, { force });
  },
  onLayoutChange: () => syncTaskHeroGlassLayout(),
  onBatchMeta: ({ itemCount } = {}) => stampValidationBatchItemCount(itemCount),
  onBatchStatus: () => {
    renderTaskList();
    renderCurrentTask();
    renderWorkflowStepper();
  },
  confirmAllReportDrafts: (options) => reportConfirmation.confirmAllValidationBatchReportDrafts(options),
  onError: (message) => {
    setActionStatus(validationBatchErrorTitle, "error", message);
  },
});
const validationBatchAutoRun = createValidationBatchAutoRun({
  taskSession, api, composerPreferences, renderAgentAcceptanceModePreference, validationBatchPanelController,
  llmSettingsController, loadLLMSettings, setActionStatus, applyProjectedValidationChild,
  waitForAgentValidation: (id) => waitForAgentValidation(id),
  dispatchAgentValidation: (id) => dispatchAgentValidation(id), renderEmptyConversationAction,
});
const { invalidateAgentBatchAutoRun, maybeResumeAgentValidationBatch, continueAgentValidationBatch } = validationBatchAutoRun;
const dataWorkspaceController = createDataWorkspaceController();
const dataWorkspacePanel = createDataWorkspacePanel({
  getElementById: $,
  controller: dataWorkspaceController,
  resolveNavigationChoice: () => taskNavigation.resolveDataWorkspaceNavigationChoice(),
  onError: (error) => taskNavigation.reportDataWorkspaceError(error),
});
const taskNavigation = createTaskNavigation({
  $, taskSession, showPlatformConfirm, dataWorkspacePanel, blindCustodyOnlyTask, setActionStatus,
  selectTask: (task, options) => workbenchSelection.selectTask(task, options),
  deselectCurrentTask: (options) => workbenchSelection.deselectCurrentTask(options),
  rememberSelectedTaskId, closeTaskDialog, homeComposer, renderCurrentTask, renderTaskList,
});
const { openTaskTypeWelcome, requestTaskSelection, reloadDataWorkspace } = taskNavigation;
createSqlImportPanel({
  getElementById: $,
  controller: dataWorkspaceController,
  onImported: async () => { await refreshTasks(); },
});
const labelingSetupPanel = createLabelingSetupPanel({
  beginActivity: (operation, taskId) => claimBusy("driver_execute", "正在提交口径…", taskId, operation),
  endActivity: releaseBusy,
  captureView: () => taskRequests.capture(),
  isCurrentView: (view) => taskRequests.current(view),
  getElementById: $,
  api,
  workspaceController: dataWorkspaceController,
  getSelectedTask: () => taskSession.task,
  getAgentMessages: () => taskSession.messages,
  onMessages: (messages, view) => {
    taskSession.replaceMessages(view, messages);
  },
  onSubmitted: async (_result, view) => {
    if (!taskRequests.current(view)) return;
    renderAll();
    await reloadDataWorkspace(taskSession.taskId, { silent: true });
    if (!taskRequests.current(view)) return;
    setActionStatus("标签构造口径已更新。", "success");
  },
  onError: (error) => {
    setActionStatus("标签构造口径处理失败。", "error", String(error?.message || error || ""));
  },
});
const portfolioSetupPanel = createPortfolioSetupPanel({
  beginActivity: (operation, taskId) => claimBusy("driver_execute", "正在提交口径…", taskId, operation),
  endActivity: releaseBusy,
  captureView: () => taskRequests.capture(),
  isCurrentView: (view) => taskRequests.current(view),
  getElementById: $,
  api,
  // Column boxes are prefilled from the uploaded table (eval S9).
  listDatasets: (taskId) => api(`/api/tasks/${encodeURIComponent(taskId)}/datasets`),
  getSelectedTask: () => taskSession.task,
  getAgentMessages: () => taskSession.messages,
  onMessages: (messages, view) => {
    taskSession.replaceMessages(view, messages);
  },
  onSubmitted: async (_result, view) => {
    if (!taskRequests.current(view)) return;
    renderAll();
    await reloadDataWorkspace(taskSession.taskId, { silent: true });
    if (!taskRequests.current(view)) return;
    setActionStatus("组合口径已校验，请确认逾期桶由好到坏的顺序。", "success");
  },
  onError: (error) => {
    setActionStatus("组合分析口径提交失败。", "error", String(error?.message || error || ""));
  },
});
const workflowInspectors = createWorkflowInspectors({
  taskSession, workspaceController: dataWorkspaceController, claimBusy, releaseBusy,
  renderAll, reloadDataWorkspace, setActionStatus,
  openWorkspace: () => workbenchChrome.openInspectorItem("dataWorkspacePanel"),
});
const agentMemoryPanel = createAgentMemoryPanelController({
  $,
  api,
  runAction,
  showPlatformConfirm,
  openMemorySettings: (navKey, options) => governanceSettings.open(navKey, options),
  openMemoryDetails: () => {
    // The management workspace is always visible now (no longer a fold), so
    // "查看记忆" just scrolls it into view within the 记忆 panel.
    const section = $("memoryManageSection");
    if (section) section.scrollIntoView({ block: "nearest" });
  },
});
const draftToolsPanel = createDraftToolsPanelController({
  $,
  api,
  runAction,
  showPlatformConfirm,
});
const planRailController = createPlanRailController({
  externallyRefreshed: true,
  waitForPoll: () => pollScheduler.hidden() ? pollScheduler.wait(0) : Promise.resolve(),
  $,
  requestOwner: taskRequests,
  onPlanProjection: (view, taskId, plan) => {
    if (!taskSession.acceptPlan(view, taskId, plan)) return false;
    workflowInspectors.acceptPlan(plan);
    return true;
  },
  captureView: () => taskRequests.capture(),
  isCurrentView: (view) => taskRequests.current(view),
  beginActivity: (operation, taskId, message) => claimBusy(
    "driver_execute", message || "正在执行下一步…", taskId, operation,
  ),
  endActivity: releaseBusy,
  stepCheckerHtml,
  getSelectedTask: () => taskSession.task,
  getSelectedTaskId: () => taskSession.taskId,
  getTaskBusyAction: () => taskBusyAction(taskSession.taskId),
  setDriverExecutionBusy: taskActivities.channel("driver_execute", renderBusyActivity),
  getAgentMessages: () => taskSession.messages,
  isAgentMode: selectedTaskIsAgentMode,
  renderWorkflowStepper: (options) => renderWorkflowStepper(options),
  setActionStatus,
  refreshTasks,
  loadAgentMessages,
  renderAll,
  fillComposer: focusAgentComposerForIntervene,
});
const {
  validateCurrentTask, cancelCurrentNotebook, cancelCurrentMetrics, cancelCurrentReport,
  generateMetrics, loadReportFields, generateReport, downloadWordReport, downloadExcelAnalysis, previewWordReport,
} = createManualValidationActions({
  $, api, taskSession, workbenchTaskId, isWorkbenchTaskId, blindCustodyOnlyTask, usesAgentValidationWorkbench,
  terminalTaskStatuses, pollValidationProgress: (states, id, options) => pollValidationProgress(states, id, options), resetReproducibilityRenderSignatures, renderValidationResult: result => renderValidationResult(result),
  appendPendingSystemSteps: () => appendPendingSystemSteps(), renderMetricPreview, loadTaskEvidence: (...args) => loadTaskEvidence(...args),
  setTaskFailureActionStatus, setActionStatus, openWordPreviewDialog,
  scrollToManualWorkflowSection: (stage) => workflowStepNavigation.scrollToManualWorkflowSection(stage),
});
const workflowStepNavigation = createWorkflowStepNavigation({
  taskSession, selectedTaskIsAgentMode, conversationResultFolds, planRailController, runAction,
  actions: {
    scanCurrentTask, validateCurrentTask, cancelCurrentNotebook, generateMetrics, cancelCurrentMetrics,
    generateReport, cancelCurrentReport, downloadWordReport, downloadExcelAnalysis, previewWordReport,
  },
});
const { scrollToManualWorkflowSection } = workflowStepNavigation;
const workbenchTaskPulse = createWorkbenchTaskPulse({
  api, taskSession, pollScheduler, workbenchTaskId, workbenchTask, isWorkbenchTaskId,
  refreshTasks, renderTaskList, findTaskInCache, validationBatchPanelController, planRailController,
  loadAgentMessages, loadTaskEvidence: (...args) => loadTaskEvidence(...args), loadReportFields, loadValidationInputContract: (...args) => loadValidationInputContract(...args),
  selectedTaskIsAgentMode, taskUsesPlanRail, renderChangedValidationViews, reloadDataWorkspace,
});
const { refreshTaskPulse, pulseDelayForTask, pollAgentMessagesUntilSettled } = workbenchTaskPulse;
const businessAcceptanceController = createBusinessAcceptanceController({
  getElement: () => $("businessAcceptancePanel"),
  getTask: () => taskSession.task,
  getPlan: () => taskSession.plan,
  captureView: () => taskRequests.capture(),
  isCurrentView: (view) => taskRequests.current(view),
  beginActivity: (operation, taskId) => claimBusy("business_objective", "正在保存业务合同…", taskId, operation),
  endActivity: releaseBusy,
  onSaved: async (task, view) => {
    if (!taskRequests.current(view) || !taskSession.refreshTask(task)) return;
    renderAll();
    await refreshTasks();
  },
  setActionStatus,
});
const historicalReplayController = createHistoricalReplayController({
  getElement: () => $("historicalReplayPanel"),
  getTask: () => taskSession.task,
  getPlan: () => taskSession.plan,
  captureView: () => taskRequests.capture(),
  isCurrentView: (view) => taskRequests.current(view),
  isBusy: selectedTaskIsBusy,
  beginActivity: (operation, taskId) => claimBusy("historical_replay", "正在提交历史回放…", taskId, operation),
  endActivity: releaseBusy,
  openIdentity: () => $("operationsOpenButton")?.click(),
  onPlanCreated: async (plan, view) => {
    if (!taskRequests.current(view)) return;
    taskSession.acceptPlan(view, taskSession.taskId, plan);
    await refreshDriverGateState(taskSession.taskId);
    renderAll();
  },
  refreshPlan: (id) => refreshDriverGateState(id),
});
const collectionWorkspaceController = createCollectionWorkspaceController({
  getElement: () => $("collectionWorkspacePanel"),
  getTask: () => taskSession.task,
  getPlan: () => taskSession.plan,
  captureView: () => taskRequests.capture(),
  isCurrentView: (view) => taskRequests.current(view),
  isBusy: selectedTaskIsBusy,
  beginActivity: (operation, taskId) => claimBusy("collection_workspace", "正在提交催收参考操作…", taskId, operation),
  endActivity: releaseBusy,
  openIdentity: () => $("operationsOpenButton")?.click(),
  onPlanCreated: async (plan, view) => {
    if (!taskRequests.current(view)) return;
    taskSession.acceptPlan(view, taskSession.taskId, plan);
    await refreshDriverGateState(taskSession.taskId);
    renderAll();
  },
  refreshPlan: (id) => refreshDriverGateState(id),
});
const riskContextPanel = createRiskContextPanel({
  getElement: () => $("riskContextPanel"), getTask: () => taskSession.task, getPlan: () => taskSession.plan,
  captureView: () => taskRequests.capture(), isCurrentView: (view) => taskRequests.current(view),
  isBusy: selectedTaskIsBusy, openIdentity: () => $("operationsOpenButton")?.click(),
  refreshPlan: (id) => refreshDriverGateState(id),
  onPlanCreated: async (plan, view) => {
    if (!taskRequests.current(view)) return;
    taskSession.acceptPlan(view, taskSession.taskId, plan);
    await refreshDriverGateState(taskSession.taskId);
    renderAll();
  },
});
const institutionAdapterPanel = createInstitutionAdapterPanel({
  getElement: () => $("institutionAdapterPanel"), getTask: () => taskSession.task,
  captureView: () => taskRequests.capture(), isCurrentView: (view) => taskRequests.current(view),
  openIdentity: () => $("operationsOpenButton")?.click(), isBusy: selectedTaskIsBusy,
});
const operationsExtensionsPanel = createOperationsExtensionsPanel({
  getElement: () => $("operationsExtensionsPanel"), getTask: () => taskSession.task,
  captureView: () => taskRequests.capture(), isCurrentView: (view) => taskRequests.current(view),
});

const blindOotController = createBlindOotController({
  root: $("blindOotPanel"), getTask: () => taskSession.task,
  openIdentity: () => $("operationsOpenButton").click(),
  onStateChange: async (taskId) => {
    await refreshTasks();
    if (taskSession.taskId !== taskId) return;
    if (blindCustodyOnlyTask()) dataWorkspacePanel.clear();
    else await reloadDataWorkspace(taskId, { silent: true });
    renderAll();
  },
});
const driverGateApi = createDriverGateApi({
  api,
  getLocalBusyAction: (taskId) => taskActivities.action(taskId) || "",
  setDriverExecutionBusy: taskActivities.channel("driver_execute", renderBusyActivity),
  onSubmissionStateChange: (binding) => {
    if (taskSession.taskId !== binding.taskId) return;
    renderAgentConversation();
    renderWorkflowStepper({ force: true });
  },
});
const strategyCandidateLabController = createStrategyCandidateLabController({
  captureView: () => taskRequests.capture(),
  isCurrentView: (view) => taskRequests.current(view),
  $,
  getSelectedTask: () => taskSession.task,
  getSelectedTaskId: () => taskSession.taskId,
  getBlockedReason: () => {
    if (latestOpenGateMessage()) return "open_gate";
    if (taskSession.task?.task_type === "strategy" && selectedTaskIsBusy()) return "active_plan";
    return "";
  },
  setActionStatus,
  setAgentMessages: (messages, view) => {
    taskSession.replaceMessages(view, messages);
  },
  renderAgentConversation,
  pollAgentMessagesUntilSettled,
  settleCandidateLabSubmission: (taskId) => pollValidationProgress(
    terminalTaskStatuses,
    taskId,
    { settleWhenServerIdle: true },
  ),
  refreshAgentMessages: loadAgentMessages,
  resetPlanFetchThrottle: (taskId) => planRailController.resetFetchThrottle(taskId),
  renderWorkflowStepper: (options) => renderWorkflowStepper(options),
});
const { ensureActiveTaskProgressPolling, pollValidationProgress } = createValidationProgress({
  taskSession, progressPolls: createProgressPollRegistry(), terminalTaskStatuses, taskServerBusyAction,
  isWorkbenchTaskId, pollScheduler, pulseDelayForTask, refreshTaskPulse, setActionStatus,
  setTaskFailureActionStatus, strategyCandidateLabController,
});
let strategyHistoryMappingView = null;
const strategyHistoryMappingPanel = {
  selectTask(task) {
    if (!strategyHistoryMappingView) {
      if (task?.task_type !== "strategy") return Promise.resolve();
      // Candidate Lab mounts its template synchronously before this selection.
      strategyHistoryMappingView = createStrategyHistoryMappingPanel({ root: $("strategyHistoryMappingPanel") });
    }
    return strategyHistoryMappingView.selectTask(task);
  },
};
// V3 5.7: data processing tasks map historical materials in their Inspector.
const dataHistoryMappingPanel = createStrategyHistoryMappingPanel({
  root: $("dataHistoryMappingPanel"), taskTypes: ["data_join"], registerSources: true, hideOutsideTaskTypes: true,
});

const workerIsolationPanel = createLazyRefreshPanel(() => createWorkerIsolationPanel({ container: $("workerIsolationPanel"), onSettings: (settings) => {
  executionEnvironmentController.mergeSettings(settings);
}, getPendingSettings: executionEnvironmentController.getSettings }));


const taskSearchController = createTaskSearchController({
  getElementById: $,
  getQuery: taskListModel.getQuery,
  setQuery: taskListModel.setQuery,
  renderTaskList: () => renderTaskList(),
});

const layoutResizeController = createLayoutResizeController({
  body: document.body,
  clamp,
  getComputedStyleFn: getComputedStyle,
  root: document.documentElement,
  storage: localStorage,
  windowObj: window,
});
const startResizeDrag = layoutResizeController.startResizeDrag;
const handleResizeKey = layoutResizeController.handleResizeKey;
const restoreLayoutWidths = layoutResizeController.restoreLayoutWidths;
const resetSidebarWidth = layoutResizeController.resetSidebarWidth;
const workbenchChrome = createWorkbenchChrome();
const taskComposer = createTaskComposer({
  $, taskSession, workbenchTaskId, taskBusyAction, selectedTaskIsAgentMode, selectedTaskNeedsManualRiskIntake,
  setAgentComposerNotice, syncAgentComposerClearance, openInspectorItem: workbenchChrome.openInspectorItem, runAction,
  startAgentValidation: () => startAgentValidation(), stopAgentValidation: () => stopAgentValidation(),
  stopAgentValidationByMessage: content => stopAgentValidationByMessage(content),
});
const { autoGrowComposerInput, updateAgentSendDisabled, agentSendIsStopMode, renderAgentQuickReplies } = taskComposer;
const workbenchViewport = createWorkbenchViewport({
  applySidebarCollapsed, setRailCollapsed: workbenchChrome.setRailCollapsed,
});
const petCatalog = globalThis.MarvisPetCatalog;

// Real validator name -> display alias, populated from the workspace brand.json
// via GET api/branding. Empty by default so real names never ship in this bundle.
let agentValidatorAliases = {};

async function loadBranding() {
  try {
    const payload = await api("api/branding");
    const branding = normalizeBranding(payload);
    agentValidatorAliases = branding.validatorAliases || {};
    applyBranding(branding);
  } catch (_error) {
    applyBranding(defaultBranding);
  }
}

// 接着做 progress: a validation task's rail is its status-driven workflowSteps;
// other tasks carry their latest plan's current step (task.current_step).
function homeTaskCurrentStep(task) {
  if (isValidationBatchTask(task)) return null;
  if (task?.task_type === "validation") {
    const index = workflowIndex(task.status, task);
    const step = workflowSteps[index];
    return step ? { number: index + 1, title: workflowStepForTask(step, task).title } : null;
  }
  return task?.current_step || null;
}

function workflowStepForTask(step, task = taskSession.task) {
  if (!usesPmmlScoringWorkflow(task)) return step;
  if (step.id === "notebook") {
    return {
      ...step,
      title: "PMML打分测试",
      hint: "PMML全量评分",
    };
  }
  if (step.id === "metrics") {
    return {
      ...step,
      title: "模型效果&稳定性验证",
      hint: "效果、稳定性与模型压力测试",
    };
  }
  if (step.id === "report") {
    return {
      ...step,
      hint: "Word验证报告",
    };
  }
  return step;
}

function syncScoringSectionCopy(task = taskSession.task) {
  const title = $("scoringSectionTitle");
  if (title) title.textContent = usesPmmlScoringWorkflow(task) ? "PMML打分测试" : "分数一致性";
}

function stepFingerprint(steps) {
  // Backend-driven progress fields ONLY. Wall-clock-derived elapsed must
  // stay out; clock ticks belong in a separate text-only refresher
  // (refreshWorkflowStepperElapsedTimes), not in the structural signature.
  return Array.isArray(steps)
    ? steps.map((step) => [
        step?.id || "",
        step?.status || "",
        step?.started_at || "",
        step?.ended_at || "",
        Number.isFinite(step?.elapsed_seconds) ? Number(step.elapsed_seconds) : "",
        Number.isFinite(step?.cell_count) ? Number(step.cell_count) : "",
      ])
    : [];
}

function workflowStepperSignature(task) {
  if (!task) return "empty";
  return signatureFromParts([
    task.id || "",
    task.status || "",
    task.failure_stage || "",
    taskFailureStage(task) || "",
    task.status_message || "",
    task.active_job_kind || "",
    task.validation_workflow_version || 0,
    task.report_available ? 1 : 0,
    taskStopped(task) ? 1 : 0,
    taskBusyAction(task.id) || "",
    stepFingerprint(notebookStepsForRail()),
    stepFingerprint(metricStepsForRail()),
    // The PMML run button waits for confirmed fields (stepActionBlockedReason).
    taskSession.panels.contract.taskId === task.id ? taskSession.panels.contract.value?.status || "" : "",
  ]);
}

function taskTypeDefinition(taskType = createTaskDialog.activeTaskType()) {
  return createTaskDialog.taskTypeDefinition(taskType);
}

function syncCreateTaskTierDefault() {
  createTaskDialog.syncCreateTaskTierDefault();
}

function openTaskDialog(taskType = defaultTaskType) {
  createTaskDialog.openTaskDialog(taskType);
}

// D7 (batch 5): a work icon only fills the home input; nothing pops up.
function pickWelcomeTaskType(event) {
  const card = event.target.closest("[data-task-kind]");
  if (!card) return;
  const definition = taskTypeDefinition(card.dataset.taskKind || defaultTaskType);
  if (definition.available === false) {
    const message = definition.unavailableMessage || "新功能开发中，敬请期待";
    showComingSoonToast(message);
    setActionStatus(message, "info", "这个入口会继续展示在任务启动页，但当前不会打开创建弹窗。");
    return;
  }
  homeComposer.pickTaskType(event);
}

function closeTaskDialog() {
  createTaskDialog.closeTaskDialog();
}

function bindRunModeDeselectableCards() {
  createTaskDialog.bindRunModeDeselectableCards();
}

const governanceSettings = createGovernanceSettings({
  $, getTaskId: () => taskSession.taskId, runAction, showPlatformConfirm,
  agentMemoryPanel, executionEnvironmentController, llmSettingsController, workerIsolationPanel,
});


function openWordPreviewDialog() {
  const taskId = workbenchTaskId();
  if (!taskId) return;
  const frame = $("wordPreviewFrame");
  const task = workbenchTask();
  const title = task ? reportTitleForTask(task) : "Word 报告预览";
  $("wordPreviewTitle").textContent = `${title} · Word 报告预览`;
  frame.src = `api/tasks/${taskId}/report/preview?ui_locale=${getUiLocale()}&t=${Date.now()}`;
  $("wordPreviewDialog").showModal();
  setActionStatus("Word 报告预览已打开。", "success");
}

function closeWordPreviewDialog() {
  $("wordPreviewDialog").close();
  $("wordPreviewFrame").src = "about:blank";
}

// VD-5: V2 driver (plan-rail) tasks never reach the V1-only "review_required"
// task status while a gate sits open awaiting confirmation - the task record
// itself typically stays at "running", so without this the mascot kept
// spinning its busy mood while the system was actually idle, waiting on the
// human. This is a pure read of already-polled state (agentMessages / the
// gate's own red-flag metadata) - no new backend calls, upholding INV-4.
function latestOpenGateMessage() {
  for (let index = taskSession.messages.length - 1; index >= 0; index--) {
    const message = taskSession.messages[index];
    if (message?.role !== "assistant") continue;
    const meta = message?.metadata || {};
    if (meta.kind === "gate" || meta.join_c1) return message;
    return null;
  }
  return null;
}

function renderSettingsState() {
  if ($("settingsSortSelect")) $("settingsSortSelect").value = taskListModel.getSortMode();
  if ($("settingsGroupSelect")) $("settingsGroupSelect").value = taskListModel.getGroupMode();
  if ($("settingsThemeSelect")) $("settingsThemeSelect").value = themeController.preference;
  if ($("settingsPetSelect")) $("settingsPetSelect").value = petCompanion.getPreference();
  renderExecutionEnvironmentSummary();
  renderLLMSettingsSummary();
}

function handleSettingsMenuChange(event) {
  const target = event.target;
  if (target.id === "settingsSortSelect") {
    taskListModel.setSortMode(target.value);
    renderTaskList();
    renderSettingsState();
    return;
  }
  if (target.id === "settingsGroupSelect") {
    taskListModel.setGroupMode(target.value);
    renderTaskList();
    renderSettingsState();
    return;
  }
  if (target.id === "settingsThemeSelect") {
    themeController.applyTheme(target.value);
  }
  if (target.id === "settingsPetSelect") {
    applyPetPreference(target.value, { explicit: true });
  }
}

function setCreateStatus(message, kind = "info") {
  createTaskDialog.setCreateStatus(message, kind);
}


const { completedReportReadyForDownloads, renderTaskArtifacts, stepActionButtonHtml } = createValidationStepActions({
  $, taskSession, workflowSteps, workbenchTask, workbenchTaskId, taskBusyAction, taskServerBusyAction,
  selectedTaskIsBusy, selectedTaskIsAgentMode, usesPmmlScoringWorkflow, canRunStepAction, recommendedAction,
  syncArtifacts: () => workbenchChrome.syncArtifacts(),
});
const conversationArtifacts = createConversationArtifacts({ taskSession, completedReportReadyForDownloads });

const { v2WorkflowSubsteps, mergePendingSystemSteps, appendPendingSystemSteps } = createValidationStepModel({
  taskSession, taskBusyAction, notebookStepTone, usesPmmlScoringWorkflow, renderWorkflowStepper: () => renderWorkflowStepper(),
});

const renderWorkflowStepper = createValidationStepRail({
  $, taskSession, workflowSteps, workflowStepNavigation, renderSignatures, planRailController, workbenchTask,
  workbenchTaskId, taskResolvedStatus, renderTaskArtifacts, workflowStepperSignature, workflowIndex,
  workflowStepForTask, workflowStepStatus, usesPmmlScoringWorkflow, v2WorkflowSubsteps, notebookStepsForRail,
  metricStepsForRail, notebookStepToneForRail, stepActionButtonHtml,
});

const workbenchSelection = createWorkbenchTaskSelection({
  taskSession, rememberResultScrollPosition, rememberSelectedTaskId, validationBatchPanelController,
  strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel, dataWorkspacePanel,
  resetAgentTypingState, invalidateAgentBatchAutoRun, setSelectedTask, applyAgentTaskComposerPreferences,
  beginTaskContentLoad, prepareResultScrollRestoreForTask, ensureActiveTaskProgressPolling, renderMetricPreview,
  renderStoredStateSummaries: () => renderStoredStateSummaries(), renderTaskList, usesAgentValidationWorkbench,
  loadTaskEvidence: (...args) => loadTaskEvidence(...args), loadReportFields,
  loadAgentMessages, renderAll, restoreResultScrollPositionAfterRender, finishTaskContentLoad, maybeResumeAgentValidationBatch,
  runAction, clearTaskContentLoad, resetAgentComposerToGlobalDefaults, setActionStatus,
  renderCurrentSelection() {
    renderCurrentTask();
    renderTaskList();
    strategyCandidateLabController.renderAvailability();
    labelingSetupPanel.renderAvailability();
    portfolioSetupPanel.renderAvailability();
    workflowInspectors.renderAvailability();
  },
});

const { renderValidationInputContract, scanCheckMessage, syncScanContractCheck } = createValidationContractPanel({
  $, taskSession, workbenchTaskId, usesPmmlScoringWorkflow, isWorkbenchTaskId,
  selectedTaskIsValidationBatch, renderWorkflowStepper, validationBatchPanelController,
});

const validationContractActions = createValidationContractActions({
  $, api, taskSession, workbenchTaskId, usesPmmlScoringWorkflow, isWorkbenchTaskId,
  selectedTaskIsValidationBatch, selectedTaskIsAgentMode, validationBatchPanelController,
  renderValidationInputContract, continueAgentValidationBatch, startAgentValidation: () => startAgentValidation(),
  refreshTasks, setActionStatus, loadAgentMessages, runAction,
});
const { renderScanResult, renderNotebookSteps } = createValidationScanEvidence({
  taskSession, workbenchTaskId, renderValidationInputContract, scanCheckMessage, syncScanContractCheck,
  updateAgentScanSectionVisibility: () => updateAgentScanSectionVisibility(), mergePendingSystemSteps,
  renderReproducibilitySectionVisibility: () => renderReproducibilitySectionVisibility(),
  renderMetricSectionVisibility: () => renderMetricSectionVisibility(), renderWorkflowStepper,
});
const { loadValidationInputContract } = validationContractActions;
if (typeof document !== "undefined") validationContractActions.bind(document);

const {
  renderValidationResult, resetEvidenceSummaries, renderEvidence, renderStoredStateSummaries, renderActionError,
  renderReproducibilitySectionVisibility, renderMetricSectionVisibility, updateAgentScanSectionVisibility,
  updateAgentReportSectionVisibility,
} = createValidationEvidencePresenter({
  $, taskSession, workbenchTaskId, workbenchTask, taskUsesPlanRail, selectedTaskIsAgentMode,
  usesPmmlScoringWorkflow, notebookReproducibilityComplete, metricOverviewComplete, syncScoringSectionCopy,
  setActionStatus, renderScoringEvidenceEmpty, renderMetricPreviewEmpty, resetReproducibilityRenderSignatures,
  renderWorkflowStepper, renderScanResult, renderNotebookSteps, renderPmmlScoringEvidence, renderReproducibilityEvidence,
  renderValidationInputContract, renderTaskSnapshot, onEvidenceChanged: () => {
    conversationView.invalidate();
    renderAgentConversation();
  },
});
const loadTaskEvidence = createTaskEvidenceReader({
  api, taskSession, workbenchTaskId, workbenchTask, isWorkbenchTaskId, blindCustodyOnlyTask,
  usesAgentValidationWorkbench, notebookReproducibilityComplete, renderEvidence, resetEvidenceSummaries, loadValidationInputContract,
});

function renderAll() {
  renderCurrentTask({ force: true });
  validationBatchPanelController.renderVisibility(taskSession.task);
  renderReproducibilitySectionVisibility();
  renderMetricSectionVisibility();
  renderWorkflowStepper({ force: true });
  renderTaskList();
  renderSettingsState();
  renderAgentConversation();
  strategyCandidateLabController.renderAvailability();
  labelingSetupPanel.renderAvailability();
  portfolioSetupPanel.renderAvailability();
  workflowInspectors.renderAvailability();
  historicalReplayController.render();
  riskContextPanel.render();
  institutionAdapterPanel.render();
  operationsExtensionsPanel.render();
  collectionWorkspaceController.render();
  renderPetState();
  updateAgentSendDisabled();
}

// Lighter-weight repaint for the per-second polling loop: each renderer's
// own signature guard decides whether to touch the DOM, so unchanged regions
// keep their existing nodes (and animations) intact.
function renderChangedValidationViews() {
  renderCurrentTask();
  validationBatchPanelController.renderVisibility(taskSession.task);
  renderReproducibilitySectionVisibility();
  renderMetricSectionVisibility();
  renderWorkflowStepper();
  renderTaskList();
  renderSettingsState();
  renderAgentConversation();
  strategyCandidateLabController.renderAvailability();
  labelingSetupPanel.renderAvailability();
  portfolioSetupPanel.renderAvailability();
  workflowInspectors.renderAvailability();
  historicalReplayController.render();
  riskContextPanel.render();
  institutionAdapterPanel.render();
  operationsExtensionsPanel.render();
  collectionWorkspaceController.render();
  renderPetState();
  updateAgentSendDisabled();
}

const reportEditor = createReportDraftWorkspace({ $, api, taskSession, workbenchTask, workbenchTaskId, selectedTaskIsAgentMode });
const { reportDraftState, renderReportDraftWorkspace, parkReportDraftCard, placeReportDraftCard, setReportDraftExpanded } = reportEditor;
const reportConfirmation = createReportDraftConfirmation({
  taskSession, reportDraftState, workbenchTaskId, api, claimBusy, releaseBusy, setActionStatus,
  renderAgentConversation, pollAgentMessagesUntilSettled, refreshTasks, loadAgentMessages,
});

function currentEmptyConversationAction() {
  return emptyConversationAction({ task: workbenchTask(), parent: taskSession.task,
    messages: taskSession.messages,
    loaded: taskSession.messagesLoaded,
    modelSettingsLoaded: llmSettingsController.loaded, hasModel: Boolean(llmSettingsController.settings.enabled_models?.length),
    busy: selectedTaskIsBusy(), batch: validationBatchPanelController.batchPayload(taskSession.taskId),
    batchStarting: validationBatchAutoRun.running,
  });
}

function renderEmptyConversationAction() {
  const host = $("emptyConversationAction");
  if (!host) return;
  const action = selectedTaskIsAgentMode() ? currentEmptyConversationAction() : "";
  const signature = `${workbenchTaskId()}|${action}`;
  if (host.dataset.signature !== signature) {
    host.innerHTML = emptyConversationActionHtml(action);
    host.dataset.signature = signature;
  }
  host.hidden = !action;
}

function startEmptyValidation() {
  const input = $("agentComposerInput");
  if (!input || input.value.trim() || currentEmptyConversationAction() !== "instruction") return;
  input.value = "开始验证";
  autoGrowComposerInput();
  void runAction(startAgentValidation, { actionId: "agent", taskId: workbenchTaskId() });
}

async function handleEmptyConversationAction(event) {
  const control = event.target?.closest?.("[data-empty-conversation-action]");
  if (!control || control.disabled) return;
  const action = control.dataset.emptyConversationAction;
  if (action !== currentEmptyConversationAction()) return;
  event.preventDefault();
  if (action === "configure") { governanceSettings.openModelSettings(); return; }
  if (action === "instruction") { $("agentComposerInput")?.focus(); return; }
  control.disabled = true;
  const view = taskRequests.capture();
  try {
    if (action === "queue") await continueAgentValidationBatch();
    else if (action === "materials") {
      if (usesAgentValidationWorkbench(taskSession.task)) {
        const task = await materialBindingDialog.ensureMaterialSelection(workbenchTask(), { force: true });
        if (!task || !taskRequests.current(view)) return;
        taskSession.projectModel(view, task);
        renderEmptyConversationAction();
        await continueAgentValidationBatch({ resumeChildId: task.id });
      } else await handleAgentMaterialSelectionRequest(workbenchTaskId());
    }
  } catch (error) { reportUiError(error); }
  finally { control.disabled = false; renderEmptyConversationAction(); }
}

function validationConversationFoldCards() {
  if (!selectedTaskIsAgentMode() || taskUsesPlanRail(taskSession.task)) return [];
  const stages = [
    { stage: "scan", id: "scanSection", step: "scan", title: "材料识别" },
    { stage: "reproducibility", id: "notebookSection", step: "notebook", title: usesPmmlScoringWorkflow() ? "PMML打分测试" : "分数一致性" },
    { stage: "metrics", id: "metricSection", step: "metrics", title: "指标概览" },
  ];
  const receipts = taskSession.messages.filter(message => message?.role === "assistant"
    && !message.metadata?.tool_call && !message.metadata?.streaming
    && (stages.some(item => item.stage === message.stage) || ["word_conclusion_draft", "word_conclusion_generated", "report"].includes(message.stage)));
  const latestStage = receipts.at(-1)?.stage;
  const task = workbenchTask();
  const activeIndex = workflowIndex(task?.status, task);
  return stages.flatMap(item => {
    const element = $(item.id);
    if (!element || element.classList.contains("hidden") || element.classList.contains("agent-evidence-awaiting-only")
        || !receipts.some(message => message.stage === item.stage)) return [];
    const index = workflowSteps.findIndex(step => step.id === item.step);
    const completed = workflowStepStatus(index, activeIndex, task) === "succeeded";
    const controls = item.stage === "scan" && ["notebookTrustPanel", "validationContractPanel"].some(id => {
      const panel = $(id);
      return panel && !panel.hidden && !panel.classList.contains("hidden")
        && Boolean(panel.querySelector("button,input,select,textarea"));
    });
    return [{
      element, key: `validation:${workbenchTaskId()}:${item.stage}`, title: item.title,
      rowCount: element.querySelector("table") ? element.querySelectorAll("tbody tr").length : null,
      summary: [], completed, keepOpen: controls || latestStage === item.stage,
    }];
  });
}

function syncConversationResultFolds() {
  const root = $("resultScrollContent");
  conversationResultFolds.sync({
    root,
    taskId: taskSession.taskId,
    messages: taskSession.messages,
    stepStatus: driverManualMessageStepStatus,
    isGateActionable: driverGateMessageIsActionable,
    cards: validationConversationFoldCards(),
  });
}

// Earlier controllers call this entry after the conversation view is composed.
function renderAgentConversation() {
  conversationView.render();
}

const agentEvidenceTimeline = createAgentEvidenceTimeline({
  $, taskSession, workbenchTaskId, selectedTaskIsAgentMode, usesPmmlScoringWorkflow, taskInitialRerunIds,
  parkReportDraftCard, updateAgentReportSectionVisibility, agentStageLabel: stage => agentStageLabel(stage),
  agentMessageHtml: (message, stage, options) => agentMessageHtml(message, stage, options),
});
const { removeAgentTimelineBuckets } = agentEvidenceTimeline;

const driverAnalysis = createDriverAnalysis({
  taskSession, planRailController, findTaskInCache, agentMessageTablesHtml, conversationArtifacts,
  removeAgentTimelineBuckets, resetAgentTypingState, syncConversationResultFolds,
  loadAgentMessages, refreshTasks, renderAgentConversation, renderWorkflowStepper,
});
const {
  driverManualMessageStepStatus, driverGateMessageInteractionState, driverGateMessageIsActionable,
  agentMessageGateButtonHtml, renderDriverManualAnalysis, refreshDriverGateState,
} = driverAnalysis;

document.addEventListener("toggle", handleResultTableToggle, true);

const gateContexts = createConversationGateContexts({
  taskSession, driverGateApi, agentAcceptanceModeValue, setActionStatus, renderAgentConversation,
  pollAgentMessagesUntilSettled, refreshDriverGateState, renderWorkflowStepper,
  planRailController, renderBusyActivity,
});
bindConversationInteractions(document, {
  contexts: gateContexts, api, taskSession, handleEmptyConversationAction, loadAgentMessages,
  renderAgentConversation, businessAcceptanceController, historicalReplayController,
  collectionWorkspaceController, handleReportDraftConfirmClick: reportConfirmation.handleReportDraftConfirmClick,
});



reportEditor.bind();

workflowStepNavigation.bind();

if (typeof document !== "undefined") {
  document.addEventListener("click", conversationArtifacts.handleDriverReportDownloadClick);
}

function handleWorkflowRecoveryCommandClick(event) {
  const button = event.target?.closest?.("[data-workflow-recovery-command]");
  if (!button || !taskSession.taskId) return;
  event.preventDefault();
  const command = String(button.dataset.workflowRecoveryCommand || "").trim();
  const input = $("agentComposerInput");
  if (!command || !input) return;
  input.value = command;
  autoGrowComposerInput();
  updateAgentSendDisabled();
  runAction(startAgentValidation, { actionId: "agent", busyText: "Agent 正在恢复当前步骤..." });
}
if (typeof document !== "undefined") {
  document.addEventListener("click", handleWorkflowRecoveryCommandClick);
}

const agentMessageGateBodyHtml = createAgentGateBodyRenderer(agentMessageTablesHtml);
const agentMessageLabels = createAgentMessageLabels({
  taskSession, planRailController, getValidatorAliases: () => agentValidatorAliases,
});
const { agentStageLabel } = agentMessageLabels;
const conversationMessageLayout = createConversationMessageLayout({
  taskSession, agentMessageDisplay, agentVisibleContent, agentStageLabel, driverGateMessageInteractionState, driverManualMessageStepStatus,
});
const conversationView = createWorkbenchConversation({
  taskSession, agentTyping, agentMessageDisplay, timeline: agentEvidenceTimeline, messageLayout: conversationMessageLayout,
  planRailController, workbenchTaskId, selectedTaskIsAgentMode, selectedTaskNeedsManualRiskIntake,
  completedReportReadyForDownloads, driverManualMessageStepStatus, renderEmptyConversationAction, renderReportDraftWorkspace,
  renderCandidateAvailability: () => strategyCandidateLabController.renderAvailability(), syncRiskMaterialUploadControl,
  renderComposerControls: () => {
    renderAgentAcceptanceModePreference();
    renderAgentModelOptions();
    renderAgentEffortPreference();
    renderAgentQuickReplies();
  },
  setThreadFilterAvailable: (available, id) => workbenchChrome.setThreadFilterAvailable(available, id),
  syncAgentComposerClearance, resetManualAnalysis: driverAnalysis.invalidate,
  renderDriverManualAnalysis, renderWorkflowStepper, syncConversationResultFolds, parkReportDraftCard, placeReportDraftCard,
  syncFaces: () => actionFeedback.syncFaces(), requestAgentConversationScrollToLatest,
});

const agentMessageHtml = createAgentMessageRenderer({
  taskSession, agentMessageDisplay, agentVisibleContent, agentMessageTablesHtml,
  driverGateMessageIsActionable, agentMessageGateButtonHtml, agentMessageGateBodyHtml, conversationArtifacts,
  labels: agentMessageLabels,
});


// Batch 3a "只看结果": a message is a result when it carries platform output
// (tables, downloads, model delivery, a report draft). Read from metadata only.
workbenchTaskPulse.bindVisibility(document);

const {
  bindMaterialUpload, handleAgentMaterialSelectionRequest, startAgentValidation,
  dispatchAgentValidation, stopAgentValidation, stopAgentValidationByMessage, waitForAgentValidation,
} = createAgentValidationConversation({
  $, api, taskSession, taskRequests, llmSettingsController, reportDraftState, materialBindingDialog,
  findTaskInCache, workbenchTask, workbenchTaskId, isWorkbenchTaskId, setSelectedTask,
  rememberSelectedTaskId, refreshTasks, reloadDataWorkspace, loadReportFields, loadAgentMessages,
  selectedTaskIsRiskAnalysisAgent, selectedTaskNeedsManualRiskIntake, selectedTaskNeedsDeterministicPortfolioTurn,
  agentModelUnavailableMessage, agentModelConfigurationErrorMessage, showAgentModelGuidance, claimBusy, releaseBusy, taskBusyAction,
  agentSendIsStopMode, autoGrowComposerInput, updateAgentSendDisabled, runAction, setActionStatus,
  onOptimisticMessagesChanged: () => {
    conversationView.invalidate();
    renderAgentConversation();
  },
  setAgentComposerNotice, agentEffort, agentAcceptanceModeValue, pollAgentMessagesUntilSettled,
  renderAgentConversation, uploadDataset, requireTaskId, invalidateAgentBatchAutoRun, agentComposerStopIntent,
  pollValidationProgress: (states, id, options) => pollValidationProgress(states, id, options), setTaskFailureActionStatus,
});

// UX-5: "发消息介入" on a plan-rail no_progress event — focuses the composer
// without overwriting anything the user may already be drafting there.
function focusAgentComposerForIntervene() {
  const input = $("agentComposerInput");
  if (!input) return;
  input.focus();
}

async function ensureValidationMaterialSelection(task) {
  if (!task || (task.task_type || "validation") !== "validation") return task;
  const selectedMaterialsTask = await materialBindingDialog.ensureMaterialSelection(task);
  if (!selectedMaterialsTask) {
    // The task already exists when the user chooses materials later: open it
    // (and list it) instead of leaving the home page in front of it.
    if (task.id) {
      await refreshTasks();
      await requestTaskSelection(taskSession.taskId === task.id ? (taskSession.task || task) : task);
    }
    setActionStatus("等待选择验证材料。", "info");
    return null;
  }
  setSelectedTask(selectedMaterialsTask);
  rememberSelectedTaskId(selectedMaterialsTask.id);
  await refreshTasks();
  // Manual validation goes straight on to the scan without a full render;
  // show the task now so the workspace does not stay on the home page.
  renderCurrentTask();
  renderTaskList();
  return taskSession.task || selectedMaterialsTask;
}

async function scanCurrentTask() {
  const taskId = taskSession.taskId;
  const task = await ensureValidationMaterialSelection(taskSession.task);
  const resolvedTaskId = task?.id || taskId;
  if (!resolvedTaskId) return;
  const controller = new AbortController();
  scanAbortController = controller;
  try {
    const result = await api(`api/tasks/${resolvedTaskId}/scan`, {
      method: "POST",
      signal: controller.signal,
    });
    if (taskSession.taskId === resolvedTaskId) renderScanResult(result);
    await refreshTasks();
    if (taskSession.taskId === resolvedTaskId) {
      if (taskSession.task?.status === "failed") {
        setTaskFailureActionStatus(taskSession.task);
        return;
      }
      setActionStatus(
        selectedTaskIsAgentMode(taskSession.task) ? "材料完备性识别完成。" : "材料扫描完成。",
        "success",
      );
      scrollToManualWorkflowSection("scan");
    }
  } finally {
    if (scanAbortController === controller) scanAbortController = null;
  }
}

const createTask = createTaskSelection({
  $, createTaskDialog, homeComposer, setSelectedTask, rememberSelectedTaskId, renderStoredStateSummaries,
  strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel, refreshTasks,
  reloadDataWorkspace, loadReportFields, setCreateStatus, closeTaskDialog, usesAgentValidationWorkbench,
  taskTypeDefinition, autoGrowComposerInput, updateAgentSendDisabled,
});
const createTaskAndScan = createTaskStarter({
  $, taskSession, createTask, ensureValidationMaterialSelection, createTaskDialog, setCreateStatus,
  usesAgentValidationWorkbench, requestTaskSelection, setActionStatus, continueAgentValidationBatch,
  taskTypeDefinition, loadAgentMessages, renderAll,
  sendFirstAgentMessage: (task, text) => homeTaskLaunch.sendFirstAgentMessage(task, text),
  dispatchDriverStart, taskUsesPlanRail, claimBusy, releaseBusy, scanCurrentTask, loadTaskEvidence,
});
const homeTaskLaunch = createHomeTaskLaunch({
  $, taskSession, taskTypeDefinition, createTaskDialog, createTaskAndScan,
  submitComposer() {
    autoGrowComposerInput();
    updateAgentSendDisabled();
    void runAction(startAgentValidation, {
      actionId: "agent", busyText: "Agent 正在处理...", taskId: workbenchTaskId(),
    });
  },
  reportStartError(error) {
    setActionStatus("任务已创建，但后续步骤失败。", "error", error?.message || "操作失败");
    renderAll();
  },
});
const { createTaskFromDialog } = homeTaskLaunch;

// Start a driver-based task's deterministic flow (manual mode, no LLM): POST the
// agent-start endpoint, which routes to the plan-conversation driver.
async function dispatchDriverStart(taskId = taskSession.taskId) {
  const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "启动");
  const busy = claimBusy("agent", "正在初始化任务...", normalizedTaskId, "agent:request");
  if (!busy) return;
  try {
    const selection = taskRequests.advance("agent");
    taskRequests.advance("plan");
    const result = await api(`/api/tasks/${normalizedTaskId}/agent/start`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
    taskRequests.advance("plan");
    taskSession.replaceMessages(selection, result.messages, taskId);
    renderAgentConversation();
    await reloadDataWorkspace(normalizedTaskId, { silent: true });
  } finally {
    releaseBusy(busy);
  }
}



$("createTaskOpenButton").onclick = () => openTaskTypeWelcome({ focusComposer: true });

$("collapsedCreateTaskButton").onclick = () => openTaskTypeWelcome({ focusComposer: true });
$("welcomeTaskCards").onclick = pickWelcomeTaskType;
homeComposer.bind();
homeTaskLaunch.bind();
$("closeTaskDialogButton").onclick = closeTaskDialog;
governanceSettings.bind();
$("closeWordPreviewButton").onclick = closeWordPreviewDialog;
$("refreshExecutionEnvironmentOptionsButton").onclick = refreshExecutionEnvironmentOptions;
$("executionEnvironmentList").addEventListener("click", handleExecutionEnvironmentListClick);
$("executionEnvironmentList").addEventListener("keydown", handleExecutionEnvironmentListKeydown);
$("notebookMemoryLimitInput").addEventListener("change", handleNotebookMemoryLimitChange);
$("notebookNetworkModeSelect").addEventListener("change", handleNotebookNetworkModeChange);
llmSettingsController.bind();

$("sidebarCollapseButton").onclick = toggleSidebarCollapsed;
$("sidebarBrandTrigger").onclick = expandSidebarFromBrand;
$("sidebarBrandTrigger").onkeydown = handleSidebarBrandKeydown;
$("createTaskButton").onclick = () =>
  runAction(createTaskFromDialog);
// The editable "编辑参数后重试" form now lives in the middle workspace
// (#planRetryPanel), not the rail. Route its clicks (submit / schema fields)
// through the same plan-rail controller handler so retryPlanStep runs.
$("planRetryPanel").onclick = (event) => {
  planRailController.handleClick(event);
};
taskSearchController.bind();
bindTaskRowPreview({
  list: $("taskList"),
  preview: $("taskRowPreview"),
  sidebar: document.querySelector(".task-sidebar"),
  getTask: findTaskInCache,
  displayName: taskDisplayName,
  typeLabel: taskTypeLabel,
  ownerLabel: (task) => taskTypeDefinition(task.task_type).validatorLabel || "负责人",
  status: taskResolvedStatus,
});
$("settingsMenu").onchange = handleSettingsMenuChange;
agentMemoryPanel.bind(document);
draftToolsPanel.bind();

composerPreferenceController.bind();
bindMaterialUpload();
taskComposer.bind(document);
bindSuggestionAccept($("homeComposerInput"), () => suggestionFromPlaceholder($("homeComposerInput")?.placeholder));

bindRunModeDeselectableCards();
bindDialogBackdropDismissal();
bindPlatformConfirmDialog();
materialBindingDialog.bind();
strategyCandidateLabController.bind(document);
createOperationsController({root: $("operationsDialog"), openButton: $("operationsOpenButton")}).bind();
workbenchChrome.bind();
onSelectedTierChange(syncCreateTaskTierDefault);
createTaskDialog.bindMaterialSourceControls();
const pet = $("petCompanion");
if (pet) pet.addEventListener("pointerdown", startPetDrag);
$("leftResizeHandle").onpointerdown = (event) => startResizeDrag("left", event);
$("rightResizeHandle").onpointerdown = (event) => startResizeDrag("right", event);
$("leftResizeHandle").onkeydown = (event) => handleResizeKey("left", event);
$("leftResizeHandle").ondblclick = resetSidebarWidth;
$("rightResizeHandle").onkeydown = (event) => handleResizeKey("right", event);
resultScroll.bind();

$("taskList").onkeydown = handleTaskListKeydown;

bindWorkbenchDocumentActions({ root: document, submitTask: () => runAction(createTaskFromDialog), setActionStatus });
bindTaskSnapshotActions({
  getElementById: $,
  getTask: () => taskSession.task,
  revealDirectory: (taskId) => api(`/api/tasks/${encodeURIComponent(taskId)}/source-directory/reveal`, { method: "POST" }),
  onError: reportUiError,
});
document.addEventListener("click", governanceSettings.closeSidebarSettingsOnOutsideClick);

// D-10: platform UI language (sidebar 中文 | English). Frontend text swaps in
// place; backend labels follow on the next fetch, so re-read the open task.
installUiFeedback();
const uiLanguageReady = installWorkbenchLanguage({
  invalidateRailLocale: planRailController.invalidateLocale, refreshTasks, reportUiError,
  refreshWordPreviewLocale: () => {
    const id = workbenchTaskId();
    if ($("wordPreviewDialog")?.open && id) $("wordPreviewFrame").src = `api/tasks/${id}/report/preview?ui_locale=${getUiLocale()}&t=${Date.now()}`;
  },
  refreshMessages: () => loadAgentMessages(undefined, { preserveOptimistic: true }),
  redrawLocalizedWidgets: () => {
    // Accessible row labels combine raw task names with localized status and
    // owner labels; rebuild those attributes even when task data is unchanged.
    taskListController.invalidate();
    // The streaming fast path updates prose only. Fixed tables and widgets
    // need a structural render when their API-provided labels change.
    conversationView.invalidate({ layout: true });
    driverAnalysis.invalidate();
    renderAll();
  },
});
installFormControlFocusRingGuard();
themeController.restoreTheme();
themeController.watchSystemTheme();
restoreTaskListSettings();
petCatalog.populateSelect($("settingsPetSelect"), document);
restorePetPreference();
restorePetPosition();
restoreLayoutWidths();
restoreSidebarCollapsed();
workbenchViewport.start();
updateWorkspaceGreeting();
setInterval(updateWorkspaceGreeting, 60 * 1000);
renderSettingsState();
const brandingReady = loadBranding();
loadLLMSettings({ silent: true });
loadResultScrollPositions();
taskHistory.start();
taskSession.selectTask(null, preferredStartupTaskId(
  initialTaskDeepLink,
  storedSelectedTaskId(),
) || null);
restoreSelectedTaskPlaceholder();
rememberSelectedTaskId(taskSession.taskId);
renderCurrentTask({ force: true });
renderMetricPreview({});
renderStoredStateSummaries();
void initializeApp({
  uiLanguageReady, brandingReady, taskSession, refreshTasks, renderAll, reloadDataWorkspace,
  validationBatchPanelController, strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel,
  renderStoredStateSummaries, loadReportFields, loadTaskEvidence, loadAgentMessages, setActionStatus, setCreateStatus,
  restoreResultScrollPositionAfterRender, maybeResumeAgentValidationBatch,
});

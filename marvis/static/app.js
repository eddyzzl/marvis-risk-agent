import { createOperationsWorkspaces } from "./js/operations-workspaces.js";
import { createEmptyConversationControls, createValidationResultFolds } from "./js/validation-conversation-controls.js";
import { createValidationBatchWorkbench } from "./js/validation-batch-workbench.js";
import { createValidationMaterialScan } from "./js/validation-material-scan.js";
import { createWorkbenchRenderer } from "./js/workbench-render.js";
import { createSidebarDisplaySettings } from "./js/sidebar-display-settings.js";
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
import { createManualValidationActions, createWordReportPreview } from "./js/manual-validation-actions.js";
import { createReportDraftConfirmation } from "./js/report-draft-confirmation.js";
import { createAgentGateBodyRenderer, driverGateRedFlags } from "./js/agent-gate-content.js";
import { createAgentMessageLabels } from "./js/agent-message-labels.js";
import { createValidationScanEvidence } from "./js/validation-scan-evidence.js";
import { createReportDraftWorkspace } from "./js/report-draft-workspace.js";
import { createWorkflowInspectors, createWorkflowPlanProjection } from "./js/workflow-inspectors.js";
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
import { taskDisplayName } from "./js/task-labels.js";
import { createWorkbenchStatus } from "./js/workbench-status.js";
import { createPetCompanion } from "./js/pet-companion.js";
import { createWorkbenchSidebar } from "./js/workbench-sidebar.js";
import { createDriverResultTables } from "./js/driver-result-tables.js";
import { createExecutionEnvironmentController } from "./js/execution-environment.js";
import { mountComposerControls } from "./js/composer-controls.js";
import { createAgentMessageDisplay } from "./js/agent-message-display.js";
import { createAgentEvidenceTimeline } from "./js/agent-evidence-timeline.js";
import { createAgentValidationConversation } from "./js/agent-validation-conversation.js";
import { createWorkbenchBlindOotController } from "./js/blind-oot-controller.js";
import { createWorkbenchBusinessAcceptance } from "./js/business-acceptance.js";
import { createOperationsController } from "./js/operations-controller.js";
import { createWorkerIsolationPanel } from "./js/worker_isolation_panel.js";
import { createNotebookTrustController } from "./js/notebook-trust.js";
import { createWorkbenchActivity, createWorkbenchActionRunner, requireTaskId } from "./js/workbench-actions.js";
import { api } from "./js/api.js";
import { installUiFeedback, reportUiError } from "./js/ui-feedback.js";
import { createTaskSession } from "./js/task-session.js";
import {
  createAgentMemoryPanelController,
} from "./js/agent-memory-panel.js";
import { createDraftToolsPanelController } from "./js/draft-tools-panel.js";
import { createWorkbenchBranding } from "./js/branding.js";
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
import { taskTypeDefinitions, taskTypeDisplayOrder } from "./js/task-types.js";
import { createThemeController } from "./js/theme.js";
import { createComingSoonToastController } from "./js/toast.js";
import { createValidationBatchAutoRun } from "./js/validation-batch-auto-run.js";
import {
  createValidationBatchPanelController,
  parseTaskDeepLink,
  preferredStartupTaskId,
  usesAgentValidationWorkbench,
} from "./js/validation-batch.js";
import { selectedTierStorageKey } from "./js/v2/capability.js";
import { createDataWorkspaceController } from "./js/v2/data_workspace_controller.js";
import { createDataWorkspacePanel } from "./js/v2/data_workspace_panel.js";
import { createSqlImportPanel } from "./js/v2/sql_import_panel.js";
import { uploadDataset } from "./js/v2/api_v2.js";
import { createValidationContractActions } from "./js/validation-contract-actions.js";
import { createValidationContractPanel } from "./js/validation-contract-panel.js";
import { createConversationResultFolds } from "./js/conversation-result-folds.js";
import { createLazyRefreshPanel } from "./js/lazy-panel.js";
import {
  createWorkbenchDriverGateApi,
  reconcileDriverGateSubmissions,
} from "./js/v2/driver_gate_confirm.js";
import {
  createPlanRailController,
  taskUsesPlanRail,
} from "./js/v2/plan_rail_controller.js";
import { createWorkbenchStrategyPanels } from "./js/workbench-strategy-panels.js";
import { getSelectedTier, onSelectedTierChange } from "./js/v2/state_v2.js";
import {
  createRenderSignatures,
  resultScrollPositionsStorageKey,
  selectedTaskStorageKey,
  terminalTaskStatuses,
  workflowSteps,
} from "./js/state.js";
import {
  $,
  clamp,
} from "./js/ui-utils.js";

mountComposerControls(document);

const taskSession = createTaskSession();
const { selectTask: setSelectedTask } = taskSession;
const { workbenchTask, workbenchTaskId, isWorkbenchTaskId } = createWorkbenchTaskView(taskSession, usesAgentValidationWorkbench);
const workbenchStatus = createWorkbenchStatus({
  taskSession, workbenchTask,
  planStatusSnapshot: (taskId) => planRailController.statusSnapshot(taskId),
  batchPayloadForTask: (taskId) => validationBatchPanelController.batchPayload(taskId),
});
const {
  usesPmmlScoringWorkflow,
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
  taskResolvedStatus,
  taskStatusLabel,
  taskStatusTone,
  notebookReproducibilityComplete,
  metricOverviewComplete,
  workflowIndex,
  homeTaskCurrentStep,
  workflowStepForTask,
  workflowStepperSignature,
  workflowStepStatus,
  recommendedAction,
  canRunStepAction,
  notebookStepTone,
  notebookStepToneForRail,
  latestOpenGateMessage,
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
const { getTasks, recentlyUpdatedTasks, refreshTasks, stampValidationBatchItemCount } = createTaskListCache({
  taskSession, api, taskDisplayName, selectedTaskIsValidationBatch, reconcileDriverGateSubmissions,
  syncSelectedTaskFromCache: () => syncSelectedTaskFromCache(), renderCurrentTask: () => renderCurrentTask(),
  renderTaskList: () => renderTaskList(), ensureActiveTaskProgressPolling: () => ensureActiveTaskProgressPolling(),
});
const initialTaskDeepLink = parseTaskDeepLink(window.location.search);
const taskHistory = createTaskHistoryController({
  windowLike: window,
  navigate: (selection, options) => taskNavigation.navigateHistorySelection(selection, options),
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
  showComingSoonToast: (message, options) => showComingSoonToast(message, options), setCreateStatus: (...args) => setCreateStatus(...args), renderAll: () => renderAll(),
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
  $, api, renderEmptyConversationAction: () => renderEmptyConversationAction(), runAction,
  renderAgentModelOptions: () => renderAgentModelOptions(),
  getBlockedTaskId: () => emptyConversation.getBlockedTaskId(),
  onSettingsSaved: (id) => emptyConversation.resumeAfterSettingsSaved(id),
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
  onTick: () => conversationView.renderChangedMessages(),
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
  loadReportFields: (id) => loadReportFields(id), renderAll: () => renderAll(), nextAnimationFrame,
  setReportDraftExpanded: (expanded) => setReportDraftExpanded(expanded),
});
const pollScheduler = createVisiblePollScheduler();
const agentMessageDisplay = createAgentMessageDisplay();
const petCompanion = createPetCompanion({
  $, taskSession, taskStopped, selectedTaskIsBusy, latestOpenGateMessage, driverGateRedFlags,
});
const { restorePetPreference, restorePetPosition, renderPetState, startPetDrag } = petCompanion;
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
const { taskTypeDefinition, closeTaskDialog, setCreateStatus } = createTaskDialog;
const taskListModel = createTaskListModel({
  taskSession, getTasks, status: workbenchStatus, taskTypeDefinition,
});
const { taskTypeLabel, restoreTaskListSettings } = taskListModel;
const deleteTask = createTaskDeletionController({
  api, taskBusyAction, taskServerBusyAction, taskDisplayName, setActionStatus,
  showPlatformConfirm, claimBusy, releaseBusy, renderAll: () => renderAll(),
  taskSession, rememberSelectedTaskId, resultScroll, refreshTasks,
  renderStoredStateSummaries: () => renderStoredStateSummaries(), loadReportFields: () => loadReportFields(),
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
  isWorkbenchTaskId, runAction, setActionStatus,
  startAgentValidation: () => startAgentValidation(), validateCurrentTask: () => validateCurrentTask(),
});
// Batch 5 (2026-10-14 redesign, D7 + 5B): the home page creates tasks from one
// sentence through the same create dialog (contract unchanged).
const homeComposer = createHomeComposer({
  $,
  allowTaskType: createTaskDialog.allowTaskType,
  taskTypeDefinitions,
  taskTypeDisplayOrder,
  hasEnabledAgent: () => Boolean(llmSettingsController.settings.enabled_models?.length),
  getTasks: recentlyUpdatedTasks,
  statusOf: (task) => taskResolvedStatus(task),
  taskName: (task) => taskDisplayName(task),
  currentStepOf: homeTaskCurrentStep,
  kindIconHtml: (task) => taskKindIconHtml(task),
  openTask: (id) => taskNavigation.openCachedTask(id),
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
  ...createValidationBatchWorkbench({
    taskSession, showPlatformConfirm, selectedTaskIsValidationBatch,
    loadValidationInputContract: (...args) => loadValidationInputContract(...args),
    refreshTasks: () => refreshTasks(), renderChangedValidationViews: () => renderChangedValidationViews(),
    taskServerBusyAction, pollScheduler, applyProjectedValidationChild,
  }),
  pollRefresh: (taskId) => refreshTaskPulse(taskId),
  waitForPoll: () => pollScheduler.hidden() ? pollScheduler.wait(0) : Promise.resolve(),
  idlePollIntervalMs: 1500,
  onRecovered: restoreValidationBatchActionStatusAfterRecovery,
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
  dispatchAgentValidation: (id) => dispatchAgentValidation(id), renderEmptyConversationAction: () => renderEmptyConversationAction(),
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
  findTaskInCache, rememberSelectedTaskId, closeTaskDialog, homeComposer, renderCurrentTask, renderTaskList,
});
const { openTaskTypeWelcome, requestTaskSelection, reloadDataWorkspace } = taskNavigation;
createSqlImportPanel({
  getElementById: $,
  controller: dataWorkspaceController,
  onImported: async () => { await refreshTasks(); },
});
const workflowInspectors = createWorkflowInspectors({
  taskSession, workspaceController: dataWorkspaceController, claimBusy, releaseBusy,
  renderAll: () => renderAll(), reloadDataWorkspace, setActionStatus,
  openWorkspace: () => workbenchChrome.openInspectorItem("dataWorkspacePanel"),
});
const { labelingSetupPanel, portfolioSetupPanel } = workflowInspectors;
const agentMemoryPanel = createAgentMemoryPanelController({
  $,
  api,
  runAction,
  showPlatformConfirm,
  openMemorySettings: (navKey, options) => governanceSettings.open(navKey, options),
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
  onPlanProjection: createWorkflowPlanProjection(taskSession, workflowInspectors),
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
  renderAll: () => renderAll(),
  fillComposer: () => $("agentComposerInput")?.focus(),
});
const { openWordPreviewDialog, closeWordPreviewDialog, refreshWordPreviewLocale } = createWordReportPreview({
  $, workbenchTask, workbenchTaskId, setActionStatus,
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
const { ensureValidationMaterialSelection, scanCurrentTask } = createValidationMaterialScan({
  api, taskSession, materialBindingDialog, refreshTasks: () => refreshTasks(), requestTaskSelection,
  rememberSelectedTaskId, renderCurrentTask: () => renderCurrentTask(), renderTaskList, setActionStatus,
  renderScanResult: (result) => renderScanResult(result), setTaskFailureActionStatus, selectedTaskIsAgentMode,
  scrollToScan: () => workflowStepNavigation.scrollToManualWorkflowSection("scan"),
});
const workflowStepNavigation = createWorkflowStepNavigation({
  taskSession, selectedTaskIsAgentMode, conversationResultFolds, planRailController, runAction,
  actions: {
    scanCurrentTask, validateCurrentTask, cancelCurrentNotebook, generateMetrics, cancelCurrentMetrics,
    generateReport, cancelCurrentReport, downloadWordReport, downloadExcelAnalysis, previewWordReport,
  },
});
const workbenchTaskPulse = createWorkbenchTaskPulse({
  api, taskSession, pollScheduler, workbenchTaskId, workbenchTask, isWorkbenchTaskId,
  refreshTasks, renderTaskList, findTaskInCache, validationBatchPanelController, planRailController,
  loadAgentMessages, loadTaskEvidence: (...args) => loadTaskEvidence(...args), loadReportFields, loadValidationInputContract: (...args) => loadValidationInputContract(...args),
  selectedTaskIsAgentMode, taskUsesPlanRail, renderChangedValidationViews: () => renderChangedValidationViews(), reloadDataWorkspace,
});
const { refreshTaskPulse, pulseDelayForTask, pollAgentMessagesUntilSettled } = workbenchTaskPulse;
const businessAcceptanceController = createWorkbenchBusinessAcceptance({
  taskSession, claimBusy, releaseBusy, renderAll: () => renderAll(), refreshTasks, setActionStatus,
});
const {
  historicalReplayController, collectionWorkspaceController, riskContextPanel, institutionAdapterPanel, operationsExtensionsPanel,
} = createOperationsWorkspaces({
  $, taskSession, isBusy: selectedTaskIsBusy, claimBusy, releaseBusy,
  refreshPlan: (id) => refreshDriverGateState(id), renderAll: () => renderAll(),
});

const blindOotController = createWorkbenchBlindOotController({
  root: $("blindOotPanel"), taskSession, refreshTasks, blindCustodyOnlyTask, dataWorkspacePanel, reloadDataWorkspace,
  openIdentity: () => $("operationsOpenButton").click(), renderAll: () => renderAll(),
});
const driverGateApi = createWorkbenchDriverGateApi({
  api, taskSession, taskActivities, renderBusyActivity,
  renderAgentConversation: () => renderAgentConversation(),
  renderWorkflowStepper: options => renderWorkflowStepper(options),
});
const { strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel } = createWorkbenchStrategyPanels({
  $, taskSession, latestOpenGateMessage: () => latestOpenGateMessage(), selectedTaskIsBusy, setActionStatus,
  renderAgentConversation: () => renderAgentConversation(), pollAgentMessagesUntilSettled,
  settleCandidateLabSubmission: taskId => settleCandidateLabSubmission(taskId), refreshAgentMessages: loadAgentMessages,
  resetPlanFetchThrottle: id => planRailController.resetFetchThrottle(id),
  renderWorkflowStepper: options => renderWorkflowStepper(options),
});
const { ensureActiveTaskProgressPolling, pollValidationProgress, settleCandidateLabSubmission } = createValidationProgress({
  taskSession, progressPolls: createProgressPollRegistry(), terminalTaskStatuses, taskServerBusyAction,
  isWorkbenchTaskId, pollScheduler, pulseDelayForTask, refreshTaskPulse, setActionStatus,
  setTaskFailureActionStatus, strategyCandidateLabController,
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
const { loadBranding, getValidatorAliases } = createWorkbenchBranding(api);

const governanceSettings = createGovernanceSettings({
  $, getTaskId: () => taskSession.taskId, runAction, showPlatformConfirm,
  agentMemoryPanel, executionEnvironmentController, llmSettingsController, workerIsolationPanel,
});


const { renderSettingsState, handleSettingsMenuChange } = createSidebarDisplaySettings({
  $, taskListModel, themeController, petCompanion, renderTaskList, renderExecutionEnvironmentSummary, renderLLMSettingsSummary,
});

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
  loadAgentMessages, renderAll: () => renderAll(), restoreResultScrollPositionAfterRender, finishTaskContentLoad, maybeResumeAgentValidationBatch,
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
  usesPmmlScoringWorkflow, notebookReproducibilityComplete, metricOverviewComplete,
  setActionStatus, renderScoringEvidenceEmpty, renderMetricPreviewEmpty, resetReproducibilityRenderSignatures,
  renderWorkflowStepper, renderScanResult, renderNotebookSteps, renderPmmlScoringEvidence, renderReproducibilityEvidence,
  renderValidationInputContract, renderTaskSnapshot, onEvidenceChanged: () => conversationView.renderChangedMessages(),
});
const loadTaskEvidence = createTaskEvidenceReader({
  api, taskSession, workbenchTaskId, workbenchTask, isWorkbenchTaskId, blindCustodyOnlyTask,
  usesAgentValidationWorkbench, notebookReproducibilityComplete, renderEvidence, resetEvidenceSummaries, loadValidationInputContract,
});

const { renderAll, renderChangedValidationViews } = createWorkbenchRenderer({
  taskSession, renderCurrentTask, validationBatchPanelController, renderReproducibilitySectionVisibility,
  renderMetricSectionVisibility, renderWorkflowStepper, renderTaskList, renderSettingsState, renderAgentConversation,
  strategyCandidateLabController, labelingSetupPanel, portfolioSetupPanel, workflowInspectors,
  historicalReplayController, riskContextPanel, institutionAdapterPanel, operationsExtensionsPanel, collectionWorkspaceController,
  renderPetState, updateAgentSendDisabled,
});

const reportEditor = createReportDraftWorkspace({ $, api, taskSession, workbenchTask, workbenchTaskId, selectedTaskIsAgentMode });
const { reportDraftState, renderReportDraftWorkspace, parkReportDraftCard, placeReportDraftCard, setReportDraftExpanded } = reportEditor;
const reportConfirmation = createReportDraftConfirmation({
  taskSession, reportDraftState, workbenchTaskId, api, claimBusy, releaseBusy, setActionStatus,
  renderAgentConversation, pollAgentMessagesUntilSettled, refreshTasks, loadAgentMessages,
});

const emptyConversation = createEmptyConversationControls({
  taskSession, workbenchTask, workbenchTaskId, selectedTaskIsBusy, selectedTaskIsAgentMode,
  getModelAvailability: () => ({ loaded: llmSettingsController.loaded, enabled: Boolean(llmSettingsController.settings.enabled_models?.length) }),
  getBatch: (id) => validationBatchPanelController.batchPayload(id), isBatchStarting: () => validationBatchAutoRun.running,
  openModelSettings: () => governanceSettings.openModelSettings(), autoGrowComposerInput, runAction,
  startAgentValidation: () => startAgentValidation(), continueAgentValidationBatch, maybeResumeAgentValidationBatch,
  ensureMaterialSelection: (task, options) => materialBindingDialog.ensureMaterialSelection(task, options),
  handleAgentMaterialSelectionRequest: (id) => handleAgentMaterialSelectionRequest(id),
});
const { renderEmptyConversationAction, handleEmptyConversationAction } = emptyConversation;
const syncConversationResultFolds = createValidationResultFolds({
  taskSession, workbenchTask, workbenchTaskId, selectedTaskIsAgentMode, usesPmmlScoringWorkflow, workflowIndex,
  workflowStepStatus, conversationResultFolds,
  driverManualMessageStepStatus: (message) => driverManualMessageStepStatus(message),
  driverGateMessageIsActionable: (message) => driverGateMessageIsActionable(message),
});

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

const agentMessageGateBodyHtml = createAgentGateBodyRenderer(agentMessageTablesHtml);
const agentMessageLabels = createAgentMessageLabels({
  taskSession, planRailController, getValidatorAliases,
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
  dispatchDriverStart, dispatchAgentValidation, stopAgentValidation, stopAgentValidationByMessage, waitForAgentValidation,
} = createAgentValidationConversation({
  $, api, taskSession, taskRequests, llmSettingsController, reportDraftState, materialBindingDialog,
  findTaskInCache, workbenchTask, workbenchTaskId, isWorkbenchTaskId, setSelectedTask,
  rememberSelectedTaskId, refreshTasks, reloadDataWorkspace, loadReportFields, loadAgentMessages,
  selectedTaskIsRiskAnalysisAgent, selectedTaskNeedsManualRiskIntake, selectedTaskNeedsDeterministicPortfolioTurn,
  agentModelUnavailableMessage, agentModelConfigurationErrorMessage, showAgentModelGuidance, claimBusy, releaseBusy, taskBusyAction,
  agentSendIsStopMode, autoGrowComposerInput, updateAgentSendDisabled, runAction, setActionStatus,
  onOptimisticMessagesChanged: () => conversationView.renderChangedMessages(),
  setAgentComposerNotice, agentEffort, agentAcceptanceModeValue, pollAgentMessagesUntilSettled,
  renderAgentConversation, uploadDataset, requireTaskId, invalidateAgentBatchAutoRun, agentComposerStopIntent,
  pollValidationProgress: (states, id, options) => pollValidationProgress(states, id, options), setTaskFailureActionStatus,
});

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
$("createTaskOpenButton").onclick = () => openTaskTypeWelcome({ focusComposer: true });

$("collapsedCreateTaskButton").onclick = () => openTaskTypeWelcome({ focusComposer: true });
$("welcomeTaskCards").onclick = homeComposer.pickTaskType;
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

createTaskDialog.bindRunModeDeselectableCards();
bindDialogBackdropDismissal();
bindPlatformConfirmDialog();
materialBindingDialog.bind();
strategyCandidateLabController.bind(document);
createOperationsController({root: $("operationsDialog"), openButton: $("operationsOpenButton")}).bind();
workbenchChrome.bind();
onSelectedTierChange(createTaskDialog.syncCreateTaskTierDefault);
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
  refreshWordPreviewLocale,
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

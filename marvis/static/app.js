import { mountComposerControls, syncComposerModelControl } from "./js/composer-controls.js";
import { renderAgentMemoryReferences, memoryCitationContent } from "./js/agent-memory-references.js";
import { createAgentMessageDisplay } from "./js/agent-message-display.js";
import { createFrozenEvidenceCard, syncAgentEvidenceCards } from "./js/agent-evidence-presentation.js";
import { sendAgentMessage, agentMessageTimeoutMs } from "./js/agent-message-submission.js";
import { createBlindOotController } from "./js/blind-oot-controller.js";
import { createCollectionWorkspaceController } from "./js/collection-workspace-controller.js";
import { createBusinessAcceptanceController } from "./js/business-acceptance.js";
import { createOperationsController } from "./js/operations-controller.js";
import { createOperationsExtensionsPanel } from "./js/operations-extensions-panel.js";
import { createProductionGovernanceController } from "./js/production-governance-controller.js";
import { createHistoricalReplayController } from "./js/historical-replay-controller.js";
import { createWorkerIsolationPanel } from "./js/worker_isolation_panel.js";
import { createNotebookTrustController } from "./js/notebook-trust.js";
import { createRiskContextPanel } from "./js/risk-context-panel.js";
import { createInstitutionAdapterPanel } from "./js/institution-adapter-panel.js";
import { createInstitutionPanel } from "./js/institution_panel.js";
import { createInstanceSynchronizationPanel } from "./js/instance_sync_panel.js";
import { handleBusinessObjectiveEvent } from "./js/business-objective.js";
import { api, sleep, describeError, errorCode } from "./js/api.js";
import { installUiFeedback, reportUiError } from "./js/ui-feedback.js";
import {
  getUiLocale,
  installUiLanguage,
  localizeHtml,
  localizeText,
  onUiLocaleChange,
  seedReplyLanguage,
  setQuickReplyCommands,
  t,
  UI_LOCALE_LOAD_ERROR_EVENT,
} from "./js/i18n.js";
import { platformLabelSource } from "./js/platform-labels.js";
import { createTaskSession } from "./js/task-session.js";
import {
  createAgentMemoryPanelController,
} from "./js/agent-memory-panel.js";
import { createDraftToolsPanelController } from "./js/draft-tools-panel.js";
import {
  agentMessageIsAdvanceIntent,
  agentFrozenSnapshotsByTriggerId,
  agentReportMessagesForDisplay,
  agentRerunMessageFingerprint,
  agentTimelineStageDefinitions,
} from "./js/agent-conversation-view.js";
import {
  appendAgentTimeline as appendAgentTimelineDom,
  lastGateMessageId,
  removeAgentTimelineBuckets as removeAgentTimelineBucketsDom,
  renderAgentTimeline as renderAgentTimelineDom,
  restoreResultScrollDefaultOrder as restoreResultScrollDefaultOrderDom,
  updateAgentMessageContentsInPlace as updateAgentMessageContentsInPlaceDom,
} from "./js/agent-conversation-mount.js";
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
import { bindSuggestionAccept, latestSuggestedReply, suggestionFromPlaceholder } from "./js/composer-suggestion.js";
import { createHomeComposer } from "./js/home-composer.js";
import {
  attachResultCardInteractions,
  scoreEvidenceTile,
  validationMetricCardHtml,
  validationMetricCardModel,
} from "./js/result-cards.js";
import {
  agentQuickReplies,
  agentQuickRepliesHtml,
  quickReplyBubbleText,
  quickReplyLabelsByCommand,
} from "./js/agent-quick-replies.js";
import { agentFaceForStatus, agentFaceHtml, syncLiveAgentFaces } from "./js/agent-face.js";
import { createPlatformConfirmController } from "./js/platform-confirm.js";
import { claimProgressPoll, createProgressPollRegistry, releaseProgressPoll, createVisiblePollScheduler, createTaskPulseController } from "./js/polling.js";
import { renderAgentMarkdown } from "./js/render-agent.js";
import {
  collectReportDraftValues,
  hasReportDraftValues,
  latestPendingReportDraftMessageId,
  latestReportDraftMessageId,
  reportDraftCardHtml,
  reportDraftFeedbackHtml,
  reportDraftPreviewHtml,
} from "./js/report-draft-table.js";
import { createReportDraftState } from "./js/report-draft-state.js";
import { renderReportDownloadCard } from "./js/report-download-card.js";
import { bindTaskRowPreview } from "./js/task-row-preview.js";
import { safeSameOriginApiHref } from "./js/url-safety.js";
import {
  attachCalibrationInteractions,
  attachMetricTooltip,
  attachRocInteractions,
  metricHeaderShouldRightAlign,
  renderCalibrationCard,
  renderMetricTableSection,
  renderScoreBandCard,
  renderVintageCurvesCard,
} from "./js/metric-tables.js";
import { renderPrecisionConsistencyChart } from "./js/precision-consistency.js";
import { stepCheckerHtml } from "./js/step-checker.js";
import {
  loadResultScrollPositions as loadStoredResultScrollPositions,
  persistResultScrollPositions as persistStoredResultScrollPositions,
  rememberSelectedTaskId as rememberStoredSelectedTaskId,
  storedSelectedTaskId as readStoredSelectedTaskId,
} from "./js/task-workspace-state.js";
import {
  bindTaskSnapshotActions,
  renderCurrentTaskWorkspace,
  renderTaskSnapshot as renderTaskSnapshotView,
  updateWorkspaceGreeting as updateWorkspaceGreetingView,
} from "./js/task-workspace-view.js";
import { createTaskSearchController } from "./js/task-search.js";
import { createTaskHistoryController } from "./js/task-history.js";
import { actionStatusPresentation, resolveTaskStatus } from "./js/task-status.js";
import { defaultTaskType, taskTypeDefinitions, taskTypeDisplayOrder } from "./js/task-types.js";
import { createThemeController } from "./js/theme.js";
import { createComingSoonToastController } from "./js/toast.js";
import {
  createValidationBatchPanelController,
  formatValidationBatchTaskName,
  isValidationBatchTask,
  normalizeValidationBatchPayload,
  parseTaskDeepLink,
  preferredStartupTaskId,
  usesAgentValidationWorkbench,
} from "./js/validation-batch.js";
import { renderTierSettings, selectedTierStorageKey } from "./js/v2/capability.js";
import { createDataWorkspaceController } from "./js/v2/data_workspace_controller.js";
import { createDataWorkspacePanel } from "./js/v2/data_workspace_panel.js";
import { createSqlImportPanel } from "./js/v2/sql_import_panel.js";
import { createStrategyHistoryMappingPanel } from "./js/v2/strategy_history_mapping_panel.js";
import { createGovernedCapabilitiesPanel } from "./js/governed_capabilities_panel.js";
import {
  createLabelingSetupPanel,
} from "./js/v2/labeling_setup_panel.js";
import {
  createPortfolioSetupPanel,
  portfolioTurnUsesDeterministicRoute,
} from "./js/v2/portfolio_setup_panel.js";
import { uploadDataset } from "./js/v2/api_v2.js";
import {
  handleAdoptionConfirmClick as handleAdoptionConfirmClickController,
  renderAdoptionGate,
  submitAdoption as submitAdoptionController,
} from "./js/v2/adoption_gate_controller.js";
import {
  driverGateBodyHtml as driverGateBodyHtmlController,
  driverGateHasWidget as driverGateHasWidgetController,
  driverManualAnalysisHtml as driverManualAnalysisHtmlController,
  filterRecoveredWorkflowFailures,
  gateMessageForCurrentTool,
  lastAssistantMessageId as lastAssistantMessageIdController,
  latestInteractiveScreenMessageId as latestInteractiveScreenMessageIdController,
  stripChatInstructions as stripChatInstructionsController,
} from "./js/v2/driver_manual_analysis.js";
import { resultSummaryHtml } from "./js/result-summary.js";
import { emptyConversationAction, emptyConversationActionHtml, conversationActionCardHtml, handleConversationActionChange, handleConversationActionClick, settledConversationActionIds } from "./js/conversation-action-cards.js";
import { displayNumberText, fieldListHtml, fieldListModel, presentedCellHtml, readableValueText } from "./js/table-presentation.js";
import { isRawResultTextColumn, resultNumberText, tableCellSpec, tableDisplayColumns, typedResultCell } from "./js/typed-result-cells.js";
import { createConversationResultFolds } from "./js/conversation-result-folds.js";
import { createLazyRefreshPanel } from "./js/lazy-panel.js";
import {
  hasWorkflowErrorDiagnostic,
  workflowMessageContentHtml,
  repairTimelineState,
} from "./js/v2/workflow_error_card.js";
import {
  confirmationSnapshotsEqual,
  createDriverGateApi,
  driverGateActionable,
  driverGatePendingClaimSignature,
  handleDriverConfirmClick as handleDriverConfirmClickController,
  reconcileDriverGateSubmissions,
  renderDriverGateButton,
  submitDriverConfirm as submitDriverConfirmController,
} from "./js/v2/driver_gate_confirm.js";
import { mountGovernanceExtensionPanels } from "./js/v2/governance_extensions.js";
import {
  handleDatasetTablePointerOut,
  handleDatasetTablePointerOver,
} from "./js/v2/artifact_view.js";
import {
  handleC1ConfirmClick as handleC1ConfirmClickController,
  handleC1PreviewClick as handleC1PreviewClickController,
  handleC1RoleChange as handleC1RoleChangeController,
  handleDedupConfirmClick as handleDedupConfirmClickController,
  handleDedupExcludeClick as handleDedupExcludeClickController,
  handleJoinKeyConfirmClick as handleJoinKeyConfirmClickController,
  handleJoinKeyOptionChange,
  renderDedupPicker,
  renderJoinKeyPicker,
  renderJoinC1Form,
  submitC1Assignment as submitC1AssignmentController,
  submitDedupExclude as submitDedupExcludeController,
  submitDedupStrategies as submitDedupStrategiesController,
  submitJoinKeySelection as submitJoinKeySelectionController,
} from "./js/v2/join_gate_controller.js";
import {
  handleModelingSetupInteraction,
  handleModelingWeightAdjustClick as handleModelingWeightAdjustClickController,
  renderModelingSetupPanel,
  submitModelingWeightAdjust as submitModelingWeightAdjustController,
} from "./js/v2/modeling_setup_panel.js";
import { renderModelDeliveryPanel } from "./js/v2/model_delivery_panel.js";
import { createModelMonitoringPanel } from "./js/v2/model_monitoring_panel.js";
import {
  hideSupersededTuningThinking,
  normalizeModelTuningProgress,
  renderModelTuningMessageProgress,
} from "./js/v2/model_tuning_progress.js";
import {
  mountWorkflowWidgetInteractions,
  renderWorkflowDataWidget,
} from "./js/v2/workflow_widgets.js";
import {
  handleFeatureBinningClick as handleFeatureBinningClickController,
  renderFeatureBinningGate,
} from "./js/v2/feature_binning_gate.js";
import {
  handleSpecialValueClick as handleSpecialValueClickController,
  renderSpecialValueGate,
} from "./js/v2/special_value_gate.js";
import {
  createPlanRailController,
  taskUsesPlanRail,
  workflowStatusSnapshot,
} from "./js/v2/plan_rail_controller.js";
import { renderPluginManager } from "./js/v2/plugin_manager.js";
import {
  handleScreenAdjustClick as handleScreenAdjustClickController,
  handleScreenAgentRecommendClick as handleScreenAgentRecommendClickController,
  handleScreenBulkClick as handleScreenBulkClickController,
  handleScreenChipClick as handleScreenChipClickController,
  handleScreenConfirmClick as handleScreenConfirmClickController,
  handleScreenPageClick as handleScreenPageClickController,
  handleScreenMetricFilterInput as handleScreenMetricFilterInputController,
  handleScreenPickChange as handleScreenPickChangeController,
  handleScreenSearchInput as handleScreenSearchInputController,
  handleScreenSortClick as handleScreenSortClickController,
  renderScreenGateTable,
  submitScreenSelection as submitScreenSelectionController,
  submitScreenThresholdAdjust as submitScreenThresholdAdjustController,
} from "./js/v2/screen_gate_controller.js";
import { renderSkillManager } from "./js/v2/skill_manager.js";
import {
  handleStrategyClarificationChange as handleStrategyClarificationChangeController,
  handleStrategyClarificationSubmit as handleStrategyClarificationSubmitController,
  isStrategyClarificationMessage as isStrategyClarificationMessageController,
  renderStrategyClarification,
} from "./js/v2/strategy_clarification_controller.js";
import { createStrategyCandidateLabController } from "./js/v2/strategy_candidate_lab_controller.js";
import { getSelectedTier, onSelectedTierChange } from "./js/v2/state_v2.js";
import {
  columnFractions,
  parseNumeric,
  psiTier,
  psiTooltipText,
} from "./js/render-metrics.js";
import {
  activeValidationStatuses,
  agentComposerPreferenceStorageKey,
  agentTaskComposerStorageKey,
  createRenderSignatures,
  defaultBranding,
  defaultExecutionEnvironment,
  defaultPetPreference,
  explicitPetNoneStorageKey,
  metricOverviewCompleteStatuses,
  notebookReproducibilityCompleteStatuses,
  petPositionStorageKey,
  petPreferenceStorageKey,
  requiredMaterialRoles,
  resultScrollPositionsStorageKey,
  roleLabels,
  scanFailurePrefix,
  selectedTaskStorageKey,
  terminalTaskStatuses,
  workflowSteps,
} from "./js/state.js";
import {
  $,
  clamp,
  escapeHtml,
  fileName,
  setHtmlIfChanged,
  setTextIfChanged,
  signatureFromParts,
} from "./js/ui-utils.js";

mountComposerControls(document);

const taskSession = createTaskSession();
const taskRequests = taskSession.requests;
let taskCache = [];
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
const taskActivities = taskSession.activities;
let createTaskInFlight = false;
const progressPolls = createProgressPollRegistry();
const resultScrollPositionsByTask = new Map();
const conversationResultFolds = createConversationResultFolds({
  onChange: () => { scheduleTaskHeroGlassState(); },
});
let actionStatusOverride = null;
// D6: expression of the newest Agent avatar and the title face, from the
// resolved task status (js/task-status.js face field).
let liveAgentFace = "idle";
const themeController = createThemeController({
  onChange: () => renderSettingsState(),
});
let taskSearchQuery = "";
let taskSortMode = "created_desc";
let taskGroupMode = "attention";
let executionEnvironmentOptions = [];
let executionEnvironmentSettings = null;
let llmSettings = { default_model_id: "", models: [], enabled_models: [] };
let llmSettingsLoaded = false;
let llmEditingIndex = null;
const agentComposerPreferences = restoreAgentComposerPreferences();
let agentSelectedModelId = agentComposerPreferences.model_id || "";
let agentSelectedEffort = agentComposerPreferences.effort || "high";
let agentAcceptanceMode = agentComposerPreferences.acceptance_mode || "normal";
let agentBatchAutoRunGeneration = 0;
let agentBatchAutoRunPromise = null;
let lastAgentRenderSignature = null;
let lastAgentTimelineMessages = [];
let lastAgentStructuralSignature = null;
// Manual-mode driver tasks now host every interactive control (gate confirm,
// retry entry, download, analysis cards) in the middle #agentMessages region.
// The per-second poll re-enters renderAgentConversation → renderDriverManualAnalysis
// each tick even though manual mode never reloads agentMessages, so guard the
// unconditional innerHTML rebuild with a content signature: unchanged messages =
// skip the rebuild, preserving :hover / focus / text selection / entry animation
// on whatever card the user is interacting with. Reset at the same task-switch /
// leave-mode points as lastAgentRenderSignature.
let lastDriverManualAnalysisSignature = null;
// Cached render-input signatures so the per-second polling loop can skip
// rewriting DOM regions whose visible inputs have not changed. Reset only
// when task selection, validation run, or filter/sort/search state changes.
const renderSignatures = createRenderSignatures();
const agentTypingState = new Map();
// messageId -> content as it appeared when the typewriter caught up and the
// server stopped streaming. Lets a later streaming-resumed render seed
// visible with the bytes the user already saw, instead of replaying from 0.
const agentTypingCompleted = new Map();
let agentTypingTimer = null;
let agentAutoScrollFrame = null;
// taskId -> [{triggerMessageId, stage, sectionId, headingHtml, label,
//             contentClassName, contentHtml}, ...]
// One entry per rerun event: the previous live section's preview is frozen
// at the moment the rerun is requested and rendered inline above the rerun
// user message so chart history persists alongside the chat history.
const taskFrozenSectionSnapshots = new Map();
const taskInitialRerunIds = new Map();
const agentMessageDisplay = createAgentMessageDisplay();
let resultScrollRestoreFrame = null;
let resultScrollPersistFrame = null;
let taskContentSettleTimer = null;
let projectedChildContentLoadVersion = 0;
let sidebarCollapsed = false;
let sidebarSlideTimer = null;
let scanAbortController = null;
let petPreference = defaultPetPreference;
let petDragState = null;
let petReactionMood = null;
let petReactionKey = "";
let petReactionTimer = null;
let taskHeroGlassFrame = null;
let taskHeroGlassActive = null;
let taskHeroCanScroll = false;
const platformConfirm = createPlatformConfirmController({ getElementById: $ });
const showPlatformConfirm = platformConfirm.showPlatformConfirm;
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
  hasEnabledAgent: () => Boolean(llmSettings.enabled_models?.length),
  selectedTierStorageKey,
  onUnavailableTaskType: (message) => {
    showComingSoonToast(message);
    setActionStatus(message, "info", "这个入口会继续展示在任务启动页，但当前不会打开创建弹窗。");
  },
});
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
const LAST_VALIDATOR_KEY = "marvis_last_validator";
const homeComposer = createHomeComposer({
  $,
  taskTypeDefinitions,
  taskTypeDisplayOrder,
  hasEnabledAgent: () => Boolean(llmSettings.enabled_models?.length),
  getTasks: () => [...taskCache].sort((left, right) => (
    String(right.updated_at || right.created_at || "").localeCompare(String(left.updated_at || left.created_at || ""))
  )),
  statusOf: (task) => taskResolvedStatus(task),
  taskName: (task) => taskDisplayName(task),
  currentStepOf: (task) => homeTaskCurrentStep(task),
  kindIconHtml: (task) => taskKindIconHtml(task),
  openTask: (taskId) => {
    const task = taskCache.find((item) => String(item.id) === String(taskId));
    if (task) void requestTaskSelection(task);
  },
  onCreate: (draft) => createTaskFromHome(draft),
  onAdvanced: (draft) => openHomeAdvancedSettings(draft),
  onError: (error) => setActionStatus("任务已创建，但后续步骤失败。", "error", error?.message || "操作失败"),
});
// The sentence behind an open 高级设置 dialog, so creating from the dialog
// still hands it to the new task's Agent (cleared when the dialog closes).
let homeAdvancedDraft = null;
const validationBatchErrorTitle = "批次操作失败。";

function restoreValidationBatchActionStatusAfterRecovery({ parentTaskId, message } = {}) {
  const normalizedParentTaskId = String(parentTaskId || "");
  if (!normalizedParentTaskId || taskSession.taskId !== normalizedParentTaskId) return false;
  const info = actionStatusPill(validationBatchErrorTitle, "error", taskSession.task);
  const transientErrorSignature = signatureFromParts([
    taskSession.taskId,
    validationBatchErrorTitle,
    "error",
    message || "",
    info?.label || "",
    info?.tone || "",
  ]);
  if (renderSignatures.actionStatus !== transientErrorSignature) return false;
  const snapshot = taskActionStatusSnapshot(taskSession.task);
  setActionStatus(snapshot.message, snapshot.kind, snapshot.detail);
  return true;
}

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
  confirmAllReportDrafts: confirmAllValidationBatchReportDrafts,
  onError: (message) => {
    setActionStatus(validationBatchErrorTitle, "error", message);
  },
});
const dataWorkspaceController = createDataWorkspaceController();
const dataWorkspacePanel = createDataWorkspacePanel({
  getElementById: $,
  controller: dataWorkspaceController,
  resolveNavigationChoice: resolveDataWorkspaceNavigationChoice,
  onError: reportDataWorkspaceError,
});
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
const modelMonitoringPanel = createModelMonitoringPanel({
  getElementById: $, api,
  workspaceController: dataWorkspaceController,
  getSelectedTask: () => taskSession.task,
  captureView: () => taskRequests.capture(),
  isCurrentView: view => taskRequests.current(view),
  beginActivity: (operation, taskId) => claimBusy("driver_execute", "正在生成监控计划…", taskId, operation),
  endActivity: releaseBusy,
  onMessages: (messages, view) => taskSession.replaceMessages(view, messages),
  onSubmitted: async (_result, view) => {
    if (!taskRequests.current(view)) return;
    renderAll();
    await reloadDataWorkspace(taskSession.taskId, { silent: true });
    if (taskRequests.current(view)) setActionStatus("监控计划已生成，请在对话中确认。", "success");
  },
});
const agentMemoryPanel = createAgentMemoryPanelController({
  $,
  api,
  runAction,
  showPlatformConfirm,
  openMemorySettings: (navKey, options) => openGovernanceSettingsCenter(navKey, options),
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
    modelMonitoringPanel.acceptPlan(plan);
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
  renderWorkflowStepper,
  setActionStatus,
  refreshTasks,
  loadAgentMessages,
  renderAll,
  fillComposer: focusAgentComposerForIntervene,
});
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
  refreshPlan: refreshDriverGateState,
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
  refreshPlan: refreshDriverGateState,
});
const riskContextPanel = createRiskContextPanel({
  getElement: () => $("riskContextPanel"), getTask: () => taskSession.task, getPlan: () => taskSession.plan,
  captureView: () => taskRequests.capture(), isCurrentView: (view) => taskRequests.current(view),
  isBusy: selectedTaskIsBusy, openIdentity: () => $("operationsOpenButton")?.click(),
  refreshPlan: refreshDriverGateState,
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
const productionGovernanceController = createProductionGovernanceController({
  root: $("productionGovernancePanel"),
  isVisible: () => $("governanceSettingsDialog").open && activeGovernanceNav === "production",
  openIdentity: () => { closeGovernanceSettingsDialog(); $("operationsOpenButton").click(); },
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
  renderWorkflowStepper,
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
const governedCapabilitiesPanel = createLazyRefreshPanel(() => createGovernedCapabilitiesPanel({ container: $("governedCapabilitiesPanel") }));
const workerIsolationPanel = createLazyRefreshPanel(() => createWorkerIsolationPanel({ container: $("workerIsolationPanel"), onSettings: (settings) => {
  executionEnvironmentSettings = { ...executionEnvironmentSettings, ...settings };
}, getPendingSettings: () => executionEnvironmentSettings }));
const institutionPanel = createLazyRefreshPanel(() => createInstitutionPanel({ container: $("institutionPanel"), onIdentityChange: () => window.location.reload() }));
const instanceSynchronizationPanel = createLazyRefreshPanel(() => createInstanceSynchronizationPanel({ container: $("instanceSynchronizationPanel"), getTaskId: () => taskSession.taskId }));
const taskSearchController = createTaskSearchController({
  getElementById: $,
  getQuery: () => taskSearchQuery,
  setQuery: (value) => {
    taskSearchQuery = value;
  },
  renderTaskList: () => renderTaskList(),
});
const openTaskSearch = taskSearchController.openTaskSearch;
const closeTaskSearch = taskSearchController.closeTaskSearch;
const toggleTaskSearch = taskSearchController.toggleTaskSearch;
const taskSearchIsActive = taskSearchController.isActive;

const PET_REACTION_DURATION_MS = 6500;
const AGENT_TYPEWRITER_INTERVAL_MS = 12;
const AGENT_TYPEWRITER_CHARS_PER_TICK = 2;
// When the typewriter falls far behind a streamed message, drain the backlog
// across at most this many ticks so big late chunks still feel like a reveal
// instead of a dump, but finish in well under a second.
const AGENT_TYPEWRITER_CATCHUP_TICKS = 15;
const AGENT_NO_ENABLED_MODEL_MESSAGE = "请先在设置中配置并启用大模型，再发送 Agent 消息。";
const AGENT_NO_SELECTED_MODEL_MESSAGE = "请先选择一个可用大模型，再发送 Agent 消息。";
// Follow-mode state machine: the typewriter only pulls the viewport to the
// bottom while agentAutoScrollFollows is true. recomputeAgentAutoScrollFollow
// runs on scroll events that arrive within AGENT_USER_SCROLL_INPUT_WINDOW_MS
// of a real wheel/touch — programmatic scrollTo() calls (typewriter snap-to-
// bottom, saved-position restore) reach the handler with no recent input, so
// they leave the flag alone and cannot override a still-fresh user scroll-up.
const AGENT_AUTO_SCROLL_BOTTOM_TOLERANCE_PX = 2;
const AGENT_USER_SCROLL_INPUT_WINDOW_MS = 250;
let agentAutoScrollFollows = true;
let lastUserScrollInputAt = 0;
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
const workbenchViewport = createWorkbenchViewport({
  applySidebarCollapsed, setRailCollapsed: workbenchChrome.setRailCollapsed,
});
const taskSortModes = new Set(["created_desc", "created_asc", "name_asc", "name_desc"]);
const taskGroupModes = new Set(["attention", "none", "task_type", "validator", "created_month"]);
const petReactionMoods = new Set(["success", "failed", "complete", "review"]);
const petCatalog = globalThis.MarvisPetCatalog;
const petDefinitions = petCatalog.definitions;

executionEnvironmentSettings = { ...defaultExecutionEnvironment };

function taskStopped(task = taskSession.task) {
  return task?.stopped === true;
}

function taskBusyAction(taskId = taskSession.taskId) {
  if (!taskId) return taskActivities.action(null);
  const localBusyAction = taskActivities.action(taskId);
  if (localBusyAction) return localBusyAction;
  if (taskId === taskSession.taskId) return taskServerBusyAction();
  if (taskId === taskSession.modelId) {
    return taskServerBusyAction(taskSession.model);
  }
  return null;
}

function taskServerBusyAction(task = taskSession.task) {
  const kind = task?.active_job_kind || "";
  if (kind === "agent") return "agent";
  if (kind === "plan") return "agent";
  // REL-1/UX-1: the V2 driver turn (JOIN/feature/modeling/strategy/vintage
  // conversation confirm) now runs inside a task job of kind "driver" so this
  // busy state is visible after a refresh or from any entry point, not just the
  // tab that sent the confirm — and it claims the same 1s progress polling as
  // every other long-running kind below.
  if (kind === "driver") return "agent";
  if (kind === "join") return "join";
  if (kind === "validation_batch") return "validation_batch";
  if (kind === "pipeline" || kind === "notebook") return "notebook";
  if (kind === "metrics") return "metrics";
  if (kind === "report") return "report";
  if (taskStopped(task)) return null;
  return null;
}

function selectedTaskIsBusy() {
  return Boolean(taskBusyAction());
}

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

function usesPmmlScoringWorkflow(task = workbenchTask()) {
  return Number(task?.validation_workflow_version) === 2;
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

function currentTaskSignature(task) {
  if (!task) return "empty";
  return signatureFromParts([
    task.id || "",
    task.name || "",
    task.status || "",
    task.workflow_status || "",
    task.blind_oot?.viewer_role || "",
    task.failure_stage || "",
    task.active_job_kind || "",
    task.status_message || "",
    task.model_name || "",
    task.item_count || "",
    task.validation_workflow_version || 0,
    task.report_available ? 1 : 0,
    taskStopped(task) ? 1 : 0,
    // Plan-rail state can change after the task payload has already rendered.
    // Include the derived label/tone so a failed current plan invalidates a
    // stale optimistic “已完成/已提交” hero without waiting for task fields to
    // change independently.
    taskStatusLabel(task),
    taskStatusTone(task),
  ]);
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

function taskListSignature(tasks, totalTaskCount) {
  const list = Array.isArray(tasks) ? tasks : [];
  return signatureFromParts([
    list.map((task) => [
      task.id || "",
      task.name || "",
      task.model_name || "",
      task.item_count || "",
      task.task_type || "",
      task.status || "",
      // Driver task rows display the active plan's derived status while the
      // task record itself commonly remains `created`.  Include that derived
      // state so a recovered plan (failed -> running) invalidates the list's
      // render guard instead of leaving the old failure pill behind.
      taskStatusLabel(task),
      taskStatusTone(task),
      task.updated_at || "",
      task.active_job_kind || "",
      task.validator || "",
    ]),
    Number.isFinite(totalTaskCount) ? totalTaskCount : 0,
    taskSearchQuery || "",
    taskSortMode || "",
    taskGroupMode || "",
    taskSession.taskId || "",
  ]);
}

function metricPreviewSignature(taskId, metricValues, tableSections, emptyMessage = "") {
  return signatureFromParts([
    taskId || "",
    emptyMessage || "",
    metricValues || {},
    tableSections || [],
  ]);
}

function resetReproducibilityRenderSignatures() {
  renderSignatures.reproducibilityEvidence = "";
  renderSignatures.reproducibilityEmpty = "";
  renderSignatures.reproducibilityTaskId = "";
  renderSignatures.reproducibilityAnimatedTaskId = "";
}

function taskTypeDefinition(taskType = createTaskDialog.activeTaskType()) {
  return createTaskDialog.taskTypeDefinition(taskType);
}

function taskTypeLabel(taskOrType = taskSession.task) {
  const taskType = typeof taskOrType === "string" ? taskOrType : taskOrType?.task_type;
  return taskTypeDefinition(taskType).label;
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

async function openTaskTypeWelcome({ historyMode = "push", isCurrent = () => true, focusComposer = false } = {}) {
  let applied = false;
  try {
    await dataWorkspacePanel.requestNavigation(() => {
      if (!isCurrent()) return;
      const taskDialog = $("taskDialog");
      if (taskDialog?.open) closeTaskDialog();
      if (taskSession.taskId || taskSession.task) {
        deselectCurrentTask({ historyMode });
      } else {
        rememberSelectedTaskId(null, { historyMode });
        setActionStatus("");
        renderCurrentTask({ force: true });
        renderTaskList();
      }
      if (focusComposer) homeComposer.focusInput();
      applied = true;
    });
  } catch (error) {
    reportDataWorkspaceError(error);
  }
  return applied;
}

function closeTaskDialog() {
  createTaskDialog.closeTaskDialog();
}

function bindRunModeDeselectableCards() {
  createTaskDialog.bindRunModeDeselectableCards();
}

function openLLMSettingsDialog() {
  setLLMSettingsStatus("正在读取大模型配置...");
  openGovernanceSettingsCenter("llm");
}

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

let activeGovernanceNav = "execution-environment";

function governanceNavButton(navKey) {
  return document.querySelector(`[data-governance-nav="${navKey}"]`);
}

function activeGovernanceButton(navKey = activeGovernanceNav) {
  return governanceNavButton(navKey) || governanceNavButton("execution-environment");
}

function setGovernanceCopy(navKey, button) {
  const copy = governanceSettingsCopy[navKey] || governanceSettingsCopy["execution-environment"];
  $("governanceSettingsTitle").textContent = copy.title;
  $("governanceSettingsSubtitle").textContent = copy.subtitle;
  if (button?.dataset?.extensionView) {
    $("governanceExtensionTitle").textContent = copy.extensionTitle || copy.title;
    $("governanceExtensionDescription").textContent = copy.extensionDescription || copy.subtitle;
  }
}

// Single, context-aware refresh for the dialog title bar. Only panels that load
// remote data appear here; execution-environment keeps its own 扫描环境 action.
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
  const button = $("governanceRefreshButton");
  if (!button) return;
  const unavailable = !governanceRefreshActions[navKey];
  button.classList.toggle("is-unavailable", unavailable);
  button.disabled = unavailable;
  button.setAttribute("aria-hidden", unavailable ? "true" : "false");
}

function refreshActiveGovernancePanel() {
  const action = governanceRefreshActions[activeGovernanceNav];
  if (!action) return;
  const button = $("governanceRefreshButton");
  if (button) {
    button.classList.add("is-spinning");
    window.setTimeout(() => button.classList.remove("is-spinning"), 700);
  }
  action();
}

function setGovernanceSettingsPanel(navKey = "execution-environment", options = {}) {
  const button = activeGovernanceButton(navKey);
  const group = button?.closest("details.governance-nav-group");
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
  for (const section of document.querySelectorAll("[data-governance-panel-content]")) {
    section.classList.toggle("selected", section.dataset.governancePanelContent === panel);
  }
  const dialog = $("governanceSettingsDialog");
  dialog.dataset.governanceActive = normalizedNav;
  dialog.dataset.extensionView = button?.dataset?.extensionView || "";
  setGovernanceCopy(normalizedNav, button);
  if (panel === "extensions") {
    mountGovernanceExtensions();
    setGovernanceExtensionStatus("");
  }
}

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
      runAction(loadAgentMemoryItems, { actionId: "agentMemory", busyText: "正在读取 Agent 记忆...", taskScoped: false });
    }
  }
}

function openGovernanceSettingsCenter(navKey = "execution-environment", options = {}) {
  closeSidebarSettingsMenu();
  setGovernanceSettingsPanel(navKey, { reloadMemory: false });
  const dialog = $("governanceSettingsDialog");
  if (!dialog.open) {
    dialog.showModal();
  }
  refreshGovernancePanel(navKey, options);
}

function closeGovernanceSettingsDialog() {
  $("governanceSettingsDialog").close();
}

function closeSidebarSettingsMenu() {
  const settings = $("sidebarSettings");
  if (!settings) return;
  settings.open = false;
}

let sidebarSettingsOpenFrame = 0;

function scheduleGovernanceSettingsFromSidebar() {
  if (sidebarSettingsOpenFrame || $("governanceSettingsDialog")?.open) return;
  sidebarSettingsOpenFrame = window.requestAnimationFrame(() => {
    sidebarSettingsOpenFrame = 0;
    openGovernanceSettingsCenter("execution-environment");
  });
}

function handleGovernanceSettingsNavClick(event) {
  const viewTab = event.target.closest("[data-agent-memory-view]");
  if (viewTab) {
    setAgentMemoryViewMode(viewTab.dataset.agentMemoryView, { reload: true });
    return;
  }
  const jump = event.target.closest("[data-governance-jump]");
  const navKey = jump
    ? jump.dataset.governanceJump
    : event.target.closest("[data-governance-nav]")?.dataset.governanceNav;
  if (!navKey) return;
  setGovernanceSettingsPanel(navKey, { reloadMemory: false });
  refreshGovernancePanel(navKey);
}

function handleGovernanceSettingsSearch(event) {
  const query = String(event.target.value || "").trim().toLowerCase();
  let visibleCount = 0;
  for (const item of document.querySelectorAll("[data-governance-nav]")) {
    const hidden = Boolean(query && !item.textContent.toLowerCase().includes(query));
    item.classList.toggle("hidden", hidden);
    if (!hidden) visibleCount += 1;
  }
  for (const group of document.querySelectorAll(".governance-nav-group")) {
    const visibleItems = group.querySelectorAll("[data-governance-nav]:not(.hidden)");
    group.classList.toggle("hidden", visibleItems.length === 0);
    if (group.matches("details")) {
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

function setAgentMemoryViewMode(mode, { reload = true } = {}) {
  agentMemoryPanel.setViewMode(mode, { reload });
}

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

function applySidebarCollapsed(collapsed) {
  const shouldKeepPetOnLeftEdge = petIsPinnedToWorkspaceLeftEdge();
  sidebarCollapsed = Boolean(collapsed);
  const shell = $("appShell");
  // Keep expanded text laid out at the expanded width while the grid column slides away.
  const expandedWidth =
    parseInt(getComputedStyle(document.documentElement).getPropertyValue("--sidebar-width"), 10) || 314;
  document.documentElement.style.setProperty("--rail-content-width", `${expandedWidth}px`);
  if (document.body.classList.contains("anim-ready")) {
    document.body.classList.add("sidebar-sliding");
    clearTimeout(sidebarSlideTimer);
    sidebarSlideTimer = setTimeout(() => document.body.classList.remove("sidebar-sliding"), 340);
  }
  shell.classList.toggle("sidebar-collapsed", sidebarCollapsed);
  window.requestAnimationFrame(() => {
    if (shouldKeepPetOnLeftEdge) {
      pinPetToWorkspaceLeftEdge({ persist: true });
    } else {
      ensurePetWithinViewport({ persist: true });
    }
    if (document.body.classList.contains("anim-ready")) {
      window.setTimeout(() => {
        if (shouldKeepPetOnLeftEdge) {
          pinPetToWorkspaceLeftEdge({ persist: true });
        } else {
          ensurePetWithinViewport({ persist: true });
        }
      }, 340);
    }
  });
  const button = $("sidebarCollapseButton");
  button.setAttribute("aria-expanded", String(!sidebarCollapsed));
  button.setAttribute("aria-label", sidebarCollapsed ? "展开侧栏" : "收起侧栏");
  button.title = sidebarCollapsed ? "展开侧栏" : "收起侧栏";
  const brandTrigger = $("sidebarBrandTrigger");
  brandTrigger.classList.toggle("is-collapse-trigger", sidebarCollapsed);
  brandTrigger.tabIndex = sidebarCollapsed ? 0 : -1;
  if (sidebarCollapsed) {
    brandTrigger.setAttribute("role", "button");
    brandTrigger.setAttribute("aria-label", "展开侧栏");
    brandTrigger.title = "展开侧栏";
  } else {
    brandTrigger.removeAttribute("role");
    brandTrigger.removeAttribute("aria-label");
    brandTrigger.removeAttribute("title");
  }
}

function toggleSidebarCollapsed() {
  workbenchViewport.toggleSidebar();
}

function restoreSidebarCollapsed() {
  try {
    applySidebarCollapsed(localStorage.getItem("sidebarCollapsed") === "1");
  } catch (_) {
    applySidebarCollapsed(false);
  }
}

function expandSidebarFromBrand(event) {
  if (!sidebarCollapsed) return;
  event?.preventDefault();
  toggleSidebarCollapsed();
}

function handleSidebarBrandKeydown(event) {
  if (!sidebarCollapsed || !["Enter", " "].includes(event.key)) return;
  expandSidebarFromBrand(event);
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

function basePetMoodFromTask() {
  const status = taskSession.task?.status || "";
  if (taskStopped(taskSession.task)) return "idle";
  if (taskUsesPlanRail(taskSession.task) && !selectedTaskIsBusy()) {
    const openGate = latestOpenGateMessage();
    if (openGate) {
      return driverGateRedFlags(openGate).length ? "failed" : "review";
    }
  }
  if (selectedTaskIsBusy()) return "running";
  if (status === "succeeded") return "success";
  if (status === "failed") return "failed";
  if (status === "review_required") return "review";
  if (["running", "computing_metrics"].includes(status)) return "running";
  if (["scanned", "executed", "writing_artifacts"].includes(status)) return "complete";
  return "idle";
}

function clearPetReactionTimer() {
  if (!petReactionTimer) return;
  clearTimeout(petReactionTimer);
  petReactionTimer = null;
}

function petReactionKeyForMood(mood) {
  if (!petReactionMoods.has(mood)) return "";
  const task = taskSession.task;
  return [
    task?.id || "",
    task?.status || "",
    task?.updated_at || "",
    task?.status_message || "",
    mood,
  ].join("|");
}

function schedulePetReactionReset(key) {
  clearPetReactionTimer();
  petReactionTimer = setTimeout(() => {
    if (petReactionKey !== key) return;
    petReactionMood = null;
    renderPetState();
  }, PET_REACTION_DURATION_MS);
}

function petMoodFromTask() {
  const mood = basePetMoodFromTask();
  if (!petReactionMoods.has(mood)) {
    petReactionMood = null;
    petReactionKey = "";
    clearPetReactionTimer();
    return mood;
  }

  const key = petReactionKeyForMood(mood);
  if (petReactionKey !== key) {
    petReactionMood = mood;
    petReactionKey = key;
    schedulePetReactionReset(key);
  }
  return petReactionMood || "idle";
}

function normalizePetPreference(value) {
  return petCatalog.normalizePreference(value);
}

function persistPetPreference(value, explicitNone = false) {
  try {
    localStorage.setItem(petPreferenceStorageKey, value);
    if (value === petCatalog.noneId && explicitNone) {
      localStorage.setItem(explicitPetNoneStorageKey, "1");
    } else {
      localStorage.removeItem(explicitPetNoneStorageKey);
    }
  } catch (_) {
    // Pet preference is optional in restricted notebook browsers.
  }
}

function applyPetPreference(value, options = {}) {
  const { persist = true, explicit = false } = options;
  const normalized = normalizePetPreference(value);
  petPreference = normalized;
  if ($("settingsPetSelect")) $("settingsPetSelect").value = petPreference;
  if (persist) {
    persistPetPreference(petPreference, explicit);
  }
  // The Agent avatar wears the chosen pet's head (css/agent-face.css); no pet
  // keeps the MARVIS head.
  const root = document.documentElement;
  if (petPreference && petPreference !== petCatalog.noneId && petDefinitions[petPreference]) {
    root.dataset.agentPet = petPreference;
  } else {
    delete root.dataset.agentPet;
  }
  renderPetState();
  ensurePetWithinViewport({ persist });
}

function restorePetPreference() {
  try {
    const stored = localStorage.getItem(petPreferenceStorageKey);
    const explicitNone = localStorage.getItem(explicitPetNoneStorageKey) === "1";
    const normalized = petCatalog.resolveStoredPreference(stored, explicitNone);
    applyPetPreference(normalized, { persist: Boolean(stored) && normalized !== stored });
  } catch (_) {
    applyPetPreference(defaultPetPreference, { persist: false });
  }
}

function applyPetPosition(left, top) {
  const pet = $("petCompanion");
  if (!pet) return;
  const workspace = $("validationWorkspace")?.getBoundingClientRect();
  const offsetLeft = workspace ? left - workspace.left : left;
  pet.style.setProperty("--pet-offset-left", `${Math.round(offsetLeft)}px`);
  pet.style.left = "";
  pet.style.top = `${Math.round(top)}px`;
  pet.style.right = "auto";
  pet.style.bottom = "auto";
}

function savePetPosition(left, top) {
  try {
    const workspace = $("validationWorkspace")?.getBoundingClientRect();
    const payload = { left, top };
    if (workspace) payload.workspaceOffsetLeft = left - workspace.left;
    localStorage.setItem(petPositionStorageKey, JSON.stringify(payload));
  } catch (_) {
    // Drag position persistence is optional in restricted notebook browsers.
  }
}

function restorePetPosition() {
  try {
    const stored = JSON.parse(localStorage.getItem(petPositionStorageKey) || "{}");
    const workspace = $("validationWorkspace")?.getBoundingClientRect();
    const storedLeft =
      workspace && Number.isFinite(stored.workspaceOffsetLeft)
        ? workspace.left + stored.workspaceOffsetLeft
        : stored.left;
    if (Number.isFinite(storedLeft) && Number.isFinite(stored.top)) {
      const next = clampPetPosition(storedLeft, stored.top);
      applyPetPosition(next.left, next.top);
      if (
        next.left !== stored.left ||
        next.top !== stored.top ||
        !Number.isFinite(stored.workspaceOffsetLeft)
      ) {
        savePetPosition(next.left, next.top);
      }
    }
  } catch (_) {
    // Keep the default fixed bottom-left workspace position.
  }
}

function petCssPx(name, fallback) {
  const pet = $("petCompanion");
  const host = pet || $("appShell") || document.documentElement;
  const value = getComputedStyle(host).getPropertyValue(name);
  const parsed = parseFloat(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function petDragBounds() {
  const pet = $("petCompanion");
  const workspace = $("validationWorkspace")?.getBoundingClientRect();
  const padding = 14;
  const minWorkspaceOffset = petCssPx("--pet-min-workspace-offset", padding);
  const minLeft = Math.max(
    padding,
    workspace ? workspace.left + minWorkspaceOffset : minWorkspaceOffset,
  );
  const minTop = Math.max(padding, workspace ? workspace.top + padding : padding);
  const maxLeft = Math.max(minLeft, window.innerWidth - (pet?.offsetWidth || 104) - padding);
  const maxTop = Math.max(minTop, window.innerHeight - (pet?.offsetHeight || 116) - padding);
  return { minLeft, minTop, maxLeft, maxTop };
}

function petWorkspaceOffset() {
  const pet = $("petCompanion");
  const workspace = $("validationWorkspace")?.getBoundingClientRect();
  if (!pet || !workspace) return null;
  return pet.getBoundingClientRect().left - workspace.left;
}

// In a task the pet sits in its in-flow footer dock (css/app-shell.css). The
// docked rect is not a free position: it must not be dragged, clamped, pinned
// or saved over the welcome-screen placement.
function petIsDocked() {
  const pet = $("petCompanion");
  return Boolean(pet) && !pet.classList.contains("hidden") && getComputedStyle(pet).position === "static";
}

function petIsPinnedToWorkspaceLeftEdge() {
  const pet = $("petCompanion");
  if (!pet || pet.classList.contains("hidden")) return false;
  if (petIsDocked()) return false;
  const offset = petWorkspaceOffset();
  if (!Number.isFinite(offset)) return false;
  const minWorkspaceOffset = petCssPx("--pet-min-workspace-offset", 14);
  return Math.abs(offset - minWorkspaceOffset) <= 2;
}

function pinPetToWorkspaceLeftEdge(options = {}) {
  const { persist = false } = options;
  const pet = $("petCompanion");
  const workspace = $("validationWorkspace")?.getBoundingClientRect();
  if (!pet || !workspace || pet.classList.contains("hidden")) return;
  if (petIsDocked()) return;
  const minWorkspaceOffset = petCssPx("--pet-min-workspace-offset", 14);
  const rect = pet.getBoundingClientRect();
  const next = clampPetPosition(workspace.left + minWorkspaceOffset, rect.top);
  applyPetPosition(next.left, next.top);
  if (persist) savePetPosition(next.left, next.top);
}

function clampPetPosition(left, top) {
  const bounds = petDragBounds();
  return {
    left: clamp(left, bounds.minLeft, bounds.maxLeft),
    top: clamp(top, bounds.minTop, bounds.maxTop),
  };
}

function ensurePetWithinViewport(options = {}) {
  const { persist = false } = options;
  const pet = $("petCompanion");
  if (!pet || pet.classList.contains("hidden")) return;
  if (petIsDocked()) return;
  const rect = pet.getBoundingClientRect();
  const next = clampPetPosition(rect.left, rect.top);
  if (Math.round(next.left) === Math.round(rect.left) && Math.round(next.top) === Math.round(rect.top)) return;
  applyPetPosition(next.left, next.top);
  if (persist) savePetPosition(next.left, next.top);
}

function renderPetState() {
  const pet = $("petCompanion");
  const sticker = $("petSticker");
  if (!pet || !sticker) return;

  const definition = petPreference === petCatalog.noneId ? null : petDefinitions[petPreference];
  pet.classList.toggle("hidden", !definition);
  pet.dataset.petId = petPreference;
  if (!definition) {
    sticker.replaceChildren();
    delete sticker.dataset.petId;
    pet.dataset.petMood = "idle";
    pet.setAttribute("aria-label", "宠物未显示");
    return;
  }

  if (sticker.dataset.petId !== petPreference) {
    sticker.replaceChildren();
    if (definition.kind === "spritesheet") {
      const sprite = document.createElement("div");
      sprite.className = "pet-sprite";
      sprite.style.backgroundImage = `url("${definition.asset}")`;
      sprite.setAttribute("aria-hidden", "true");
      sticker.appendChild(sprite);
    } else {
      const image = document.createElement("img");
      image.className = "pet-image";
      image.src = definition.asset;
      image.alt = "";
      image.decoding = "async";
      image.draggable = false;
      sticker.appendChild(image);
    }
    sticker.dataset.petId = petPreference;
  }
  const mood = petMoodFromTask();
  pet.dataset.petMood = mood;
  pet.setAttribute("aria-label", `${definition.name}，${definition.label}，当前状态：${mood}`);
  ensurePetWithinViewport({ persist: false });
}

function startPetDrag(event) {
  const pet = $("petCompanion");
  if (!pet || pet.classList.contains("hidden")) return;
  if (petIsDocked()) return;
  if (event.button !== undefined && event.button !== 0) return;
  event.preventDefault();
  const rect = pet.getBoundingClientRect();
  petDragState = {
    offsetX: event.clientX - rect.left,
    offsetY: event.clientY - rect.top,
  };
  pet.classList.add("dragging");

  function onPointerMove(moveEvent) {
    if (!petDragState) return;
    const next = clampPetPosition(moveEvent.clientX - petDragState.offsetX, moveEvent.clientY - petDragState.offsetY);
    const current = pet.getBoundingClientRect();
    pet.dataset.petMood = next.left >= current.left ? "running-right" : "running-left";
    applyPetPosition(next.left, next.top);
  }

  function onPointerUp() {
    const current = pet.getBoundingClientRect();
    petDragState = null;
    pet.classList.remove("dragging");
    window.removeEventListener("pointermove", onPointerMove);
    window.removeEventListener("pointerup", onPointerUp);
    savePetPosition(current.left, current.top);
    renderPetState();
  }

  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", onPointerUp);
}

function renderSettingsState() {
  if ($("settingsSortSelect")) $("settingsSortSelect").value = taskSortMode;
  if ($("settingsGroupSelect")) $("settingsGroupSelect").value = taskGroupMode;
  if ($("settingsThemeSelect")) $("settingsThemeSelect").value = themeController.preference;
  if ($("settingsPetSelect")) $("settingsPetSelect").value = petPreference;
  renderExecutionEnvironmentSummary();
  renderLLMSettingsSummary();
}

function normalizeTaskSortMode(value) {
  return taskSortModes.has(value) ? value : "created_desc";
}

function normalizeTaskGroupMode(value) {
  return taskGroupModes.has(value) ? value : "attention";
}

function saveTaskListSettings() {
  try {
    localStorage.setItem("marvis_task_list_settings", JSON.stringify({
      sort: taskSortMode,
      group: taskGroupMode,
      groupVersion: 2,
    }));
  } catch (_) {
    // Sidebar list preferences are optional in restricted notebook browsers.
  }
}

function restoreTaskListSettings() {
  try {
    const stored = JSON.parse(localStorage.getItem("marvis_task_list_settings") || "{}");
    taskSortMode = normalizeTaskSortMode(stored.sort);
    // 2026-10-19: grouping by what needs you became the default (mockup
    // sidebar). A "none" saved before that was the old default, not a choice.
    taskGroupMode = stored.groupVersion === 2 || stored.group !== "none"
      ? normalizeTaskGroupMode(stored.group)
      : "attention";
  } catch (_) {
    taskSortMode = "created_desc";
    taskGroupMode = "attention";
  }
}

function handleSettingsMenuChange(event) {
  const target = event.target;
  if (target.id === "settingsSortSelect") {
    taskSortMode = normalizeTaskSortMode(target.value);
    saveTaskListSettings();
    renderTaskList();
    renderSettingsState();
    return;
  }
  if (target.id === "settingsGroupSelect") {
    taskGroupMode = normalizeTaskGroupMode(target.value);
    saveTaskListSettings();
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

function taskDisplayName(task) {
  if (!task) return "";
  if (isValidationBatchTask(task)) {
    const stored = String(task.model_name || "").trim();
    const generated = stored.match(/^\d{4}-\d{2}-\d{2} 模型验证批次(?: \(\d+个模型\))?( · [1-9]\d*)?$/);
    if (Number.isInteger(Number(task.item_count)) && Number(task.item_count) > 0) {
      return formatValidationBatchTaskName(task.created_at, task.item_count) + (generated?.[1] || "");
    }
    if (generated) return stored;
    return formatValidationBatchTaskName(task.created_at, task.item_count);
  }
  const name = String(task.model_name || "").trim();
  const version = displayModelVersion(task.model_version);
  return version ? `${name} · ${version}` : name;
}

// Tasks the modeling delivery creates carry the internal artifact id as their
// version (kept for traceability); the name shows what the task is instead.
function displayModelVersion(value) {
  const version = String(value || "").trim();
  if (/^artifact_[0-9a-f]{8,}-challenger-backtest$/i.test(version)) return "挑战者回测";
  if (/^artifact_[0-9a-f]{8,}$/i.test(version)) return "交付验证";
  return version;
}

function stampValidationBatchItemCount(itemCount) {
  const count = Number(itemCount);
  if (!selectedTaskIsValidationBatch() || !Number.isInteger(count) || count < 1) return;
  const nextName = taskDisplayName({ ...taskSession.task, item_count: count });
  const currentName = String(taskSession.task.model_name || "").trim();
  if (Number(taskSession.task?.item_count) === count && currentName === nextName) return;
  taskSession.refreshTask({ ...taskSession.task, item_count: count, model_name: nextName });
  taskCache = taskCache.map((task) => (
    task.id === taskSession.taskId ? { ...task, item_count: count, model_name: nextName } : task
  ));
  renderCurrentTask();
  renderTaskList();
}

function reportTitleForTask(task) {
  const displayName = taskDisplayName(task);
  return displayName ? `${displayName}模型验证文档` : "未选择任务";
}

function setCreateStatus(message, kind = "info") {
  createTaskDialog.setCreateStatus(message, kind);
}

function setExecutionEnvironmentStatus(message, kind = "info") {
  const status = $("executionEnvironmentStatus");
  if (Array.isArray(message)) {
    status.innerHTML = message.map((part) => `<span>${escapeHtml(part)}</span>`).join(" · ");
  } else {
    status.textContent = message;
  }
  status.className = `status ${kind}`;
}

function actionStatusPill(
  message,
  kind,
  task = typeof taskSession.task !== "undefined" ? taskSession.task : null,
) {
  const usesPlanWorkflow = Boolean(task && taskUsesPlanRail(task));
  return actionStatusPresentation(message, kind, {
    task,
    stopped: taskStopped(task),
    usesPlanWorkflow,
    workflowSnapshot: usesPlanWorkflow ? taskPlanWorkflowStatusSnapshot(task) : null,
    // The word comes from the same resolver as the sidebar row and the rail.
    status: task ? taskResolvedStatus(task) : null,
  });
}

function describeActionStatus(message, kind, detail) {
  if (!message) return "";
  // typeof guard: test harnesses slice this function without its helper.
  const compactDetail = typeof compactActionStatusDetail === "function"
    ? compactActionStatusDetail(detail)
    : String(detail || "").split(/\r?\n/, 1)[0].trim();
  if (compactDetail && compactDetail !== message) return `${message} · ${compactDetail}`;
  return message;
}

function compactActionStatusDetail(value, maxChars = 180) {
  const firstLine = String(value || "").split(/\r?\n/, 1)[0].trim();
  if (firstLine.length <= maxChars) return firstLine;
  return `${firstLine.slice(0, Math.max(0, maxChars - 1)).trimEnd()}…`;
}

function setActionErrorDetail(message = "", kind = "info", parts = null) {
  const detail = $("actionErrorDetail");
  if (!detail) return;
  if (parts) {
    // Each platform phrase keeps its own canonical text node so locale
    // changes can translate and restore it independently of the separator.
    detail.innerHTML = parts.map((part) => `<span>${escapeHtml(part)}</span>`).join(" · ");
  } else {
    detail.textContent = message || "";
  }
  detail.setAttribute("role", kind === "error" ? "alert" : "status");
  detail.setAttribute("aria-live", kind === "error" ? "assertive" : "polite");
  detail.className = `action-error-detail ${kind === "error" ? "error" : ""}`.trim();
}

function setActionStatus(message, kind = "info", detail = "") {
  const info = actionStatusPill(message, kind, taskSession.task);
  const nextSignature = signatureFromParts([
    taskSession.taskId || "",
    message || "",
    kind || "info",
    detail || "",
    info?.label || "",
    info?.tone || "",
  ]);
  if (renderSignatures.actionStatus === nextSignature) return;
  renderSignatures.actionStatus = nextSignature;

  const pill = $("actionStatus");
  if (pill) {
    pill.textContent = info ? info.label : "";
    pill.className = `task-pill ${info ? info.tone : ""}`.trim();
    if (pill.dataset) pill.dataset.status = info ? info.key : "";
    const hero = pill.closest(".task-hero");
    if (hero) hero.dataset.tone = info ? info.tone : "";
  }
  liveAgentFace = agentFaceForStatus(info);
  const statusFace = $("taskStatusFace");
  if (statusFace) {
    statusFace.hidden = !info;
    statusFace.dataset.face = liveAgentFace;
  }
  syncLiveAgentFaces($("resultScrollContent"), liveAgentFace);
  const compactDetail = typeof compactActionStatusDetail === "function"
    ? compactActionStatusDetail(detail)
    : String(detail || "").split(/\r?\n/, 1)[0].trim();
  const detailParts = [message, compactDetail !== message ? compactDetail : ""].filter(Boolean);
  setActionErrorDetail(describeActionStatus(message, kind, detail), kind, detailParts);
  requestAnimationFrame(syncTaskHeroGlassLayout);
}

function setActionStatusOverride(message, kind = "info", detail = "") {
  if (!taskSession.taskId) {
    setActionStatus(message, kind, detail);
    return;
  }
  actionStatusOverride = { taskId: taskSession.taskId, message, kind, detail };
  setActionStatus(message, kind, detail);
}

function clearActionStatusOverride(taskId = taskSession.taskId) {
  if (!actionStatusOverride) return;
  if (!taskId || actionStatusOverride.taskId === taskId) actionStatusOverride = null;
}

function taskFailureActionStatusMessage(task = taskSession.task) {
  if (!task || !["failed", "review_required"].includes(task.status)) return "";
  if (task.status === "review_required") return "验证已完成，需复核报告。";
  if (task.status_message) return task.status_message;
  return "验证失败。";
}

function taskStoppedActionStatusMessage(task = taskSession.task) {
  if (!taskStopped(task)) return "";
  return "已停止当前动作，请问有什么指示？";
}

function taskFailedDuringScan(task = taskSession.task) {
  return task?.status === "failed" && normalizedFailureStage(task.failure_stage) === "scan";
}

function taskFailureWasRestartReclaim(task = taskSession.task) {
  return task?.status === "failed" && task?.failure_reason_code === "server_restart_while_running";
}

function normalizedFailureStage(stage) {
  const value = String(stage || "");
  return ["scan", "notebook", "metrics", "report"].includes(value) ? value : null;
}

function failureStageRank(stage) {
  return {
    scan: 0,
    notebook: 1,
    metrics: 2,
    report: 3,
  }[stage] ?? Number.POSITIVE_INFINITY;
}

function earliestFailureStage(...stages) {
  const normalizedStages = stages
    .map((stage) => normalizedFailureStage(stage))
    .filter(Boolean);
  if (normalizedStages.length === 0) return null;
  return normalizedStages.reduce((earliest, stage) => (
    failureStageRank(stage) < failureStageRank(earliest) ? stage : earliest
  ));
}

function notebookStepStageFailure() {
  if (notebookStepsForRail().some((step) => notebookStepTone(step?.status) === "failed")) {
    return "notebook";
  }
  if (metricStepsForRail().some((step) => notebookStepTone(step?.status) === "failed")) {
    return "metrics";
  }
  return null;
}

function taskFailureStage(task = taskSession.task) {
  if (!task || task.status !== "failed") return null;
  const structuredStage = normalizedFailureStage(task.failure_stage);
  return earliestFailureStage(structuredStage, notebookStepStageFailure());
}

function taskFailedDuringMetrics(task = taskSession.task) {
  return taskFailureStage(task) === "metrics";
}

function taskFailedDuringReport(task = taskSession.task) {
  return taskFailureStage(task) === "report";
}

function taskFailedDuringNotebook(task = taskSession.task) {
  return taskFailureStage(task) === "notebook";
}

function taskFailureActionStatusTitle(task = taskSession.task) {
  if (!task || !["failed", "review_required"].includes(task.status)) return "";
  if (task.status === "review_required") return "验证已完成，需复核报告。";
  const stage = taskFailureStage(task);
  if (stage === "scan") return "材料识别失败。";
  if (stage === "metrics") return "模型效果&稳定性验证失败。";
  if (stage === "report") return "报告输出失败。";
  if (stage === "notebook") {
    return usesPmmlScoringWorkflow(task) ? "PMML打分测试失败。" : "模型可复现性验证失败。";
  }
  return "任务执行失败。";
}

function taskStoppedActionStatusTitle(task = taskSession.task) {
  if (!taskStopped(task)) return "";
  return "已停止当前动作。";
}

function setTaskFailureActionStatus(task = taskSession.task) {
  if (taskStopped(task)) {
    setActionStatus(
      taskStoppedActionStatusTitle(task),
      "stopped",
      taskStoppedActionStatusMessage(task),
    );
    return true;
  }
  const message = taskFailureActionStatusMessage(task);
  if (!message) return false;
  const kind = task.status === "review_required" ? "review" : "error";
  setActionStatus(taskFailureActionStatusTitle(task), kind, message);
  return true;
}

// Platform refusals that reach the user verbatim.
const ACTION_ERROR_TEXT = [
  [/validation input contract requires confirmation/i, "请先确认上面的验证字段，再运行。"],
  [/task already has an active stage/i, "这个任务正在执行另一步，请等它结束。"],
];

function humanizeActionError(error) {
  if (errorCode(error)) return describeError(error, { localize: false });
  const text = String(error?.message || error || "");
  const match = ACTION_ERROR_TEXT.find(([pattern]) => pattern.test(text));
  return match ? match[1] : text;
}

function actionFailureStatusTitle(actionId) {
  switch (actionId) {
    case "agent":
      return "Agent 执行失败。";
    case "join":
      return "数据拼接失败。";
    case "scan":
      return "材料识别失败。";
    case "notebook":
      return usesPmmlScoringWorkflow() ? "PMML打分测试失败。" : "模型可复现性验证失败。";
    case "metrics":
      return "指标概览失败。";
    case "report":
      return "报告输出失败。";
    case "delete":
      return "任务删除失败。";
    default:
      return "操作失败。";
  }
}

function actionCancelledStatusTitle(actionId) {
  switch (actionId) {
    case "scan":
      return "材料扫描已停止。";
    case "notebook":
    case "cancelNotebook":
      return usesPmmlScoringWorkflow() ? "PMML打分测试已停止，可重新运行。" : "Notebook 已停止，可重新运行。";
    case "metrics":
    case "cancelMetrics":
      return "指标生成已停止，可重新生成。";
    case "report":
    case "cancelReport":
      return "报告生成已停止，可重新生成。";
    default:
      return "操作已停止。";
  }
}

function taskActionStatusSnapshot(task = taskSession.task) {
  if (!task) return { message: "", kind: "info", detail: "" };
  if (taskStopped(task)) {
    return { message: "已停止当前动作。", kind: "stopped", detail: "当前步骤已停止，可按需重新发起。" };
  }
  if (task.active_job_kind === "join") {
    return { message: "数据拼接进行中。", kind: "busy", detail: "当前步骤：执行数据拼接。" };
  }
  if (task.active_job_kind === "plan") {
    return { message: "计划执行进行中。", kind: "busy", detail: "当前步骤：执行已确认计划。" };
  }
  if (task.active_job_kind === "validation_batch") {
    // Batch 4: kind "info" (not "busy") so the pill resolves through the batch's
    // worst-first aggregation like the sidebar; an all-pending running batch
    // still reads 执行中 there.
    return {
      message: "批次模型验证进行中。",
      kind: "info",
      detail: "平台正在按顺序处理批次中的模型。",
    };
  }
  // REL-1/UX-1: V2 driver-turn task (data_join/feature_analysis/modeling/
  // strategy/vintage) job — these task types don't carry the V1.1 validation
  // task.status values the switch below keys on, so without this the busy pill
  // would go blank for the whole turn instead of showing "正在执行下一步…".
  if (task.active_job_kind === "driver") {
    return { message: "正在执行下一步…", kind: "busy", detail: "当前步骤：执行工作流任务。" };
  }
  const usesPlanWorkflow = typeof taskUsesPlanRail === "function" && taskUsesPlanRail(task);
  const workflowSnapshot = taskPlanWorkflowStatusSnapshot(task);
  if (workflowSnapshot) return workflowSnapshot;
  // Driver/portfolio task.status reuses the shared task record and can look
  // terminal after a setup/contract sub-stage. Until an authoritative plan or
  // workflow_status says `done`, never feed that value into the validation-only
  // switch below (which would claim the whole task/report is complete).
  if (usesPlanWorkflow) {
    return {
      message: "等待下一步确认。",
      kind: "info",
      detail: "请在中间信息流完成当前工作流输入或确认。",
    };
  }
  switch (task.status) {
    case "created":
      return { message: "任务已创建。", kind: "info", detail: "当前步骤：等待材料识别。" };
    case "scanned":
    case "configured":
      return {
        message: "材料识别完成。",
        kind: "success",
        detail: usesPmmlScoringWorkflow(task)
          ? "已完成：材料识别；下一步：PMML打分测试。"
          : "已完成：材料识别；下一步：模型可复现性验证。",
      };
    case "running":
      return {
        message: usesPmmlScoringWorkflow(task) ? "PMML打分测试进行中。" : "模型可复现性验证进行中。",
        kind: "busy",
        detail: usesPmmlScoringWorkflow(task) ? "当前步骤：PMML解析与全量评分。" : "当前步骤：执行 Notebook 与分数一致性验证。",
      };
    case "executed":
      return {
        message: usesPmmlScoringWorkflow(task) ? "PMML打分测试完成。" : "模型可复现性验证完成。",
        kind: "success",
        detail: usesPmmlScoringWorkflow(task)
          ? "已完成：PMML打分测试；下一步：模型效果、稳定性与压力测试。"
          : "已完成：模型可复现性验证；下一步：模型效果与稳定性验证。",
      };
    case "computing_metrics":
      return {
        message: "指标概览进行中。",
        kind: "busy",
        detail: "当前步骤：模型效果、稳定性与压力测试。",
      };
    case "writing_artifacts":
      // writing_artifacts is dual-meaning: backend flips here the moment
      // metrics finishes (idle, awaiting "生成 Word") and stays here while
      // the report job actually runs. Only the second case is in-progress.
      if (task.active_job_kind === "report") {
        return {
          message: "报告输出进行中。",
          kind: "busy",
          detail: "当前步骤：生成最终结论、Word报告与Excel分析。",
        };
      }
      return {
        message: "模型效果&稳定性验证完成。",
        kind: "success",
        detail: "已完成：模型效果、稳定性与压力测试；下一步：报告输出。",
      };
    case "succeeded":
      return {
        message: "验证完成。",
        kind: "success",
        detail: usesPmmlScoringWorkflow(task)
          ? "已完成：材料识别、PMML打分、模型验证与报告输出。"
          : "已完成：材料识别、可复现性验证、模型验证与报告输出。",
      };
    case "review_required":
      return {
        message: "验证完成，需人工复核。",
        kind: "review",
        detail: "已完成：全部验证与报告输出；当前：等待人工复核。",
      };
    default:
      // An unrecognised status still resolves to 状态未知 in the pill, as it
      // does in the sidebar and rail.
      return { message: task.status ? "状态未知。" : "", kind: "info", detail: task.status_message || "" };
  }
}

function taskPlanWorkflowStatusSnapshot(task) {
  if (
    typeof taskUsesPlanRail === "function"
    && typeof planRailController !== "undefined"
    && taskUsesPlanRail(task)
  ) {
    const planSnapshot = planRailController.statusSnapshot(task?.id);
    if (planSnapshot) return planSnapshot;
  }
  return workflowStatusSnapshot(task?.workflow_status);
}

// D16 (2026-10-14 redesign, batch 4): the sidebar row, the title pill and the
// collapsed rail resolve a record through js/task-status.js. This gathers the
// structured inputs; typeof guards keep the isolated harnesses that slice
// these helpers working.
function taskStatusContext(task) {
  const usesPlanWorkflow = typeof taskUsesPlanRail === "function" && taskUsesPlanRail(task);
  const selected = Boolean(task?.id) && task.id === taskSession.taskId;
  const batchPayload = (id) => (
    id && typeof validationBatchPanelController !== "undefined"
      ? validationBatchPanelController.batchPayload?.(id) || null
      : null
  );
  // A batch parent aggregates its items (worst first): from the loaded batch
  // payload when it is the selected batch, otherwise from the task list's
  // batch_summary, so a row's dot does not change when it is clicked. The
  // projected child reads its own item, so the rail matches that model's chip.
  const batch = batchPayload(task?.id)
    || (task?.task_type === "validation_batch" && task.batch_summary ? task.batch_summary : null);
  const parentBatch = !batch && task?.id && task.id === taskSession.modelId
    ? batchPayload(taskSession.taskId)
    : null;
  return {
    usesPlanWorkflow,
    planStatus: taskPlanWorkflowStatusSnapshot(task),
    busy: Boolean(task?.id && typeof taskBusyAction === "function" && taskBusyAction(task.id)),
    openGate: Boolean(
      usesPlanWorkflow && selected && typeof latestOpenGateMessage === "function" && latestOpenGateMessage(),
    ),
    batch,
    batchItem: parentBatch?.items?.find((item) => item.childTaskId === task.id) || null,
    batchStatus: parentBatch?.status || "",
  };
}

function taskResolvedStatus(task) {
  return resolveTaskStatus(task, taskStatusContext(task));
}

function taskStatusLabel(task) {
  return taskResolvedStatus(task).label;
}

function taskStatusTone(task) {
  return taskResolvedStatus(task).tone;
}

function taskStatusDot(task) {
  return taskResolvedStatus(task).dot;
}

function notebookReproducibilityComplete(task = taskSession.task) {
  return (
    notebookReproducibilityCompleteStatuses.has(task?.status || "") ||
    taskFailedDuringMetrics(task) ||
    taskFailedDuringReport(task) ||
    (taskFailureWasRestartReclaim(task) && workflowStageCompleteFromEvidence("notebook"))
  );
}

function shouldShowReproducibilitySection() {
  return Boolean(workbenchTaskId() && notebookReproducibilityComplete(workbenchTask()));
}

function renderReproducibilitySectionVisibility() {
  // Driver tasks (data_join / feature / modeling) have no validation notebook
  // section — they run through the conversation + plan rail.
  if (taskUsesPlanRail(taskSession.task)) {
    $("notebookSection")?.classList.add("hidden");
    return;
  }
  syncScoringSectionCopy(workbenchTask());
  $("notebookSection")?.classList.toggle("hidden", !shouldShowReproducibilitySection());
}

function metricOverviewComplete(task = taskSession.task) {
  return (
    metricOverviewCompleteStatuses.has(task?.status || "") ||
    taskFailedDuringReport(task) ||
    (taskFailureWasRestartReclaim(task) && workflowStageCompleteFromEvidence("metrics"))
  );
}

function shouldShowMetricSection() {
  return Boolean(workbenchTaskId() && metricOverviewComplete(workbenchTask()));
}

function renderMetricSectionVisibility() {
  // Driver tasks render metrics inline in the conversation, not in the validation
  // metric section.
  if (taskUsesPlanRail(taskSession.task)) {
    $("metricSection")?.classList.add("hidden");
    return;
  }
  $("metricSection")?.classList.toggle("hidden", !shouldShowMetricSection());
}

function workflowIndex(status, task = taskSession.task) {
  if (!taskSession.taskId && !task?.id) return -1;
  if (taskFailedDuringScan(task)) return 0;
  if (taskFailedDuringMetrics(task)) return 2;
  if (taskFailedDuringReport(task)) return 3;
  if (status === "succeeded" || status === "review_required") return 3;
  if (status === "writing_artifacts") return 3;
  if (status === "computing_metrics" || status === "executed") return 2;
  if (status === "running" || status === "failed" || status === "scanned" || status === "configured") return 1;
  return 0;
}

function taskFailureStepId(task = taskSession.task) {
  return taskFailureStage(task);
}

function taskRunningStepId(status = taskSession.task?.status, taskId = taskSession.taskId) {
  const selectedBusyAction = taskBusyAction(taskId);
  if (selectedBusyAction === "scan") return "scan";
  if (selectedBusyAction === "notebook" || selectedBusyAction === "cancelNotebook") return "notebook";
  if (selectedBusyAction === "metrics" || selectedBusyAction === "cancelMetrics") return "metrics";
  if (selectedBusyAction === "report" || selectedBusyAction === "cancelReport") return "report";
  if (status === "running") return "notebook";
  if (status === "computing_metrics") return "metrics";
  return null;
}

function recommendedAction() {
  if (!taskSession.taskId || selectedTaskIsBusy()) return null;
  const status = taskSession.task?.status;
  if (status === "created" || taskFailedDuringScan(taskSession.task)) return "scan";
  if (taskFailedDuringMetrics(taskSession.task)) return "metrics";
  if (taskFailedDuringReport(taskSession.task)) return "report";
  if (taskFailedDuringNotebook(taskSession.task)) return "notebook";
  if (status === "scanned" || status === "configured") {
    return "notebook";
  }
  if (status === "executed") return "metrics";
  if (status === "writing_artifacts") return "report";
  return null;
}

function canRunStepAction(actionId) {
  if (!taskSession.taskId) return false;
  const status = taskSession.task?.status;
  if (actionId === "notebook" && status === "running") return true;
  switch (actionId) {
    case "scan":
      return ["created", "scanned", "failed", "executed", "writing_artifacts", "succeeded", "review_required"].includes(status);
    case "notebook":
      if (taskFailedDuringScan(taskSession.task)) return false;
      return ["scanned", "configured", "executed", "writing_artifacts", "succeeded", "review_required"].includes(status) || taskFailedDuringNotebook(taskSession.task);
    case "metrics":
      return status === "executed" || taskFailedDuringMetrics(taskSession.task);
    case "report":
      return ["writing_artifacts", "review_required"].includes(status) || taskFailedDuringReport(taskSession.task);
    default:
      return false;
  }
}

function renderBusyActivity(lease, active) {
  if (active && (!lease.taskId || isWorkbenchTaskId(lease.taskId))) {
    setActionStatus("正在执行下一步…", "busy");
  }
  renderWorkflowStepper();
  historicalReplayController.render();
  riskContextPanel.render();
  institutionAdapterPanel.render();
  operationsExtensionsPanel.render();
  collectionWorkspaceController.render();
  renderPetState();
  updateAgentSendDisabled();
  // A gate widget is drawn read-only while a driver turn holds the task; the
  // widget controllers render the reply before releasing it, so the release
  // itself must redraw the conversation (eval S6: the re-diagnosed join key
  // picker stayed read-only until a page reload). The render is signature-
  // guarded and only rebuilds when a gate's actionable state flips.
  if (!active && typeof renderAgentConversation === "function") renderAgentConversation();
}

function claimBusy(actionId, message = "", taskId = taskSession.taskId, operation = actionId) {
  const lease = taskActivities.claim(taskId, actionId, operation);
  if (!lease) return null;
  if (!taskId || isWorkbenchTaskId(taskId)) {
    setActionStatus(message || "正在处理...", "busy");
  }
  renderBusyActivity(lease, false);
  return lease;
}

function releaseBusy(lease) {
  if (taskActivities.release(lease)) renderBusyActivity(lease, false);
}

function setAgentMemoryStatus(message = "", kind = "") {
  agentMemoryPanel.setStatus(message, kind);
}

function setGovernanceExtensionStatus(message = "", kind = "") {
  const status = $("governanceExtensionStatus");
  if (!status) return;
  status.textContent = message;
  status.className = ["status", kind].filter(Boolean).join(" ");
}

function governanceExtensionActions() {
  const showExtensionError = (message) => {
    setGovernanceExtensionStatus(message || "操作失败", "error");
  };
  return {
    pluginActions: {
      showError: showExtensionError,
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

function runGovernanceExtensionAction(action) {
  action().catch((error) => {
    setGovernanceExtensionStatus(error?.message || "扩展设置操作失败", "error");
  });
}

async function loadAgentMemoryItems() {
  return agentMemoryPanel.loadItems();
}

function handleAgentMemoryListClick(event) {
  agentMemoryPanel.handleListClick(event);
}

function handleAgentMemoryInlineInspect(event) {
  agentMemoryPanel.handleInlineInspect(event);
}

function setDraftToolsStatus(message = "", kind = "") {
  draftToolsPanel.setStatus(message, kind);
}

async function loadDraftTools({ preserveSelection = false } = {}) {
  return draftToolsPanel.load({ preserveSelection });
}

async function runDraftTool() {
  return draftToolsPanel.run();
}

async function promoteDraftTool() {
  return draftToolsPanel.promote();
}

async function rejectDraftTool() {
  return draftToolsPanel.reject();
}

function handleDraftToolsListClick(event) {
  draftToolsPanel.handleListClick(event);
}

function handleDraftToolsListKeydown(event) {
  draftToolsPanel.handleListKeydown(event);
}

function requireTaskId(taskId, actionName = "当前操作") {
  const normalizedTaskId = String(taskId || "").trim();
  if (!normalizedTaskId) {
    throw new Error(`${actionName}缺少任务 ID，请刷新任务列表后重试。`);
  }
  return normalizedTaskId;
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
    await workerIsolationPanel.refresh();
    await notebookTrustController.refresh(workbenchTask(), { force: true });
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

function setLLMSettingsStatus(message, kind = "info") {
  const status = $("llmSettingsStatus");
  if (!status) return;
  status.textContent = message;
  status.className = `status ${kind}`.trim();
}

function setLLMEngineEditStatus(message, kind = "info") {
  const status = $("llmEngineEditStatus");
  if (!status) return;
  status.textContent = message;
  status.className = `status ${kind}`.trim();
}

// GAP-8: LLM configuration preflight -- lets the user confirm base_url/model
// name/api_key actually connect before saving, instead of only discovering a
// typo once the agent silently degrades mid-conversation.
function setLLMEngineTestResult(message, kind = "info") {
  const status = $("llmEngineTestResult");
  if (!status) return;
  status.textContent = message;
  status.className = `status ${kind}`.trim();
}

async function testLLMEngineConnection() {
  const editing = llmEditingIndex !== null ? (llmSettings.models[llmEditingIndex] || {}) : null;
  const apiKey = $("llmEngineApiKey").value.trim();
  const payload = {
    api_base_url: $("llmEngineBaseUrl").value.trim(),
    model_name: $("llmEngineModelName").value.trim(),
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
    setLLMEngineTestResult(error.message || "连接测试失败。", "error");
  }
}

function normalizeLLMSettings(payload = {}) {
  return {
    default_model_id: payload.default_model_id || "",
    models: Array.isArray(payload.models) ? payload.models : [],
    enabled_models: Array.isArray(payload.enabled_models) ? payload.enabled_models : [],
  };
}

function normalizeAgentEffort(value) {
  return ["low", "medium", "high"].includes(value) ? value : "high";
}

function normalizeAgentAcceptanceMode(value) {
  return value === "auto_accept" ? "auto_accept" : "normal";
}

function restoreAgentComposerPreferences() {
  try {
    const stored = JSON.parse(localStorage.getItem(agentComposerPreferenceStorageKey) || "{}");
    return {
      model_id: typeof stored.model_id === "string" ? stored.model_id : "",
      effort: normalizeAgentEffort(stored.effort),
      acceptance_mode: normalizeAgentAcceptanceMode(stored.acceptance_mode),
    };
  } catch (_) {
    return { model_id: "", effort: "high", acceptance_mode: "normal" };
  }
}

function saveAgentComposerPreferences() {
  const preferences = {
    model_id: agentSelectedModelId || "",
    effort: normalizeAgentEffort(agentSelectedEffort),
    acceptance_mode: normalizeAgentAcceptanceMode(agentAcceptanceMode),
  };
  // The in-memory copy is the seed for new tasks and for tasks without their
  // own override; keep it in step with what was just chosen (home chips write
  // here while no task is selected).
  Object.assign(agentComposerPreferences, preferences);
  try {
    localStorage.setItem(agentComposerPreferenceStorageKey, JSON.stringify(preferences));
  } catch (_) {
    // Restricted browsers keep the in-memory preference for this session.
  }
}

function loadAgentTaskComposerOverrides() {
  try {
    const stored = JSON.parse(localStorage.getItem(agentTaskComposerStorageKey) || "{}");
    if (stored && typeof stored === "object" && !Array.isArray(stored)) return stored;
  } catch (_) {
    /* fall through */
  }
  return {};
}

let agentTaskComposerOverrides = loadAgentTaskComposerOverrides();

function persistAgentTaskComposerOverrides() {
  try {
    localStorage.setItem(
      agentTaskComposerStorageKey,
      JSON.stringify(agentTaskComposerOverrides),
    );
  } catch (_) {
    /* swallow quota errors */
  }
}

function getAgentTaskComposerOverride(taskId) {
  if (!taskId) return null;
  const entry = agentTaskComposerOverrides[taskId];
  if (!entry || typeof entry !== "object") return null;
  const result = {};
  if (typeof entry.model_id === "string") result.model_id = entry.model_id;
  if (entry.effort) result.effort = normalizeAgentEffort(entry.effort);
  if (entry.acceptance_mode) {
    result.acceptance_mode = normalizeAgentAcceptanceMode(entry.acceptance_mode);
  }
  return result;
}

function updateAgentTaskComposerOverride(taskId, patch) {
  if (!taskId || !patch) return;
  // Re-read from localStorage so a sibling tab's overrides for OTHER tasks
  // are not silently clobbered. We still own the entry for `taskId`.
  const latest = loadAgentTaskComposerOverrides();
  const current = latest[taskId] || {};
  agentTaskComposerOverrides = { ...latest, [taskId]: { ...current, ...patch } };
  persistAgentTaskComposerOverrides();
}

function applyAgentTaskComposerPreferences(taskId) {
  // Called whenever a task becomes the selected one. Falls back to the
  // global seed preferences when no override exists so the composer always
  // shows a coherent state.
  const fallback = {
    model_id: agentComposerPreferences.model_id || "",
    effort: normalizeAgentEffort(agentComposerPreferences.effort),
    acceptance_mode: normalizeAgentAcceptanceMode(agentComposerPreferences.acceptance_mode),
  };
  const override = getAgentTaskComposerOverride(taskId) || {};
  agentSelectedModelId = override.model_id !== undefined
    ? override.model_id
    : fallback.model_id;
  agentSelectedEffort = override.effort !== undefined
    ? override.effort
    : fallback.effort;
  agentAcceptanceMode = override.acceptance_mode !== undefined
    ? override.acceptance_mode
    : fallback.acceptance_mode;
  const task = taskSession.taskId === taskId && taskSession.task
    ? taskSession.task
    : findTaskInCache(taskId);
  if (override.acceptance_mode === undefined && usesAgentValidationWorkbench(task)) {
    agentAcceptanceMode = "auto_accept";
  }
}

function resetAgentComposerToGlobalDefaults() {
  agentSelectedModelId = agentComposerPreferences.model_id || "";
  agentSelectedEffort = normalizeAgentEffort(agentComposerPreferences.effort);
  agentAcceptanceMode = normalizeAgentAcceptanceMode(agentComposerPreferences.acceptance_mode);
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

function llmModelDisplayName(model = {}) {
  return model.display_name || model.model_name || model.model_id || "未命名模型";
}

function renderLLMModelProfiles() {
  const list = $("llmModelProfiles");
  if (!list) return;
  const models = llmSettings.models || [];
  const addButton = $("addLLMModelButton");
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
    if (!silent) setLLMSettingsStatus(error.message || "大模型配置读取失败。", "error");
  }
}

// Persists the current in-memory engine list. Throws on failure so callers can
// roll back; status reporting is left to the caller's dialog.
async function saveLLMSettings() {
  const blockedTaskId = currentEmptyConversationAction() === "configure" ? workbenchTaskId() : "";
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
  if (blockedTaskId && blockedTaskId === workbenchTaskId() && llmSettings.enabled_models.length) {
    if (usesAgentValidationWorkbench(taskSession.task)) maybeResumeAgentValidationBatch();
    else if (workbenchTask()?.task_type === "validation" && currentEmptyConversationAction() === "instruction") startEmptyValidation();
  }
}

function setMemoryPolicyStatus(message, kind = "info") {
  const status = $("memoryPolicyStatus");
  if (!status) return;
  status.textContent = message || "";
  status.className = `status ${kind}`;
}

function applyMemoryPolicy(settings = {}) {
  for (const input of document.querySelectorAll(".memory-policy-switch")) {
    const key = input.dataset.memoryPolicy;
    if (key && key in settings) input.checked = Boolean(settings[key]);
  }
}

function collectMemoryPolicy() {
  const out = {};
  for (const input of document.querySelectorAll(".memory-policy-switch")) {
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
    if (!silent) setMemoryPolicyStatus(error.message || "记忆策略读取失败。", "error");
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
    setMemoryPolicyStatus(error.message || "记忆策略保存失败。", "error");
    loadMemoryPolicySettings({ silent: true });
  }
}

function handleMemoryPolicyChange(event) {
  if (event.target.closest(".memory-policy-switch")) saveMemoryPolicySettings();
}

function addLLMModelProfile() {
  openLLMEngineEdit(null);
}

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
    setLLMSettingsStatus(error.message || "删除失败。", "error");
  }
}

function openLLMEngineEdit(index) {
  llmEditingIndex = index;
  const model = index === null ? {} : (llmSettings.models[index] || {});
  $("llmEngineEditTitle").textContent = index === null ? "添加模型" : "编辑模型";
  $("llmEngineDisplayName").value = model.display_name || "";
  $("llmEngineModelName").value = model.model_name || "";
  $("llmEngineBaseUrl").value = model.api_base_url || "";
  $("llmEngineEnableThinking").checked = Boolean(model.enable_thinking);
  const keyInput = $("llmEngineApiKey");
  keyInput.value = "";
  keyInput.placeholder = model.has_api_key ? "留空保持不变" : "sk-...";
  setLLMEngineEditStatus("");
  setLLMEngineTestResult("");
  $("llmEngineEditDialog").showModal();
  $("llmEngineDisplayName").focus();
}

function closeLLMEngineEdit() {
  $("llmEngineEditDialog").close();
  llmEditingIndex = null;
}

async function saveLLMEngineEdit() {
  const displayName = $("llmEngineDisplayName").value.trim();
  const modelName = $("llmEngineModelName").value.trim();
  const baseUrl = $("llmEngineBaseUrl").value.trim();
  const apiKey = $("llmEngineApiKey").value.trim();
  const editing = llmEditingIndex !== null ? (llmSettings.models[llmEditingIndex] || {}) : null;
  if (!modelName) return setLLMEngineEditStatus("请填写模型名称。", "error");
  if (!baseUrl) return setLLMEngineEditStatus("请填写 API 地址。", "error");
  if (!apiKey && !(editing && editing.has_api_key)) {
    return setLLMEngineEditStatus("请填写 API 密钥。", "error");
  }

  const model = editing
    ? { ...editing }
    : { model_id: "", provider: "OpenAI Compatible", timeout_seconds: 60, enabled: true, has_api_key: false };
  model.display_name = displayName;
  model.model_name = modelName;
  model.api_base_url = baseUrl;
  model.enable_thinking = $("llmEngineEnableThinking").checked;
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
    setLLMEngineEditStatus(error.message || "保存失败。", "error");
  }
}

function rememberSelectedTaskId(taskId, { historyMode = "replace", itemId: requestedItemId } = {}) {
  rememberStoredSelectedTaskId(selectedTaskStorageKey, taskId);
  if (!taskId) {
    taskHistory.sync({ taskId: "", itemId: "" }, { mode: historyMode });
    return;
  }
  const currentLink = parseTaskDeepLink(window.location.search);
  const itemId = requestedItemId !== undefined ? requestedItemId : (
    (taskId === taskSession.taskId && taskSession.modelId)
    || (currentLink.taskId === taskId ? currentLink.itemId : "")
    || (taskId === initialTaskDeepLink.taskId ? initialTaskDeepLink.itemId : "")
    || ""
  );
  taskHistory.sync({ taskId, itemId }, { mode: historyMode });
}

function storedSelectedTaskId() {
  return readStoredSelectedTaskId(selectedTaskStorageKey);
}

function loadResultScrollPositions() {
  loadStoredResultScrollPositions(resultScrollPositionsStorageKey, resultScrollPositionsByTask);
}

function persistResultScrollPositions() {
  persistStoredResultScrollPositions(resultScrollPositionsStorageKey, resultScrollPositionsByTask);
}

function scheduleResultScrollPositionsPersist() {
  if (resultScrollPersistFrame !== null) return;
  resultScrollPersistFrame = window.requestAnimationFrame(() => {
    resultScrollPersistFrame = null;
    persistResultScrollPositions();
  });
}

function restoreSelectedTaskPlaceholder() {
  if (taskSession.taskId) return;
  const storedTaskId = storedSelectedTaskId();
  if (!storedTaskId) return;
  setSelectedTask(null, storedTaskId);
}

function syncSelectedTaskFromCache() {
  if (!taskSession.taskId) {
    const storedTaskId = storedSelectedTaskId();
    if (storedTaskId) {
      const restored = taskCache.find((task) => task.id === storedTaskId);
      if (restored) {
        setSelectedTask(restored);
        applyAgentTaskComposerPreferences(restored.id);
        prepareResultScrollRestoreForTask(restored.id);
        return;
      }
      rememberSelectedTaskId(null);
    }
    taskSession.selectTask(null);
    return;
  }
  const current = taskCache.find((task) => task.id === taskSession.taskId);
  if (current) {
    const wasPlaceholder = !taskSession.task;
    taskSession.refreshTask(current);
    rememberSelectedTaskId(current.id);
    if (wasPlaceholder) {
      applyAgentTaskComposerPreferences(current.id);
      prepareResultScrollRestoreForTask(current.id);
    }
    return;
  }
  setSelectedTask(null);
  rememberSelectedTaskId(null);
}

function findTaskInCache(taskId) {
  return taskCache.find((task) => task.id === taskId) || null;
}

function ensureActiveTaskProgressPolling(task = taskSession.task) {
  if (usesAgentValidationWorkbench(task)) {
    const childId = taskSession.modelId;
    const child = taskSession.model;
    if (!childId || !taskServerBusyAction(child)) return;
    if (progressPolls.has(childId)) return;
    pollValidationProgress(terminalTaskStatuses, childId, { background: true }).catch(() => null);
    return;
  }
  if (isValidationBatchTask(task)) return;
  const taskId = task?.id || taskSession.taskId;
  if (!taskId || !taskServerBusyAction(task)) return;
  if (progressPolls.has(taskId)) return;
  pollValidationProgress(terminalTaskStatuses, taskId, { background: true }).catch(() => null);
}

function runModeLabel(mode) {
  return mode === "agent" ? "Agent 模式" : "手动模式";
}

function blindCustodyOnlyTask(task = taskSession.task) {
  return Boolean(task?.blind_oot && task.blind_oot.viewer_role !== "develop");
}

function selectedTaskIsAgentMode(task = taskSession.task) {
  return !blindCustodyOnlyTask(task) && task?.run_mode === "agent";
}

function selectedTaskIsValidationBatch(task = taskSession.task) {
  return isValidationBatchTask(task);
}

function setSelectedTask(task, taskId = task?.id || null) {
  taskSession.selectTask(task, taskId);
}

function workbenchTask() {
  if (usesAgentValidationWorkbench(taskSession.task) && taskSession.model) {
    return taskSession.model;
  }
  return taskSession.task;
}

function workbenchTaskId() {
  if (usesAgentValidationWorkbench(taskSession.task) && taskSession.modelId) {
    return taskSession.modelId;
  }
  return taskSession.taskId;
}

function isWorkbenchTaskId(taskId) {
  const id = String(taskId || "");
  return Boolean(id) && (id === taskSession.taskId || id === taskSession.modelId);
}

function isCurrentProjectedChildLoad(loadVersion, childChanged) {
  return !childChanged || loadVersion === projectedChildContentLoadVersion;
}

async function applyProjectedValidationChild(childTaskId, { force = false } = {}) {
  const normalizedChildId = String(childTaskId || "").trim();
  if (!normalizedChildId || !usesAgentValidationWorkbench(taskSession.task)) return false;
  if (
    !force
    && taskSession.modelId === normalizedChildId
    && taskSession.model
  ) {
    return true;
  }
  const childChanged = taskSession.modelId !== normalizedChildId;
  const loadVersion = childChanged
    ? ++projectedChildContentLoadVersion
    : projectedChildContentLoadVersion;
  if (childChanged) {
    resetAgentTypingState();
    beginTaskContentLoad(normalizedChildId);
    taskSession.panels.scroll.suppressAutoScrollTaskId = taskSession.taskId;
    const scrollContent = $("resultScrollContent");
    if (scrollContent) scrollContent.scrollTop = 0;
  }
  taskSession.selectModel(normalizedChildId);
  const request = taskRequests.begin("projected-child");
  try {
    let childTask;
    try {
      childTask = await api(`api/tasks/${encodeURIComponent(normalizedChildId)}`, { signal: request.signal });
    } catch (_error) {
      if (!taskRequests.accepts(request)) return false;
      childTask = {
        id: normalizedChildId,
        task_type: "validation",
        run_mode: "agent",
        validation_workflow_version: 2,
      };
    }
    if (!taskRequests.accepts(request) || !isWorkbenchTaskId(normalizedChildId)) return false;
    taskSession.projectModel(request, childTask);
    rememberSelectedTaskId(taskSession.taskId);
    await loadTaskEvidence(normalizedChildId);
    if (!taskRequests.accepts(request) || !isCurrentProjectedChildLoad(loadVersion, childChanged)) return false;
    await loadAgentMessages(normalizedChildId);
    if (!taskRequests.accepts(request) || !isCurrentProjectedChildLoad(loadVersion, childChanged)) return false;
    await loadReportFields(normalizedChildId);
    if (!taskRequests.accepts(request) || !isCurrentProjectedChildLoad(loadVersion, childChanged)) return false;
    renderAll();
    if (childChanged) {
      await nextAnimationFrame();
      await nextAnimationFrame();
      if (!taskRequests.accepts(request)) return false;
      // The report layer belongs to the model that was open; the new one starts in the conversation.
      setReportDraftExpanded(false);
    }
    return true;
  } finally {
    const ownsCompletion = taskRequests.accepts(request);
    taskRequests.finish(request);
    if (ownsCompletion && loadVersion === projectedChildContentLoadVersion) {
      if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskSession.taskId) {
        taskSession.panels.scroll.suppressAutoScrollTaskId = null;
      }
      finishTaskContentLoad(normalizedChildId);
    }
  }
}

function selectedTaskIsRiskAnalysisAgent(task = taskSession.task) {
  return task?.run_mode === "agent" && task?.task_type === "vintage";
}

function latestRiskAnalysisIntakePhase(messages = taskSession.messages) {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const intake = messages[index]?.metadata?.risk_analysis_intake;
    if (intake && typeof intake === "object") return String(intake.phase || "");
  }
  return "";
}

function selectedTaskNeedsManualRiskIntake(
  task = taskSession.task,
  messages = taskSession.messages,
) {
  if (task?.run_mode !== "manual" || task?.task_type !== "vintage") return false;
  return latestRiskAnalysisIntakePhase(messages) !== "ready";
}

function selectedTaskNeedsDeterministicPortfolioTurn(
  task = taskSession.task,
  messages = taskSession.messages,
) {
  if (task?.task_type !== "portfolio") return false;
  return portfolioTurnUsesDeterministicRoute(task, messages);
}

function syncRiskMaterialUploadControl() {
  const button = $("riskMaterialUploadButton");
  if (!button) return;
  const visible = selectedTaskIsRiskAnalysisAgent()
    || selectedTaskNeedsManualRiskIntake();
  button.classList.toggle("hidden", !visible);
  button.disabled = !visible || taskBusyAction(taskSession.taskId) === "agent";
}

function updateWorkspaceGreeting(now = new Date()) {
  updateWorkspaceGreetingView({ now, getElementById: $ });
}

function setTaskHeroGlassActive(hero, workspace, glassActive) {
  if (taskHeroGlassActive === glassActive) return;
  taskHeroGlassActive = glassActive;
  hero.classList.toggle("is-glass-active", glassActive);
  workspace.classList.toggle("is-glass-active", glassActive);
}

function updateTaskHeroGlassState({ measureScroll = false } = {}) {
  const scrollContent = $("resultScrollContent");
  const hero = $("taskHero");
  const workspace = $("resultWorkspace");
  if (!scrollContent || !hero || !workspace) return;
  if (measureScroll) {
    taskHeroCanScroll = scrollContent.scrollHeight > scrollContent.clientHeight + 1;
  }
  const glassActive = taskHeroCanScroll && scrollContent.scrollTop > 6;
  setTaskHeroGlassActive(hero, workspace, glassActive);
}

function beginTaskContentLoad(taskId) {
  if (taskContentSettleTimer !== null) {
    window.clearTimeout(taskContentSettleTimer);
    taskContentSettleTimer = null;
  }
  taskSession.panels.scroll.pendingContentLoadTaskId = taskId || null;
  const workspace = $("validationWorkspace");
  workspace?.classList.remove("is-task-content-settling");
  workspace?.classList.toggle("is-task-content-loading", Boolean(taskId));
}

function finishTaskContentLoad(taskId = taskSession.panels.scroll.pendingContentLoadTaskId) {
  if (taskId && taskSession.panels.scroll.pendingContentLoadTaskId !== taskId) return;
  taskSession.panels.scroll.pendingContentLoadTaskId = null;
  const workspace = $("validationWorkspace");
  if (!workspace) return;
  workspace.classList.remove("is-task-content-loading");
  if (!taskId) {
    workspace.classList.remove("is-task-content-settling");
    return;
  }
  workspace.classList.add("is-task-content-settling");
  taskContentSettleTimer = window.setTimeout(() => {
    taskContentSettleTimer = null;
    workspace.classList.remove("is-task-content-settling");
  }, 220);
}

function clearTaskContentLoad() {
  if (taskContentSettleTimer !== null) {
    window.clearTimeout(taskContentSettleTimer);
    taskContentSettleTimer = null;
  }
  taskSession.panels.scroll.pendingContentLoadTaskId = null;
  const workspace = $("validationWorkspace");
  workspace?.classList.remove("is-task-content-loading");
  workspace?.classList.remove("is-task-content-settling");
}

function rememberResultScrollPosition(taskId = taskSession.taskId) {
  const scrollContent = $("resultScrollContent");
  if (!scrollContent || !taskId) return;
  resultScrollPositionsByTask.set(taskId, scrollContent.scrollTop);
  scheduleResultScrollPositionsPersist();
}

function cancelResultScrollRestoreFrame() {
  if (resultScrollRestoreFrame === null) return;
  window.cancelAnimationFrame(resultScrollRestoreFrame);
  resultScrollRestoreFrame = null;
}

function prepareResultScrollRestoreForTask(taskId) {
  if (!taskId) return;
  taskSession.panels.scroll.pendingRestoreTaskId = taskId;
  taskSession.panels.scroll.suppressAutoScrollTaskId = taskId;
  // Reset on every task switch so a stale `false` from the previous task
  // does not stop the next task's typewriter from auto-following.
  agentAutoScrollFollows = true;
  if (agentAutoScrollFrame !== null) {
    window.cancelAnimationFrame(agentAutoScrollFrame);
    agentAutoScrollFrame = null;
  }
}

function applyResultScrollPosition(taskId = taskSession.taskId) {
  const scrollContent = $("resultScrollContent");
  if (!scrollContent || !taskId) return;
  if (!resultScrollPositionsByTask.has(taskId) && taskResolvedStatus(taskSession.task).key === "done") {
    const delivery = conversationResultFolds.lastDeliveryTarget(scrollContent);
    if (delivery) {
      conversationResultFolds.revealTarget(delivery);
      scrollContent.scrollTop += delivery.getBoundingClientRect().top - scrollContent.getBoundingClientRect().top;
      updateTaskHeroGlassState({ measureScroll: true });
      return;
    }
  }
  const savedTop = resultScrollPositionsByTask.get(taskId) || 0;
  const maxTop = Math.max(0, scrollContent.scrollHeight - scrollContent.clientHeight);
  scrollContent.scrollTop = Math.min(savedTop, maxTop);
  updateTaskHeroGlassState({ measureScroll: true });
}

function syncAgentAutoScrollFollowFromCurrentPosition(taskId = taskSession.taskId) {
  if (taskId !== taskSession.taskId || !selectedTaskIsAgentMode()) return;
  const scrollContent = $("resultScrollContent");
  if (!scrollContent) return;
  if (scrollContent.scrollHeight <= scrollContent.clientHeight) {
    agentAutoScrollFollows = true;
    return;
  }
  const distance = scrollContent.scrollHeight - scrollContent.scrollTop - scrollContent.clientHeight;
  agentAutoScrollFollows = distance <= AGENT_AUTO_SCROLL_BOTTOM_TOLERANCE_PX;
}

function nextAnimationFrame() {
  return new Promise((resolve) => window.requestAnimationFrame(resolve));
}

async function restoreResultScrollPositionAfterRender(taskId = taskSession.taskId) {
  if (!taskId) return;
  cancelResultScrollRestoreFrame();
  await nextAnimationFrame();
  await nextAnimationFrame();
  if (taskSession.taskId !== taskId) {
    if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskId) taskSession.panels.scroll.suppressAutoScrollTaskId = null;
    return;
  }
  applyResultScrollPosition(taskId);
  if (taskSession.panels.scroll.pendingRestoreTaskId === taskId) taskSession.panels.scroll.pendingRestoreTaskId = null;
  if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskId) taskSession.panels.scroll.suppressAutoScrollTaskId = null;
  syncAgentAutoScrollFollowFromCurrentPosition(taskId);
}

function scheduleTaskHeroGlassState() {
  if (taskHeroGlassFrame !== null) return;
  taskHeroGlassFrame = requestAnimationFrame(() => {
    taskHeroGlassFrame = null;
    updateTaskHeroGlassState();
  });
}

function handleResultScroll() {
  if (taskSession.panels.scroll.pendingRestoreTaskId !== taskSession.taskId) {
    rememberResultScrollPosition();
  }
  scheduleTaskHeroGlassState();
  recomputeAgentAutoScrollFollow();
}

function recomputeAgentAutoScrollFollow() {
  if (!selectedTaskIsAgentMode()) return;
  const scrollContent = $("resultScrollContent");
  if (!scrollContent) return;
  // Programmatic scrolls reach this handler without a preceding wheel/touch
  // event. Treat them as no-ops so the typewriter's own snap-to-bottom cannot
  // re-enable follow-mode the user just disengaged a few milliseconds ago.
  if (performance.now() - lastUserScrollInputAt > AGENT_USER_SCROLL_INPUT_WINDOW_MS) return;
  if (scrollContent.scrollHeight <= scrollContent.clientHeight) return;
  const distance =
    scrollContent.scrollHeight - scrollContent.scrollTop - scrollContent.clientHeight;
  if (distance < 0) return;
  agentAutoScrollFollows = distance <= AGENT_AUTO_SCROLL_BOTTOM_TOLERANCE_PX;
}

function noteAgentUserScrollInput() {
  lastUserScrollInputAt = performance.now();
}

function routeWorkspaceWheelToResult(event) {
  const scrollContent = $("resultScrollContent");
  const appShell = $("appShell");
  const target = event.target instanceof Element ? event.target : null;
  if (!scrollContent || !appShell || !target) return;
  if (event.defaultPrevented || event.ctrlKey) return;
  if (!appShell.contains(target)) return;
  if (scrollTargetIsWithin(target, "#taskSidebar, #progressRail, #workflowStepper, #taskInspector")) return;
  if (scrollTargetIsWithin(target, "#resultScrollContent")) return;
  if (scrollTargetIsWithin(target, "dialog, textarea, select, input, .metric-table-scroll")) return;

  const previousTop = scrollContent.scrollTop;
  const previousLeft = scrollContent.scrollLeft;
  scrollContent.scrollTop += event.deltaY;
  scrollContent.scrollLeft += event.deltaX;
  if (scrollContent.scrollTop !== previousTop || scrollContent.scrollLeft !== previousLeft) {
    event.preventDefault();
  }
}

function scrollTargetIsWithin(target, selector) {
  return target instanceof Element && Boolean(target.closest(selector));
}

function syncTaskHeroGlassLayout() {
  const workspace = $("resultWorkspace");
  const head = document.querySelector("#resultWorkspace .workspace-head");
  if (!workspace || !head) return;
  const headHeight = head.getBoundingClientRect().height;
  if (Number.isFinite(headHeight) && headHeight > 0) {
    workspace.style.setProperty("--workspace-head-space", `${Math.ceil(headHeight)}px`);
    // The plan rail floats below the header row, which can wrap to two lines.
    // Measured to the row's bottom so the folded-out details card (a floating
    // panel on the left) does not push the rail down.
    const row = head.querySelector(".task-hero-top");
    const rowBottom = row ? row.getBoundingClientRect().bottom - head.getBoundingClientRect().top : headHeight;
    $("validationWorkspace")?.style.setProperty("--task-head-height", `${Math.ceil(rowBottom > 0 ? rowBottom : headHeight)}px`);
  }
  syncAgentComposerClearance();
  updateTaskHeroGlassState({ measureScroll: true });
}

function setTaskHeroCollapsed(collapsed) {
  const hero = $("taskHero");
  if (!hero) return;
  hero.classList.toggle("is-collapsed", collapsed);
  const details = $("taskHeroDetails");
  if (details) {
    details.setAttribute("aria-hidden", collapsed ? "true" : "false");
    details.toggleAttribute("inert", collapsed);
  }
  const toggle = $("taskHeroToggle");
  if (toggle) {
    const label = collapsed ? "展开任务详情" : "收起任务详情";
    toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
    toggle.setAttribute("aria-label", label);
    toggle.setAttribute("title", label);
  }
  // The head shrank/grew, so scroll padding, composer clearance and the
  // scroll-driven glass tint all need a recompute once layout settles.
  requestAnimationFrame(syncTaskHeroGlassLayout);
}

function handleTaskHeroToggle(event) {
  // Interactive descendants (path-copy button, form controls) keep their own
  // behaviour instead of folding the card.
  if (event.target.closest("a[href], button:not(#taskHeroToggle), [data-copy], input, select, textarea, .task-hero-batch-switcher, .task-hero-top-right, .task-thread-filter")) {
    return;
  }
  // Don't fold when the user is finishing a text selection inside the card.
  const selection = typeof window.getSelection === "function" ? window.getSelection() : null;
  const hero = $("taskHero");
  if (!hero) return;
  if (selection && !selection.isCollapsed && selection.anchorNode && hero.contains(selection.anchorNode)) {
    return;
  }
  setTaskHeroCollapsed(!hero.classList.contains("is-collapsed"));
}

function syncAgentComposerClearance() {
  const workspace = $("resultWorkspace");
  const composer = $("agentComposer");
  if (!workspace || !composer || composer.classList.contains("hidden")) return;
  const composerHeight = composer.getBoundingClientRect().height;
  const composerGap = parseFloat(getComputedStyle(workspace).getPropertyValue("--agent-composer-gap")) || 28;
  if (!Number.isFinite(composerHeight) || composerHeight <= 0) return;
  workspace.style.setProperty("--agent-composer-clearance", `${Math.ceil(composerHeight + composerGap)}px`);
}

function setWorkspaceActionStatus(message, kind = "info", detail = undefined) {
  const snapshot = taskActionStatusSnapshot(taskSession.task);
  const persistentDetail = detail === undefined && snapshot.message === message
    ? snapshot.detail || ""
    : detail || "";
  setActionStatus(message, kind, persistentDetail);
}

function renderCurrentTask({ force = false } = {}) {
  blindOotController.refresh();
  void notebookTrustController.refresh(workbenchTask(), { force });
  const nextSignature = currentTaskSignature(taskSession.task);
  if (!force && renderSignatures.currentTask === nextSignature) return;
  renderSignatures.currentTask = nextSignature;

  renderCurrentTaskWorkspace({
    selectedTask: taskSession.task,
    selectedTaskId: taskSession.taskId,
    getElementById: $,
    taskDisplayName,
    renderTaskSnapshot,
    setActionStatus: setWorkspaceActionStatus,
    updateGreeting: updateWorkspaceGreetingView,
    statusOverride: actionStatusOverride?.taskId === taskSession.taskId ? actionStatusOverride : null,
    setTaskFailureActionStatus,
    taskActionStatusSnapshot,
    syncTaskHeroGlassLayout,
  });
}

function workflowStepStatus(index, activeIndex, task = taskSession.task) {
  if (!taskSession.taskId && !task?.id) return "pending";
  const status = task?.status || "";
  const step = workflowSteps[index];
  const runningStepId = taskRunningStepId(status, task?.id);
  if (runningStepId && step.id === runningStepId) return "running";
  if (taskFailureWasRestartReclaim(task) && workflowStageCompleteFromEvidence(step.id)) return "succeeded";
  const failedStepId = taskFailureStepId(task);
  if (failedStepId) {
    const failedIndex = workflowSteps.findIndex((candidate) => candidate.id === failedStepId);
    if (step.id === failedStepId) return "failed";
    if (failedIndex >= 0) return index < failedIndex ? "succeeded" : "pending";
  }
  // A user-stopped task parks the step it stopped on (D16: 已停止 on the rail
  // as in the title), instead of showing it as an untouched pending step.
  if (index === activeIndex && taskStopped(task)) return "stopped";
  // D6: the step the platform waits for the user to start (待继续) carries the
  // review state, so the rail shows the 等你 face on it as the title does.
  const waitsOnUser = typeof taskResolvedStatus === "function"
    && taskResolvedStatus(task)?.key === "awaiting_next";
  const nextOrPending = (nextIndex) => (index === nextIndex && waitsOnUser ? "review" : "pending");
  if (status === "created") return "pending";
  if (status === "scanned" || status === "configured") {
    return index < 1 ? "succeeded" : nextOrPending(1);
  }
  if (status === "running") {
    return index < 1 ? "succeeded" : index === 1 ? "running" : "pending";
  }
  if (status === "executed") {
    return index < 2 ? "succeeded" : nextOrPending(2);
  }
  if (status === "computing_metrics") {
    return index < 2 ? "succeeded" : index === 2 ? "running" : "pending";
  }
  if (status === "writing_artifacts") {
    return index < 3 ? "succeeded" : index === 3 && taskServerBusyAction(task) === "report" ? "running" : nextOrPending(3);
  }
  if (status === "review_required") return "succeeded";
  if (status === "succeeded") return "succeeded";
  return "pending";
}

function stepStopAction(step, task = workbenchTask()) {
  const status = task?.status || "";
  const selectedBusyAction = taskBusyAction(task?.id);
  if (step.action === "notebook" && status === "running") return "cancelNotebook";
  if (step.action === "metrics" && status === "computing_metrics") return "cancelMetrics";
  if (step.action === "report" && (selectedBusyAction === "report" || taskServerBusyAction(task) === "report")) return "cancelReport";
  return null;
}

function completedReportReadyForDownloads(step, task = workbenchTask()) {
  const selectedBusyAction = taskBusyAction(task?.id);
  return (
    step.action === "report" &&
    selectedBusyAction !== "report" &&
    task?.report_available === true &&
    ["succeeded", "review_required"].includes(task?.status)
  );
}

// File-type icons (brand/file-icons/*.svg, css/workbench-shell.css): a proper
// document icon with a coloured Word / Excel badge (2026-10-19 user feedback).
const RAIL_ARTIFACT_ICONS = {
  doc: '<span class="file-type-icon rail-artifact-icon" data-kind="word" aria-hidden="true"></span>',
  sheet: '<span class="file-type-icon rail-artifact-icon is-sheet" data-kind="excel" aria-hidden="true"></span>',
};

// Mockup rail (2026-10-19): finished reports are listed as 产物 rows. The
// button words stay "预览 / 下载Word / 下载Excel" because the Agent's
// report-ready message points the user at exactly these labels.
function stepDownloadActionsHtml(step) {
  if (!completedReportReadyForDownloads(step)) return "";
  return [
    '<div class="step-download-actions">',
    '<p class="rail-artifacts-label">产物</p>',
    '<div class="rail-artifact">',
    RAIL_ARTIFACT_ICONS.doc,
    '<span class="rail-artifact-name"><b>验证报告</b><small>Word</small></span>',
    '<button class="button compact step-action-button secondary" type="button" data-step-action="previewWordReport">',
    "预览",
    "</button>",
    '<button class="button compact step-action-button primary word" type="button" data-step-action="downloadWordReport">',
    "下载Word",
    "</button>",
    "</div>",
    '<div class="rail-artifact">',
    RAIL_ARTIFACT_ICONS.sheet,
    '<span class="rail-artifact-name"><b>指标明细</b><small>Excel</small></span>',
    '<button class="button compact step-action-button excel" type="button" data-step-action="downloadExcelAnalysis">',
    "下载Excel",
    "</button>",
    "</div>",
    "</div>",
  ].join("");
}

// Keep the existing readiness checks and actions while placing their controls
// in the header's dedicated output popover instead of inside the progress rail.
function renderTaskArtifacts() {
  const body = $("taskArtifactsBody");
  if (!body) return;
  const task = workbenchTask();
  const reportStep = workflowSteps.find((step) => step.action === "report");
  const html = task?.task_type === "validation" && reportStep ? stepDownloadActionsHtml(reportStep) : "";
  body.dataset.taskId = workbenchTaskId() || "";
  setHtmlIfChanged(body, html);
  workbenchChrome.syncArtifacts();
}

// The PMML run needs confirmed validation fields; without them the click
// only came back as an English 422 nobody saw (eval S10).
function stepActionBlockedReason(actionId) {
  if (actionId !== "notebook" || !usesPmmlScoringWorkflow()) return "";
  const taskId = workbenchTaskId() || taskSession.taskId || "";
  if (!taskSession.panels.contract.value || taskSession.panels.contract.taskId !== taskId) return "";
  return taskSession.panels.contract.value.status === "ready" ? "" : "请先确认上面的验证字段";
}

function stepActionButtonHtml(step, stepStatus = "") {
  if (selectedTaskIsAgentMode()) return "";
  if (!step.action || completedReportReadyForDownloads(step)) return "";
  const selectedBusy = selectedTaskIsBusy();
  const stopAction = stepStopAction(step);
  const isStopAction = Boolean(stopAction);
  const action = stopAction || step.action;
  const canRunAction = isStopAction || canRunStepAction(step.action);
  const blockedReason = isStopAction ? "" : stepActionBlockedReason(step.action);
  const disabled = !taskSession.taskId || (selectedBusy && !isStopAction) || !canRunAction || Boolean(blockedReason);
  const recommended = !isStopAction && recommendedAction() === step.action;
  const tone = isStopAction ? "danger" : recommended ? "primary" : "secondary";
  const label = isStopAction ? "停止" : step.actionLabel || "执行";
  const title = !taskSession.taskId
    ? "请先选择任务"
    : (selectedBusy && !isStopAction)
      ? "当前任务正在执行"
      : !canRunAction
        ? (stepStatus === "succeeded" ? "这一步已完成" : "请先完成上一步")
      : blockedReason
        ? blockedReason
      : isStopAction
        ? "停止当前执行"
        : "";
  return [
    `<button class="button compact step-action-button ${tone}" type="button" data-step-action="${escapeHtml(action)}"${disabled ? " disabled" : ""}${title ? ` title="${escapeHtml(title)}"` : ""}>`,
    escapeHtml(label),
    "</button>",
  ].join("");
}

function notebookStepTone(status) {
  const value = String(status || "").toLowerCase();
  if (["success", "succeeded", "done", "completed", "passed"].includes(value)) return "succeeded";
  if (taskStopped(taskSession.task) && ["running", "executing", "active"].includes(value)) return "stopped";
  if (["running", "executing", "active"].includes(value)) return "running";
  if (["failed", "error", "exception"].includes(value)) return "failed";
  return "pending";
}

function notebookStepStartedOrFinished(step) {
  const tone = notebookStepTone(step?.status);
  return tone !== "pending" || Boolean(step?.started_at || step?.ended_at);
}

function notebookStepToneForRail(step, parentStatus = "", nextStep = null) {
  const tone = notebookStepTone(step?.status);
  if (parentStatus === "succeeded" && tone === "running") return "succeeded";
  if (tone === "running" && notebookStepStartedOrFinished(nextStep)) return "succeeded";
  return tone;
}

function stepWorkflowStage(step) {
  const id = String(step?.id || "");
  if (id.startsWith("system-metrics-")) return "metrics";
  return "notebook";
}

function notebookStepsForRail() {
  const pmmlWorkflow = typeof usesPmmlScoringWorkflow === "function"
    ? usesPmmlScoringWorkflow()
    : Number(taskSession.task?.validation_workflow_version) === 2;
  if (pmmlWorkflow) {
    return taskSession.panels.notebook.steps.filter((step) => {
      const id = String(step?.id || "");
      return id.startsWith("system-repro-");
    });
  }
  return taskSession.panels.notebook.steps.filter((step) => stepWorkflowStage(step) === "notebook");
}

function metricStepsForRail() {
  return taskSession.panels.notebook.steps.filter((step) => stepWorkflowStage(step) === "metrics");
}

const v2WorkflowSubstepPlans = {
  scan: [
    { id: "v2-scan-materials", title: "材料文件识别" },
    { id: "v2-scan-metadata", title: "数据字典与特征元数据" },
    { id: "v2-scan-contract", title: "验证输入契约" },
  ],
  notebook: [
    { id: "system-repro-parse", title: "PMML 解析" },
    { id: "system-repro-pmml", title: "PMML 全量评分" },
    { id: "system-repro-validate", title: "评分结果校验" },
  ],
  metrics: [
    { id: "system-metrics-prepare", title: "指标数据准备" },
    { id: "system-metrics-effectiveness", title: "模型效果计算" },
    { id: "system-metrics-stability", title: "稳定性分析" },
    { id: "system-metrics-stress", title: "模型压力测试" },
    { id: "system-metrics-summary", title: "总体判断" },
  ],
  report: [
    { id: "v2-report-conclusion", title: "最终结论" },
    { id: "v2-report-word", title: "Word 报告" },
    { id: "v2-report-excel", title: "Excel 分析" },
  ],
};

function v2WorkflowSubsteps(stageId, parentStatus = "pending") {
  const plannedSteps = v2WorkflowSubstepPlans[stageId] || [];
  return plannedSteps.map((plannedStep, index) => {
    const existingStep = taskSession.panels.notebook.steps.find((step) => step?.id === plannedStep.id) || null;
    const step = {
      ...(existingStep || {}),
      ...plannedStep,
      system: true,
    };
    if (parentStatus === "succeeded" || parentStatus === "review") {
      return { ...step, status: "succeeded" };
    }
    if (parentStatus === "pending") {
      return { ...step, status: "pending" };
    }
    if (parentStatus === "stopped") {
      const evidenceTone = notebookStepTone(existingStep?.status);
      return { ...step, status: evidenceTone === "succeeded" ? "succeeded" : "stopped" };
    }
    if (parentStatus === "failed") {
      const evidenceTone = notebookStepTone(existingStep?.status);
      if (evidenceTone === "succeeded" || evidenceTone === "failed") {
        return { ...step, status: evidenceTone };
      }
      return { ...step, status: index === 0 ? "failed" : "pending" };
    }
    return { ...step, status: existingStep?.status || "pending" };
  });
}

function workflowStageCompleteFromEvidence(stepId) {
  if (stepId === "scan") return taskSession.panels.notebook.steps.length > 0;
  const stageSteps = stepId === "notebook"
    ? notebookStepsForRail()
    : stepId === "metrics"
      ? metricStepsForRail()
      : [];
  return stageSteps.length > 0 && stageSteps.every((step) => notebookStepTone(step.status) === "succeeded");
}

function plannedReproducibilitySteps() {
  if (usesPmmlScoringWorkflow()) {
    return [
      {
        id: "system-repro-pmml",
        title: "PMML 全量评分",
        status: "pending",
        cell_count: 0,
        cell_indexes: [],
        source_previews: [],
        system: true,
      },
    ];
  }
  return [
    {
      id: "system-repro-pmml",
      title: "PMML 打分",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-repro-compare",
      title: "分数一致性对比",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
  ];
}

function plannedMetricSteps() {
  if (usesPmmlScoringWorkflow()) {
    return [
      {
        id: "system-metrics-prepare",
        title: "指标数据准备",
        status: "pending",
        cell_count: 0,
        cell_indexes: [],
        source_previews: [],
        system: true,
      },
      {
        id: "system-metrics-effectiveness",
        title: "效果与稳定性计算",
        status: "pending",
        cell_count: 0,
        cell_indexes: [],
        source_previews: [],
        system: true,
      },
      {
        id: "system-metrics-stress",
        title: "模型压力测试",
        status: "pending",
        cell_count: 0,
        cell_indexes: [],
        source_previews: [],
        system: true,
      },
    ];
  }
  return [
    {
      id: "system-metrics-prepare",
      title: "指标数据准备",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-metrics-score",
      title: "RMC_SCORE_FN 全量打分",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-metrics-basic",
      title: "样本与变量概览",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-metrics-ks",
      title: "KS 计算",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-metrics-psi",
      title: "PSI 计算",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-metrics-binning",
      title: "分箱计算",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-metrics-stress",
      title: "压力测试",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
    {
      id: "system-metrics-output",
      title: "写入指标产物",
      status: "pending",
      cell_count: 1,
      cell_indexes: [],
      source_previews: [],
      system: true,
    },
  ];
}

function shouldPrimeReproducibilitySteps() {
  return taskBusyAction() === "notebook" || taskSession.task?.status === "running";
}

function shouldPrimeMetricSteps() {
  return taskBusyAction() === "metrics" || taskSession.task?.status === "computing_metrics";
}

function mergePendingSystemSteps(notebookSteps = []) {
  const steps = Array.isArray(notebookSteps) ? [...notebookSteps] : [];
  const existingIds = new Set(steps.map((step) => step?.id).filter(Boolean));
  const plannedSteps = [
    ...(shouldPrimeReproducibilitySteps() ? plannedReproducibilitySteps() : []),
    ...(shouldPrimeMetricSteps() ? plannedMetricSteps() : []),
  ];
  plannedSteps.forEach((step) => {
    if (!existingIds.has(step.id)) steps.push(step);
  });
  return steps;
}

function appendPendingReproducibilitySteps() {
  taskSession.panels.notebook.steps = mergePendingSystemSteps(taskSession.panels.notebook.steps);
  renderWorkflowStepper();
}

function appendPendingMetricSteps() {
  taskSession.panels.notebook.steps = mergePendingSystemSteps(taskSession.panels.notebook.steps);
  renderWorkflowStepper();
}

function stepElapsedSeconds(step, nextStep = null) {
  const startedAt = Date.parse(step?.started_at || "");
  if (step?.status !== "running" && Number.isFinite(step?.elapsed_seconds)) {
    const elapsed = Number(step.elapsed_seconds);
    const nextStartedAt = Date.parse(nextStep?.started_at || "");
    if (
      elapsed < 1 &&
      Number.isFinite(startedAt) &&
      Number.isFinite(nextStartedAt) &&
      nextStartedAt > startedAt
    ) {
      return Math.max(elapsed, (nextStartedAt - startedAt) / 1000);
    }
    return elapsed;
  }
  if (!Number.isFinite(startedAt)) return null;
  const endedAt = Date.parse(step?.ended_at || "");
  const endMs = Number.isFinite(endedAt) ? endedAt : Date.now();
  return Math.max(0, (endMs - startedAt) / 1000);
}

function formatStepElapsed(step, nextStep = null) {
  const seconds = stepElapsedSeconds(step, nextStep);
  if (!Number.isFinite(seconds)) return "";
  const totalSeconds = Math.max(0, Math.round(seconds));
  if (totalSeconds === 0 && seconds >= 0 && step?.status !== "pending" && step?.started_at) return "0s";
  const minutes = Math.floor(totalSeconds / 60);
  const remainder = totalSeconds % 60;
  if (minutes <= 0) return `${remainder}s`;
  return `${minutes}m ${String(remainder).padStart(2, "0")}s`;
}

function stepAfterInLatestNotebookSteps(step) {
  if (!step || !Array.isArray(taskSession.panels.notebook.steps)) return null;
  const index = taskSession.panels.notebook.steps.findIndex((candidate) => (
    candidate === step || (step.id && candidate.id === step.id)
  ));
  return index >= 0 ? taskSession.panels.notebook.steps[index + 1] || null : null;
}

const expandedValidationStages = new Map();
function renderNotebookStepRail(
  notebookSteps = taskSession.panels.notebook.steps,
  title = "分段进度",
  parentNumber = "",
  parentStatus = "",
  stageId = "",
) {
  if (!Array.isArray(notebookSteps) || notebookSteps.length === 0) {
    return "";
  }
  const tones = notebookSteps.map((step, index) => (
    notebookStepToneForRail(step, parentStatus, notebookSteps[index + 1] || null)
  ));
  // When the parent stage is running but the backend has not flagged a specific
  // sub-step as running yet, spin the first unfinished sub-step so it stays in
  // sync with the parent's spinner instead of sitting on a hollow circle.
  const hasRunning = tones.includes("running");
  const activeIndex = parentStatus === "running" && !hasRunning
    ? tones.findIndex((tone) => tone !== "succeeded" && tone !== "failed")
    : -1;
  return [
    `<section class="notebook-step-group" aria-label="${escapeHtml(title)}">`,
    ...notebookSteps.map((step, index) => {
      const title = step.title || step.heading || step.name || `步骤 ${step.step_order ?? index + 1}`;
      const tone = index === activeIndex ? "running" : tones[index];
      const cells = Number.isFinite(step.cell_count) ? `${step.cell_count} 格` : "";
      const elapsed = formatStepElapsed(step, notebookSteps[index + 1] || stepAfterInLatestNotebookSteps(step));
      const number = parentNumber ? `${parentNumber}.${index + 1}` : `${index + 1}`;
      // Two separate spans so the per-second elapsed updater can rewrite just
      // the elapsed text without touching the rest of the substep DOM.
      const cellsHtml = cells ? `<span class="step-cells">${escapeHtml(cells)}</span>` : "";
      const elapsedKey = stageId && step?.id ? `${stageId}:${step.id}` : "";
      const elapsedHtml = elapsedKey
        ? `<span class="step-elapsed" data-step-elapsed-key="${escapeHtml(elapsedKey)}">${escapeHtml(elapsed)}</span>`
        : (elapsed ? `<span class="step-elapsed">${escapeHtml(elapsed)}</span>` : "");
      const metaHtml = cellsHtml || elapsedHtml ? `<small class="step-meta">${cellsHtml}${elapsedHtml}</small>` : "";
      return [
        `<div class="notebook-step ${tone}">`,
        stepCheckerHtml(tone),
        `<span class="notebook-step-no">${escapeHtml(number)}</span>`,
        `<strong title="${escapeHtml(title)}">`,
        escapeHtml(title),
        "</strong>",
        metaHtml,
        "</div>",
      ].join("");
    }),
    "</section>",
  ].join("");
}

function refreshWorkflowStepperElapsedTimes() {
  const stepper = $("workflowStepper");
  if (!stepper) return;
  const notebookSteps = notebookStepsForRail();
  const metricSteps = metricStepsForRail();
  const lookup = new Map();
  const fillLookup = (stageId, steps) => {
    steps.forEach((step, index, arr) => {
      if (!step?.id) return;
      lookup.set(`${stageId}:${step.id}`, {
        step,
        next: arr[index + 1] || stepAfterInLatestNotebookSteps(step),
      });
    });
  };
  fillLookup("notebook", notebookSteps);
  fillLookup("metrics", metricSteps);
  stepper.querySelectorAll("[data-step-elapsed-key]").forEach((node) => {
    const entry = lookup.get(node.dataset.stepElapsedKey || "");
    if (!entry) return;
    const elapsed = formatStepElapsed(entry.step, entry.next);
    if (node.textContent !== elapsed) node.textContent = elapsed;
  });
}

// D16 (batch 4): the collapsed rail capsule reads the rail record's resolved
// status from this attribute (js/workbench-chrome.js); step classes only give
// the position.
function syncRailStatus() {
  const stepper = $("workflowStepper");
  if (!stepper?.dataset) return;
  const task = workbenchTask();
  const key = task ? taskResolvedStatus(task).key : "";
  if ((stepper.dataset.railStatus || "") !== key) stepper.dataset.railStatus = key;
}

function renderWorkflowStepper({ force = false } = {}) {
  renderTaskArtifacts();
  const progressRail = $("progressRail");
  const railTitle = document.querySelector("#progressRail .step-rail-head h3");
  progressRail?.classList.remove("hidden");
  if (planRailController.render({ force, renderSignatures })) {
    syncRailStatus();
    return;
  }
  syncRailStatus();
  if (progressRail && progressRail.getAttribute("aria-label") !== "验证步骤") {
    progressRail.setAttribute("aria-label", "验证步骤");
  }
  planRailController.clearRetryPanel();
  planRailController.clearDriverActionsPanel();
  setTextIfChanged(railTitle, "验证步骤");
  const task = workbenchTask();
  const nextSignature = workflowStepperSignature(task);
  if (!force && renderSignatures.workflowStepper === nextSignature) {
    // Structure unchanged; still tick elapsed-seconds spans so running steps
    // do not freeze at the value captured during the last structural render.
    refreshWorkflowStepperElapsedTimes();
    return;
  }
  renderSignatures.workflowStepper = nextSignature;

  const stepper = $("workflowStepper");
  const activeIndex = workflowIndex(task?.status, task);
  const stepActionIds = ["scan", "notebook", "metrics", "report"];
  const renderTaskId = workbenchTaskId() || "";
  const previousScrollTop = stepper.dataset.taskId === renderTaskId ? stepper.scrollTop : 0;
  // Built off-screen and swapped in only when it differs: forced renders
  // (renderAll on every poll) otherwise rebuilt identical steps each second.
  const nextSteps = document.createElement("div");
  workflowSteps.forEach((step, index) => {
    if (step.action && !stepActionIds.includes(step.action)) return;
    const displayStep = workflowStepForTask(step, task);
    const classes = ["step"];
    const stepStatus = workflowStepStatus(index, activeIndex, task);
    const childSteps = usesPmmlScoringWorkflow(task)
      ? v2WorkflowSubsteps(step.id, stepStatus)
      : step.id === "notebook" ? notebookStepsForRail()
        : step.id === "metrics" ? metricStepsForRail() : [];
    const hasChildren = childSteps.length > 0;
    const item = document.createElement(hasChildren ? "details" : "div");
    if (stepStatus === "succeeded") {
      classes.push("succeeded");
    } else if (stepStatus === "running") {
      classes.push("running");
    } else if (stepStatus === "failed") {
      classes.push("failed");
    } else if (stepStatus === "stopped") {
      classes.push("stopped");
    } else if (stepStatus === "review") {
      classes.push("review");
    } else {
      classes.push("pending");
    }
    item.className = classes.join(" ");
    item.dataset.stepTarget = displayStep.target;
    item.setAttribute("role", "group");
    if (hasChildren) {
      const expansionKey = `${renderTaskId}:${step.id}`;
      item.dataset.validationStageExpansion = expansionKey;
      item.open = expandedValidationStages.get(expansionKey) ?? stepStatus !== "succeeded";
    } else {
      item.tabIndex = 0;
    }
    item.innerHTML = [
      hasChildren ? '<summary class="step-head">' : '<div class="step-head">',
      // The step waiting on the user shows the amber 等你 mark; the rail carries
      // no mascot (2026-10-19 user feedback).
      stepCheckerHtml(stepStatus),
      `<span class="step-number">${index + 1}</span>`,
      '<span class="step-copy">',
      `<strong class="step-title" title="${escapeHtml(displayStep.title)}">${escapeHtml(displayStep.title)}</strong>`,
      !hasChildren && stepStatus !== "succeeded" ? `<small class="step-hint">${escapeHtml(displayStep.hint)}</small>` : "",
      "</span>",
      stepActionButtonHtml(displayStep, stepStatus),
      hasChildren ? "</summary>" : "</div>",
      hasChildren ? renderNotebookStepRail(childSteps, displayStep.title, index + 1, stepStatus, step.id) : "",
    ].join("");
    nextSteps.appendChild(item);
  });
  if (stepper.dataset.taskId !== renderTaskId || (nextSteps.innerHTML !== stepper.innerHTML
    && localizeHtml(nextSteps.innerHTML, { context: stepper }) !== stepper.innerHTML)) {
    stepper.replaceChildren(...nextSteps.childNodes);
  }
  if (stepper.dataset.taskId !== renderTaskId) stepper.dataset.taskId = renderTaskId;
  if (stepper.scrollTop !== previousScrollTop) stepper.scrollTop = previousScrollTop;
  refreshWorkflowStepperElapsedTimes();
}

function formatDate(value) {
  if (!value) return "";
  try {
    return new Intl.DateTimeFormat("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(value));
  } catch (_) {
    return value;
  }
}

function taskCreatedMonth(task) {
  const rawDate = task.created_at || task.updated_at || "";
  const date = new Date(rawDate);
  if (Number.isNaN(date.getTime())) return "未知创建月份";
  return `${date.getFullYear()}年${String(date.getMonth() + 1).padStart(2, "0")}月`;
}

function sortMonthGroups([left], [right]) {
  if (left === right) return 0;
  if (left === "未知创建月份") return 1;
  if (right === "未知创建月份") return -1;
  const direction = taskSortMode === "created_asc" ? 1 : -1;
  return left.localeCompare(right, "zh-CN") * direction;
}

function sortTaskTypeGroups([left], [right]) {
  const leftType = left || defaultTaskType;
  const rightType = right || defaultTaskType;
  const leftRank = taskTypeDisplayOrder.indexOf(leftType);
  const rightRank = taskTypeDisplayOrder.indexOf(rightType);
  if (leftRank >= 0 && rightRank >= 0) return leftRank - rightRank;
  if (leftRank >= 0) return -1;
  if (rightRank >= 0) return 1;
  return taskTypeLabel(leftType).localeCompare(taskTypeLabel(rightType), "zh-CN");
}

function compareTasks(left, right) {
  if (taskSortMode === "name_asc") {
    return taskDisplayName(left).localeCompare(taskDisplayName(right), "zh-CN");
  }
  if (taskSortMode === "name_desc") {
    return taskDisplayName(right).localeCompare(taskDisplayName(left), "zh-CN");
  }
  const leftDate = Date.parse(left.created_at || left.updated_at || "") || 0;
  const rightDate = Date.parse(right.created_at || right.updated_at || "") || 0;
  return taskSortMode === "created_asc" ? leftDate - rightDate : rightDate - leftDate;
}

function applyTaskFilters(tasks = taskCache) {
  const query = taskSearchQuery.trim().toLowerCase();
  return tasks
    .filter((task) => {
      if (!query) return true;
      return [
        taskDisplayName(task),
        task.model_name,
        task.model_version,
        task.validator,
        task.status_message,
        task.source_dir,
      ].some((value) => String(value || "").toLowerCase().includes(query));
    })
    .sort(compareTasks);
}

// Layered, multi-tone glyphs for task kinds — one shared source used by
// the sidebar rows and the task-hero snapshot. Mirrors the welcome-card icons
// in index.html; classes (back/mid/cut/cs/cst/ln) are themed in styles.css.
const TASK_KIND_GLYPHS = {
  data_join:
    '<rect class="back" x="3" y="8" width="10.5" height="10.5" rx="3"></rect><rect class="mid" x="6.75" y="6.75" width="10.5" height="10.5" rx="3"></rect><rect x="10.5" y="5.5" width="10.5" height="10.5" rx="3"></rect><rect class="cut" x="13" y="8.7" width="5.5" height="1.3" rx="0.65"></rect><rect class="cut" x="13" y="11.2" width="3.8" height="1.3" rx="0.65"></rect>',
  feature_analysis:
    '<rect class="back" x="4.4" y="16.6" width="17" height="3.4" rx="1.6"></rect><rect x="5" y="10.5" width="3.2" height="6.6" rx="1"></rect><rect x="9.2" y="7.5" width="3.2" height="9.6" rx="1"></rect><rect x="13.4" y="5" width="3.2" height="12.1" rx="1"></rect><rect x="17.6" y="9" width="3.2" height="8.1" rx="1"></rect>',
  vintage:
    '<rect class="back" x="3.5" y="6" width="17" height="12.5" rx="2"></rect><path class="ln vintage-calendar-binding" d="M7.2 4.8v2.8M16.8 4.8v2.8"></path><path class="ln" d="M6.3 15.5 9.6 12.7 13 14.1 17.8 10"></path>',
  modeling:
    '<rect x="2.6" y="4.6" width="18.8" height="14.8" rx="2.6"></rect><path class="mid" d="M2.6 8 V7 Q2.6 4.6 5 4.6 H19 Q21.4 4.6 21.4 7 V8 Z"></path><circle class="cut" cx="5.5" cy="6.2" r="0.82"></circle><circle class="cut" cx="7.7" cy="6.2" r="0.82"></circle><circle class="cut" cx="9.9" cy="6.2" r="0.82"></circle><path class="cs" d="M8.2 11.2 11 13.8 8.2 16.4"></path><rect class="cut" x="12" y="14.9" width="4" height="1.5" rx="0.75"></rect>',
  validation:
    '<rect class="back" x="7" y="3.5" width="11.5" height="16" rx="2.2"></rect><rect x="5" y="5" width="11.5" height="15.5" rx="2.2"></rect><rect class="mid" x="7.75" y="3.7" width="6" height="2.2" rx="1.1"></rect><rect class="cut" x="7.4" y="9" width="6.6" height="1.2" rx="0.6"></rect><rect class="cut" x="7.4" y="12" width="6.6" height="1.2" rx="0.6"></rect><rect class="cut" x="7.4" y="15" width="4.4" height="1.2" rx="0.6"></rect><circle class="cut" cx="16.6" cy="17.6" r="4.9"></circle><circle cx="16.6" cy="17.6" r="4"></circle><path class="cst" d="M14.8 17.7 16 18.9 18.4 16.4"></path>',
  strategy:
    '<rect class="back" x="4" y="13.8" width="16" height="4.6" rx="1.8"></rect><rect class="mid" x="4" y="9.6" width="16" height="4.6" rx="1.8"></rect><rect x="4" y="5" width="16" height="5.6" rx="1.8"></rect><rect class="cut" x="6.6" y="6.2" width="7.2" height="1.3" rx="0.65"></rect><rect class="cut" x="6.6" y="8.1" width="4.6" height="1.3" rx="0.65"></rect>',
  portfolio:
    '<circle class="back" cx="10" cy="12" r="7.2"></circle><path class="mid" d="M10 4.8a7.2 7.2 0 0 1 6.24 10.8L10 12Z"></path><path d="M11.5 3.5a8.7 8.7 0 0 1 7.53 13.05l-2.79-.95A7.2 7.2 0 0 0 10 4.8Z"></path><circle class="cut" cx="10" cy="12" r="2.35"></circle>',
};

function taskKindIconKind(taskOrType = taskSession.task) {
  const kind = typeof taskOrType === "string" ? taskOrType : taskOrType?.task_type;
  // N≥2 仍是模型验证工作台，侧栏/标题图标与单模型验证共用剪贴板勾选。
  if (kind === "validation_batch") return "validation";
  return TASK_KIND_GLYPHS[kind] ? kind : defaultTaskType;
}

function taskKindIconHtml(taskOrType = taskSession.task, extraClass = "") {
  const safeKind = taskKindIconKind(taskOrType);
  const cls = "task-kind-icon" + (extraClass ? ` ${extraClass}` : "");
  return `<svg class="${escapeHtml(cls)}" data-kind="${escapeHtml(safeKind)}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${TASK_KIND_GLYPHS[safeKind] || ""}</svg>`;
}

// Per-row content fingerprint. When two poll ticks produce the same value the
// row's inner DOM is left untouched, so the :hover target node under the cursor
// is never rebuilt (the flicker fix) — only the shell node's mutable children
// (name/status/selected/aria-label) refresh when this actually changes.
function taskRowContentSignature(task) {
  return signatureFromParts([
    task.id === taskSession.taskId ? 1 : 0,
    taskDisplayName(task),
    task.item_count || "",
    task.task_type || "",
    taskStatusTone(task),
    taskStatusLabel(task),
    task.validator || "-",
    formatDate(task.created_at || task.updated_at),
  ]);
}

function taskRowAriaLabel(task) {
  const ownerLabel = taskTypeDefinition(task.task_type).validatorLabel || "负责人";
  const createdText = formatDate(task.created_at || task.updated_at);
  return [
    taskDisplayName(task),
    localizeText(taskStatusLabel(task)),
    `${localizeText(ownerLabel)} ${task.validator || "-"}`,
    createdText ? localizeText(`创建于 ${createdText}`) : "",
  ].filter(Boolean).join("，");
}

// Builds the innerHTML for the `.task-row` button. Shared by fresh creation and
// in-place content refresh so both paths stay byte-for-byte identical.
// D6 (batch 4): a status dot replaces the word pill (blue pulse running, amber
// waiting on the user, red failed, nothing otherwise); the word lives in the
// row's aria-label and the hover card.
function taskRowInnerHtml(task) {
  const dot = taskStatusDot(task);
  const displayName = taskDisplayName(task);
  const characters = Array.from(displayName);
  const tail = characters.length > 6 ? characters.splice(-6).join("") : "";
  return [
    '<span class="task-row-top">',
    '<span class="task-row-title">',
    taskKindIconHtml(task),
    `<strong class="task-row-name" translate="no"><span class="task-row-name-head">${escapeHtml(characters.join(""))}</span><span class="task-row-name-tail">${escapeHtml(tail)}</span></strong>`,
    "</span>",
    `<span class="task-row-status" aria-hidden="true">${dot && dot !== "none" ? `<span class="task-status-dot ${escapeHtml(dot)}"></span>` : ""}</span>`,
    "</span>",
  ].join("");
}

// Creates a brand-new `.task-row-shell` node for a task (used when a row first
// appears). The returned node carries data-task-id / data-row-signature so the
// reconciler can key on it and skip untouched rows on later ticks.
function createTaskRowShell(task) {
  const item = document.createElement("div");
  item.className = "task-row-shell";
  item.setAttribute("role", "listitem");
  item.dataset.taskId = task.id || "";

  const row = document.createElement("button");
  row.type = "button";
  row.className = "task-row" + (task.id === taskSession.taskId ? " selected" : "");
  row.setAttribute("aria-current", task.id === taskSession.taskId ? "true" : "false");
  row.setAttribute("aria-label", taskRowAriaLabel(task));
  row.innerHTML = taskRowInnerHtml(task);
  row.onclick = () => requestTaskSelection(task);

  const deleteButton = document.createElement("button");
  deleteButton.type = "button";
  deleteButton.className = "delete-task-button";
  deleteButton.title = "删除任务";
  deleteButton.setAttribute("aria-label", `删除任务 ${taskDisplayName(task)}`);
  deleteButton.innerHTML = [
    '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">',
    '<path d="M5 7h14"></path>',
    '<path d="M9.5 7V5.5h5V7"></path>',
    '<path d="M6.5 7 7.4 19h9.2L17.5 7"></path>',
    '<path d="M10 10.5v5"></path>',
    '<path d="M14 10.5v5"></path>',
    "</svg>",
  ].join("");
  deleteButton.onclick = (event) => {
    event.stopPropagation();
    deleteTask(task);
  };

  item.appendChild(row);
  item.appendChild(deleteButton);
  item.dataset.rowSignature = taskRowContentSignature(task);
  return item;
}

// Refreshes an existing `.task-row-shell` in place: the shell/row/delete-button
// nodes are all preserved (so :hover never drops), and the row's inner content +
// selected class + click closure are rewritten only when the signature changed.
function updateTaskRowShell(item, task) {
  const nextSignature = taskRowContentSignature(task);
  const row = item.querySelector(".task-row");
  // The click closure captures the task object; refresh it every tick so a
  // click always requests the latest task snapshot through the workspace
  // navigation guard even when the visible signature is unchanged.
  if (row) {
    row.onclick = () => requestTaskSelection(task);
    row.setAttribute("aria-label", taskRowAriaLabel(task));
  }
  const deleteButton = item.querySelector(".delete-task-button");
  if (deleteButton) {
    deleteButton.onclick = (event) => {
      event.stopPropagation();
      deleteTask(task);
    };
    deleteButton.setAttribute("aria-label", `删除任务 ${taskDisplayName(task)}`);
  }
  if (item.dataset.rowSignature === nextSignature) return;
  item.dataset.rowSignature = nextSignature;
  if (row) {
    row.className = "task-row" + (task.id === taskSession.taskId ? " selected" : "");
    row.setAttribute("aria-current", task.id === taskSession.taskId ? "true" : "false");
    row.innerHTML = taskRowInnerHtml(task);
  }
}

// Keyed reconciliation of task-row shells inside a container. Existing rows are
// reused (kept as the same node object so hover survives), new rows inserted,
// removed rows dropped, and order fixed with insertBefore. `stopBefore` marks
// the first node that is NOT a managed task row (e.g. the next group heading),
// so grouped rendering can reconcile one group's slice without disturbing the
// rest of the list.
// Splices `tasks` into `container` as keyed `.task-row-shell` nodes starting
// right after `anchor`. Existing shells (matched by data-task-id) are reused so
// the hovered node survives; missing/new/reordered rows are handled by move or
// create. Returns the last node placed (the next group's anchor).
//
// `removeMissing`: when true, shells left unmatched are removed here. In grouped
// rendering this MUST be false — the same container holds other groups' rows, so
// per-group removal would nuke sibling groups. The grouped caller
// (reconcileTaskListGroups) does one authoritative removal pass instead.
function reconcileTaskRows(container, tasks, { anchor = null, stopBefore = null, removeMissing = true } = {}) {
  // Index the shells currently present in this container by task id.
  const existing = new Map();
  for (const node of Array.from(container.children)) {
    if (node === stopBefore) break;
    if (node.classList && node.classList.contains("task-row-shell") && node.dataset.taskId) {
      existing.set(node.dataset.taskId, node);
    }
  }
  let cursor = anchor;
  for (const task of tasks) {
    const key = task.id || "";
    let node = existing.get(key);
    if (node) {
      updateTaskRowShell(node, task);
      existing.delete(key);
    } else {
      node = createTaskRowShell(task);
    }
    const desiredNext = cursor ? cursor.nextSibling : container.firstChild;
    if (node !== desiredNext) {
      container.insertBefore(node, desiredNext);
    } else if (!node.parentNode) {
      container.insertBefore(node, desiredNext);
    }
    cursor = node;
  }
  // Any shell left in `existing` corresponds to a task that vanished.
  if (removeMissing) {
    for (const node of existing.values()) {
      node.remove();
    }
  }
  return cursor;
}

function renderTaskSnapshot() {
  renderTaskSnapshotView({
    selectedTask: taskSession.task,
    getElementById: $,
    taskTypeLabel,
    taskKindIconHtml,
    runModeLabel,
  });
  // The title capsule leads with the task kind's glyph, like the sidebar row.
  setHtmlIfChanged($("currentTaskGlyph"), taskSession.task ? taskKindIconHtml(taskSession.task) : "");
  // The capsule may cut a long name; the full name stays one hover away.
  const title = $("currentTaskTitle");
  title?.setAttribute("translate", taskSession.task ? "no" : "yes");
  const fullTitle = String(title?.textContent || "").trim();
  if (title && title.title !== fullTitle) title.title = fullTitle;
}

// Computes the ordered group plan for the current group mode: an array of
// { key, name, tasks } entries. Plain (ungrouped) mode returns a single
// synthetic group so the reconciler has one uniform shape to consume.
const TASK_ATTENTION_GROUPS = [
  { key: "attention:needs_you", name: "需要你" },
  { key: "attention:running", name: "进行中" },
  { key: "attention:recent", name: "最近" },
];

// Mockup sidebar: tasks waiting on the user first, then running ones, then the
// rest, each keeping the chosen sort. Reads the same resolved status as the
// row's dot, so a task never sits under a heading its dot contradicts.
function taskAttentionGroupKey(task) {
  // Grouped from the list payload only: an open gate is only known for the
  // selected task, and a row must not jump groups when it is clicked.
  // The plan rail's live snapshot and a loaded batch payload exist only for
  // the selected task too, so the group reads the list's workflow_status and
  // batch_summary instead.
  const context = typeof taskStatusContext === "function" ? taskStatusContext(task) : {};
  const tone = resolveTaskStatus(task, {
    ...context,
    openGate: false,
    planStatus: workflowStatusSnapshot(task?.workflow_status),
    batch: task?.task_type === "validation_batch" && task.batch_summary ? task.batch_summary : null,
    batchItem: null,
    batchStatus: "",
  })?.tone;
  if (tone === "review" || tone === "fail") return "attention:needs_you";
  if (tone === "run") return "attention:running";
  return "attention:recent";
}

function taskListGroupPlan(tasks) {
  if (taskGroupMode === "attention") {
    const buckets = new Map(TASK_ATTENTION_GROUPS.map((group) => [group.key, []]));
    for (const task of tasks) buckets.get(taskAttentionGroupKey(task)).push(task);
    // Every status group is listed, so the user sees the categories at once;
    // an empty one says so (2026-10-19 user feedback).
    return TASK_ATTENTION_GROUPS.map((group) => ({
      ...group,
      tasks: buckets.get(group.key),
      showEmpty: true,
    }));
  }
  if (taskGroupMode === "validator") {
    const groups = new Map();
    for (const task of tasks) {
      const key = task.validator || "未填写验证人员";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(task);
    }
    return [...groups.entries()]
      .sort(([left], [right]) => left.localeCompare(right, "zh-CN"))
      .map(([key, groupTasks]) => ({ key: `validator:${key}`, name: key, tasks: groupTasks }));
  }
  if (taskGroupMode === "task_type") {
    const groups = new Map();
    for (const task of tasks) {
      const key = task.task_type || defaultTaskType;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(task);
    }
    return [...groups.entries()]
      .sort(sortTaskTypeGroups)
      .map(([taskType, groupTasks]) => ({
        key: `task_type:${taskType}`,
        name: taskTypeLabel(taskType),
        tasks: groupTasks,
      }));
  }
  if (taskGroupMode === "created_month") {
    const groups = new Map();
    for (const task of tasks) {
      const key = taskCreatedMonth(task);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(task);
    }
    return [...groups.entries()]
      .sort(sortMonthGroups)
      .map(([key, groupTasks]) => ({ key: `created_month:${key}`, name: key, tasks: groupTasks }));
  }
  return [{ key: "__all__", name: null, tasks }];
}

// Reconciles the whole task list against the desired group plan without ever
// replacing the shell node under the cursor. Group headings are keyed by their
// group key and task rows by task id, so a poll tick that only bumps updated_at
// touches nothing structural — the :hover'd card node survives intact.
function reconcileTaskListGroups(list, plan) {
  // Existing headings (by key) so a group that persists keeps its heading node.
  const existingHeadings = new Map();
  for (const node of Array.from(list.children)) {
    if (node.classList && node.classList.contains("task-group-title") && node.dataset.groupKey) {
      existingHeadings.set(node.dataset.groupKey, node);
    }
  }
  // Drop any stale empty-state placeholder left over from a previous render;
  // per-group "没有对应的任务" lines are kept by key and reused below.
  const existingGroupEmpties = new Map();
  for (const node of Array.from(list.children)) {
    if (node.classList && node.classList.contains("empty-state")) node.remove();
    if (node.classList && node.classList.contains("task-group-empty") && node.dataset.groupKey) {
      existingGroupEmpties.set(node.dataset.groupKey, node);
    }
  }
  const keptTaskIds = new Set();
  let cursor = null;
  for (const group of plan) {
    if (group.name !== null) {
      let heading = existingHeadings.get(group.key);
      if (!heading) {
        heading = document.createElement("div");
        heading.className = "task-group-title";
        heading.dataset.groupKey = group.key;
      }
      setTextIfChanged(heading, group.name);
      const desiredNext = cursor ? cursor.nextSibling : list.firstChild;
      if (heading !== desiredNext) list.insertBefore(heading, desiredNext);
      existingHeadings.delete(group.key);
      cursor = heading;
    }
    if (group.showEmpty && !group.tasks.length) {
      let empty = existingGroupEmpties.get(group.key);
      if (!empty) {
        empty = document.createElement("div");
        empty.className = "task-group-empty";
        empty.dataset.groupKey = group.key;
        empty.textContent = "没有对应的任务";
      }
      const desiredNext = cursor ? cursor.nextSibling : list.firstChild;
      if (empty !== desiredNext) list.insertBefore(empty, desiredNext);
      existingGroupEmpties.delete(group.key);
      cursor = empty;
      continue;
    }
    for (const task of group.tasks) keptTaskIds.add(task.id || "");
    cursor = reconcileTaskRows(list, group.tasks, { anchor: cursor, removeMissing: false });
  }
  // Remove headings and empty lines for groups that disappeared or filled.
  for (const heading of existingHeadings.values()) heading.remove();
  for (const empty of existingGroupEmpties.values()) empty.remove();
  // Remove task-row shells whose task is no longer present anywhere in the plan.
  for (const node of Array.from(list.children)) {
    if (
      node.classList
      && node.classList.contains("task-row-shell")
      && !keptTaskIds.has(node.dataset.taskId || "")
    ) {
      node.remove();
    }
  }
}

function renderTaskList(tasks = applyTaskFilters(taskCache), { force = false } = {}) {
  // The home page's 接着做 list follows the same task list and status words;
  // it is only worked out while the home page shows (renderAll renders the
  // workspace first, so returning home refreshes it).
  if ($("validationWorkspace")?.classList.contains("is-empty")) {
    homeComposer.renderContinue();
    if (typeof syncHomeComposerChips === "function") syncHomeComposerChips();
  }
  const nextSignature = taskListSignature(tasks, taskCache.length);
  if (!force && renderSignatures.taskList === nextSignature) return;
  renderSignatures.taskList = nextSignature;

  const list = $("taskList");
  if (taskCache.length === 0) {
    list.innerHTML = '<div class="empty-state">暂无任务</div>';
    return;
  }
  if (tasks.length === 0) {
    list.innerHTML = '<div class="empty-state">没有匹配的任务。</div>';
    return;
  }

  reconcileTaskListGroups(list, taskListGroupPlan(tasks));
  const selectedId = taskSession.taskId || "";
  if (list.dataset.visibleTaskId !== selectedId) {
    const selected = list.querySelector('.task-row[aria-current="true"]');
    if (selected) {
      selected.scrollIntoView?.({ block: "nearest" });
      list.dataset.visibleTaskId = selectedId;
    } else {
      delete list.dataset.visibleTaskId;
    }
  }
}

function reportDataWorkspaceError(error) {
  const detail = error?.message || "数据工作区同步失败。";
  if (Number(error?.status) === 412) {
    setActionStatus("数据工作区版本冲突。", "error", detail);
    return;
  }
  setActionStatus("数据工作区同步失败。", "error", detail);
}

async function resolveDataWorkspaceNavigationChoice() {
  const saveFirst = await showPlatformConfirm({
    title: "数据工作区有未保存修改",
    message: "切换任务前保存当前字段语义吗？",
    confirmText: "保存并切换",
    cancelText: "其他选项",
  });
  if (saveFirst) return "save";
  // <dialog> dispatches its close event after the first confirmation promise
  // resolves. Opening the discard confirmation in the same turn lets that
  // stale close event immediately close the new dialog. Cross one render frame
  // so the second choice remains visible and the user can still abort the task
  // switch without losing the draft.
  await new Promise((resolve) => requestAnimationFrame(() => resolve()));
  const discard = await showPlatformConfirm({
    title: "放弃数据工作区修改？",
    message: "放弃后，本次目标字段、字段角色和业务名称修改不会保存。",
    confirmText: "放弃并切换",
    cancelText: "留在当前任务",
    tone: "danger",
  });
  return discard ? "discard" : "cancel";
}

async function reloadDataWorkspace(taskId = taskSession.taskId, options = {}) {
  const normalizedTaskId = String(taskId || "").trim();
  if (!normalizedTaskId || !taskUsesDataWorkspace(taskSession.task)) {
    dataWorkspacePanel.clear();
    return false;
  }
  if (taskSession.taskId !== normalizedTaskId) return false;
  return dataWorkspacePanel.reload(normalizedTaskId, options);
}

function taskUsesDataWorkspace(task) {
  if (blindCustodyOnlyTask(task)) return false;
  return [
    "data_join",
    "feature_analysis",
    "modeling",
    "strategy",
    "vintage",
    "portfolio",
  ].includes(task?.task_type);
}

async function requestTaskSelection(task, { historyMode = "push", itemId, isCurrent = () => true } = {}) {
  if (!task?.id) return false;
  if (taskSession.taskId === task.id && taskSession.task) {
    if (!isCurrent()) return false;
    selectTask(task, { historyMode, itemId });
    return true;
  }
  let applied = false;
  try {
    await dataWorkspacePanel.requestNavigation(async () => {
      if (!isCurrent()) return;
      selectTask(task, { historyMode, itemId });
      applied = true;
      if (taskUsesDataWorkspace(task)) await dataWorkspacePanel.selectTask(task.id);
      else dataWorkspacePanel.clear();
    });
  } catch (error) {
    reportDataWorkspaceError(error);
  }
  return applied;
}

function selectTask(task, { historyMode = "replace", itemId } = {}) {
  rememberResultScrollPosition();
  if (taskSession.taskId === task.id && taskSession.task) {
    taskSession.refreshTask(task);
    rememberSelectedTaskId(task.id, { historyMode, itemId });
    void validationBatchPanelController.selectTask(task, { itemId });
    renderCurrentTask();
    renderTaskList();
    strategyCandidateLabController.renderAvailability();
    labelingSetupPanel.renderAvailability();
    portfolioSetupPanel.renderAvailability();
    modelMonitoringPanel.renderAvailability();
    if (task.task_type === "strategy") {
      void strategyCandidateLabController.refresh(task.id, { silent: true });
    }
    return;
  }
  // Task identity is changing — drop any in-flight typewriter state so a
  // still-revealing message from the previous task can't re-reveal (or worse,
  // leak its visible-prefix via shared messageId) on the new task's panel.
  resetAgentTypingState();
  if (taskSession.taskId !== task.id) {
    invalidateAgentBatchAutoRun();
  }
  setSelectedTask(task);
  rememberSelectedTaskId(task.id, { historyMode, itemId });
  applyAgentTaskComposerPreferences(task.id);
  beginTaskContentLoad(task.id);
  prepareResultScrollRestoreForTask(task.id);
  ensureActiveTaskProgressPolling(task);
  renderMetricPreview({});
  renderStoredStateSummaries();
  const selection = taskRequests.capture({ includeModel: false });
  const validationBatchLoadPromise = validationBatchPanelController.selectTask(task, { itemId });
  const candidateLabLoadPromise = strategyCandidateLabController.selectTask(task);
  void strategyHistoryMappingPanel.selectTask(task);
  if (typeof dataHistoryMappingPanel !== "undefined") void dataHistoryMappingPanel.selectTask(task);
  runAction(async () => {
    try {
      renderTaskList();
      if (!usesAgentValidationWorkbench(task)) {
        await loadTaskEvidence(task.id);
        if (!taskRequests.current(selection)) return;
        await loadReportFields(task.id);
        if (!taskRequests.current(selection)) return;
        await loadAgentMessages(task.id);
      }
      await validationBatchLoadPromise;
      await candidateLabLoadPromise;
    } finally {
      if (taskRequests.current(selection)) {
        renderAll();
        await restoreResultScrollPositionAfterRender(task.id);
        if (taskRequests.current(selection)) {
          validationBatchPanelController.focusRequestedItem();
          finishTaskContentLoad(task.id);
        }
      }
    }
    if (taskRequests.current(selection)) maybeResumeAgentValidationBatch();
  }, { renderAfter: false });
}

function deselectCurrentTask({ historyMode = "replace" } = {}) {
  invalidateAgentBatchAutoRun();
  rememberResultScrollPosition();
  clearTaskContentLoad();
  setSelectedTask(null);
  rememberSelectedTaskId(null, { historyMode });
  validationBatchPanelController.clear();
  dataWorkspacePanel.clear();
  taskSession.panels.notebook.steps = [];
  taskSession.replaceMessages(taskRequests.capture(), []);
  strategyCandidateLabController.clear();
  resetAgentComposerToGlobalDefaults();
  renderMetricPreview({});
  setActionStatus("");
  renderStoredStateSummaries();
  renderAll();
}

function renderMetricPreview(
  metricValues = taskSession.panels.metrics.values,
  workbookSource = null,
  sections = taskSession.panels.metrics.tableSections,
) {
  const metrics = taskSession.panels.metrics;
  renderMetricSectionVisibility();
  metrics.values = metricValues || {};
  metrics.valuesTaskId = taskSession.taskId || null;
  metrics.tableSections = Array.isArray(sections) ? sections : [];

  // Identical metric payloads (same taskId + same values + same sections) must
  // leave the existing DOM intact so charts and KPI cards do not replay their
  // animations or drop hover state during the per-second polling loop.
  const previewTaskId = metrics.valuesTaskId || "";
  const emptyMessage = metricPreviewEmptyMessage();
  const scoreTile = metrics.scoreEvidence && metrics.scoreEvidence.taskId === workbenchTaskId()
    ? scoreEvidenceTile(metrics.scoreEvidence)
    : null;
  const cardTitle = String(workbenchTask()?.model_name || "");
  const nextSignature = metricPreviewSignature(
    previewTaskId,
    metrics.values,
    [metrics.tableSections, scoreTile, cardTitle],
    emptyMessage,
  );
  if (
    renderSignatures.metricPreviewTaskId === previewTaskId
    && renderSignatures.metricPreview === nextSignature
  ) {
    return;
  }
  renderSignatures.metricPreviewTaskId = previewTaskId;
  renderSignatures.metricPreview = nextSignature;

  // VD-9: play the databar/KPI-bar entry animation only on the first
  // populated metric render for this task - later rebuilds triggered by
  // real data drift (polling) still rebuild the DOM but skip the replay,
  // mirroring the reproducibility precision-bar animation policy above.
  const shouldAnimateMetricBars = renderSignatures.metricPreviewAnimatedTaskId !== previewTaskId;

  // Extract the standalone ROC&KS section so each curve can sit beneath
  // its matching KPI card. The original section is dropped from the
  // visible list (we render 6 sections, not 7).
  let rocCurves = null;
  const visibleSections = metrics.tableSections.filter((section) => {
    const tables = Array.isArray(section && section.tables) ? section.tables : [];
    const isRocSection =
      (tables[0] && tables[0].layout === "roc_ks_curve")
      || (section && section.title === "ROC&KS 曲线");
    if (isRocSection) {
      rocCurves = (tables[0] && tables[0].curves) || null;
      return false;
    }
    return true;
  });

  if (visibleSections.length === 0) {
    renderMetricPreviewEmpty(emptyMessage);
    return;
  }
  // D12 (batch 6a) + 2026-10-19 user feedback: one result card in the
  // conversation, everything open and nothing twice. The card's summary
  // already shows the overall KPIs, the monthly trend and the stress test, so
  // only the other sections follow it (the stress section keeps its coverage
  // table; the ROC/KS curves stand on their own).
  const summarizedLayouts = new Set(["kpi_cards", "trend_table"]);
  const detailSections = metrics.tableSections
    .map((section) => {
      const tables = Array.isArray(section?.tables) ? section.tables : [];
      if (tables.some((table) => summarizedLayouts.has(table?.layout))) return null;
      if (String(section?.title || "").includes("压力测试")) {
        const coverage = tables.filter((table) => !(table?.headers || []).some((header) => /delta/i.test(String(header))));
        return coverage.length
          ? { ...section, title: coverage.length === 1 ? (coverage[0].title || section.title) : section.title, tables: coverage }
          : null;
      }
      return section;
    })
    .filter(Boolean);
  const sectionHtml = detailSections
    .map((section, index) => renderMetricTableSection(section, index, { rocCurves, animate: shouldAnimateMetricBars }))
    .join("");
  $("metricPreview").innerHTML = validationMetricCardHtml(
    validationMetricCardModel(metrics.tableSections),
    { title: cardTitle, scoreTile, detailsHtml: sectionHtml },
  );
  attachRocInteractions($("metricPreview"));
  attachMetricTooltip($("metricPreview"));
  attachResultCardInteractions($("resultScrollContent"));
  if (shouldAnimateMetricBars) {
    renderSignatures.metricPreviewAnimatedTaskId = previewTaskId;
  }
}

function currentMetricPreviewHasValues(taskId = taskSession.taskId) {
  const metrics = taskSession.panels.metrics;
  return metrics.valuesTaskId === taskId && metrics.tableSections.length > 0;
}

function roleCounts(artifacts) {
  return artifacts.reduce((counts, artifact) => {
    counts[artifact.role] = (counts[artifact.role] || 0) + 1;
    return counts;
  }, {});
}

function materialRoleField(role) {
  return {
    notebook: "notebook_path",
    sample: "sample_path",
    model_pmml: "pmml_path",
    data_dictionary: "dictionary_path",
  }[role] || "";
}

function scanCheckTone(status) {
  if (status === "success") return "success";
  if (status === "warning") return "warning";
  if (status === "error") return "danger";
  return "";
}

function renderScanResult(result, notebookCells = []) {
  const artifacts = result.artifacts || [];
  if ($("scanSection")) $("scanSection").dataset.materialCount = String(artifacts.length);
  const checks = result.checks || [];
  const counts = roleCounts(artifacts);
  const selectedMaterials = result.selected_materials || {};
  const materialChecks = requiredMaterialRoles.map(({ role, label }) => {
    const selected = selectedMaterials[materialRoleField(role)];
    if (selected) {
      return `<span class="pill success">${escapeHtml(label)} · 已指定</span>`;
    }
    const found = counts[role] || 0;
    const tone = found === 0 ? "danger" : found > 1 ? "warning" : "success";
    const text = found === 0 ? "缺失" : found > 1 ? `${found} 个候选` : "已识别";
    return `<span class="pill ${tone}">${escapeHtml(label)} · ${escapeHtml(text)}</span>`;
  }).join("");
  const preflightChecks = checks.length
    ? [
        '<div class="preflight-check-list" aria-label="扫描前置检查">',
        ...checks.map((check) => {
          const tone = scanCheckTone(check.status);
          const contractClass = check.id === "notebook_contract" ? " notebook-contract-check" : "";
          const statusText = check.status === "error"
            ? "异常"
            : check.status === "warning"
              ? "提示"
              : "通过";
          // Mockup step rows (2026-10-19): a round mark carries the state —
          // check, exclamation or cross — and the status word stays for
          // screen readers.
          const mark = check.status === "error" ? "×" : check.status === "warning" ? "!" : "✓";
          return [
            `<div class="preflight-check-item ${tone}${contractClass}" data-check-id="${escapeHtml(check.id || "")}">`,
            `<span class="preflight-check-mark" aria-hidden="true">${mark}</span>`,
            `<span class="visually-hidden">${escapeHtml(statusText)}</span>`,
            `<strong>${escapeHtml(check.label || check.id || "检查项")}</strong>`,
            `<small>${escapeHtml(typeof scanCheckMessage === "function" ? scanCheckMessage(check) : check.message || "")}</small>`,
            "</div>",
          ].join("");
        }),
        "</div>",
      ].join("")
    : "";
  if ($("scanSummary").className !== "result-summary") $("scanSummary").className = "result-summary";
  setHtmlIfChanged($("scanSummary"), [
    `<strong data-scan-material-count>识别到 ${artifacts.length} 个材料文件。</strong>`,
    `<div class="chip-row">${materialChecks}</div>`,
    preflightChecks,
  ].join(""));
  renderValidationInputContract(result.validation_input_contract || null, {
    taskId: workbenchTaskId(),
    source: "scan",
  });
  syncScanContractCheck();
  updateAgentScanSectionVisibility();
  renderNotebookSteps(result.notebook_steps || [], result.notebook_cells || notebookCells);
}

// The scan card's 验证输入契约 line was written at scan time ("等待用户确认");
// once the fields are confirmed it says so (eval S10). Used both when the
// card is built and when the contract arrives later, so polls write the same
// text and leave the card alone.
const SCAN_CONTRACT_CONFIRMED_TEXT = "验证字段已确认。";

function scanContractConfirmed() {
  const taskId = workbenchTaskId() || taskSession.taskId || "";
  return taskSession.panels.contract.taskId === taskId && taskSession.panels.contract.value?.status === "ready";
}

function scanCheckMessage(check) {
  if (check?.id === "validation_input_contract" && check.status !== "error" && scanContractConfirmed()) {
    return SCAN_CONTRACT_CONFIRMED_TEXT;
  }
  return check?.message || "";
}

function syncScanContractCheck() {
  const item = document.querySelector('#scanSummary [data-check-id="validation_input_contract"]');
  const line = item?.querySelector("small");
  // Only the confirmed wording is patched in; the card's own rebuild owns
  // every other state (no extra attributes, so polls compare equal).
  if (!line || item.classList.contains("error") || !scanContractConfirmed()) return;
  setTextIfChanged(line, SCAN_CONTRACT_CONFIRMED_TEXT);
}

function validationContractCandidates(contract, key) {
  const values = [];
  const seen = new Set();
  for (const candidate of contract?.candidates?.[key] || []) {
    const value = candidate?.value;
    const identity = JSON.stringify(value);
    if (identity === undefined || seen.has(identity)) continue;
    seen.add(identity);
    values.push(value);
  }
  return values;
}

function validationContractSelectHtml(contract, key, label, { requireExplicit = false } = {}) {
  const values = validationContractCandidates(contract, key);
  return [
    `<label>${escapeHtml(label)}<select name="${escapeHtml(key)}"${requireExplicit ? " required" : ""}>`,
    requireExplicit ? '<option value="" selected disabled>请选择候选值</option>' : "",
    ...values.map((value, index) => {
      // Structured candidates read as business words, not JSON (eval S1/S2).
      const text = value && typeof value === "object"
        ? (typeof readableValueText === "function" ? readableValueText(value) : JSON.stringify(value))
        : String(value);
      return `<option value="${index}">${escapeHtml(text)}</option>`;
    }),
    "</select></label>",
  ].join("");
}

function validationContractCandidateValue(form, contract, key) {
  const rawIndex = form.elements.namedItem(key)?.value;
  if (rawIndex === undefined || rawIndex === null || rawIndex === "") return undefined;
  const index = Number(rawIndex);
  if (!Number.isInteger(index) || index < 0) return undefined;
  return validationContractCandidates(contract, key)[index];
}

function validationContractScalar(value) {
  const text = String(value ?? "").trim();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch (_) {
    return text;
  }
}

function renderValidationInputContract(record, options = {}) {
  const taskId = String(options.taskId || workbenchTaskId() || taskSession.taskId || "");
  const parentTaskId = String(options.parentTaskId || "");
  const item = options.item || null;
  const panelId = options.panelId || (
    parentTaskId ? "batchValidationContractPanel" : "validationContractPanel"
  );
  const panel = $(panelId);
  if (!panel) return;
  // The scan result carries the contract as it was at scan time; once the
  // contract endpoint's record is on screen for this task, an older copy
  // from the scan must not replace it (polling ran both, so the confirmed
  // panel flashed back to the pending form every second).
  if (
    options.source === "scan"
    && panel.dataset.renderSource === "api"
    && panel.dataset.renderTaskId === taskId
    && !panel.classList.contains("hidden")
  ) {
    return;
  }
  const batchMode = Boolean(parentTaskId);
  const matchesWorkspace = batchMode
    ? taskSession.taskId === parentTaskId && selectedTaskIsValidationBatch()
    : usesPmmlScoringWorkflow() && isWorkbenchTaskId(taskId);
  if (!record || !matchesWorkspace) {
    panel.classList.add("hidden");
    panel.innerHTML = "";
    delete panel.dataset.renderSignature;
    delete panel.dataset.renderSource;
    delete panel.dataset.renderTaskId;
    if (taskSession.panels.contract.context?.panelId === panelId) {
      taskSession.panels.contract.value = null;
      taskSession.panels.contract.taskId = "";
      taskSession.panels.contract.context = null;
    }
    return;
  }
  const previousContractState = `${taskSession.panels.contract.taskId}|${taskSession.panels.contract.value?.status || ""}`;
  taskSession.panels.contract.value = record;
  taskSession.panels.contract.taskId = taskId;
  // The PMML run button and the scan card's contract line follow the
  // contract (stepActionBlockedReason, syncScanContractCheck).
  if (previousContractState !== `${taskId}|${record.status || ""}`) {
    if (typeof renderWorkflowStepper === "function") renderWorkflowStepper();
    if (typeof syncScanContractCheck === "function") syncScanContractCheck();
  }
  taskSession.panels.contract.context = {
    taskId,
    parentTaskId,
    item,
    panelId,
  };
  // Evidence polling reloads the contract every few seconds (a batch's
  // projected child is polled like any other task). Rebuilding an unchanged
  // form would wipe what the user typed and swap the submit button mid-click.
  const renderSignature = [panelId, taskId, parentTaskId, record.status || "", record.revision ?? ""].join("|");
  panel.dataset.renderSource = options.source === "scan" ? "scan" : "api";
  panel.dataset.renderTaskId = taskId;
  if (panel.dataset.renderSignature === renderSignature && panel.innerHTML && !panel.classList.contains("hidden")) {
    return;
  }
  panel.dataset.renderSignature = renderSignature;
  panel.classList.remove("hidden");
  const modelLabel = [item?.modelName, item?.modelVersion].filter(Boolean).join(" · ");
  const batchHead = batchMode
    ? [
      '<div class="validation-batch-contract-head">',
      '<div><span class="validation-batch-contract-eyebrow">BATCH CHILD INPUT CONTRACT</span>',
      `<h4>确认验证字段${modelLabel ? ` · ${escapeHtml(modelLabel)}` : ""}</h4></div>`,
      '<button type="button" class="button compact secondary" data-validation-contract-close>收起合同</button>',
      "</div>",
    ].join("")
    : '<h4>确认验证字段</h4>';
  if (record.status === "ready") {
    if (batchMode) validationBatchPanelController.markContractConfirmed?.(taskId);
    panel.innerHTML = batchMode
      ? `${batchHead}<p>此模型的验证字段已经确认。</p>`
      : '<h4>验证字段已确认</h4><p>契约已就绪，可以执行 PMML 打分测试。</p>';
    return;
  }
  if (record.status !== "pending_confirmation") {
    panel.innerHTML = batchMode
      ? `${batchHead}<p>验证字段暂不可确认：${escapeHtml(record.status || "未知状态")}</p>`
      : `<h4>验证字段暂不可确认</h4><p>${escapeHtml(record.status || "未知状态")}</p>`;
    return;
  }
  const contract = record.contract || {};
  const timeField = validationContractCandidates(contract, "time_col")[0] || "";
  const timeGranularity = /date|day|dt/i.test(String(timeField)) ? "date" : "month";
  const algorithm = validationContractCandidates(contract, "algorithm")[0]
    || contract.pmml_manifest?.algorithm
    || "-";
  const formContextAttributes = [
    ` data-validation-contract-task-id="${escapeHtml(taskId)}"`,
    ` data-validation-contract-parent-task-id="${escapeHtml(parentTaskId)}"`,
    ` data-validation-contract-panel-id="${escapeHtml(panelId)}"`,
  ].join("");
  const explicitChoice = { requireExplicit: false };
  panel.innerHTML = [
    `<form id="validationContractForm"${formContextAttributes}>`,
    batchHead,
    batchMode
      ? `<p>已从此模型的 Notebook、PMML、样本和数据字典识别候选。算法：${escapeHtml(algorithm)}。无冲突时请在对话里回复「都按这个」；某个模型要改列时指出模型名和字段。表单可展开核对。</p>`
      : `<p>已从 Notebook、PMML、样本和数据字典识别候选。算法：${escapeHtml(algorithm)}。请确认后继续。</p>`,
    '<div class="validation-contract-grid">',
    validationContractSelectHtml(contract, "target_col", "目标字段", explicitChoice),
    '<label>坏样本值<input name="positive_label" value="1" /></label>',
    '<label>好样本值<input name="negative_label" value="0" /></label>',
    validationContractSelectHtml(contract, "split_col", "样本划分字段", explicitChoice),
    '<label>训练集取值<input name="split_train" value="train" /></label>',
    '<label>测试集取值<input name="split_test" value="test" /></label>',
    '<label>时间外样本取值<input name="split_oot" value="oot" /></label>',
    validationContractSelectHtml(contract, "time_col", "时间字段", explicitChoice),
    `<label>时间粒度<select name="time_granularity"><option value="date"${timeGranularity === "date" ? " selected" : ""}>日</option><option value="month"${timeGranularity === "month" ? " selected" : ""}>月</option></select></label>`,
    validationContractSelectHtml(contract, "pmml_output_field", "PMML 分数字段", explicitChoice),
    validationContractSelectHtml(contract, "model_params", "模型参数来源", explicitChoice),
    validationContractSelectHtml(contract, "feature_metadata_selection", "特征元数据列", explicitChoice),
    "</div>",
    '<div class="validation-contract-actions">',
    `<button class="button primary" type="submit" data-validation-contract-submit>${batchMode ? "确认此模型字段" : "确认字段并继续"}</button>`,
    '<span class="status" data-validation-contract-status></span>',
    "</div>",
    "</form>",
  ].join("");
  if (batchMode) {
    window.requestAnimationFrame(() => panel.scrollIntoView?.({ block: "nearest", behavior: "smooth" }));
  }
}

async function loadValidationInputContract(taskId = workbenchTaskId(), options = {}) {
  const parentTaskId = String(options.parentTaskId || "");
  const batchMode = Boolean(parentTaskId);
  if (!taskId || (!batchMode && !usesPmmlScoringWorkflow())) return null;
  const loadVersion = ++taskSession.panels.contract.loadVersion;
  const request = taskRequests.begin("validation-contract");
  const renderOptions = { ...options, taskId, parentTaskId };
  if (batchMode && taskSession.taskId === parentTaskId) {
    const panel = $("batchValidationContractPanel");
    panel?.classList.remove("hidden");
    if (panel) {
      panel.innerHTML = '<div class="validation-batch-loading" role="status">正在读取此模型的验证字段合同…</div>';
      delete panel.dataset.renderSignature;
      delete panel.dataset.renderSource;
    }
  }
  try {
    const record = await api(`/api/tasks/${encodeURIComponent(taskId)}/validation-input-contract`, { signal: request.signal });
    if (!taskRequests.accepts(request) || loadVersion !== taskSession.panels.contract.loadVersion) return null;
    if (batchMode) {
      if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return null;
      renderValidationInputContract(record, renderOptions);
    } else if (isWorkbenchTaskId(taskId)) {
      renderValidationInputContract(record, renderOptions);
    }
    return record;
  } catch (error) {
    if (!taskRequests.accepts(request) || loadVersion !== taskSession.panels.contract.loadVersion) return null;
    if (batchMode && taskSession.taskId === parentTaskId) {
      const panel = $("batchValidationContractPanel");
      panel?.classList.remove("hidden");
      if (panel) {
        panel.innerHTML = `<div class="validation-batch-load-error" role="alert"><strong>验证字段合同读取失败</strong><span>${escapeHtml(error?.message || "请稍后重试。")}</span></div>`;
        delete panel.dataset.renderSignature;
        delete panel.dataset.renderSource;
      }
    }
    if (options.throwOnError) throw error;
    // The scan result remains the fallback until a contract record exists.
    return null;
  } finally {
    taskRequests.finish(request);
  }
}

async function submitValidationInputContract(form) {
  const record = taskSession.panels.contract.value;
  const taskId = form.dataset.validationContractTaskId || workbenchTaskId() || taskSession.taskId;
  const parentTaskId = form.dataset.validationContractParentTaskId || "";
  const context = taskSession.panels.contract.context || {};
  if (
    !record
    || !taskId
    || taskSession.panels.contract.taskId !== taskId
    || record.status !== "pending_confirmation"
  ) return;
  if (parentTaskId) {
    if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return;
  } else if (!isWorkbenchTaskId(taskId)) {
    return;
  }
  const contract = record.contract || {};
  const status = form.querySelector("[data-validation-contract-status]");
  const button = form.querySelector("[data-validation-contract-submit]");
  const candidateKeys = [
    "target_col",
    "split_col",
    "time_col",
    "pmml_output_field",
    "model_params",
    "feature_metadata_selection",
  ];
  const selectedCandidates = Object.fromEntries(
    candidateKeys.map((key) => [key, validationContractCandidateValue(form, contract, key)]),
  );
  if (
    parentTaskId
    && (
      candidateKeys.some((key) => selectedCandidates[key] === undefined)
      || !form.elements.time_granularity.value
    )
  ) {
    if (status) status.textContent = "请逐项选择所有候选字段和时间粒度。";
    return;
  }
  const metadata = selectedCandidates.feature_metadata_selection || {};
  button.disabled = true;
  if (status) status.textContent = "正在校验字段…";
  try {
    const confirmed = await api(`/api/tasks/${encodeURIComponent(taskId)}/validation-input-contract`, {
      method: "PUT",
      body: JSON.stringify({
        revision: record.revision,
        target_col: selectedCandidates.target_col,
        positive_label: validationContractScalar(form.elements.positive_label.value),
        negative_label: validationContractScalar(form.elements.negative_label.value),
        split_col: selectedCandidates.split_col,
        split_value_mapping: {
          train: validationContractScalar(form.elements.split_train.value),
          test: validationContractScalar(form.elements.split_test.value),
          oot: validationContractScalar(form.elements.split_oot.value),
        },
        time_col: selectedCandidates.time_col,
        time_granularity: form.elements.time_granularity.value,
        pmml_output_field: selectedCandidates.pmml_output_field,
        model_params: selectedCandidates.model_params || {},
        metadata_sheet: metadata.metadata_sheet ?? null,
        feature_col: metadata.feature_col,
        category_col: metadata.category_col,
        importance_col: metadata.importance_col,
        transformations: contract.transformations || [],
      }),
    });
    if (parentTaskId) {
      if (taskSession.taskId !== parentTaskId) return;
      await validationBatchPanelController.selectTask(taskSession.task, { force: true });
      if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return;
      const remaining = validationBatchPanelController.markContractConfirmed(taskId);
      if (taskSession.panels.contract.taskId === taskId) {
        renderValidationInputContract(confirmed, context);
      }
      const modelLabel = [context.item?.modelName, context.item?.modelVersion]
        .filter(Boolean)
        .join(" · ");
      setActionStatus(
        remaining > 0
          ? `${modelLabel || "当前模型"}字段已确认，正在继续自动审查。`
          : "字段已确认，正在继续自动审查。",
        "success",
      );
      await continueAgentValidationBatch({ resumeChildId: taskId });
      return;
    }
    if (!isWorkbenchTaskId(taskId)) return;
    renderValidationInputContract(confirmed, { taskId });
    // The header reads 待确认 from the task record; reload it (eval S10).
    try {
      await refreshTasks();
    } catch (_) {
      // The confirmation stands; the next poll refreshes the header.
    }
    if (!isWorkbenchTaskId(taskId)) return;
    setActionStatus(
      selectedTaskIsAgentMode()
        ? "验证字段已确认，正在继续 PMML 打分测试。"
        : "验证字段已确认，下一步点右侧「运行」做 PMML 打分测试。",
      "success",
    );
    if (selectedTaskIsAgentMode()) {
      const input = $("agentComposerInput");
      input.value = "继续";
      await startAgentValidation();
    }
  } catch (error) {
    button.disabled = false;
    if (status) status.textContent = error?.message || "字段确认失败";
    // B-line: in Agent mode the backend also posts a diagnosis card with
    // ways forward; show it now instead of on the next poll.
    if (!parentTaskId && isWorkbenchTaskId(taskId) && selectedTaskIsAgentMode()) {
      void loadAgentMessages(taskId).catch(reportUiError);
    }
    throw error;
  }
}

if (typeof document !== "undefined") {
  document.addEventListener("click", (event) => {
    if (!event.target?.closest?.("[data-validation-contract-close]")) return;
    taskSession.panels.contract.loadVersion += 1;
    renderValidationInputContract(null, {
      panelId: "batchValidationContractPanel",
      parentTaskId: taskSession.taskId,
    });
  });
  document.addEventListener("submit", (event) => {
    const form = event.target?.closest?.("#validationContractForm");
    if (!form) return;
    event.preventDefault();
    runAction(() => submitValidationInputContract(form), {
      actionId: "validationContract",
      busyText: "正在确认验证字段…",
    });
  });
}

function renderValidationResult(result) {
  if (!result?.status) return;
  setActionStatus(
    usesPmmlScoringWorkflow() ? "PMML 打分测试已提交执行。" : "Notebook 已提交执行。",
    "busy",
  );
}

function evidenceEmpty(id, message) {
  const element = $(id);
  if (!element) return;
  element.className = "result-summary empty";
  element.textContent = message;
}

function reproducibilityEmptyMessage(task = taskSession.task) {
  if (usesPmmlScoringWorkflow(task)) {
    const stage = taskFailureStage(task);
    if (stage === "notebook") return "PMML打分测试失败，检查 PMML 文件和输入字段后重新运行。";
    if (stage === "scan") return "材料完备性验证未通过，暂不展示 PMML 打分证据。";
    return "暂无 PMML 打分证据，完成 PMML 全量评分后展示结果";
  }
  const stage = taskFailureStage(task);
  if (stage === "notebook") {
    return "模型可复现性验证失败，修复 Notebook 后重新运行该阶段。";
  }
  if (stage === "scan") {
    return "材料完备性验证未通过，暂不展示分数一致性。";
  }
  return "暂无分数一致性证据，运行完建模代码后展示结果";
}

function metricPreviewEmptyMessage(task = taskSession.task) {
  const stage = taskFailureStage(task);
  if (stage === "notebook") {
    return usesPmmlScoringWorkflow(task)
      ? "PMML打分测试未通过，暂不展示效果&稳定性指标。"
      : "模型可复现性验证未通过，暂不展示效果&稳定性指标。";
  }
  if (stage === "metrics") {
    return "模型效果&稳定性验证失败，修复后重新生成指标概览。";
  }
  if (stage === "scan") {
    return "材料完备性验证未通过，暂不展示效果&稳定性指标。";
  }
  return "效果&稳定性验证完成后展示";
}

function renderMetricPreviewEmpty(message = metricPreviewEmptyMessage()) {
  const element = $("metricPreview");
  if (!element) return;
  element.innerHTML = `<div class="result-summary empty">${escapeHtml(message)}</div>`;
}

function resetEvidenceSummaries() {
  taskSession.panels.notebook.steps = [];
  evidenceEmpty("reproducibilitySummary", reproducibilityEmptyMessage());
  renderMetricPreviewEmpty();
  resetReproducibilityRenderSignatures();
  renderWorkflowStepper();
}

function normalizeNotebookSteps(notebookSteps = [], notebookCells = []) {
  const steps = Array.isArray(notebookSteps) ? notebookSteps : [];
  const cells = Array.isArray(notebookCells) ? notebookCells : [];
  if (!cells.length) return steps;
  const cellsByIndex = new Map(cells.map((cell) => [Number(cell?.cell_index), cell]));
  return steps.map((step) => {
    const id = String(step?.id || "");
    const cellIndexes = Array.isArray(step?.cell_indexes) ? step.cell_indexes : [];
    if (!step?.system || !id.startsWith("system-") || cellIndexes.length <= 1) return step;

    let latestCell = null;
    let latestCellIndex = null;
    let latestSourcePreview = null;
    cellIndexes.forEach((cellIndex, index) => {
      const numericIndex = Number(cellIndex);
      if (!Number.isFinite(numericIndex)) return;
      const cell = cellsByIndex.get(numericIndex);
      if (!cell || (cell.step_id && cell.step_id !== id)) return;
      if (latestCellIndex !== null && numericIndex < latestCellIndex) return;
      latestCell = cell;
      latestCellIndex = numericIndex;
      latestSourcePreview = Array.isArray(step.source_previews) ? step.source_previews[index] : null;
    });
    if (!latestCell || latestCellIndex === null) return step;

    const normalized = {
      ...step,
      status: latestCell.status || step.status,
      started_at: latestCell.started_at ?? step.started_at,
      ended_at: latestCell.ended_at ?? step.ended_at,
      elapsed_seconds: latestCell.elapsed_seconds ?? null,
      cell_count: 1,
      cell_indexes: [latestCellIndex],
    };
    if (latestSourcePreview !== null && latestSourcePreview !== undefined) {
      normalized.source_previews = [latestSourcePreview];
    }
    return normalized;
  });
}

function renderNotebookSteps(notebookSteps = [], notebookCells = []) {
  taskSession.panels.notebook.steps = mergePendingSystemSteps(normalizeNotebookSteps(notebookSteps, notebookCells));
  renderReproducibilitySectionVisibility();
  renderMetricSectionVisibility();
  renderWorkflowStepper();
}

function formatScoreValue(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  if (!Number.isFinite(number)) return "-";
  return number.toFixed(6);
}

function reproducibilityStatusLabel(status) {
  if (status === "pass") return "一致";
  if (status === "fail") return "不一致";
  if (status === "review") return "需复核";
  return status || "未知";
}

function reproducibilityStatusClass(status) {
  if (status === "pass") return "repro-status-pass";
  if (status === "fail") return "repro-status-fail";
  if (status === "review") return "repro-status-review";
  return "";
}

function reproducibilityEvidenceSignature(reproducibility = {}, summary = {}, rows = []) {
  return JSON.stringify({
    status: summary.status || "",
    sample_size: reproducibility.sample_size ?? null,
    seed: reproducibility.seed ?? null,
    mismatch_count: summary.mismatch_count ?? null,
    max_abs_diff: summary.max_abs_diff ?? null,
    rows: rows.map((row) => ({
      row_index: row.row_index ?? null,
      score_code_model: row.score_code_model ?? null,
      score_submitted_pmml: row.score_submitted_pmml ?? null,
      abs_diff: row.abs_diff ?? null,
      matched: row.matched ?? null,
    })),
  });
}

function currentReproducibilityTaskId() {
  return taskSession.taskId || "unselected";
}

function rememberScoreEvidence(kind, data, taskId) {
  const metrics = taskSession.panels.metrics;
  const populated = data && Object.keys(data).length;
  // Polls can arrive empty between populated ones; keep what this model showed.
  if (!populated && metrics.scoreEvidence?.taskId === taskId) return;
  const next = populated ? { kind, taskId, data } : null;
  if (JSON.stringify(next) === JSON.stringify(metrics.scoreEvidence)) return;
  metrics.scoreEvidence = next;
  // The sections on screen may still be another model's while a switch loads.
  if (metrics.tableSections.length && metrics.sectionsOwnerId === taskId) renderMetricPreview();
}

function renderPmmlScoringEvidence(scoring = {}) {
  const element = $("reproducibilitySummary");
  if (!element) return;
  const taskId = currentReproducibilityTaskId();
  rememberScoreEvidence("pmml", scoring, workbenchTaskId());
  if (!scoring || Object.keys(scoring).length === 0) {
    const emptyMessage = reproducibilityEmptyMessage();
    evidenceEmpty("reproducibilitySummary", emptyMessage);
    renderSignatures.reproducibilityTaskId = taskId;
    renderSignatures.reproducibilityEvidence = "";
    renderSignatures.reproducibilityEmpty = emptyMessage;
    return;
  }
  const evidenceSignature = JSON.stringify({
    status: scoring.status || "",
    input_row_count: scoring.input_row_count ?? null,
    success_count: scoring.success_count ?? null,
    failure_count: scoring.failure_count ?? null,
    null_count: scoring.null_count ?? null,
    non_finite_count: scoring.non_finite_count ?? null,
    output_field: scoring.output_field || "",
    engine: scoring.engine || "",
    elapsed_seconds: scoring.elapsed_seconds ?? null,
    rows_per_second: scoring.rows_per_second ?? null,
    bounded_errors: scoring.bounded_errors || [],
  });
  if (
    renderSignatures.reproducibilityTaskId === taskId
    && renderSignatures.reproducibilityEvidence === evidenceSignature
  ) {
    return;
  }
  const passed = scoring.status === "pass";
  const statusClass = passed ? "repro-status-pass" : "repro-status-fail";
  const errors = Array.isArray(scoring.bounded_errors) ? scoring.bounded_errors : [];
  const errorsHtml = errors.length
    ? `<div class="result-summary error-detail">${errors.slice(0, 5).map((error) => `<div>${escapeHtml(error)}</div>`).join("")}</div>`
    : "";
  const elapsed = Number(scoring.elapsed_seconds);
  const throughput = Number(scoring.rows_per_second);
  element.className = "result-summary";
  element.innerHTML = [
    '<div class="summary-grid">',
    `<div class="summary-item ${statusClass}"><span>状态</span><strong>${passed ? "通过" : "失败"}</strong></div>`,
    `<div class="summary-item"><span>全量样本</span><strong>${escapeHtml(scoring.input_row_count ?? "-")}</strong></div>`,
    `<div class="summary-item"><span>成功评分</span><strong>${escapeHtml(scoring.success_count ?? "-")}</strong></div>`,
    `<div class="summary-item"><span>失败评分</span><strong>${escapeHtml(scoring.failure_count ?? 0)}</strong></div>`,
    `<div class="summary-item"><span>空值 / 非有限值</span><strong>${escapeHtml(scoring.null_count ?? 0)} / ${escapeHtml(scoring.non_finite_count ?? 0)}</strong></div>`,
    `<div class="summary-item"><span>输出字段</span><strong>${escapeHtml(scoring.output_field || "-")}</strong></div>`,
    `<div class="summary-item"><span>批量引擎</span><strong>${escapeHtml(scoring.engine || "-")}</strong></div>`,
    `<div class="summary-item"><span>耗时 / 吞吐</span><strong>${Number.isFinite(elapsed) ? `${elapsed.toFixed(2)}s` : "-"} / ${Number.isFinite(throughput) ? `${Math.round(throughput)} 行/s` : "-"}</strong></div>`,
    "</div>",
    errorsHtml,
  ].join("");
  renderSignatures.reproducibilityTaskId = taskId;
  renderSignatures.reproducibilityEvidence = evidenceSignature;
  renderSignatures.reproducibilityEmpty = "";
}

function renderReproducibilityEvidence(reproducibility = {}) {
  const summary = reproducibility?.summary || {};
  const rows = Array.isArray(reproducibility?.rows) ? reproducibility.rows : [];
  const element = $("reproducibilitySummary");
  const taskId = currentReproducibilityTaskId();
  rememberScoreEvidence("reproducibility", reproducibility, workbenchTaskId());
  if (!summary || Object.keys(summary).length === 0) {
    const emptyMessage = reproducibilityEmptyMessage();
    // While polling an active run, evidence payloads may transiently arrive
    // empty between populated ones (different backend writers update at
    // different times). Don't clobber a chart we've already rendered for
    // THIS task — that would let the next populated poll re-trigger the
    // precision-bar CSS entry animation, causing the bars to "keep
    // bouncing" each second.
    if (
      !taskFailedDuringNotebook(taskSession.task)
      && renderSignatures.reproducibilityEvidence
      && renderSignatures.reproducibilityTaskId === taskId
    ) {
      return;
    }
    if (
      !renderSignatures.reproducibilityEvidence
      && emptyMessage === renderSignatures.reproducibilityEmpty
      && renderSignatures.reproducibilityTaskId === taskId
    ) {
      return;
    }
    evidenceEmpty("reproducibilitySummary", emptyMessage);
    renderSignatures.reproducibilityTaskId = taskId;
    renderSignatures.reproducibilityEvidence = "";
    renderSignatures.reproducibilityEmpty = emptyMessage;
    return;
  }
  const evidenceSignature = reproducibilityEvidenceSignature(reproducibility, summary, rows);
  if (
    renderSignatures.reproducibilityTaskId === taskId
    && renderSignatures.reproducibilityEvidence === evidenceSignature
  ) {
    return;
  }
  // Animation policy: play the precision-bar entry animation only on the
  // FIRST populated render for a given task. Subsequent rebuilds caused by
  // real data drift (rows changed, summary updated) still rebuild the DOM
  // but with `data-animation="none"` so the bars do not visually replay.
  const shouldAnimatePrecisionChart = renderSignatures.reproducibilityAnimatedTaskId !== taskId;
  const maxDiff = rows.reduce((current, row) => {
    const diff = row.abs_diff === null || row.abs_diff === undefined ? Number.NaN : Number(row.abs_diff);
    return Number.isFinite(diff) ? Math.max(current, diff) : current;
  }, 0);
  const rowLimit = 10;
  const rowItems = rows.slice(0, rowLimit).map((row) => {
    const diff = row.abs_diff === null || row.abs_diff === undefined ? Number.NaN : Number(row.abs_diff);
    const diffWidth = maxDiff > 0 && Number.isFinite(diff)
      ? Math.max(2, Math.min(100, (diff / maxDiff) * 100))
      : 0;
    return [
      `<div class="score-compare-row ${row.matched ? "matched" : "mismatched"}">`,
      `<span>${escapeHtml(row.row_index ?? "-")}</span>`,
      `<strong>${escapeHtml(formatScoreValue(row.score_code_model))}</strong>`,
      `<strong>${escapeHtml(formatScoreValue(row.score_submitted_pmml))}</strong>`,
      '<span class="score-diff-cell">',
      `<span>${escapeHtml(formatScoreValue(row.abs_diff))}</span>`,
      '<span class="score-diff-track" aria-hidden="true">',
      `<span class="score-diff-bar" style="width: ${diffWidth}%"></span>`,
      "</span>",
      "</span>",
      "</div>",
    ].join("");
  });
  const shouldShowRows = summary.status !== "pass";
  const rowsHtml = !shouldShowRows
    ? ""
    : rows.length
    ? [
        '<div class="score-compare-list">',
        '<div class="score-compare-row score-compare-head">',
        "<span>行号</span>",
        "<span>代码模型分</span>",
        "<span>PMML 分</span>",
        "<span>绝对差</span>",
        "</div>",
        ...rowItems,
        rows.length > rowLimit ? `<small>仅展示前 ${rowLimit} 行，共 ${rows.length} 行。</small>` : "",
        "</div>",
      ].join("")
    : '<div class="result-summary empty">暂无明细行。</div>';
  const precisionChartHtml = renderPrecisionConsistencyChart(rows, {
    animate: shouldAnimatePrecisionChart,
  });
  const statusClass = ["summary-item", reproducibilityStatusClass(summary.status)]
    .filter(Boolean)
    .join(" ");
  element.className = "result-summary";
  element.innerHTML = [
    '<div class="summary-grid">',
    `<div class="${statusClass}"><span>状态</span><strong>${escapeHtml(reproducibilityStatusLabel(summary.status))}</strong></div>`,
    `<div class="summary-item"><span>抽样行数</span><strong>${escapeHtml(reproducibility.sample_size ?? "-")}</strong></div>`,
    `<div class="summary-item"><span>6位小数不一致条数</span><strong>${escapeHtml(summary.mismatch_count ?? 0)}</strong></div>`,
    `<div class="summary-item"><span>最大绝对差</span><strong>${escapeHtml(formatScoreValue(summary.max_abs_diff))}</strong></div>`,
    "</div>",
    precisionChartHtml,
    rowsHtml,
  ].join("");
  renderSignatures.reproducibilityTaskId = taskId;
  renderSignatures.reproducibilityEvidence = evidenceSignature;
  renderSignatures.reproducibilityEmpty = "";
  if (shouldAnimatePrecisionChart) {
    renderSignatures.reproducibilityAnimatedTaskId = taskId;
  }
}

function renderEvidence(evidence = {}) {
  renderReproducibilitySectionVisibility();
  if (evidence.scan && Object.keys(evidence.scan).length > 0) {
    renderScanResult(evidence.scan, evidence.notebook_cells || []);
  } else {
    renderNotebookSteps(evidence.notebook_steps || [], evidence.notebook_cells || []);
  }
  if (usesPmmlScoringWorkflow()) {
    renderPmmlScoringEvidence(evidence.pmml_scoring || {});
  } else {
    renderReproducibilityEvidence(evidence.reproducibility || {});
  }
  if (selectedTaskIsAgentMode()) {
    lastAgentRenderSignature = null;
    renderAgentConversation();
  }
}

async function loadTaskEvidence(taskId = workbenchTaskId(), { loadContract = true, throwOnError = false } = {}) {
  if (taskId && !isWorkbenchTaskId(taskId)) return;
  if (!taskId || blindCustodyOnlyTask(taskSession.task) || (usesAgentValidationWorkbench(taskSession.task) && taskId === taskSession.taskId)) {
    resetEvidenceSummaries();
    return;
  }
  const request = taskRequests.begin("evidence");
  try {
    const evidence = await api(`/api/tasks/${taskId}/evidence`, { signal: request.signal });
    if (!taskRequests.accepts(request) || !isWorkbenchTaskId(taskId)) return;
    renderEvidence(evidence || {});
    if (loadContract) await loadValidationInputContract(taskId);
  } catch (error) {
    if (taskRequests.accepts(request) && !notebookReproducibilityComplete(workbenchTask())) {
      resetEvidenceSummaries();
    }
    if (throwOnError && taskRequests.accepts(request)) throw error;
  } finally {
    taskRequests.finish(request);
  }
}

function renderActionError(actionId, message) {
  const summaryId = {
    scan: "scanSummary",
    notebook: "reproducibilitySummary",
  }[actionId];
  if (!summaryId) return;
  $(summaryId).className = "result-summary error";
  $(summaryId).innerHTML = `<strong>操作失败。</strong><span>${escapeHtml(message)}</span>`;
  if (actionId === "scan") updateAgentScanSectionVisibility();
}

function scanSummaryHasResult() {
  const scanSummary = $("scanSummary");
  return Boolean(scanSummary && !scanSummary.classList.contains("empty") && scanSummary.textContent.trim());
}

function updateAgentScanSectionVisibility() {
  const scanSection = $("scanSection");
  if (!scanSection) return;
  // Driver tasks (data_join / feature / modeling) never use the validation
  // scan→notebook→metrics flow — they drive everything through the conversation +
  // plan rail. Hide the scan section entirely so a manual driver task doesn't show
  // a dead "点击扫描材料开始" prompt with no scan button to click.
  if (taskUsesPlanRail(taskSession.task)) {
    scanSection.classList.add("hidden");
    return;
  }
  if (!selectedTaskIsAgentMode(workbenchTask())) {
    scanSection.classList.remove("hidden");
    return;
  }
  const hasScanResult = scanSummaryHasResult() || $("notebookTrustPanel")?.hidden === false;
  scanSection.classList.toggle("hidden", !hasScanResult);
}

function updateAgentReportSectionVisibility() {
  const reportSection = $("reportSection");
  if (!reportSection) return;
  const hasReportMessages = ["agentReportLeadMessages", "agentReportMessages"]
    .some((targetId) => Boolean($(targetId)?.children.length));
  reportSection.setAttribute("aria-hidden", hasReportMessages ? "false" : "true");
}

function renderStoredStateSummaries() {
  renderReproducibilitySectionVisibility();
  renderMetricSectionVisibility();
  const scanEmptyText = taskSession.taskId ? "点击\"扫描材料\"开始" : "选择任务后点击\"扫描材料\"开始";
  $("scanSummary").className = "result-summary empty";
  $("scanSummary").textContent = selectedTaskIsAgentMode() ? "" : scanEmptyText;
  taskSession.panels.contract.loadVersion += 1;
  renderValidationInputContract(null);
  renderValidationInputContract(null, { panelId: "batchValidationContractPanel" });
  updateAgentScanSectionVisibility();
  resetEvidenceSummaries();
  updateAgentReportSectionVisibility();
  renderTaskSnapshot();
}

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
  modelMonitoringPanel.renderAvailability();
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
  modelMonitoringPanel.renderAvailability();
  historicalReplayController.render();
  riskContextPanel.render();
  institutionAdapterPanel.render();
  operationsExtensionsPanel.render();
  collectionWorkspaceController.render();
  renderPetState();
  updateAgentSendDisabled();
}

function renderAgentModelOptions() {
  const select = $("agentModelSelect");
  if (!select) return;
  const enabledModels = llmSettings.enabled_models || [];
  const configureModel = $("configureAgentModelButton");
  if (configureModel) configureModel.hidden = enabledModels.length > 0;
  syncComposerModelControl(select, enabledModels.length > 0);
  const preferred = agentPreferredModelId(enabledModels);
  const signature = JSON.stringify({
    default_model_id: llmSettings.default_model_id || "",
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

function agentPreferredModelId(enabledModels = llmSettings.enabled_models || []) {
  const enabledIds = new Set(
    enabledModels
      .map((model) => model.model_id || "")
      .filter(Boolean),
  );
  if (agentSelectedModelId && enabledIds.has(agentSelectedModelId)) return agentSelectedModelId;
  if (llmSettings.default_model_id && enabledIds.has(llmSettings.default_model_id)) {
    return llmSettings.default_model_id;
  }
  return enabledModels.find((model) => model.model_id)?.model_id || "";
}

function setAgentComposerNotice(message = "", kind = "info") {
  const notice = $("agentComposerNotice");
  if (!notice) return;
  if (!message) clearActionStatusOverride();
  notice.textContent = message || "";
  notice.className = `agent-composer-notice ${message ? kind : ""}`.trim();
  notice.setAttribute("role", kind === "error" ? "alert" : "status");
  notice.setAttribute("aria-live", kind === "error" ? "assertive" : "polite");
  requestAnimationFrame(syncAgentComposerClearance);
}

function agentModelUnavailableMessage() {
  const enabledModels = llmSettings.enabled_models || [];
  if (enabledModels.length === 0) return AGENT_NO_ENABLED_MODEL_MESSAGE;
  const selectedId = $("agentModelSelect")?.value || "";
  if (!selectedId) return AGENT_NO_SELECTED_MODEL_MESSAGE;
  return "";
}

function agentModelConfigurationErrorMessage(error) {
  const code = errorCode(error);
  if (["llm_no_enabled_model", "llm_selected_model_unavailable", "llm_model_configuration_incomplete"].includes(code)) return describeError(error, { localize: false });
  if (code) return "";
  // One-version compatibility with plain-text errors from older servers.
  const message = String(error?.message || error || "");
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

function showAgentModelGuidance(message) {
  if (!message) return false;
  setAgentComposerNotice(message, "error");
  setActionStatusOverride(message, "error");
  (llmSettings.enabled_models?.length ? $("agentModelSelect") : $("configureAgentModelButton"))?.focus();
  return true;
}

function renderAgentEffortPreference() {
  const select = $("agentEffortSelect");
  if (!select) return;
  agentSelectedEffort = normalizeAgentEffort(agentSelectedEffort);
  if (select.value !== agentSelectedEffort) select.value = agentSelectedEffort;
}

function renderAgentAcceptanceModePreference() {
  const select = $("agentAcceptanceModeSelect");
  if (!select) return;
  agentAcceptanceMode = normalizeAgentAcceptanceMode(agentAcceptanceMode);
  if (select.value !== agentAcceptanceMode) select.value = agentAcceptanceMode;
  const chip = select.closest(".agent-composer-acceptance");
  if (chip) chip.dataset.acceptanceMode = agentAcceptanceMode;
  // Relabel the auto-accept option per task type so the chip reads naturally for the
  // current flow (自动拼接/分析/建模) instead of always "自动审查".
  const autoOption = select.querySelector('option[value="auto_accept"]');
  if (autoOption) autoOption.textContent = autoAcceptLabel(taskSession.task?.task_type);
}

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

function requestAgentConversationScrollToLatest() {
  if (!selectedTaskIsAgentMode()) return;
  if (taskSession.panels.reportDraft.expanded) return;
  if (taskSession.panels.scroll.suppressAutoScrollTaskId === taskSession.taskId) return;
  if (!agentAutoScrollFollows) return;
  const scrollContent = $("resultScrollContent");
  if (!scrollContent) return;
  if (agentAutoScrollFrame !== null) {
    window.cancelAnimationFrame(agentAutoScrollFrame);
  }
  agentAutoScrollFrame = window.requestAnimationFrame(() => {
    agentAutoScrollFrame = null;
    scrollContent.scrollTo({ top: scrollContent.scrollHeight, behavior: "auto" });
    if (typeof scheduleTaskHeroGlassState === "function") scheduleTaskHeroGlassState();
  });
}

const reportDraftState = createReportDraftState({ api, onChange: updateReportDraftSaveStatus });
// D13 (batch 6a): the report draft is a card in the conversation, and 展开全文
// opens that same element as an editing layer over the conversation, so there
// is one editor for one edit buffer. Its open/owner/signature state is
// taskSession.panels.reportDraft.

function updateReportDraftSaveStatus(taskId, entry) {
  if (taskId !== workbenchTaskId()) return;
  const panel = $("reportDraftWorkspace");
  const status = panel?.querySelector("[data-report-draft-save-status]");
  if (status) status.textContent = entry.confirming ? "正在确认报告 · 编辑已暂停" : entry.status;
  const feedback = panel?.querySelector("[data-report-draft-feedback]");
  if (feedback) feedback.innerHTML = reportDraftFeedbackHtml(entry);
  const confirm = panel?.querySelector("[data-report-draft-confirm]");
  if (confirm) confirm.disabled = Boolean(entry.conflict || entry.pending || entry.confirming);
  panel?.querySelectorAll("[data-report-draft-key]").forEach((field) => { field.readOnly = Boolean(entry.confirming); });
  panel?.querySelectorAll("[data-report-draft-save], [data-report-draft-revise], [data-report-draft-resolve]").forEach((button) => { button.disabled = Boolean(entry.confirming); });
}

// restoreFocus: a user open/close (button, Esc) moves focus; a close forced by
// a task or model switch leaves focus where the user put it.
function setReportDraftExpanded(open, { restoreFocus = false } = {}) {
  const panel = $("reportDraftWorkspace");
  const next = Boolean(open) && Boolean(panel) && !panel.hidden;
  if (next === taskSession.panels.reportDraft.expanded && panel?.classList.contains("is-expanded") === next) return;
  taskSession.panels.reportDraft.expanded = next;
  if (!panel) return;
  panel.classList.toggle("is-expanded", next);
  $("resultWorkspace")?.classList.toggle("report-layer-open", next);
  const expand = panel.querySelector("[data-report-draft-expand]");
  if (expand) {
    expand.textContent = next ? "收起" : "展开全文";
    expand.setAttribute("aria-expanded", String(next));
  }
  if (next) {
    setReportCardMoreOpen(panel, true);
    panel.querySelectorAll(".report-card-row.is-editing").forEach((row) => row.classList.remove("is-editing"));
  } else {
    refreshReportCardPreviews(panel);
  }
  placeReportDraftCard();
  if (!restoreFocus) return;
  if (next) panel.querySelector("[data-report-draft-key]")?.focus({ preventScroll: true });
  else panel.querySelector("[data-report-draft-expand]")?.focus({ preventScroll: true });
}

function setReportCardMoreOpen(panel, open) {
  const more = panel?.querySelector("[data-report-card-more]");
  if (more) more.hidden = !open;
  panel?.querySelector("[data-report-card-more-toggle]")?.setAttribute("aria-expanded", String(open));
}

function refreshReportCardPreviews(panel) {
  panel?.querySelectorAll("[data-report-card-row]").forEach((row) => {
    const field = row.querySelector("[data-report-draft-key]");
    const preview = row.querySelector("[data-report-card-preview]");
    if (!field || !preview) return;
    preview.innerHTML = reportDraftPreviewHtml(field.value);
    row.toggleAttribute("data-empty", !String(field.value || "").trim());
  });
}

function beginReportCardEdit(row) {
  if (!row || taskSession.panels.reportDraft.expanded) return;
  row.classList.add("is-editing");
  const field = row.querySelector("[data-report-draft-key]");
  if (!field) return;
  field.focus();
  const end = String(field.value || "").length;
  field.setSelectionRange?.(end, end);
}

function endReportCardEdit(row) {
  if (!row?.classList.contains("is-editing")) return;
  row.classList.remove("is-editing");
  refreshReportCardPreviews(row.closest("[data-report-draft-table]"));
}

// Parked beside the conversation while the timeline is rebuilt (rebuilding
// clears the message buckets), then slotted back under the latest draft
// message; an edit in progress keeps its caret.
// Moving a focused field blurs it (except with moveBefore). While the card
// moves, the blur is not "leaving the field": the focused field, its caret and
// the open item are remembered and restored once the card is back in place.
let reportCardRelocating = false;
let reportCardFocusMemo = null;

function rememberReportCardFocus(panel) {
  const active = document.activeElement;
  if (!active || !panel.contains(active) || active === panel) return;
  reportCardFocusMemo = {
    key: active.dataset?.reportDraftKey || "",
    selector: active.matches?.("[data-report-draft-expand]") ? "[data-report-draft-expand]" : "",
    selection: typeof active.selectionStart === "number" ? [active.selectionStart, active.selectionEnd] : null,
    editingRow: active.closest(".report-card-row.is-editing")?.dataset.reportCardRow || "",
  };
}

function moveReportCard(panel, parent, before = null) {
  reportCardRelocating = true;
  try {
    if (typeof parent.moveBefore === "function" && panel.isConnected && parent.isConnected) {
      parent.moveBefore(panel, before);
    } else {
      parent.insertBefore(panel, before);
    }
  } finally {
    reportCardRelocating = false;
  }
}

function restoreReportCardFocus(panel) {
  const memo = reportCardFocusMemo;
  reportCardFocusMemo = null;
  if (!memo || !panel.isConnected) return;
  const row = memo.editingRow
    ? panel.querySelector(`[data-report-card-row="${CSS.escape(memo.editingRow)}"]`)
    : null;
  row?.classList.add("is-editing");
  const target = memo.key
    ? panel.querySelector(`[data-report-draft-key="${CSS.escape(memo.key)}"]`)
    : memo.selector ? panel.querySelector(memo.selector) : null;
  if (!target || document.activeElement === target) return;
  target.focus({ preventScroll: true });
  if (memo.selection) target.setSelectionRange?.(memo.selection[0], memo.selection[1]);
}

function parkReportDraftCard() {
  const panel = $("reportDraftWorkspace");
  const home = $("resultWorkspace");
  if (!panel || !home || taskSession.panels.reportDraft.expanded || panel.parentElement === home) return;
  rememberReportCardFocus(panel);
  moveReportCard(panel, home, $("resultScrollContent"));
}

function placeReportDraftCard() {
  const panel = $("reportDraftWorkspace");
  if (!panel) return;
  const home = $("resultWorkspace");
  const slot = $("resultScrollContent")?.querySelector("[data-report-draft-slot]");
  const target = taskSession.panels.reportDraft.expanded ? home : !panel.hidden && slot ? slot : home;
  if (target && panel.parentElement !== target) {
    if (!reportCardFocusMemo) rememberReportCardFocus(panel);
    if (target === home) moveReportCard(panel, home, $("resultScrollContent"));
    else moveReportCard(panel, target, null);
  }
  restoreReportCardFocus(panel);
}

function renderReportDraftWorkspace({ force = false } = {}) {
  const enabled = workbenchTask()?.task_type === "validation" && selectedTaskIsAgentMode();
  const panel = $("reportDraftWorkspace");
  if (!panel) return;
  if (!enabled) {
    taskSession.panels.reportDraft.cardTaskId = "";
    if (taskSession.panels.reportDraft.expanded) setReportDraftExpanded(false);
    panel.hidden = true;
    return;
  }
  const taskId = workbenchTaskId();
  const taskMessages = taskSession.messages.filter((item) => !item.task_id || item.task_id === taskId);
  const pendingId = latestPendingReportDraftMessageId(taskMessages);
  const message = [...taskMessages].reverse().find((item) => item.stage === "word_conclusion_draft" && hasReportDraftValues(item.metadata?.draft_values));
  const cached = reportDraftState.get(taskId);
  const pending = Boolean(message && message.id === pendingId);
  const latestReportEvent = [...taskMessages].reverse().find((item) =>
    ["word_conclusion_draft", "word_conclusion_confirmed"].includes(item.stage));
  // Another window may confirm a draft while this window still has edits.
  // Keep those edits reachable, with confirmation disabled, until copied or redrafted.
  const retained = !pending && cached?.dirty;
  const editable = pending || retained;
  const entry = pending ? reportDraftState.receive(taskId, message) : retained ? cached : null;
  // Evidence renders before messages load during a model switch. Missing messages
  // are a loading state; only an explicit confirmation can retire local edits.
  if (retained && latestReportEvent?.stage === "word_conclusion_confirmed") {
    entry.conflict = { unavailable: true };
    entry.status = "草稿已确认或撤回 · 当前修改仍保留";
  }
  const values = entry?.values || message?.metadata?.draft_values || {};
  if (taskSession.panels.reportDraft.cardTaskId !== taskId) {
    taskSession.panels.reportDraft.cardTaskId = taskId;
    if (taskSession.panels.reportDraft.expanded) setReportDraftExpanded(false);
  }
  // No draft yet: there is no card (the conversation shows the progress).
  panel.hidden = !message;
  const signature = JSON.stringify([taskId, message?.id, editable, entry?.messageId, entry?.revision]);
  if (force || signature !== taskSession.panels.reportDraft.renderedSignature) {
    const title = workbenchTask()?.model_name || "当前模型";
    panel.innerHTML = message
      ? reportDraftCardHtml(values, {
        editable,
        taskId,
        state: entry,
        title,
        expanded: taskSession.panels.reportDraft.expanded,
        revision: entry?.revision ?? message.metadata.report_revision,
        messageId: entry?.messageId || message.id,
      })
      : "";
    taskSession.panels.reportDraft.renderedSignature = signature;
  }
  if (entry) updateReportDraftSaveStatus(taskId, entry);
  if (entry && !entry.dirty && !entry.pending) {
    let changed = false;
    panel.querySelectorAll("[data-report-draft-key]").forEach((field) => {
      const value = String(entry.values[field.dataset.reportDraftKey] || "");
      if (field.value !== value) {
        field.value = value;
        changed = true;
      }
    });
    if (changed) refreshReportCardPreviews(panel);
  }
}

function currentEmptyConversationAction() {
  return emptyConversationAction({ task: workbenchTask(), parent: taskSession.task,
    messages: taskSession.messages,
    loaded: taskSession.messagesLoaded,
    modelSettingsLoaded: llmSettingsLoaded, hasModel: Boolean(llmSettings.enabled_models?.length),
    busy: selectedTaskIsBusy(), batch: validationBatchPanelController.batchPayload(taskSession.taskId),
    batchStarting: Boolean(agentBatchAutoRunPromise),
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
  if (action === "configure") { openLLMSettingsDialog(); return; }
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

function renderAgentConversation() {
  renderEmptyConversationAction();
  renderReportDraftWorkspace();
  const panel = $("agentConversationPanel");
  const composer = $("agentComposer");
  const workspace = $("resultWorkspace");
  if (!panel) return;
  strategyCandidateLabController.renderAvailability();
  const isAgent = selectedTaskIsAgentMode();
  const showManualRiskIntake = selectedTaskNeedsManualRiskIntake();
  if (!isAgent) syncAgentEvidenceCards({ isAgent: false });
  // Driver tasks (data_join / feature / modeling) show the same conversation +
  // controls in BOTH modes. Manual = the user operates the controls (no free-text
  // composer, no LLM); agent = an LLM operates them + free-text composer.
  const showConversation = isAgent || taskUsesPlanRail(taskSession.task);
  panel.classList.toggle("hidden", !showConversation);
  panel.setAttribute("aria-hidden", showConversation ? "false" : "true");
  composer?.classList.toggle("hidden", !(isAgent || showManualRiskIntake));
  composer?.classList.toggle("manual-risk-intake", showManualRiskIntake);
  composer?.setAttribute("aria-hidden", isAgent || showManualRiskIntake ? "false" : "true");
  workspace?.classList.toggle("agent-composer-active", isAgent || showManualRiskIntake);
  const composerInput = $("agentComposerInput");
  if (composerInput) {
    // V3 UI-6: the Agent's suggested reply for this turn shows as the
    // placeholder and → takes it; otherwise the plain prompt (not takeable).
    const suggestion = isAgent && !showManualRiskIntake && typeof latestSuggestedReply === "function"
      ? latestSuggestedReply(taskSession.messages)
      : "";
    if (composerInput.dataset) composerInput.dataset.suggestion = suggestion;
    composerInput.placeholder = suggestion || (showManualRiskIntake
      ? "输入分析类型或材料口径"
      : "输入执行步骤或问题");
  }
  syncRiskMaterialUploadControl();
  renderAgentAcceptanceModePreference();
  renderAgentModelOptions();
  renderAgentEffortPreference();
  renderAgentQuickReplies();
  workbenchChrome.setThreadFilterAvailable(showConversation && isAgent, taskSession.taskId);
  requestAnimationFrame(syncAgentComposerClearance);
  panel.classList.remove("driver-analysis-mode");
  panel.setAttribute("aria-label", "Agent 对话");
  // Manual mode for a driver task is a TOOL, not a conversation: render the step
  // outputs as analysis panels (no speaker labels / chat bubbles) and put the gate
  // confirm controls in the step rail — exactly like 模型验证 manual mode. Only agent
  // mode is a genuine LLM conversation; keeping manual mode conversation-free is what
  // proves the agent-mode dialogue isn't pre-written.
  if (showConversation && !isAgent && taskUsesPlanRail(taskSession.task)) {
    lastAgentTimelineMessages = [];
    lastAgentRenderSignature = null;
    lastAgentStructuralSignature = null;
    renderDriverManualAnalysis(taskSession.messages);
    planRailController.resetFetchThrottle(taskSession.taskId, { invalidate: false });
    renderWorkflowStepper({ force: true });
    return;
  }
  // Any render that is NOT the driver-manual path leaves #agentMessages in a
  // different state (agent timeline buckets, or emptied). Drop the manual-analysis
  // cache so a later switch back into a manual driver task rebuilds it even if the
  // messages are byte-identical to the last manual render.
  lastDriverManualAnalysisSignature = null;
  if (!showConversation) {
    taskSession.replaceMessages(taskRequests.capture(), []);
    lastAgentRenderSignature = null;
    lastAgentStructuralSignature = null;
    lastAgentTimelineMessages = [];
    resetAgentTypingState();
    clearAgentStageMessages();
    restoreResultScrollDefaultOrder();
    syncConversationResultFolds();
    return;
  }
  // Resource refreshes and typing ticks share this renderer. Keep receipt
  // revisions separate from display state so unchanged history and edits
  // retain their DOM carrier.
  freezeAgentSectionSnapshotsForReruns();
  syncAgentEvidenceCards({
    isAgent,
    snapshots: taskFrozenSectionSnapshots.get(workbenchTaskId()) || [],
    messages: taskSession.messages,
  });
  const visibleStages = agentTimelineVisibleStages();
  const reportMessages = agentReportMessagesForDisplay(taskSession.messages);
  const displayedMessages = agentMessageDisplay.project(hideSupersededTuningThinking(
    taskUsesPlanRail(taskSession.task)
      ? filterRecoveredWorkflowFailures(reportMessages, driverManualMessageStepStatus)
      : reportMessages,
  ), { isExcluded: message => agentMessageHasStructuredContent(message) || agentMessageIsResult(message) });
  const reportArtifactsReady = typeof completedReportReadyForDownloads === "function"
    && completedReportReadyForDownloads({ action: "report" });
  const currentPlanId = taskUsesPlanRail(taskSession.task)
    ? planRailController.planId(taskSession.taskId) : "";
  const contextSignature = JSON.stringify([
    taskSession.taskId, taskSession.modelId, currentPlanId, reportArtifactsReady,
  ]);
  const structuralSignature = `${agentStructuralSignature(displayedMessages, visibleStages)}|${contextSignature}`;
  const typingSignature = [...agentTypingState].map(([id, state]) => [id, state.visible.length]);
  const signature = JSON.stringify([taskSession.messagesRevision, structuralSignature, typingSignature]);
  if (signature === lastAgentRenderSignature) { syncConversationResultFolds(); return; }
  if (
    lastAgentStructuralSignature !== null
    && structuralSignature === lastAgentStructuralSignature
    && updateAgentMessageContentsInPlace(changedAgentMessageContents(displayedMessages))
  ) {
    // Fast path: structural layout unchanged (typewriter tick / streaming
    // delta). We only patched the content of the affected messages, so the
    // metric-section bars and other animated descendants are not moved or
    // re-rendered, which avoids the flicker observed during agent streaming.
    lastAgentRenderSignature = signature;
    lastAgentTimelineMessages = displayedMessages;
    syncConversationResultFolds();
    requestAgentConversationScrollToLatest();
    return;
  }
  // A tail append may change contextual widgets on an older message (latest
  // gate/draft, settled form, repair report). Compare the old prefix using the
  // NEW context before allowing a DOM-preserving append.
  const prefix = displayedMessages.slice(0, lastAgentTimelineMessages.length);
  const unchangedPrefix = lastAgentStructuralSignature !== null
    && `${agentStructuralSignature(prefix, visibleStages, displayedMessages)}|${contextSignature}` === lastAgentStructuralSignature;
  const appended = unchangedPrefix && appendAgentTimelineDom(
    displayedMessages, lastAgentTimelineMessages, agentTimelineDependencies(),
  );
  lastAgentRenderSignature = signature;
  lastAgentStructuralSignature = structuralSignature;
  if (appended) {
    lastAgentTimelineMessages = displayedMessages;
    syncLiveAgentFaces($("resultScrollContent"), liveAgentFace);
    attachCalibrationInteractions($("agentMessages"));
    syncConversationResultFolds();
    requestAgentConversationScrollToLatest();
    if (taskUsesPlanRail(taskSession.task)) {
      planRailController.resetFetchThrottle(taskSession.taskId, { invalidate: false });
      renderWorkflowStepper({ force: true });
    }
    return;
  }
  clearAgentStageMessages();
  parkReportDraftCard();
  renderAgentTimeline(displayedMessages);
  lastAgentTimelineMessages = displayedMessages;
  placeReportDraftCard();
  syncLiveAgentFaces($("resultScrollContent"), liveAgentFace);
  attachCalibrationInteractions($("agentMessages"));
  syncConversationResultFolds();
  requestAgentConversationScrollToLatest();
  // The conversation just changed (a driver turn likely created/advanced the
  // plan). Plan-rail tasks have no validation poll tick to refresh the right
  // rail, so force a fresh plan fetch + re-render here (only on real changes,
  // since this is the post-signature full-rebuild path).
  if (taskUsesPlanRail(taskSession.task)) {
    planRailController.resetFetchThrottle(taskSession.taskId, { invalidate: false });
    renderWorkflowStepper({ force: true });
  }
}

function agentStructuralSignature(messages = [], visibleStages = [], contextMessages = messages) {
  const latestGateId = lastGateMessageId(contextMessages);
  const latestPendingDraftId = latestPendingReportDraftMessageId(contextMessages);
  const latestDraftId = latestReportDraftMessageId(contextMessages);
  const settledActions = settledConversationActionIds(taskSession.messages);
  const lastAssistantId = lastAssistantMessageIdController(contextMessages);
  let previousAssistantLabel = "";
  const skeleton = messages.map((message) => {
    const role = message?.role === "user" ? "user" : "assistant";
    const label = role === "user" ? "" : agentStageLabel(message?.stage);
    const hideMeta = Boolean(label && label === previousAssistantLabel);
    previousAssistantLabel = label || "";
    const metadata = message?.metadata || {};
    const revision = taskSession.messageRevision(message);
    const gate = (metadata.kind === "gate" || metadata.join_c1)
      ? driverGateMessageInteractionState(message) : null;
    return {
      id: message?.id || "", role, stage: message?.stage || "", label, hideMeta,
      repeatCount: agentMessageDisplay.repeatCount(message),
      // All metadata (including memory citations, snapshots and widget data)
      // participates, but its complete value is compared only on receipt.
      presentation: revision?.presentation,
      structuredContent: agentMessageHasStructuredContent(message) ? revision?.content : "",
      thinking: agentMessageIsThinking(message),
      flags: {
        is_latest_gate: Boolean(latestGateId) && String(message?.id || "") === latestGateId,
        gate_actionable: Boolean(gate?.actionable),
        gate_status: gate?.stepStatus || "",
        gate_claim: gate?.pendingClaim || "",
        step_status: taskUsesPlanRail(taskSession.task) ? driverManualMessageStepStatus(message) : "",
        conversation_action: metadata.conversation_action
          ? settledActions.has(String(message?.id || "")) : "",
        report_draft: message?.stage === "word_conclusion_draft"
          ? [String(message?.id || "") === latestDraftId, String(message?.id || "") === latestPendingDraftId] : "",
        // These cards depend on later timeline events as well as their own
        // metadata, so a new event keeps the existing full-render behavior.
        repair_report: metadata.repair_report ? contextMessages.at(-1)?.id || "" : "",
        clarification: isStrategyClarificationMessageController(message)
          ? String(message?.id || "") === lastAssistantId : "",
      },
    };
  });
  return JSON.stringify({ skeleton, visibleStages });
}

function changedAgentMessageContents(messages) {
  const previous = new Map(lastAgentTimelineMessages.map(message => [message.id, message]));
  return messages.filter(message => previous.get(message.id) !== message || agentTypingState.has(message.id));
}

function updateAgentMessageContentsInPlace(messages = []) {
  return updateAgentMessageContentsInPlaceDom(messages, {
    getElementById: $,
    isStreaming: agentMessageIsStreaming,
    isThinking: agentMessageIsThinking,
    thinkingHtml: agentThinkingHtml,
    visibleContent: message => message?.role === "assistant"
      ? memoryCitationContent(agentVisibleContent(message), message?.metadata || {})
      : agentVisibleContent(message),
    formatMessageContent: formatAgentMessageContent,
    memoryReferencesHtml: agentMemoryReferencesHtml,
    hasStructuredContent: agentMessageHasStructuredContent,
  });
}

function agentMessageHasStructuredContent(message) {
  if (message?.role === "user") return false;
  const metadata = message?.metadata || {};
  return hasWorkflowErrorDiagnostic(metadata)
    || (Array.isArray(metadata.ingest_notices) && metadata.ingest_notices.length > 0)
    || Boolean(metadata.repair_report)
    || Boolean(metadata.repair_undo);
}

function agentFrozenStageConfig(stage) {
  if (stage === "scan") {
    return {
      sectionId: "scanSection",
      contentId: "scanSummary",
      headingHtml: "<h3>材料识别</h3>",
      label: "材料识别（历史）",
    };
  }
  if (stage === "reproducibility") {
    const pmmlScoring = usesPmmlScoringWorkflow();
    return {
      sectionId: "notebookSection",
      contentId: "reproducibilitySummary",
      headingHtml: pmmlScoring ? "<h3>PMML打分测试</h3>" : "<h3>分数一致性</h3>",
      label: pmmlScoring ? "PMML打分测试（历史）" : "分数一致性（历史）",
    };
  }
  if (stage === "metrics") {
    return {
      sectionId: "metricSection",
      contentId: "metricPreview",
      headingHtml: "<h3>指标概览</h3>",
      label: "指标概览（历史）",
    };
  }
  return null;
}

function freezeAgentSectionSnapshotsForReruns() {
  const taskId = workbenchTaskId();
  if (!taskId || !selectedTaskIsAgentMode()) return;
  const stored = taskFrozenSectionSnapshots.get(taskId) || [];
  // Resolve an optimistic replacement before deciding which triggers are new.
  agentFrozenSnapshotsByTriggerId({
    selectedTaskId: taskId, taskFrozenSectionSnapshots, agentMessages: taskSession.messages,
  });
  const frozenIds = new Set(stored.map(entry => entry.triggerMessageId));
  const initialIds = taskInitialRerunIds.get(taskId) || new Set();
  for (const [index, message] of taskSession.messages.entries()) {
    const fingerprint = agentRerunMessageFingerprint(message);
    if (!fingerprint) continue;
    const stage = message?.metadata?.target_stage;
    const config = agentFrozenStageConfig(stage);
    const messageId = String(message?.id || "");
    if (!config || !messageId || frozenIds.has(messageId) || initialIds.has(messageId)) continue;
    const contentNode = $(config.contentId);
    if (!contentNode || contentNode.classList.contains("empty") || !contentNode.innerHTML.trim()) continue;
    const section = $(config.sectionId);
    const count = stage === "scan" ? section?.dataset.materialCount : undefined;
    stored.push({
      triggerMessageId: messageId,
      triggerFingerprint: fingerprint,
      triggerOptimistic: Boolean(message.metadata?.optimistic),
      previousMessageId: String(taskSession.messages[index - 1]?.id || ""),
      stage,
      sectionId: config.sectionId,
      contentId: config.contentId,
      label: count !== undefined ? `材料识别（历史） · ${count} 个文件` : config.label,
      contentClassName: contentNode.className || "",
      contentHtml: contentNode.innerHTML,
      expanded: false,
    });
    frozenIds.add(messageId);
  }
  if (stored.length) taskFrozenSectionSnapshots.set(taskId, stored);
}

function createAgentFrozenSnapshotElement(snapshot) {
  return createFrozenEvidenceCard(snapshot);
}

function agentPersistentTimelineElementIds() {
  return [
    "batchOverviewPanel",
    "scanSection",
    "notebookSection",
    "metricSection",
    "reportSection",
    "agentConversationPanel",
    "planRetryPanel",
    "planDriverActions",
  ];
}

function restoreResultScrollDefaultOrder() {
  // Clearing the timeline destroys the message buckets; the report card that
  // may sit in one of them is parked first (batch 6a).
  parkReportDraftCard();
  restoreResultScrollDefaultOrderDom({
    getElementById: $,
    persistentElementIds: agentPersistentTimelineElementIds(),
  });
}

function appendOptimisticAgentUserMessage(content, modelId = "") {
  const metadata = { optimistic: true };
  if (modelId) metadata.model_id = modelId;
  if (agentMessageIsAdvanceIntent({ role: "user", stage: "chat", content, metadata })) {
    metadata.intent = "advance";
  }
  const message = {
    id: `optimistic-${Date.now()}-${Math.random().toString(36).slice(2)}`,
    role: "user",
    stage: "chat",
    content,
    metadata,
  };
  taskSession.appendMessages(taskRequests.capture(), [message]);
  lastAgentRenderSignature = null;
  renderAgentConversation();
  return message;
}

function appendOptimisticAgentThinkingMessage(modelId = "") {
  const metadata = { optimistic: true, streaming: true };
  if (modelId) metadata.model_id = modelId;
  const message = {
    id: `optimistic-thinking-${Date.now()}-${Math.random().toString(36).slice(2)}`,
    role: "assistant",
    stage: "chat",
    content: "",
    metadata,
  };
  taskSession.appendMessages(taskRequests.capture(), [message]);
  lastAgentRenderSignature = null;
  renderAgentConversation();
  return message;
}

function removeOptimisticAgentMessage(messageId) {
  if (!messageId) return;
  taskSession.removeMessage(taskRequests.capture(), messageId);
  lastAgentRenderSignature = null;
  renderAgentConversation();
}

function clearAgentStageMessages() {
  const stageMessageIds = [
    "agentScanLeadMessages",
    "agentScanBeforeMessages",
    "agentScanMessages",
    "agentReproducibilityLeadMessages",
    "agentReproducibilityMessages",
    "agentMetricLeadMessages",
    "agentMetricMessages",
    "agentReportLeadMessages",
    "agentReportMessages",
  ];
  for (const targetId of stageMessageIds) {
    const target = $(targetId);
    if (!target) continue;
    target.innerHTML = "";
    target.classList.add("hidden");
  }
  updateAgentReportSectionVisibility();
}

function removeAgentTimelineBuckets() {
  parkReportDraftCard();
  removeAgentTimelineBucketsDom(document);
}

function agentTimelineVisibleStages() {
  return agentTimelineStageDefinitions()
    .filter(({ sectionId }) => {
      const section = $(sectionId);
      return section && !section.classList.contains("hidden")
        && !section.classList.contains("agent-evidence-awaiting-only")
        && section.getAttribute("aria-hidden") !== "true";
    })
    .map(({ stage }) => stage);
}

function agentTimelineDependencies() {
  return {
    getElementById: $,
    visibleStages: agentTimelineVisibleStages(),
    selectedTaskId: workbenchTaskId(),
    taskFrozenSectionSnapshots,
    agentMessages: taskSession.messages,
    createFrozenSnapshotElement: createAgentFrozenSnapshotElement,
    persistentElementIds: agentPersistentTimelineElementIds(),
    agentStageLabel,
    // Agent mode keeps natural-language chat, while agentMessageHtml promotes
    // only the latest typed gate to an interactive control. Historical gates
    // remain conversation-only evidence so stale actions cannot be replayed.
    agentMessageHtml: (message, labelStage, options = {}) => agentMessageHtml(
      message,
      labelStage,
      { ...options, conversationOnly: true },
    ),
  };
}


function renderAgentTimeline(messages = []) {
  renderAgentTimelineDom(messages, agentTimelineDependencies());
}

function stripChatInstructions(content) {
  return stripChatInstructionsController(content);
}

function driverManualMessageStepStatus(message) {
  const metadata = message?.metadata || {};
  const currentPlanId = planRailController.planId(taskSession.taskId);
  const messagePlanId = String(
    metadata.plan_id
    || metadata.failure_envelope?.plan_id
    || "",
  );
  if (currentPlanId && messagePlanId && messagePlanId !== currentPlanId) {
    return "historical";
  }
  const stepId = metadata.step_id
    || metadata.failure_envelope?.failed_step_id
    || "";
  return planRailController.planStep(
    { ...metadata, step_id: stepId },
    taskSession.taskId,
  )?.status || "";
}

function driverGateMessageInteractionState(message) {
  const metadata = message?.metadata || {};
  const taskId = taskSession.taskId || "";
  const planId = String(metadata.plan_id || "");
  const stepId = String(metadata.step_id || "");
  const localBusyAction = String(taskActivities.action(taskId) || "");
  const localBusy = ["driver_execute", "agent"].includes(localBusyAction);
  const currentTask = findTaskInCache(taskId) || taskSession.task;
  const serverBusy = Boolean(currentTask?.active_job_kind);

  // C1 material-role assignment can be opened before a plan exists. It has no
  // CAS binding yet, but it must still respect task-level execution ownership.
  if (!planId || !stepId) {
    const prePlanC1 = Boolean(metadata.join_c1) && !planId && !stepId;
    return {
      actionable: prePlanC1 && !localBusy && !serverBusy,
      localBusy,
      serverBusy,
      pendingClaim: "",
      stepStatus: "",
    };
  }

  const step = planRailController.planStep(metadata, taskId);
  const stepStatus = String(step?.status || driverManualMessageStepStatus(message));
  const messageSnapshot = metadata.confirmation_snapshot || {};
  const snapshot = step?.confirmation_snapshot || {};
  const snapshotCurrent = confirmationSnapshotsEqual(messageSnapshot, snapshot, {
    requireStep: true,
  });
  const gate = {
    taskId,
    planId,
    stepId,
    stepStatus,
    snapshot,
    localBusy,
    serverBusy,
  };
  return {
    actionable: snapshotCurrent && driverGateActionable(gate),
    localBusy,
    serverBusy,
    pendingClaim: driverGatePendingClaimSignature(gate),
    stepStatus,
  };
}

function driverGateMessageIsActionable(message) {
  return driverGateMessageInteractionState(message).actionable;
}

function driverManualAnalysisHtml(messages) {
  return driverManualAnalysisHtmlController(messages, {
    renderAgentMarkdown,
    renderC1Form: agentMessageC1FormHtml,
    renderDedupPicker: agentMessageDedupPickerHtml,
    renderJoinKeyPicker: agentMessageJoinKeyPickerHtml,
    renderModelingSetup: agentMessageModelingSetupHtml,
    renderScreenTable: agentMessageScreenTableHtml,
    renderTables: agentMessageTablesHtml,
    renderModelDelivery: agentMessageModelDeliveryHtml,
    renderResultDataset: agentMessageResultDatasetHtml,
    renderReportDownload: agentMessageReportDownloadHtml,
    renderAdoptionGate: agentMessageAdoptionGateHtml,
    renderFeatureBinning: agentMessageFeatureBinningHtml,
    renderSpecialValues: agentMessageSpecialValuesHtml,
    renderStrategyClarification: agentMessageStrategyClarificationHtml,
    // The plain-gate confirm control now lives in the middle analysis section
    // (not the rail). renderDriverGateButton already returns "" for gates that
    // carry a structured widget, so only genuinely plain gates get this button —
    // reusing the same document-level data-driver-confirm handler.
    renderGateConfirm: agentMessageGateButtonHtml,
    // Retry history remains in agentMessages for auditability. Resolve each
    // message's step against the current plan so recovered failures cannot steal
    // the interactive slot from the newly-opened gate.
    stepStatus: driverManualMessageStepStatus,
    isGateActionable: driverGateMessageIsActionable,
  });
}

function latestInteractiveScreenMessageId(messages = []) {
  return latestInteractiveScreenMessageIdController(messages);
}

function renderDriverManualAnalysis(messages) {
  const panel = $("agentConversationPanel");
  const container = $("agentMessages");
  if (!panel || !container) return;
  // Gate interactivity also depends on the current plan step state. A retry can
  // move failed -> done and open the next gate without appending a new message,
  // so include per-message step status in the cache key or the stale failure DOM
  // survives even after the plan cache advances.
  const currentPlanId = planRailController.planId(taskSession.taskId);
  const planStepStatuses = (messages || []).map((message) => {
    const metadata = message?.metadata || {};
    return [
      String(message?.id || ""),
      String(metadata.step_id || metadata.failure_envelope?.failed_step_id || ""),
      String(driverManualMessageStepStatus(message)),
      driverGateMessageInteractionState(message),
    ];
  });
  const signature = JSON.stringify({
    messagesRevision: taskSession.messagesRevision,
    currentPlanId,
    planStepStatuses,
  });
  if (signature === lastDriverManualAnalysisSignature) { syncConversationResultFolds(); return; }
  removeAgentTimelineBuckets();
  resetAgentTypingState();
  panel.classList.remove("hidden");
  panel.classList.add("driver-analysis-mode");
  panel.setAttribute("aria-hidden", "false");
  panel.setAttribute("aria-label", "分析结果");
  container.innerHTML = driverManualAnalysisHtml(messages);
  lastDriverManualAnalysisSignature = signature;
  attachCalibrationInteractions(container);
  syncConversationResultFolds();
  // Keep the (hidden-for-driver) validation sections ordered after the analysis
  // panel so a later switch to a validation task restores cleanly.
  const scrollContent = $("resultScrollContent");
  if (scrollContent) {
    scrollContent.appendChild(panel);
    for (const elementId of agentPersistentTimelineElementIds()) {
      if (elementId === "agentConversationPanel") continue;
      const element = $(elementId);
      if (element) scrollContent.appendChild(element);
    }
  }
}

function resetAgentTypingState() {
  agentTypingState.clear();
  agentTypingCompleted.clear();
  if (agentTypingTimer !== null) {
    window.clearTimeout(agentTypingTimer);
    agentTypingTimer = null;
  }
}

function agentMessageIsStreaming(message) {
  const metadata = message?.metadata || {};
  return message?.role !== "user" && metadata.streaming === true;
}

function agentMessageIsThinking(message) {
  return agentMessageIsStreaming(message) && !String(message?.content || "").trim();
}

function agentVisibleContent(message) {
  if (message?.role === "user" && getUiLocale() === "en") {
    // D-10: a quick-reply command shows its English chip label (display only).
    const messages = typeof taskSession !== "undefined" && Array.isArray(taskSession?.messages)
      ? taskSession.messages
      : [];
    return quickReplyBubbleText(message, messages, t);
  }
  const content = String(message?.content || "");
  const messageId = message?.id || "";
  if (!messageId) return content;
  let typing = agentTypingState.get(messageId);
  const streaming = agentMessageIsStreaming(message);
  if (!typing) {
    if (!streaming) return content;
    // A previously-completed id flipping back to streaming = server resumed
    // delta delivery. Seed visible with the bytes the user already saw so
    // the new tail appends, instead of visually clearing the message and
    // re-typing from byte 0. The startsWith guard below resets to empty if
    // the server actually rewrote the message instead of appending.
    const seedVisible = agentTypingCompleted.get(messageId) || "";
    typing = { visible: seedVisible, target: content };
    agentTypingState.set(messageId, typing);
  }
  if (!content.startsWith(typing.visible)) {
    typing.visible = "";
  }
  typing.target = content;
  if (typing.visible.length < typing.target.length) {
    scheduleAgentTyping();
    return typing.visible;
  }
  // Caught up. Only drop the state once the server has also signaled that
  // no further chunks are coming; remember the completion so a later resume
  // takes the seeded-visible path above instead of replaying from empty.
  if (!streaming) {
    agentTypingState.delete(messageId);
    agentTypingCompleted.set(messageId, content);
  }
  return content;
}

function scheduleAgentTyping() {
  if (agentTypingTimer !== null) return;
  agentTypingTimer = window.setTimeout(tickAgentTyping, AGENT_TYPEWRITER_INTERVAL_MS);
}

function tickAgentTyping() {
  agentTypingTimer = null;
  let changed = false;
  let pending = false;
  for (const typing of agentTypingState.values()) {
    if (typing.visible.length < typing.target.length) {
      const backlog = typing.target.length - typing.visible.length;
      const chunkSize = Math.max(
        AGENT_TYPEWRITER_CHARS_PER_TICK,
        Math.ceil(backlog / AGENT_TYPEWRITER_CATCHUP_TICKS),
      );
      const nextLength = typing.visible.length + chunkSize;
      typing.visible += typing.target.slice(typing.visible.length, nextLength);
      changed = true;
    }
    if (typing.visible.length < typing.target.length) {
      pending = true;
    }
  }
  if (changed) {
    lastAgentRenderSignature = null;
    renderAgentConversation();
  }
  if (pending) scheduleAgentTyping();
}

function agentMemoryReferencesHtml(references = []) {
  return renderAgentMemoryReferences(references);
}

// VD-1: infer a rich-cell kind from a driver table's header text, mirroring the
// column_specs mechanism the validation metric preview uses (app.js:3502+),
// since generic driver tables (JOIN diagnostics / feature metrics / model
// compare) carry no explicit specs — only a {title, columns, rows} shape.
function driverColumnKindFromHeader(headerLabel) {
  const label = String(headerLabel || "").trim();
  if (!label) return "text";
  if (/^PSI$/i.test(label)) return "psi";
  if (/(匹配率|命中率|缺失率|占比|比例|坏率|坏账率|审批率|通过率|match rate|hit rate|missing rate|share|proportion|bad rate|bad.debt rate|approval rate|pass rate)/i.test(label)) return "databar-percent";
  if (/^(KS|KS\(%\)|AUC|AUC\(%\)|IV|VIF|重要性|相关系数|预期利润|Gain|Lift|Importance|Correlation|Expected profit)/i.test(label)) return "databar";
  if (/(行数|列数|样本数|记录数|新增列|特征数|数量|个数|row count|column count|sample count|record count|new columns|feature count|quantity|count)/i.test(label)) return "integer";
  return "text";
}

function driverIntegerText(value) {
  const numeric = parseNumeric(value);
  return numeric === null ? String(value ?? "") : String(Math.trunc(numeric));
}

// Champion / winning candidate rows in comparison tables (候选模型对比 etc.) are
// marked by the backend appending " ★" to the first cell (marvis/agent/
// renderers.py:350); render that as a highlighted row instead of a literal star.
function driverTableCellHtml(value, rowIndex, columnIndex, headerLabel, kind, fractionsForColumn, presentation, rawColumn = false) {
  const raw = value ?? "";
  const displayRaw = resultNumberText(raw, presentation?.decimals);
  const platformValue = /^(状态|结果|检查结果|校验结果|判断|结论|建议|Agent建议|Agent 建议|风险等级|Status|Result|Check result|Validation result|Verdict|Conclusion|Recommendation|Suggestion|Agent suggestion|Risk level)$/i.test(String(headerLabel || "").trim());
  if (!rawColumn && columnIndex === 0 && /^(算法|algorithm|recipe)$/i.test(String(headerLabel).trim())
      && typeof value === "string" && /\s★$/.test(value)) {
    const label = String(raw).replace(/\s★$/, "");
    return {
      cls: "cell-text cell-champion",
      html: `<span class="champion-badge" data-tip="表现最优，当前推荐候选"><span translate="no">${escapeHtml(label)}</span></span>`,
      platform: true,
    };
  }
  const typed = typedResultCell(value, presentation, {
    taskId: workbenchTaskId(), rawColumn: rawColumn || isRawResultTextColumn(headerLabel),
  });
  if (typed && typed.cls !== "cell-number") return typed;
  // Status codes read as tags and evidence strings as metric chips
  // (js/table-presentation.js); the raw text stays in the tooltip.
  const identifierColumn = /特征|变量|字段|名称|文件|路径|列名|类别|分类|数据源|feature|variable|field|name|file|path|column|category|source|^id$/i.test(String(headerLabel || ""));
  const presented = !identifierColumn && (columnIndex > 0 || platformValue) && typeof presentedCellHtml === "function"
    ? presentedCellHtml(raw) : null;
  if (presented) return { ...presented, platform: true };
  if (kind === "psi") {
    const numeric = parseNumeric(raw);
    const thresholds = [0.02, 0.10];
    const tier = psiTier(numeric, thresholds);
    const tip = psiTooltipText(numeric, thresholds);
    const stripMarker = numeric === null
      ? ""
      : `<i class="psi-marker" style="left:${Math.min(Math.abs(numeric) / 0.20, 1) * 100}%"></i>`;
    return {
      cls: "cell-psi",
      platform: true,
      html: `<span class="psi-cell" data-tip="${escapeHtml(tip)}">`
        + `<span class="psi-value" data-tier="${tier}">${escapeHtml(displayRaw)}</span>`
        + `<span class="psi-strip"><span></span><span></span><span></span>${stripMarker}</span>`
        + `</span>`,
    };
  }
  if (kind === "integer") {
    return { cls: "cell-number cell-integer", html: escapeHtml(driverIntegerText(raw)) };
  }
  if (kind === "matrix-heat") {
    // Migration matrix: each cell is shaded by its own 0..1 rate (U13). The
    // printed value stays the platform's; 无观测 cells stay plain.
    const numeric = parseNumeric(raw);
    if (numeric === null) return { cls: "cell-matrix-heat is-empty", html: escapeHtml(displayRaw), platform: raw === "无观测" };
    const heat = Math.max(0, Math.min(1, numeric));
    const strong = heat >= 0.65 ? " data-strong" : "";
    return {
      cls: "cell-matrix-heat",
      platform: true,
      html: `<span class="matrix-heat" style="--heat:${heat.toFixed(4)}"${strong} title="${escapeHtml(`${headerLabel} ${raw}`)}">${escapeHtml(displayRaw)}</span>`,
    };
  }
  if (kind === "databar" || kind === "databar-percent") {
    const fraction = fractionsForColumn.get(rowIndex);
    if (fraction !== undefined && parseNumeric(raw) !== null) {
      const tip = `${headerLabel} ${raw}`;
      return {
        cls: "cell-databar",
        platform: true,
        // VD-9: driver-timeline tables render once and are never rebuilt in
        // place (see comment on agentMessageTablesHtml below), so the entry
        // animation is always safe to play here - no data-animation gate
        // needed, unlike the polled validation metric preview above.
        html: `<span class="databar" data-color="primary" data-tip="${escapeHtml(tip)}" style="--fraction:${fraction.toFixed(4)};--bar-index:${rowIndex}">`
          + `<span class="databar-fill"></span>`
          + `<span class="databar-label">${escapeHtml(displayRaw)}</span>`
          + `</span>`,
      };
    }
    if (metricHeaderShouldRightAlign(headerLabel) && parseNumeric(raw) !== null) {
      return { cls: "cell-number", html: escapeHtml(displayRaw) };
    }
    return { cls: "cell-text", html: escapeHtml(displayRaw) };
  }
  if (metricHeaderShouldRightAlign(headerLabel) && parseNumeric(raw) !== null) {
    return { cls: "cell-number", html: escapeHtml(displayRaw) };
  }
  return { cls: "cell-text", html: escapeHtml(displayRaw), platform: platformValue };
}

// Inline rich tables carried by the generic plan driver (data_join / future
// feature / modeling). Format is the driver's simple {title, columns, rows};
// validation metric tables use a different path (metadata.sections). VD-1:
// column kind is inferred from the header text (no column_specs on this path)
// and rendered with the same databar / PSI-band / tabular-nums primitives the
// validation metric preview already uses (render-metrics.js). Each driver
// message is appended whole, so this renders once on the full timeline
// rebuild — no streaming fast-path interaction.
const FIELD_LABEL_HEADERS = /^(特征|特征A|特征B|字段|变量|列|feature|field|column)$/i;

function agentMessageTablesHtml(message) {
  const tables = message?.metadata?.tables;
  if (!Array.isArray(tables) || !tables.length) return "";
  const blocks = tables
    // Historical gates may have persisted the old flattened alternatives table.
    // It made two key candidates for one feature look like two additional joins;
    // the per-feature join-key picker is now the single authoritative surface.
    .filter((table) => !String(table?.title || "").startsWith("择键建议"))
    .map((table, tableIndex) => {
      const columns = Array.isArray(table?.columns) ? tableDisplayColumns(table) : [];
      const rows = Array.isArray(table?.rows)
        ? table.rows.map((row) => (Array.isArray(row) ? row : [row]))
        : [];
      if (!columns.length && !rows.length) return "";
      // A table may declare matrix-heat cells (the migration matrix); other
      // column kinds are still read off the header.
      const specs = Array.isArray(table?.column_specs) ? table.column_specs : [];
      const fieldLabels = table?.field_labels && typeof table.field_labels === "object" ? table.field_labels : {};
      const kinds = columns.map((col, index) => (
        specs[index]?.kind === "matrix-heat" ? "matrix-heat" : driverColumnKindFromHeader(col)
      ));
      const fractionsByColumn = new Map();
      kinds.forEach((kind, columnIndex) => {
        if (kind === "databar" || kind === "databar-percent") {
          fractionsByColumn.set(columnIndex, columnFractions(rows, columnIndex));
        }
      });
      const head = columns.length
        ? `<thead><tr>${columns.map((col, index) => table.presentation?.raw_headers?.includes(index)
          ? `<th translate="no">${escapeHtml(String(col))}</th>`
          : `<th>${escapeHtml(platformLabelSource(col))}</th>`).join("")}</tr></thead>`
        : "";
      const body = `<tbody>${rows
        .map((cells, rowIndex) => {
          const tds = cells.map((cell, columnIndex) => {
            const rendered = driverTableCellHtml(
              cell,
              rowIndex,
              columnIndex,
              columns[columnIndex] ?? "",
              kinds[columnIndex] || "text",
              fractionsByColumn.get(columnIndex) || new Map(),
              tableCellSpec(table, rowIndex, columnIndex),
              Boolean(table.presentation?.raw_headers?.includes(columnIndex)),
            );
            const explicitPlatformValue = ["enum", "status", "tag", "platform-label", "split-badge"].includes(specs[columnIndex]?.kind);
            const rawLabel = /^(特征|特征名|字段|字段名|名称|文件名|路径|类别|数据源|feature|feature name|field|field name|name|file name|path|category|source)$/i.test(String(columns[columnIndex] || "").trim());
            const platformCell = rendered.platform || (explicitPlatformValue && !rawLabel);
            // V3 5.7: a confirmed business name sits under the field code; the
            // code stays the cell's value.
            const alias = typeof cell === "string" && typeof FIELD_LABEL_HEADERS !== "undefined"
              && FIELD_LABEL_HEADERS.test(String(columns[columnIndex] || "").trim())
              ? fieldLabels[cell] : "";
            const aliasHtml = typeof alias === "string" && alias ? `<small class="field-alias">${escapeHtml(alias)}</small>` : "";
            return `<td class="${rendered.cls}"${platformCell ? "" : ' translate="no"'}>${rendered.html}${aliasHtml}</td>`;
          });
          return `<tr>${tds.join("")}</tr>`;
        })
        .join("")}</tbody>`;
      const chartHtml = driverTableChartHtml(table?.chart);
      const title = String(table?.title || `结果组件 ${tableIndex + 1}`);
      // A field/value table (验证字段候选, 最优 trial 指标 …) reads as a list.
      const fieldList = typeof fieldListModel === "function" ? fieldListModel(table, { taskId: workbenchTaskId() }) : null;
      return {
        title,
        rows: rows.length,
        columns: columns.length,
        hasChart: Boolean(chartHtml),
        html: `<div class="agent-inline-table">${renderWorkflowDataWidget({
          title,
          chartHtml,
          tableHtml: fieldList ? fieldListHtml(fieldList) : `<table>${head}${body}</table>`,
          rowCount: rows.length,
          columnCount: columns.length,
          index: tableIndex,
        })}</div>`,
      };
    })
    .filter(Boolean);
  if (!blocks.length) return "";
  // D12 (batch 6b): one result card per message. The step's first table (the
  // platform's own order) stays open; the others fold into one line each and
  // open in place. Every table, value and chart is the same as before.
  // A confirmation gate never folds: its tables are the evidence being
  // confirmed. Risk tables (red flags, leakage, blocking questions) stay open
  // everywhere.
  const isGate = message?.metadata?.kind === "gate";
  const messageKey = String(message?.id || "");
  // 2026-10-19: the card leads with its headline — metric tiles and one bar
  // chart copied from the platform tables (js/result-summary.js). With a
  // headline the tables fold beneath it, except in a gate, whose tables are
  // the evidence being confirmed and stay open.
  const summaryHtml = typeof resultSummaryHtml !== "function" ? "" : resultSummaryHtml(tables);
  // Platform titles of tables that must never start folded.
  // A table that carries its own chart (Vintage curves) opens with it: the
  // chart is what the user came for (U13).
  const open = (block, index) => isGate
    || (index === 0 && !summaryHtml)
    || block.hasChart
    || /红旗|泄漏|风险|警告|待补充|阻断/.test(block.title);
  const remembered = typeof openResultTableFolds === "undefined" ? new Set() : openResultTableFolds;
  const openHtml = blocks.filter(open).map((block) => block.html).join("");
  const rest = blocks.map((block, index) => ({ block, index })).filter(({ block, index }) => !open(block, index));
  const folded = rest.length
    ? [
      '<div class="result-tables-more" role="list">',
      rest.map(({ block, index }) => {
        const foldKey = `${messageKey}:${index}`;
        return [
          '<div role="listitem">',
          `<details class="result-more result-table-more" data-fold-key="${escapeHtml(foldKey)}"${messageKey && remembered.has(foldKey) ? " open" : ""}>`,
          `<summary><span class="result-grow">${escapeHtml(block.title)}</span>`,
          "</summary>",
          block.html,
          "</details>",
          "</div>",
        ].join("");
      }).join(""),
      "</div>",
    ].join("")
    : "";
  return `<div class="agent-message-tables result-tables-card" data-result-message-id="${escapeHtml(messageKey)}">${summaryHtml}${openHtml}${folded}</div>`;
}

// Folds the user opened survive conversation rebuilds (new messages redraw it).
const openResultTableFolds = new Set();
if (typeof document !== "undefined") {
  document.addEventListener("toggle", (event) => {
    const key = event.target?.dataset?.foldKey;
    if (!key || !event.target.matches?.("details.result-table-more")) return;
    if (event.target.open) openResultTableFolds.add(key);
    else openResultTableFolds.delete(key);
  }, true);
}

// VD-4: renders the calibration reliability curve / score-band bar+line chart
// above its table when the driver table carries a `chart` payload (see
// marvis/agent/renderers.py::_calibration_table / _score_band_table). The
// table itself is unchanged and stays visible below the chart — the chart is
// an enhancement, not a replacement. Numbers are read straight off payload
// coordinates (no frontend computation, INV-1). Missing/empty chart data
// renders nothing rather than an empty frame.
function driverTableChartHtml(chart) {
  if (!chart || typeof chart !== "object") return "";
  if (chart.kind === "calibration_curve") {
    if (!Array.isArray(chart.points) || chart.points.length === 0) return "";
    return `<div class="agent-inline-table-chart">${renderCalibrationCard(chart)}</div>`;
  }
  if (chart.kind === "score_band_bars") {
    if (!Array.isArray(chart.bands) || chart.bands.length === 0) return "";
    return `<div class="agent-inline-table-chart">${renderScoreBandCard(chart)}</div>`;
  }
  if (chart.kind === "vintage_curves" && typeof renderVintageCurvesCard === "function") {
    const html = renderVintageCurvesCard(chart);
    return html ? `<div class="agent-inline-table-chart">${html}</div>` : "";
  }
  return "";
}

function agentMessageModelingSetupHtml(message, options = {}) {
  return renderModelingSetupPanel(message, options);
}

function agentMessageModelDeliveryHtml(message, options = {}) {
  return renderModelDeliveryPanel(message, options);
}

function agentMessageAdoptionGateHtml(message, options = {}) {
  return renderAdoptionGate(message, options);
}

function agentMessageFeatureBinningHtml(message, options = {}) {
  return renderFeatureBinningGate(message, options);
}

function agentMessageSpecialValuesHtml(message, options = {}) {
  return renderSpecialValueGate(message, options);
}

function agentMessageStrategyClarificationHtml(message, options = {}) {
  return renderStrategyClarification(message, options);
}

async function refreshDriverGateState(taskId) {
  if (!taskId) return;
  try {
    // Message rendering may schedule another plan read. Complete that work
    // before the authoritative post-mutation read advances its request scope.
    await Promise.all([loadAgentMessages(taskId), refreshTasks()]);
    planRailController.resetFetchThrottle(taskId);
    const plan = await planRailController.maybeFetchPlan(taskId);
    if (!plan) throw new Error("最新执行计划加载失败。");
  } finally {
    if (taskSession.taskId === taskId) {
      renderAgentConversation();
      renderWorkflowStepper({ force: true });
    }
  }
}

function handleStrategyClarificationSubmit(event) {
  return handleStrategyClarificationSubmitController(
    event,
    strategyClarificationControllerContext(),
  );
}

function handleStrategyClarificationChange(event) {
  return handleStrategyClarificationChangeController(event);
}

function strategyClarificationControllerContext() {
  return {
    ...driverConfirmControllerContext(),
    refreshAgentMessages: refreshDriverGateState,
  };
}

async function submitAdoption(button) {
  return submitAdoptionController(button, driverConfirmControllerContext());
}

function handleAdoptionConfirmClick(event) {
  return handleAdoptionConfirmClickController(event, driverConfirmControllerContext());
}

function handleFeatureBinningClick(event) {
  return handleFeatureBinningClickController(event, driverConfirmControllerContext());
}

function handleSpecialValueClick(event) {
  return handleSpecialValueClickController(event, driverConfirmControllerContext());
}

async function submitModelingWeightAdjust(button) {
  return submitModelingWeightAdjustController(button, modelingSetupControllerContext());
}

function handleModelingWeightAdjustClick(event) {
  return handleModelingWeightAdjustClickController(event, modelingSetupControllerContext());
}

function agentAcceptanceControllerContext() {
  const selection = taskRequests.capture();
  return {
    getSelectedTaskId: () => taskSession.taskId,
    api: typeof driverGateApi === "function" ? driverGateApi : api,
    agentAcceptanceModeValue,
    setActionStatus: (...args) => { if (taskRequests.current(selection)) setActionStatus(...args); },
    setAgentMessages: (messages) => {
      if (!taskRequests.current(selection)) return;
      taskSession.replaceMessages(selection, messages);
    },
    renderAgentConversation,
    // UX-1: let the v2 gate controllers show busy state + keep the agent-message
    // stream and plan rail live while their driver turn (now job-wrapped, REL-1)
    // runs, instead of freezing until the request finally resolves.
    pollAgentMessagesUntilSettled,
    refreshAgentMessages: typeof refreshDriverGateState === "function"
      ? refreshDriverGateState
      : async () => {},
    resetFetchThrottle: (taskId) => planRailController.resetFetchThrottle(taskId),
    renderWorkflowStepper,
    setDriverExecutionBusy: taskActivities.channel("driver_execute", renderBusyActivity),
  };
}

function modelingSetupControllerContext() {
  return agentAcceptanceControllerContext();
}

async function handleTypedResultDownload(event) {
  const link = event.target?.closest?.("[data-result-file-download]");
  if (!link) return;
  event.preventDefault();
  if (link.dataset.downloading === "true") return;
  link.dataset.downloading = "true";
  try {
    const blob = await api(link.getAttribute("href"), { responseType: "blob" });
    const href = URL.createObjectURL(blob);
    const download = document.createElement("a");
    download.href = href;
    download.download = link.getAttribute("download") || "";
    download.click();
    window.setTimeout(() => URL.revokeObjectURL(href), 1000);
  } catch (error) {
    reportUiError(error);
  } finally {
    delete link.dataset.downloading;
  }
}
if (typeof document !== "undefined") {
  mountWorkflowWidgetInteractions(document);
  document.addEventListener("click", handleTypedResultDownload);
  document.addEventListener("click", handleEmptyConversationAction);
  document.addEventListener("click", handleModelingSetupInteraction);
  document.addEventListener("input", handleModelingSetupInteraction);
  document.addEventListener("click", handleModelingWeightAdjustClick);
  document.addEventListener("click", handleAdoptionConfirmClick);
  // V3 D-6/D-8: SQL proposal and monitoring form cards in the conversation.
  document.addEventListener("change", (event) => handleConversationActionChange(event, {
    getMessages: () => taskSession.messages,
  }));
  document.addEventListener("click", (event) => handleConversationActionClick(event, {
    getSelectedTaskId: () => taskSession.taskId,
    getMessages: () => taskSession.messages,
    api,
    refreshAgentMessages: async (taskId) => {
      await loadAgentMessages(taskId);
      if (taskSession.taskId === taskId) renderAgentConversation();
    },
  }));
  document.addEventListener("click", handleFeatureBinningClick);
  document.addEventListener("click", handleSpecialValueClick);
  document.addEventListener("click", handleStrategyClarificationSubmit);
  document.addEventListener("click", (event) => businessAcceptanceController.handleClick(event));
  for (const type of ["click", "input", "change", "submit"]) {
    document.addEventListener(type, (event) => historicalReplayController.handle(event));
    document.addEventListener(type, (event) => collectionWorkspaceController.handle(event));
  }
  document.addEventListener("click", handleBusinessObjectiveEvent);
  document.addEventListener("change", handleBusinessObjectiveEvent);
  document.addEventListener("change", handleStrategyClarificationChange);
}

function agentMessageC1FormHtml(message, options = {}) {
  return renderJoinC1Form(message, options);
}

async function submitC1Assignment(button) {
  return submitC1AssignmentController(button, joinGateControllerContext());
}

function handleC1ConfirmClick(event) {
  return handleC1ConfirmClickController(event, joinGateControllerContext());
}

function handleC1PreviewClick(event) {
  return handleC1PreviewClickController(event, joinGateControllerContext());
}

function handleC1RoleChange(event) {
  return handleC1RoleChangeController(event);
}

function joinGateControllerContext() {
  return agentAcceptanceControllerContext();
}
if (typeof document !== "undefined") {
  document.addEventListener("click", handleC1ConfirmClick);
  document.addEventListener("click", handleC1PreviewClick);
  document.addEventListener("change", handleC1RoleChange);
  document.addEventListener("mouseover", handleDatasetTablePointerOver);
  document.addEventListener("mouseout", handleDatasetTablePointerOut);
}

function agentMessageScreenTableHtml(message, options = {}) {
  return renderScreenGateTable(message, options);
}

async function submitScreenThresholdAdjust(button) {
  return submitScreenThresholdAdjustController(button, screenGateControllerContext());
}

async function submitScreenSelection(button) {
  return submitScreenSelectionController(button, screenGateControllerContext());
}

function handleScreenAdjustClick(event) {
  return handleScreenAdjustClickController(event, screenGateControllerContext());
}

function handleScreenConfirmClick(event) {
  return handleScreenConfirmClickController(event, screenGateControllerContext());
}

function screenGateControllerContext() {
  const selection = taskRequests.capture();
  return {
    getSelectedTaskId: () => taskSession.taskId,
    // UX-4: the search/sort/chip/page/bulk handlers re-render a gate message's
    // table client-side (no backend round trip), so they need to look the
    // message back up by id from the live conversation state.
    getAgentMessages: () => taskSession.messages,
    api: typeof driverGateApi === "function" ? driverGateApi : api,
    agentAcceptanceModeValue,
    setActionStatus: (...args) => { if (taskRequests.current(selection)) setActionStatus(...args); },
    setAgentMessages: (messages) => {
      if (!taskRequests.current(selection)) return;
      taskSession.replaceMessages(selection, messages);
    },
    renderAgentConversation,
    // UX-1: let the v2 gate controllers show busy state + keep the agent-message
    // stream and plan rail live while their driver turn (now job-wrapped, REL-1)
    // runs, instead of freezing until the request finally resolves.
    pollAgentMessagesUntilSettled,
    refreshAgentMessages: typeof refreshDriverGateState === "function"
      ? refreshDriverGateState
      : async () => {},
    resetFetchThrottle: (taskId) => planRailController.resetFetchThrottle(taskId),
    renderWorkflowStepper,
    setDriverExecutionBusy: taskActivities.channel("driver_execute", renderBusyActivity),
  };
}
function handleScreenSearchInput(event) {
  return handleScreenSearchInputController(event, screenGateControllerContext());
}
function handleScreenSortClick(event) {
  return handleScreenSortClickController(event, screenGateControllerContext());
}
function handleScreenChipClick(event) {
  return handleScreenChipClickController(event, screenGateControllerContext());
}
function handleScreenPageClick(event) {
  return handleScreenPageClickController(event, screenGateControllerContext());
}
function handleScreenBulkClick(event) {
  return handleScreenBulkClickController(event, screenGateControllerContext());
}
function handleScreenAgentRecommendClick(event) {
  return handleScreenAgentRecommendClickController(event, screenGateControllerContext());
}
function handleScreenMetricFilterInput(event) {
  return handleScreenMetricFilterInputController(event, screenGateControllerContext());
}
function handleScreenPickChange(event) {
  return handleScreenPickChangeController(event, screenGateControllerContext());
}
if (typeof document !== "undefined") {
  document.addEventListener("click", handleScreenAdjustClick);
  document.addEventListener("click", handleScreenConfirmClick);
  document.addEventListener("click", handleScreenSortClick);
  document.addEventListener("click", handleScreenChipClick);
  document.addEventListener("click", handleScreenPageClick);
  document.addEventListener("click", handleScreenBulkClick);
  document.addEventListener("click", handleScreenAgentRecommendClick);
  document.addEventListener("input", handleScreenSearchInput);
  document.addEventListener("input", handleScreenMetricFilterInput);
  document.addEventListener("change", handleScreenPickChange);
}

function agentMessageDedupPickerHtml(message, options = {}) {
  return renderDedupPicker(message, options);
}

function agentMessageJoinKeyPickerHtml(message, options = {}) {
  return renderJoinKeyPicker(message, options);
}

async function submitJoinKeySelection(button) {
  return submitJoinKeySelectionController(button, joinGateControllerContext());
}

function handleJoinKeyConfirmClick(event) {
  return handleJoinKeyConfirmClickController(event, joinGateControllerContext());
}

async function submitDedupStrategies(button) {
  return submitDedupStrategiesController(button, joinGateControllerContext());
}

function handleDedupConfirmClick(event) {
  return handleDedupConfirmClickController(event, joinGateControllerContext());
}

async function submitDedupExclude(button) {
  return submitDedupExcludeController(button, joinGateControllerContext());
}

function handleDedupExcludeClick(event) {
  return handleDedupExcludeClickController(event, joinGateControllerContext());
}
if (typeof document !== "undefined") {
  document.addEventListener("click", handleJoinKeyConfirmClick);
  document.addEventListener("change", handleJoinKeyOptionChange);
  document.addEventListener("click", handleDedupConfirmClick);
  document.addEventListener("click", handleDedupExcludeClick);
}

function agentMessageGateButtonHtml(message) {
  // UX-10: resolve the gate step's own tool (the step it is confirming) so the
  // button copy can state the consequence (确认并执行拼接/确认所选特征/...).
  const step = planRailController.planStep(message?.metadata || {});
  return renderDriverGateButton(message, {
    gateStepTool: step?.tool_ref?.tool || "",
    interactive: driverGateMessageIsActionable(message),
  });
}

async function submitDriverConfirm(button) {
  return submitDriverConfirmController(button, driverConfirmControllerContext());
}

function handleDriverConfirmClick(event) {
  return handleDriverConfirmClickController(event, driverConfirmControllerContext());
}

function driverConfirmControllerContext() {
  const selection = taskRequests.capture();
  return {
    getSelectedTaskId: () => taskSession.taskId,
    getSelectedTask: () => taskSession.task,
    api: typeof driverGateApi === "function" ? driverGateApi : api,
    setActionStatus: (...args) => { if (taskRequests.current(selection)) setActionStatus(...args); },
    setAgentMessages: (messages) => {
      if (!taskRequests.current(selection)) return;
      taskSession.replaceMessages(selection, messages);
    },
    renderAgentConversation,
    // UX-1: let the v2 gate controllers show busy state + keep the agent-message
    // stream and plan rail live while their driver turn (now job-wrapped, REL-1)
    // runs, instead of freezing until the request finally resolves.
    pollAgentMessagesUntilSettled,
    refreshAgentMessages: typeof refreshDriverGateState === "function"
      ? refreshDriverGateState
      : async () => {},
    resetFetchThrottle: (taskId) => planRailController.resetFetchThrottle(taskId),
    renderWorkflowStepper,
    setDriverExecutionBusy: taskActivities.channel("driver_execute", renderBusyActivity),
  };
}
if (typeof document !== "undefined") {
  document.addEventListener("click", handleDriverConfirmClick);
  document.addEventListener("click", handleReportDraftConfirmClick);
}

function handleReportDraftConfirmClick(event) {
  const button = event.target?.closest?.("[data-report-draft-confirm]");
  if (!button || button.disabled) return;
  event.preventDefault();
  void submitVisibleReportDraft(button);
}

if (typeof document !== "undefined") {
  document.addEventListener("input", (event) => {
    const field = event.target?.closest?.("[data-report-draft-key]");
    const table = field?.closest("[data-report-draft-table]");
    if (table) reportDraftState.edit(table.dataset.reportDraftTaskId, collectReportDraftValues(table));
  });
  document.addEventListener("click", (event) => {
    const expand = event.target?.closest?.("[data-report-draft-expand]");
    if (expand) setReportDraftExpanded(!taskSession.panels.reportDraft.expanded, { restoreFocus: true });
    const more = event.target?.closest?.("[data-report-card-more-toggle]");
    if (more) setReportCardMoreOpen(more.closest("[data-report-draft-table]"), more.getAttribute("aria-expanded") !== "true");
    const preview = event.target?.closest?.("[data-report-card-preview]");
    if (preview && !event.target.closest("a")) beginReportCardEdit(preview.closest("[data-report-card-row]"));
    const save = event.target?.closest?.("[data-report-draft-save]");
    if (save) void reportDraftState.save(workbenchTaskId()).catch(() => {});
    const resolution = event.target?.closest?.("[data-report-draft-resolve]");
    if (resolution) {
      reportDraftState.resolve(workbenchTaskId(), resolution.dataset.reportDraftResolve);
      renderReportDraftWorkspace({ force: true });
    }
    const revise = event.target?.closest?.("[data-report-draft-revise]");
    if (revise) {
      setReportDraftExpanded(false);
      const input = $("agentComposerInput");
      input.value = `请根据当前证据修订当前模型报告的「${revise.dataset.reportDraftRevise}」：`;
      input.focus();
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  document.addEventListener("keydown", (event) => {
    const inReport = Boolean(event.target?.closest?.("#reportDraftWorkspace"));
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s"
      && workbenchTask()?.task_type === "validation" && selectedTaskIsAgentMode()
      && (inReport || taskSession.panels.reportDraft.expanded)) {
      event.preventDefault();
      void reportDraftState.save(workbenchTaskId()).catch(() => {});
      return;
    }
    const preview = event.target?.closest?.("[data-report-card-preview]");
    if (preview && ["Enter", " "].includes(event.key)) {
      event.preventDefault();
      beginReportCardEdit(preview.closest("[data-report-card-row]"));
      return;
    }
  });
  // Esc runs before the Inspector's own Escape handler (capture), and is left
  // alone while an IME candidate is open.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
    const row = event.target?.closest?.(".report-card-row.is-editing");
    const inspectorOpen = $("taskInspector") && !$("taskInspector").hidden;
    if (row) {
      endReportCardEdit(row);
      row.querySelector("[data-report-card-preview]")?.focus();
    } else if (taskSession.panels.reportDraft.expanded && (event.target?.closest?.("#reportDraftWorkspace") || !inspectorOpen)) {
      setReportDraftExpanded(false, { restoreFocus: true });
    } else {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
  }, true);
  document.addEventListener("focusout", (event) => {
    if (reportCardRelocating) return;
    const row = event.target?.closest?.(".report-card-row.is-editing");
    if (row && !row.contains(event.relatedTarget)) endReportCardEdit(row);
  });
  window.addEventListener("beforeunload", (event) => {
    if (reportDraftState.hasUnsaved()) { event.preventDefault(); event.returnValue = ""; }
  });
}

async function submitVisibleReportDraft(button) {
  const table = button.closest("[data-report-draft-table]");
  const taskId = table?.dataset.reportDraftTaskId;
  if (!table || !taskId || taskId !== workbenchTaskId() || taskSession.panels.scroll.pendingContentLoadTaskId
    || reportDraftState.isConfirming(taskId)) return;
  const originalLabel = button.textContent;
  button.disabled = true;
  button.textContent = "正在生成报告…";
  reportDraftState.setConfirming([taskId], true);
  const busy = claimBusy("report_confirm", "正在生成报告…", taskId);
  const selection = taskRequests.capture();
  try {
    await reportDraftState.save(taskId);
    const draftPayload = reportDraftState.payload(taskId);
    if (!draftPayload) throw new Error("当前草稿尚未就绪");
    const result = await api(`api/tasks/${encodeURIComponent(taskId)}/agent/report-draft/confirm`, {
      method: "POST",
      body: JSON.stringify(draftPayload),
    });
    reportDraftState.discard(taskId);
    if (!taskRequests.current(selection)) return;
    taskSession.replaceMessages(selection, result?.messages);
    renderAgentConversation();
    await pollAgentMessagesUntilSettled(taskId, Promise.resolve());
    await refreshTasks();
    if (taskRequests.current(selection)) setActionStatus("报告结论已确认，正在生成 Word 和 Excel…", "busy");
  } catch (error) {
    if (!taskRequests.current(selection)) return;
    button.disabled = false;
    button.textContent = originalLabel || "确认并生成报告";
    setActionStatus("确认报告失败", "error", error?.message || "");
  } finally {
    reportDraftState.setConfirming([taskId], false);
    releaseBusy(busy);
  }
}

async function confirmAllValidationBatchReportDrafts({ parentTaskId } = {}) {
  const parentId = String(parentTaskId || taskSession.taskId || "").trim();
  if (!parentId) return;
  const overrides = {};
  let confirmationTaskIds = [];
  const busy = claimBusy("report_confirm_all", "正在生成全部报告…", parentId);
  if (!busy) return;
  const selection = taskRequests.capture({ includeModel: false });
  try {
    const detail = normalizeValidationBatchPayload(await api(`api/validation-batches/${encodeURIComponent(parentId)}`));
    const pendingIds = detail.items.filter((item) => item.pendingReportDraft && !["failed", "cancelled"].includes(item.status)).map((item) => item.childTaskId);
    if (pendingIds.some((id) => reportDraftState.isConfirming(id))) {
      throw new Error("有模型正在确认报告，请等待本次确认完成。");
    }
    confirmationTaskIds = pendingIds;
    reportDraftState.setConfirming(confirmationTaskIds, true);
    await reportDraftState.flush(pendingIds);
    for (const id of pendingIds) {
      const saved = reportDraftState.payload(id);
      if (saved) overrides[id] = saved;
    }
    await api(`api/validation-batches/${encodeURIComponent(parentId)}/report-drafts/confirm-all`, {
      method: "POST",
      body: JSON.stringify({ overrides }),
    });
    pendingIds.forEach((id) => reportDraftState.discard(id));
    if (!taskRequests.current(selection)) return;
    setActionStatus("已确认全部报告草稿，正在生成 Word、Excel 和汇总文档…", "busy");
    const currentChildId = workbenchTaskId();
    if (currentChildId) {
      await loadAgentMessages(currentChildId);
      await pollAgentMessagesUntilSettled(currentChildId, Promise.resolve());
    }
    await refreshTasks();
  } catch (error) {
    if (taskRequests.current(selection)) setActionStatus("全部确认失败", "error", error?.message || "");
    throw error;
  } finally {
    reportDraftState.setConfirming(confirmationTaskIds, false);
    releaseBusy(busy);
  }
}

function handleDriverReportDownloadClick(event) {
  const button = event.target?.closest?.("[data-driver-report-download]");
  if (!button || !taskSession.taskId) return;
  event.preventDefault();
  window.location.href = `api/tasks/${encodeURIComponent(taskSession.taskId)}/driver-report/download`;
}

function agentMessageResultDatasetHtml(message) {
  const result = message?.metadata?.result_dataset;
  const datasetId = String(result?.dataset_id || "").trim();
  if (!datasetId) return "";
  const persistedHref = String(result?.download_url || "");
  const expectedPrefix = taskSession.taskId
    ? `/api/tasks/${encodeURIComponent(taskSession.taskId)}/datasets/${encodeURIComponent(datasetId)}/download?`
    : "";
  const href = expectedPrefix
    && persistedHref.startsWith(expectedPrefix)
    && persistedHref.includes("plan_id=")
    && persistedHref.includes("step_id=")
    && persistedHref.includes("output_ref=")
    && persistedHref.includes("expected_content_hash=")
    ? safeSameOriginApiHref(persistedHref)
    : "";
  if (!href) return "";
  const title = String(result?.title || "结果数据集已生成");
  const downloadLabel = String(result?.download_label || "下载结果数据集");
  return [
    '<section class="result-dataset-download">',
    '<div class="result-dataset-download-copy">',
    `<strong>${escapeHtml(title)}</strong>`,
    // The dataset id is for tracing only; it rides in the tooltip.
    `<span title="${escapeHtml(datasetId)}">包含这一步处理后的全部样本行</span>`,
    '</div>',
    `<a class="button compact primary" data-result-dataset-download href="${escapeHtml(href)}" download>${escapeHtml(downloadLabel)}</a>`,
    '</section>',
  ].join("");
}

// 2026-10-19 (plan batch 3 follow-up): a finished validation report shows its
// files in the conversation as well as in the rail's 产物 list. The actions
// reuse the rail's handlers, so preview and download behave identically.
function artifactCardHtml(rows = []) {
  const items = rows.filter(Boolean);
  if (!items.length) return "";
  const icons = typeof RAIL_ARTIFACT_ICONS === "undefined" ? {} : RAIL_ARTIFACT_ICONS;
  return [
    '<section class="artifact-card" aria-label="产物">',
    ...items.map((row) => [
      '<div class="artifact-row">',
      icons[row.icon] || icons.doc || "",
      '<span class="artifact-row-name">',
      `<b>${escapeHtml(row.name)}</b>`,
      row.detail ? `<small>${escapeHtml(row.detail)}</small>` : "",
      "</span>",
      '<span class="artifact-row-actions">',
      ...(row.actions || []).map((action) => (
        `<button type="button" class="artifact-action" data-artifact-action="${escapeHtml(action.action)}">${escapeHtml(action.label)}</button>`
      )),
      "</span>",
      "</div>",
    ].join("")),
    "</section>",
  ].join("");
}

function agentMessageValidationArtifactsHtml(message) {
  if (message?.stage !== "word_report_ready" || message?.metadata?.report_ready !== true) return "";
  // Same readiness check as the rail's 产物 rows: the report exists, the task
  // finished, and no report job is rewriting it right now.
  if (!completedReportReadyForDownloads({ action: "report" })) return "";
  return artifactCardHtml([
    {
      icon: "doc",
      name: "验证报告",
      detail: "Word，按确认后的报告文案生成",
      actions: [
        { label: "预览", action: "previewWordReport" },
        { label: "下载Word", action: "downloadWordReport" },
      ],
    },
    {
      icon: "sheet",
      name: "指标明细",
      detail: "Excel，平台计算的全部指标",
      actions: [{ label: "下载Excel", action: "downloadExcelAnalysis" }],
    },
  ]);
}

function handleArtifactActionClick(event) {
  const button = event.target?.closest?.("[data-artifact-action]");
  if (!button || !$("resultScrollContent")?.contains(button)) return;
  event.preventDefault();
  const actionId = button.dataset.artifactAction;
  const config = workflowActionConfig(actionId);
  if (config) runAction(config.action, { actionId, busyText: config.busyText });
}
if (typeof document !== "undefined") {
  document.addEventListener("click", handleArtifactActionClick);
}

function agentMessageReportDownloadHtml(message) {
  return renderReportDownloadCard(message, { task: taskSession.task });
}

if (typeof document !== "undefined") {
  document.addEventListener("click", handleDriverReportDownloadClick);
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

// Red flags are read from the backend's already-emitted "⚠️" markers for the
// compact task status.  Agent prose itself remains unboxed; structured widgets
// own their individual visual surfaces.
function driverGateRedFlags(message) {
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
function agentGateUsesConversationOnly(options = {}) {
  return options.conversationOnly === true;
}

function stripGateButtonsHtml(html) {
  // Historical gate widgets remain valuable evidence, but stale continuation
  // buttons must not survive after a newer gate appears. Passive component
  // controls (collapse, local inspection) do not advance the workflow and stay
  // useful. The latest typed gate bypasses this filter and remains actionable.
  return String(html || "").replace(
    /<button\b(?![^>]*\bdata-gate-passive-control\b)[^>]*>[\s\S]*?<\/button>/gi,
    "",
  );
}

function normalizeAgentConversationGateContent(content) {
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

function agentMessageGateBodyHtml(message, interactive, options = {}) {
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
}

function agentMessageStrategyClarificationBodyHtml(message, interactive) {
  return agentMessageStrategyClarificationHtml(message, { interactive });
}

// B-line: a repair report reads "已撤销" once a later message undoes it, and
// only the newest still-undoable report keeps its undo button. The full
// timeline is the source, since incremental pages miss earlier reports.
function currentRepairTimelineState() {
  const messages = typeof taskSession !== "undefined" && Array.isArray(taskSession?.messages)
    ? taskSession.messages
    : [];
  return repairTimelineState(messages);
}

function agentMessageHtml(message, labelStage = message?.stage, options = {}) {
  message = gateMessageForCurrentTool(message);
  const role = message.role === "user" ? "user" : "assistant";
  const isTuningProgress = role === "assistant"
    && String(message?.metadata?.kind || "") === "tool_progress"
    && Boolean(normalizeModelTuningProgress(message));
  const hasWorkflowError = role === "assistant"
    && hasWorkflowErrorDiagnostic(message?.metadata || {});
  const isStrategyClarification = role === "assistant"
    && !hasWorkflowError
    && isStrategyClarificationMessageController(message);
  // join_c1 turns carry no explicit metadata.kind (backend groups them with
  // "gate" for turn-boundary purposes at turn_handlers.py:612) but are the
  // same needs_confirmation moment — the C1 role-assignment form — so they
  // get the same card treatment.
  const isGate = role === "assistant"
    && !hasWorkflowError
    && (message?.metadata?.kind === "gate" || Boolean(message?.metadata?.join_c1));
  const hasWidget = isGate && driverGateHasWidgetController(message);
  const agentConversationOnly = agentGateUsesConversationOnly(options)
    && !(hasWidget && Boolean(options.isLatestGate));
  const conversationOnly = isGate && agentConversationOnly;
  const className = role === "user"
    ? "agent-message user"
    : `agent-message assistant${isGate ? " has-gate" : ""}${conversationOnly ? " conversation-only-gate" : ""}${isStrategyClarification ? " has-strategy-clarification" : ""}${hasWorkflowError ? " has-workflow-error" : ""}`;
  const streaming = agentMessageIsStreaming(message);
  const thinking = agentMessageIsThinking(message);
  const draftValues = message?.metadata?.draft_values;
  const hasDraftTable = role === "assistant"
    && message?.stage === "word_conclusion_draft"
    && hasReportDraftValues(draftValues)
    && !thinking;
  const displayContent = role === "assistant"
    ? memoryCitationContent(agentVisibleContent(message), message?.metadata || {})
    : agentVisibleContent(message);
  const visibleContent = role === "assistant" && agentGateUsesConversationOnly(options)
    ? normalizeAgentConversationGateContent(displayContent)
    : displayContent;
  const legacyContentHtml = thinking || hasDraftTable
    ? ""
    : formatAgentMessageContent(visibleContent, { markdown: role === "assistant" });
  const contentHtml = thinking
    ? agentThinkingHtml()
    : role === "assistant"
      ? workflowMessageContentHtml(message, () => legacyContentHtml, {
        repairState: message?.metadata?.repair_report ? currentRepairTimelineState() : null,
      })
      : legacyContentHtml;
  const memoryReferencesHtml = role === "assistant"
    ? agentMemoryReferencesHtml(message?.metadata?.memory_references)
    : "";
  // Batch 3b: Agent-mode-only reply guidance travels as structured metadata so
  // the message content stays mode-neutral (marvis/agent/quick_replies.py).
  const replyHint = role === "assistant" && !thinking
    ? String(message?.metadata?.reply_hint || "").trim()
    : "";
  const replyHintHtml = replyHint ? `<p class="agent-reply-hint">${escapeHtml(replyHint)}</p>` : "";
  const messageId = message?.id ? String(message.id) : "";
  // Batch 3a: a regenerated draft supersedes the earlier one, so only the newest
  // revision offers the report entry point (multi-model batches showed two).
  const supersededDraft = hasDraftTable && options.isLatestReportDraft === false;
  const reportDraftHtml = !hasDraftTable
    ? ""
    : supersededDraft
      ? '<p class="report-draft-superseded">这一版报告草稿已被后面的新版本取代。</p>'
      : '<div class="report-draft-slot" data-report-draft-slot></div>';
  const idAttr = messageId ? ` data-agent-message-id="${escapeHtml(messageId)}"` : "";
  const stageAttr = message?.stage
    ? ` data-agent-stage="${escapeHtml(String(message.stage))}"`
    : "";
  const resultAttr = agentMessageIsResult(message) ? ' data-agent-result="true"' : "";
  // D17 (batch 6b): the plan rail's step jumps to its latest message.
  const planStepAttr = planStepMessageAttrs(message?.metadata);
  // VD-2/UX-2: only the latest typed gate (stale-protection identical to manual
  // mode's latestInteractiveScreenMessageId / lastAssistantMessageId) renders
  // its widgets as interactive; earlier gate cards render the same widgets as
  // read-only snapshots so a stale card cannot be actioned against an
  // already-advanced step.
  const interactive = hasWidget
    && Boolean(options.isLatestGate)
    && !conversationOnly
    && driverGateMessageIsActionable(message);
  const clarificationInteractive = !agentConversationOnly && isStrategyClarification
    && Boolean(messageId)
    && messageId === lastAssistantMessageIdController(taskSession.messages);
  const rawBodyHtml = [
    `<div class="agent-message-content${hasDraftTable ? " hidden" : ""}" data-agent-streaming="${streaming ? "true" : "false"}" data-agent-thinking="${thinking ? "true" : "false"}">${contentHtml}</div>`,
    reportDraftHtml,
    isStrategyClarification
      ? agentMessageStrategyClarificationBodyHtml(message, clarificationInteractive)
      : "",
    role === "assistant" && hasWidget
      ? agentMessageGateBodyHtml(message, interactive, { conversationOnly })
      : "",
    role === "assistant" ? renderModelTuningMessageProgress(message) : "",
    role === "assistant" && !hasWidget ? `${agentMessageModelDeliveryHtml(message)}${agentMessageTablesHtml(message)}${agentMessageResultDatasetHtml(message)}${conversationActionCardHtml(message, taskSession.messages)}${agentMessageReportDownloadHtml(message)}${agentMessageValidationArtifactsHtml(message)}` : "",
    role === "assistant" && !conversationOnly ? agentMessageGateButtonHtml(message) : "",
  ].join("");
  const bodyHtml = agentConversationOnly
    && role === "assistant"
    && (isGate || hasWorkflowError || isStrategyClarification)
    ? stripGateButtonsHtml(rawBodyHtml)
    : rawBodyHtml;
  return [
    `<article class="${className}"${idAttr}${stageAttr}${resultAttr}${planStepAttr}${role === "assistant" && !options.hideMeta ? ' data-run-start="true"' : ""}>`,
    // D6: the first message of each consecutive Agent run shows the mascot
    // avatar (data-run-start). Every Agent message carries a face so the
    // 只看结果 filter can show one on a result whose run-start is filtered out;
    // CSS hides the rest. Faces render idle and syncLiveAgentFaces sets the
    // newest run-start live, so a status change never re-renders the messages.
    role === "assistant"
      ? agentFaceHtml(!options.hideMeta ? { face: "idle", label: agentStageLabel(labelStage) } : { face: "idle" })
      : "",
    role === "assistant" && (!options.hideMeta || isTuningProgress) ? agentMessageMetaHtml(agentMessageMetaLabel(message, labelStage), agentStageLabel(labelStage)) : "",
    // Agent prose stays in the normal conversation flow.  Functional widgets
    // inside bodyHtml (ingest notice, C1 table, screening panel, etc.) retain
    // their own visual shells; the entire reply is no longer wrapped in a
    // large coloured gate card.
    bodyHtml,
    agentMessageDisplay.repeatCount(message) > 1
      ? `<span class="agent-message-repeat" data-agent-repeat-count="${agentMessageDisplay.repeatCount(message)}">相同消息 ×${agentMessageDisplay.repeatCount(message)}</span>`
      : "",
    replyHintHtml,
    memoryReferencesHtml,
    "</article>",
  ].join("");
}

// Batch 3a "只看结果": a message is a result when it carries platform output
// (tables, downloads, model delivery, a report draft). Read from metadata only.
function agentMessageIsResult(message) {
  if (message?.role !== "assistant") return false;
  const metadata = message?.metadata || {};
  if (Array.isArray(metadata.tables) && metadata.tables.length) return true;
  if (Array.isArray(metadata.report_downloads) && metadata.report_downloads.length) return true;
  if (metadata.report_download?.download_url) return true;
  if (metadata.result_dataset?.dataset_id) return true;
  if (["sql_query_result", "monitoring_schedule_created"].includes(metadata.conversation_action?.kind)) return true;
  if (metadata.model_delivery) return true;
  if (metadata.risk_analysis_report) return true;
  if (metadata.summary_download_url) return true;
  return message?.stage === "word_conclusion_draft" && hasReportDraftValues(metadata.draft_values);
}

function agentThinkingHtml() {
  return [
    '<span class="agent-thinking" role="status" aria-live="polite">',
    '<span class="agent-thinking-text">正在思考</span>',
    '<span class="agent-thinking-dots" aria-hidden="true"><span></span><span></span><span></span></span>',
    "</span>",
  ].join("");
}

function agentValidatorAlias(validator) {
  return agentValidatorAliases[String(validator || "").trim()] || "";
}

function agentStageLabel(_stage) {
  return agentValidatorAlias(taskSession.task?.validator) || "Agent";
}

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

function agentMessagePlanStep(metadata = {}) {
  return planRailController.planStep(metadata, taskSession.taskId);
}

// D6: the avatar replaces the default speaker word; a brand.json validator alias
// and the phase / step / round context stay visible
// ("Agent · 特征 · 筛选特征" -> "特征 · 筛选特征").
function agentMessageMetaHtml(label, speaker) {
  const text = String(label || "");
  const visible = speaker === "Agent" && text.startsWith("Agent")
    ? text.slice("Agent".length).replace(/^ · /, "")
    : text;
  const parts = visible.split(" · ").map((part, index) => (
    `<span${index === 0 && part === speaker ? ' translate="no"' : ""}>${escapeHtml(part)}</span>`
  ));
  return visible ? `<div class="agent-message-meta">${parts.join(" · ")}</div>` : "";
}

function formatAgentMessageContent(content, { markdown = false } = {}) {
  if (markdown) return renderAgentMarkdown(content);
  return escapeHtml(content).replaceAll("\n", "<br>");
}

function shouldPreserveOptimisticAgentMessages(nextMessages = []) {
  const optimisticCount = taskSession.messages.filter((message) => message?.metadata?.optimistic).length;
  return optimisticCount > 0 && nextMessages.length < taskSession.messages.length;
}

function agentMessageCanPollIncrementally({ preserveOptimistic = false } = {}) {
  if (preserveOptimistic || !taskSession.messages.length) return false;
  if (latestPendingReportDraftMessageId(taskSession.messages)) return false;
  return !taskSession.messages.some((message) => message?.metadata?.optimistic || message?.metadata?.streaming);
}

function mergeIncrementalAgentMessages(nextMessages = []) {
  if (!nextMessages.length) return false;
  const seen = new Set(taskSession.messages.map((message) => message.id).filter(Boolean));
  const additions = nextMessages.filter((message) => !seen.has(message.id));
  if (!additions.length) return false;
  taskSession.appendMessages(taskRequests.capture(), additions);
  return true;
}

async function loadAgentMessages(taskId = workbenchTaskId(), { preserveOptimistic = false } = {}) {
  if (taskId && !isWorkbenchTaskId(taskId)) return;
  const messageTask = (
    (taskId === taskSession.modelId && taskSession.model)
    || findTaskInCache(taskId)
    || taskSession.task
  );
  // Driver tasks have a conversation in manual mode too (controls, no LLM).
  const hasConversation = selectedTaskIsAgentMode(messageTask) || taskUsesPlanRail(messageTask);
  if (!taskId || !hasConversation) {
    taskSession.replaceMessages(taskRequests.capture(), []);
    renderAgentConversation();
    return;
  }
  const useIncremental = agentMessageCanPollIncrementally({ preserveOptimistic });
  const lastMessageId = useIncremental ? taskSession.messages[taskSession.messages.length - 1]?.id : "";
  const suffix = lastMessageId ? `?after_id=${encodeURIComponent(lastMessageId)}` : "";
  const request = taskRequests.begin("messages", { operation: "agent" });
  try {
    const payload = await api(`api/tasks/${taskId}/agent/messages${suffix}`, { signal: request.signal });
    if (!taskRequests.accepts(request) || !isWorkbenchTaskId(taskId)) return;
    const nextMessages = payload.messages || [];
    if (!taskSession.messages.length) {
      // Loading history cannot reconstruct the evidence of past reruns. Only
      // newly observed triggers may freeze the live result the user just saw.
      const initialIds = taskInitialRerunIds.get(taskId) || new Set();
      for (const message of nextMessages) {
        if (agentRerunMessageFingerprint(message)) initialIds.add(String(message.id || ""));
      }
      taskInitialRerunIds.set(taskId, initialIds);
    }
    if (payload.incremental) {
      if (mergeIncrementalAgentMessages(nextMessages)) renderAgentConversation();
      return;
    }
    if (preserveOptimistic && shouldPreserveOptimisticAgentMessages(nextMessages)) {
      // Keep local messages while refreshing matching server metadata (for
      // example labels returned after the UI language changes).
      const nextById = new Map(nextMessages.filter((message) => message.id).map((message) => [message.id, message]));
      const existingIds = new Set(taskSession.messages.map((message) => message.id).filter(Boolean));
      const merged = taskSession.messages.map((message) => nextById.get(message.id) || message);
      merged.push(...nextMessages.filter((message) => !message.id || !existingIds.has(message.id)));
      taskSession.replaceMessages(request, merged, taskId);
      renderAgentConversation();
      return;
    }
    taskSession.replaceMessages(request, nextMessages, taskId);
    renderAgentConversation();
  } catch (error) {
    if (taskRequests.accepts(request)) throw error;
  } finally {
    taskRequests.finish(request);
  }
}

const pollScheduler = createVisiblePollScheduler();
const taskPulseController = createTaskPulseController({
  read: (context) => {
    const child = context.resourceId !== context.taskId
      ? `?child_task_id=${encodeURIComponent(context.resourceId)}` : "";
    return api(`/api/tasks/${encodeURIComponent(context.taskId)}/pulse${child}`);
  },
  apply: applyTaskPulseChanges,
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    taskPulseController.invalidate();
    const taskId = workbenchTaskId();
    if (taskId) void refreshTaskPulse(taskId).catch(() => null);
  }
});

function taskPulseContext(taskId) {
  const selected = isWorkbenchTaskId(taskId);
  const parentId = selected ? taskSession.taskId : taskId;
  return {
    taskId: parentId,
    resourceId: selected ? workbenchTaskId() : taskId,
    view: taskRequests.capture({ operation: "agent" }),
    selected,
  };
}

async function applyTaskPulseChanges(context, changed) {
  const current = () => !context.selected || (
    taskRequests.current(context.view) && workbenchTaskId() === context.resourceId
  );
  if (!current() || pollScheduler.hidden()) return false;
  if (changed.has("task_list") || changed.has("task")) await refreshTasks();
  if (!current() || pollScheduler.hidden()) return false;
  if (!context.selected) { renderTaskList(); return true; }
  const taskId = context.resourceId;
  if (taskId !== context.taskId && changed.has("model_task")) {
    const task = await api(`/api/tasks/${encodeURIComponent(taskId)}`);
    if (!current() || pollScheduler.hidden()) return false;
    taskSession.projectModel(context.view, task);
  }
  if (changed.has("batch") && isValidationBatchTask(taskSession.task)) {
    const batch = await validationBatchPanelController.selectTask(taskSession.task, {
      force: true, refreshProjectedChild: false,
    });
    if (!batch) return false;
  }
  if (!current() || pollScheduler.hidden()) return false;
  // Observe rerun triggers while the previous evidence is still on screen.
  // Otherwise the same pulse could freeze new metrics as a historical result.
  if (changed.has("messages") && (selectedTaskIsAgentMode(workbenchTask()) || taskUsesPlanRail(workbenchTask()) || usesAgentValidationWorkbench(taskSession.task))) {
    await loadAgentMessages(taskId, { preserveOptimistic: true });
  }
  if (!current() || pollScheduler.hidden()) return false;
  if (changed.has("evidence")) await loadTaskEvidence(taskId, { loadContract: false, throwOnError: true });
  if (!current() || pollScheduler.hidden()) return false;
  if (changed.has("contract")) await loadValidationInputContract(taskId, { throwOnError: true });
  if (!current() || pollScheduler.hidden()) return false;
  if (changed.has("report_fields")) await loadReportFields(taskId);
  if (!current() || pollScheduler.hidden()) return false;
  if (changed.has("plans") && taskUsesPlanRail(taskSession.task)) {
    planRailController.resetFetchThrottle(context.taskId, { invalidate: false });
    await planRailController.maybeFetchPlan(context.taskId, { throwOnError: true });
  }
  if (!current()) return false;
  if (changed.size) renderChangedValidationViews();
  return true;
}

async function refreshTaskPulse(taskId) {
  const context = taskPulseContext(taskId);
  if (pollScheduler.hidden()) await pollScheduler.wait(0);
  if (context.selected && !taskRequests.current(context.view)) return null;
  try {
    if (await taskPulseController.refresh(context) === null) return null;
  } catch (error) {
    if (![403, 404].includes(error?.status)) throw error;
    // The selected task may have been removed or access revoked. The scoped
    // list is still readable and clears a no-longer-visible selection.
    if (!pollScheduler.hidden()) await refreshTasks();
    return null;
  }
  return taskId === taskSession.modelId ? taskSession.model : findTaskInCache(taskId);
}

async function pollAgentMessagesUntilSettled(taskId, pendingPromise, { preserveOptimistic = false } = {}) {
  const selection = taskRequests.capture({ operation: "agent" });
  let settled = false;
  const settlement = pendingPromise.then(
    () => { settled = true; },
    () => { settled = true; },
  );
  while (!settled && taskRequests.current(selection) && isWorkbenchTaskId(taskId)) {
    const reason = await pollScheduler.wait(taskPulseController.delay(taskPulseContext(taskId)), settlement);
    if (reason === "settled" || settled || !taskRequests.current(selection) || !isWorkbenchTaskId(taskId)) break;
    try {
      await refreshTaskPulse(taskId);
    } catch (_) {
      // The primary request path owns user-visible errors; retry the pulse.
    }
  }
  if (taskRequests.current(selection) && !pollScheduler.hidden()) await reloadDataWorkspace(taskId, { silent: true });
}

async function handleAgentMaterialSelectionRequest(taskId) {
  const selection = taskRequests.capture();
  const task = findTaskInCache(taskId) || (taskSession.taskId === taskId ? taskSession.task : null);
  if (!task) {
    setActionStatus("无法打开材料选择。", "error", "请刷新任务后重试。");
    return false;
  }
  const selectedMaterialsTask = await materialBindingDialog.ensureMaterialSelection(task, { force: true });
  if (!taskRequests.current(selection)) return false;
  if (!selectedMaterialsTask) {
    setActionStatus("等待选择验证材料。", "info", "完成材料选择后请重新扫描材料。");
    return false;
  }
  setSelectedTask(selectedMaterialsTask);
  rememberSelectedTaskId(selectedMaterialsTask.id);
  await refreshTasks();
  await reloadDataWorkspace(taskId, { silent: true });
  if (taskSession.taskId === taskId) {
    if ((selectedMaterialsTask.run_mode || task.run_mode) === "agent") {
      setActionStatus("材料选择已保存，正在重新扫描。", "info");
      continueAgentAfterMaterialSelection(taskId);
    } else {
      setActionStatus("材料选择已保存。", "success", "下一步：请重新扫描材料。");
    }
  }
  return true;
}

// Saving new materials is the go-ahead to rescan (eval round 1: the Agent
// said "保存后再重新扫描", then nothing happened until the user typed 继续).
// Sent like a quick reply once the Agent request that opened the dialog has
// released its busy claim.
function continueAgentAfterMaterialSelection(taskId, attempt = 0) {
  setTimeout(() => {
    if (taskSession.taskId !== taskId) return;
    if (taskBusyAction(taskId) || agentSendIsStopMode()) {
      if (attempt < 50) continueAgentAfterMaterialSelection(taskId, attempt + 1);
      return;
    }
    const input = $("agentComposerInput");
    if (!input) return;
    input.value = "继续验证";
    autoGrowComposerInput();
    updateAgentSendDisabled();
    runAction(startAgentValidation, {
      actionId: "agent",
      busyText: "Agent 正在处理...",
      taskId: workbenchTaskId(),
    });
  }, attempt ? 120 : 0);
}

async function startAgentValidation() {
  const taskId = workbenchTaskId();
  if (!taskId) return;
  const input = $("agentComposerInput");
  const originalValue = input.value;
  const content = input.value.trim();
  if (!content) {
    setActionStatus("请输入要交给 Agent 的任务。", "error");
    return;
  }
  // Agent mode is manual operation delegated to an LLM and therefore requires a
  // configured model. Manual risk intake is the one deterministic exception: the
  // existing risk state machine parses the operator's explicit analysis type and
  // material contract without invoking an LLM.
  const deterministicRiskIntake = selectedTaskNeedsManualRiskIntake();
  const deterministicPortfolioTurn = deterministicRiskIntake
    ? false
    : selectedTaskNeedsDeterministicPortfolioTurn();
  const deterministicTurn = deterministicRiskIntake || deterministicPortfolioTurn;
  if (!deterministicTurn) {
    const unavailableModelMessage = agentModelUnavailableMessage();
    if (showAgentModelGuidance(unavailableModelMessage)) return;
  }
  const busy = claimBusy("agent", "Agent 正在处理...", taskId, "agent:request");
  if (!busy) return;
  try {
    const selection = taskRequests.advance("agent");
    taskRequests.advance("plan");
    setAgentComposerNotice("");
    const modelId = deterministicTurn ? "" : ($("agentModelSelect")?.value || "");
    input.value = "";
    autoGrowComposerInput();
    updateAgentSendDisabled();
    const optimisticMessage = appendOptimisticAgentUserMessage(content, modelId);
    const optimisticThinkingMessage = appendOptimisticAgentThinkingMessage(modelId);
    const request = taskSession.beginAgentRequest(taskId);
    const requestBody = { content };
    if (!deterministicTurn) {
      requestBody.model_id = modelId || null;
      requestBody.effort = agentEffort();
      requestBody.acceptance_mode = agentAcceptanceModeValue();
    }
    let result;
    try {
      // A revision or chat confirmation must see the latest local edits, even
      // when sent before the autosave delay or after a previous save failed.
      if (reportDraftState.get(taskId)) await reportDraftState.save(taskId);
      const requestPromise = sendAgentMessage(api, taskId, requestBody, { signal: request.signal, timeoutMs: agentMessageTimeoutMs(llmSettings, requestBody) });
      const streamPollPromise = pollAgentMessagesUntilSettled(taskId, requestPromise, { preserveOptimistic: true });
      result = await requestPromise;
      await streamPollPromise;
    } catch (error) {
      if (!taskRequests.current(selection)) return;
      removeOptimisticAgentMessage(optimisticMessage.id);
      removeOptimisticAgentMessage(optimisticThinkingMessage.id);
      if (error?.name === "AbortError") {
        autoGrowComposerInput();
        updateAgentSendDisabled();
        setActionStatus("已停止当前动作，请问有什么指示？", "stopped");
        return;
      }
      input.value = originalValue;
      autoGrowComposerInput();
      updateAgentSendDisabled();
      if (showAgentModelGuidance(agentModelConfigurationErrorMessage(error))) return;
      throw error;
    } finally {
      taskSession.finishAgentRequest(request);
    }
    if (!taskRequests.current(selection)) return result;
    taskRequests.advance("plan");
    taskSession.replaceMessages(selection, result.messages, taskId);
    renderAgentConversation();
    if (result.status === "cancel_requested") {
      await waitForAgentValidation(taskId, { stopping: true });
      return;
    }
    if (
      result.status === "awaiting_material_selection"
      || result.ui_action?.type === "select_validation_materials"
    ) {
      await handleAgentMaterialSelectionRequest(taskId);
      return;
    }
    if (result.status !== "accepted") return;
    await waitForAgentValidation(taskId);
  } finally {
    releaseBusy(busy);
  }
}

async function uploadRiskAnalysisMaterials(files) {
  const taskId = requireTaskId(taskSession.taskId, "上传风险分析材料");
  const selection = taskRequests.capture();
  if (
    !selectedTaskIsRiskAnalysisAgent()
    && !selectedTaskNeedsManualRiskIntake()
  ) {
    throw new Error("当前任务不支持风险分析材料上传。");
  }
  const selectedFiles = Array.from(files || []);
  if (!selectedFiles.length) return;
  const uploadButton = $("riskMaterialUploadButton");
  if (uploadButton) uploadButton.disabled = true;
  setAgentComposerNotice(`正在上传 ${selectedFiles.length} 个材料文件...`);
  try {
    for (const file of selectedFiles) {
      await uploadDataset(taskId, file, { role: "sample" });
    }
    await reloadDataWorkspace(taskId, { silent: true });
    if (!taskRequests.current(selection)) return;
    const names = selectedFiles.map((file) => file.name).join("、");
    const input = $("agentComposerInput");
    input.value = `已上传材料：${names}。请检查表结构和字段是否满足要求，并继续分析。`;
    autoGrowComposerInput();
    updateAgentSendDisabled();
    setAgentComposerNotice(`已上传 ${selectedFiles.length} 个文件，正在校验字段...`);
    await startAgentValidation();
  } finally {
    if (taskRequests.current(selection)) {
      if (uploadButton) uploadButton.disabled = false;
      const picker = $("riskMaterialUploadInput");
      if (picker) picker.value = "";
    }
  }
}

async function dispatchAgentValidation(taskId = taskSession.taskId) {
  const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "Agent 初始化");
  const busy = claimBusy("agent", "Agent 正在初始化...", normalizedTaskId, "agent:request");
  if (!busy) return;
  try {
    const selection = taskRequests.advance("agent");
    taskRequests.advance("plan");
    const modelId = $("agentModelSelect").value || "";
    const result = await api(`/api/tasks/${normalizedTaskId}/agent/start`, {
      method: "POST",
      body: JSON.stringify({
        model_id: modelId || null,
        effort: agentEffort(),
        acceptance_mode: agentAcceptanceModeValue(),
      }),
    });
    if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
    taskRequests.advance("plan");
    taskSession.replaceMessages(selection, result.messages, taskId);
    renderAgentConversation();
    if (result.status !== "accepted") return result;
    await waitForAgentValidation(normalizedTaskId);
    return result;
  } finally {
    releaseBusy(busy);
  }
}

async function stopAgentValidation(taskId = workbenchTaskId()) {
  invalidateAgentBatchAutoRun();
  const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "Agent 停止");
  const busy = claimBusy("agent", "Agent 正在停止...", normalizedTaskId, "agent:stop-request");
  if (!busy) return;
  try {
    const selection = taskRequests.advance("agent");
    taskRequests.advance("plan");
    setAgentComposerNotice("");
    taskSession.abortAgentRequest(normalizedTaskId);
    const result = await api(`api/tasks/${normalizedTaskId}/agent/stop`, {
      method: "POST",
    });
    if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
    taskRequests.advance("plan");
    taskSession.replaceMessages(selection, result.messages, taskId);
    renderAgentConversation();
    updateAgentSendDisabled();
    if (result.status === "cancel_requested") {
      await waitForAgentValidation(normalizedTaskId, { stopping: true });
      return;
    }
    setActionStatus(result.message || "已停止当前动作，请问有什么指示？", "stopped");
  } finally {
    releaseBusy(busy);
  }
}

async function stopAgentValidationByMessage(content, taskId = workbenchTaskId()) {
  invalidateAgentBatchAutoRun();
  const normalizedTaskId = requireTaskId(taskId || taskSession.taskId, "Agent 停止");
  const busy = claimBusy("agent", "Agent 正在停止...", normalizedTaskId, "agent:stop-request");
  if (!busy) return;
  try {
    const selection = taskRequests.advance("agent");
    taskRequests.advance("plan");
    const text = String(content || "").trim();
    if (!agentComposerStopIntent(text)) {
      setAgentComposerNotice("请输入明确的停止指令，例如“停止当前动作”。", "info");
      return;
    }
    const input = $("agentComposerInput");
    if (input) {
      input.value = "";
      autoGrowComposerInput();
      updateAgentSendDisabled();
    }
    const result = await sendAgentMessage(api, normalizedTaskId, { content: text }, { timeoutMs: agentMessageTimeoutMs(llmSettings) });
    if (!taskRequests.current(selection) || !isWorkbenchTaskId(normalizedTaskId)) return result;
    taskRequests.advance("plan");
    taskSession.replaceMessages(selection, result.messages, taskId);
    renderAgentConversation();
    updateAgentSendDisabled();
    if (result.status === "cancel_requested") {
      await waitForAgentValidation(normalizedTaskId, { stopping: true });
      return;
    }
    setActionStatus(result.message || "当前没有可停止的 Agent 动作。", "info");
  } finally {
    releaseBusy(busy);
  }
}

async function waitForAgentValidation(taskId, { stopping = false } = {}) {
  const selection = taskRequests.capture({ operation: "agent" });
  const busyText = stopping ? "Agent 正在停止..." : "Agent 正在执行验证...";
  const busy = claimBusy("agent", busyText, taskId, stopping ? "agent:stop-poll" : "agent:poll");
  if (isWorkbenchTaskId(taskId)) setActionStatus(busyText, "busy");
  try {
    const progressPromise = pollValidationProgress(
      new Set(["scanned", "executed", "writing_artifacts", "failed", "succeeded", "review_required"]),
      taskId,
      { stopping, settleWhenServerIdle: true },
    );
    const streamPollPromise = pollAgentMessagesUntilSettled(taskId, progressPromise);
    const finalTask = await progressPromise;
    await streamPollPromise;
    if (taskRequests.current(selection) && isWorkbenchTaskId(taskId)) {
      await loadAgentMessages(taskId);
      if (!taskRequests.current(selection)) return finalTask;
      await loadReportFields(taskId);
      if (!taskRequests.current(selection)) return finalTask;
      if (stopping || agentValidationStopped(finalTask || workbenchTask())) {
        setActionStatus("Agent 已停止，可根据当前阶段结果重新发起或继续下一步。", "stopped");
        return finalTask;
      }
      if (agentValidationPaused(finalTask || workbenchTask())) {
        setActionStatus("当前阶段已完成，等待你的下一步指令。", "success");
        return finalTask;
      }
      if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
        setTaskFailureActionStatus(finalTask || taskSession.task);
      } else {
        setActionStatus("Agent 已完成当前处理。", "success");
      }
    }
    return finalTask;
  } finally {
    releaseBusy(busy);
  }
}

function agentValidationStopped(task) {
  return task?.stopped === true;
}

function agentValidationPaused(task) {
  const status = task?.status || "";
  return ["scanned", "executed", "writing_artifacts", "review_required"].includes(status);
}

function invalidateAgentBatchAutoRun() {
  agentBatchAutoRunGeneration += 1;
}

function maybeResumeAgentValidationBatch() {
  if (!usesAgentValidationWorkbench(taskSession.task)) return;
  void continueAgentValidationBatch();
}

function agentBatchChildIsTerminal(task) {
  return ["succeeded", "failed", "cancelled"].includes(
    String(task?.status || "").toLowerCase(),
  );
}

function agentBatchAutoRunIsFinished(payload) {
  const parentStatus = String(payload?.status || "").toLowerCase();
  if (["completed", "succeeded", "failed", "cancelled"].includes(parentStatus)) {
    return true;
  }
  const items = payload?.items || [];
  if (!items.length) return true;
  return items.every((item) => {
    const status = String(item.status || "").toLowerCase();
    if (["succeeded", "failed", "cancelled"].includes(status)) return true;
    return status === "review_required" && Boolean(item.reportComplete);
  });
}

async function agentBatchChildNeedsInputConfirmation(childId) {
  try {
    const record = await api(
      `/api/tasks/${encodeURIComponent(childId)}/validation-input-contract`,
    );
    return record?.status === "pending_confirmation" || record?.status === "blocked";
  } catch (_error) {
    return false;
  }
}

async function continueAgentValidationBatch({ resumeChildId = "" } = {}) {
  if (!usesAgentValidationWorkbench(taskSession.task)) return;
  if (agentBatchAutoRunPromise) return agentBatchAutoRunPromise;
  const run = runContinueAgentValidationBatch({ resumeChildId });
  const tracked = run.finally(() => {
    if (agentBatchAutoRunPromise === tracked) agentBatchAutoRunPromise = null;
    renderEmptyConversationAction();
  });
  agentBatchAutoRunPromise = tracked;
  return agentBatchAutoRunPromise;
}

async function runContinueAgentValidationBatch({ resumeChildId = "" } = {}) {
  const generation = agentBatchAutoRunGeneration;
  const parentId = taskSession.taskId;
  if (!parentId || !usesAgentValidationWorkbench(taskSession.task)) return;
  agentAcceptanceMode = "auto_accept";
  renderAgentAcceptanceModePreference();
  let payload;
  try {
    await validationBatchPanelController.selectTask(taskSession.task, { force: true });
    const raw = await api(`api/validation-batches/${encodeURIComponent(parentId)}`);
    payload = normalizeValidationBatchPayload(raw, parentId);
  } catch (error) {
    setActionStatus("读取多模型任务失败，无法自动审查。", "error", error?.message || "");
    return;
  }
  if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
  if (agentBatchAutoRunIsFinished(payload)) return;
  if (!llmSettings.enabled_models?.length) {
    await loadLLMSettings({ silent: true });
    if (!llmSettings.enabled_models?.length) {
      setActionStatus("待配置大模型", "info", "请在对话输入区配置大模型后继续自动审查。草稿仍可编辑和确认。");
      return;
    }
  }
  const items = [...(payload.items || [])].sort((left, right) => left.ordinal - right.ordinal);
  const resumeId = String(resumeChildId || "").trim();
  let seenResume = !resumeId;
  setActionStatus("正在按自动审查逐个执行模型验证…", "busy");
  for (const item of items) {
    if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
    const childId = item.childTaskId;
    if (!childId) continue;
    if (item.pendingReportDraft) continue;
    if (!seenResume) {
      if (childId === resumeId) seenResume = true;
      else continue;
    }
    let child;
    try {
      child = await api(`api/tasks/${encodeURIComponent(childId)}`);
    } catch (error) {
      setActionStatus(
        `${item.modelName || "当前模型"}读取失败，自动审查已停下。`,
        "error",
        error?.message || "",
      );
      return;
    }
    if (agentBatchChildIsTerminal(child)) continue;
    if (typeof validationBatchPanelController.selectChild === "function") {
      validationBatchPanelController.selectChild(childId);
    }
    await applyProjectedValidationChild(childId, { force: true });
    if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
    const modelLabel = [item.modelName, item.modelVersion].filter(Boolean).join(" · ")
      || "当前模型";
    setActionStatus(`正在自动审查：${modelLabel}`, "busy");
    if (child.active_job_kind) {
      await waitForAgentValidation(childId);
    } else {
      const result = await dispatchAgentValidation(childId);
      if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
      if (result?.status === "awaiting_confirmation") {
        setActionStatus(
          `${modelLabel}字段有歧义，请确认后再继续自动审查。`,
          "success",
        );
        return;
      }
    }
    if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
    let latest = child;
    try {
      latest = await api(`api/tasks/${encodeURIComponent(childId)}`);
    } catch (_error) {
      latest = child;
    }
    if (
      !agentBatchChildIsTerminal(latest)
      && await agentBatchChildNeedsInputConfirmation(childId)
    ) {
      setActionStatus(
        `${modelLabel}字段有歧义，请确认后再继续自动审查。`,
        "success",
      );
      return;
    }
    try {
      await validationBatchPanelController.selectTask(taskSession.task, { force: true });
    } catch (_error) {
      // Switcher refresh is presentational.
    }
  }
  if (generation !== agentBatchAutoRunGeneration || taskSession.taskId !== parentId) return;
  setActionStatus("自动审查已完成全部模型。", "success");
}

function prefillAgentTaskInstruction(task) {
  if (task?.run_mode !== "agent") return;
  if (usesAgentValidationWorkbench(task)) return;
  const input = $("agentComposerInput");
  if (!input || input.value.trim()) return;
  const definition = taskTypeDefinition(task.task_type || createTaskDialog.activeTaskType());
  input.value = definition.initialGoal;
  autoGrowComposerInput();
  updateAgentSendDisabled();
}

// UX-5: "发消息介入" on a plan-rail no_progress event — focuses the composer
// without overwriting anything the user may already be drafting there.
function focusAgentComposerForIntervene() {
  const input = $("agentComposerInput");
  if (!input) return;
  input.focus();
}

function setCreateTaskSubmitting(isSubmitting) {
  const button = $("createTaskButton");
  if (!button) return;
  button.disabled = isSubmitting;
  button.dataset.createBusy = isSubmitting ? "true" : "false";
}

function rememberLastValidator(task) {
  const validator = String(task?.validator || $("validator")?.value || "").trim();
  if (!validator) return;
  try {
    localStorage.setItem(LAST_VALIDATOR_KEY, validator);
  } catch (_) {
    // Optional per-viewer convenience.
  }
}

// onCreated fires as soon as the task exists, before the loads below, so a
// later failure is reported on the task rather than on the home card.
async function createTask({ onCreated = null } = {}) {
  const task = await createTaskDialog.createTask();
  if (!task) return null;
  rememberLastValidator(task);
  // Created from the home card or its 高级设置 dialog: the home page starts fresh.
  homeComposer.reset();
  onCreated?.(task);
  setSelectedTask(task);
  rememberSelectedTaskId(task.id);
  renderStoredStateSummaries();
  const candidateLabLoadPromise = strategyCandidateLabController.selectTask(task);
  void strategyHistoryMappingPanel.selectTask(task);
  if (typeof dataHistoryMappingPanel !== "undefined") void dataHistoryMappingPanel.selectTask(task);
  await refreshTasks();
  await reloadDataWorkspace(task.id, { silent: true });
  await loadReportFields();
  await candidateLabLoadPromise;
  setCreateStatus("任务已创建。");
  closeTaskDialog();
  prefillAgentTaskInstruction(task);
  return task;
}

async function refreshTasks() {
  const request = taskRequests.begin("task-list", { includeSelection: false });
  try {
    const tasks = await api("api/tasks", { signal: request.signal });
    if (!taskRequests.accepts(request)) return;
    taskCache = tasks;
    syncSelectedTaskFromCache();
    for (const task of taskCache) {
      if (typeof reconcileDriverGateSubmissions === "function") {
        reconcileDriverGateSubmissions(task?.id, {
          serverBusy: Boolean(task?.active_job_kind),
        });
      }
    }
    ensureActiveTaskProgressPolling();
  } catch (error) {
    if (taskRequests.accepts(request)) throw error;
  } finally {
    taskRequests.finish(request);
  }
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

// firstMessage (home page, batch 5): in agent mode the sentence the user typed
// on the home page becomes the task's first Agent message. onCreated: see
// createTask.
async function createTaskAndScan({ firstMessage = "", onCreated = null } = {}) {
  if (createTaskInFlight) {
    setCreateStatus("任务正在创建，请稍候。");
    return null;
  }
  createTaskInFlight = true;
  setCreateTaskSubmitting(true);
  try {
    let task = await createTask({ onCreated });
    if (!task) return null;
    task = await ensureValidationMaterialSelection(task);
    if (!task) return null;
    const isValidationTask = (task.task_type || createTaskDialog.activeTaskType() || defaultTaskType) === "validation";
    if (usesAgentValidationWorkbench(task)) {
      await requestTaskSelection(task);
      setActionStatus("正在按自动审查逐个执行模型验证…", "busy");
      await continueAgentValidationBatch();
      return;
    }
    if (task.run_mode === "agent") {
      const taskId = task.id || taskSession.taskId;
      const activeDialogTaskType = createTaskDialog.activeTaskType();
      const definition = taskTypeDefinition(task.task_type || activeDialogTaskType);
      await loadAgentMessages(taskId);
      renderAll();
      if (!isValidationTask && task.task_type === "vintage") {
        // The home card already chose the analysis, and the intake takes a
        // first message that names one as its answer: starting first only
        // asked 「你想分析什么」 again (eval round 1, S7).
        if (await sendFirstAgentMessage(task, firstMessage)) return;
        await dispatchDriverStart(taskId);
        renderAll();
        setActionStatus("风险分析任务已创建，请先告诉 Agent 要分析什么。", "success");
        return;
      }
      if (!isValidationTask && task.task_type === "portfolio") {
        await dispatchDriverStart(taskId);
        renderAll();
        setActionStatus("组合分析任务已创建，请填写经业务确认的组合口径。", "success");
        return;
      }
      if (await sendFirstAgentMessage(task, firstMessage)) return;
      if (!isValidationTask && definition.initialGoal) {
        // createTask() already seeded the conversation composer via
        // prefillAgentTaskInstruction; just focus it (the V2 plan dialog is retired).
        $("agentComposerInput")?.focus?.();
        setActionStatus(`${definition.label}任务已创建，已填入建议目标，确认后发送即可。`, "success");
        return;
      }
      setActionStatus("Agent 任务已创建，等待你的下一条指令。", "success");
      return;
    }
    // Manual mode for a driver task (data_join / feature / modeling): start the
    // deterministic, control-driven flow (no LLM). Validation manual still scans.
    if (taskUsesPlanRail(task)) {
      const taskId = task.id || taskSession.taskId;
      await dispatchDriverStart(taskId);
      renderAll();
      // Manual risk intake parses the analysis command deterministically.
      if (task.task_type === "vintage" && await sendFirstAgentMessage(task, firstMessage)) return;
      setActionStatus(`${taskTypeDefinition(task.task_type).label}任务已创建，请在下方逐步确认。`, "success");
      return;
    }
    const busy = claimBusy("scan", "任务已创建，正在自动扫描材料...", task.id);
    setActionStatus("任务已创建，正在自动扫描材料...", "busy");
    try {
      await scanCurrentTask();
      await loadTaskEvidence(task.id);
    } finally {
      releaseBusy(busy);
    }
    return task;
  } finally {
    createTaskInFlight = false;
    setCreateTaskSubmitting(false);
  }
}

// "创建并开始" is the user's explicit go-ahead, so the first Agent message leads
// with the workflow's own start command (the governed router never creates a
// plan from a bare goal) and carries the home sentence as the goal. Validation
// sends the bare command: its start check rejects any question form and the
// run takes no free-text goal. Vintage has no start command; its first
// question is what to analyse, which the sentence answers.
function homeFirstAgentMessage(task, sentence) {
  const goal = String(sentence || "").trim();
  if (!goal) return "";
  const command = taskTypeDefinition(task?.task_type).initialGoal || "";
  if (!command) return goal;
  if (task?.task_type === "validation" || goal === command) return command;
  return `${command}。我的目标：${goal}`;
}

// Sent through the normal Agent send path (same busy, model and error rules).
// Not awaited: the turn can run for minutes and must not hold the create lock;
// startAgentValidation reads the composer before its first await.
async function sendFirstAgentMessage(task, firstMessage) {
  const content = homeFirstAgentMessage(task, firstMessage);
  const input = $("agentComposerInput");
  const manualRiskIntake = task?.run_mode === "manual" && task?.task_type === "vintage";
  if (!content || !input || taskSession.taskId !== task?.id) return false;
  if (task.run_mode !== "agent" && !manualRiskIntake) return false;
  input.value = content;
  autoGrowComposerInput();
  updateAgentSendDisabled();
  void runAction(startAgentValidation, {
    actionId: "agent",
    busyText: "Agent 正在处理...",
    taskId: workbenchTaskId(),
  });
  return true;
}

// The risk intake takes the chosen analysis command, not free text.
function homeDraftFirstMessage(draft) {
  return draft?.taskType === "vintage" ? draft.analysis || "" : draft?.text || "";
}

// Resolves as soon as the task exists; the rest of the start (material
// selection, scan, first Agent message) carries on on the task itself, and
// its failures are reported there.
function createTaskFromHome(draft) {
  createTaskDialog.prefillTaskDialog(draft);
  return new Promise((resolve, reject) => {
    let created = false;
    createTaskAndScan({
      firstMessage: homeDraftFirstMessage(draft),
      onCreated: () => {
        created = true;
        resolve(true);
      },
    }).then(() => {
      if (created) return;
      // The dialog's own checks stay the contract; show their message on the card.
      const message = $("statusMessage")?.textContent?.trim();
      reject(new Error(message ? `${message}可以在「高级设置」里补充。` : "没有创建任务，请检查后重试。"));
    }).catch((error) => {
      if (!created) {
        reject(error);
        return;
      }
      setActionStatus("任务已创建，但后续步骤失败。", "error", error?.message || "操作失败");
      renderAll();
    });
  });
}

function openHomeAdvancedSettings(draft) {
  createTaskDialog.prefillTaskDialog(draft, { show: true });
  homeAdvancedDraft = draft;
}

// Create from the dialog; when it was opened from the home card for the same
// task type, the home sentence still becomes the first Agent message.
function createTaskFromDialog() {
  const draft = homeAdvancedDraft;
  const sameType = draft && ($("taskType")?.value || createTaskDialog.activeTaskType()) === draft.taskType;
  return createTaskAndScan(sameType ? { firstMessage: homeDraftFirstMessage(draft) } : {});
}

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

async function refreshStrategyCandidateLabAfterSettled(taskId, task) {
  if (
    taskSession.taskId !== taskId
    || task?.task_type !== "strategy"
  ) {
    return;
  }
  try {
    await strategyCandidateLabController.refresh(taskId, { silent: true });
  } catch (_error) {
    // Candidate evidence is secondary to the main job lifecycle. A projection
    // refresh failure must not keep a completed Agent task inside the poller.
  }
}

async function pollValidationProgress(
  doneStatuses = terminalTaskStatuses,
  taskId = taskSession.taskId,
  { stopping = false, background = false, settleWhenServerIdle = false } = {},
) {
  if (!taskId) return null;
  const claim = claimProgressPoll(progressPolls, taskId, { background });
  if (!claim.claimed) return claim.existing.promise;
  const pollState = claim.pollState;
  const promise = (async () => {
    const startedAt = Date.now();
    const timeoutMs = 1000 * 60 * 60;
    while (true) {
      if (pollState.cancelled || !isWorkbenchTaskId(taskId)) return null;
      await pollScheduler.wait(taskPulseController.delay(taskPulseContext(taskId)));
      if (pollState.cancelled || !isWorkbenchTaskId(taskId)) return null;
      const selection = taskRequests.capture({ operation: "agent" });
      let polledTask;
      try {
        polledTask = await refreshTaskPulse(taskId);
      } catch (_) {
        if (Date.now() - startedAt <= timeoutMs) continue;
        return null;
      }
      if (!polledTask) return null;

      const status = polledTask.status || "";
      const serverBusyAction = taskServerBusyAction(polledTask);
      const stopped = stopping && !serverBusyAction;
      const settledOnServerIdle = settleWhenServerIdle && !serverBusyAction;
      const reachedTerminalStatus = doneStatuses.has(status) && !serverBusyAction;
      if (stopping && !serverBusyAction) {
        if (taskRequests.current(selection) && isWorkbenchTaskId(taskId) && !background) {
          setActionStatus("Agent 已停止，可根据当前阶段结果重新发起或继续下一步。", "stopped");
        }
      }
      // Agent-stage exceptions may occur before a deterministic stage updates
      // the task status (for example while constructing the scan contract).
      // The job lease is the authoritative liveness signal in that gap: once
      // it is gone, return control to the composer instead of polling the stale
      // pre-stage status for an hour.
      if (!stopped && !settledOnServerIdle && reachedTerminalStatus) {
        if (taskRequests.current(selection) && isWorkbenchTaskId(taskId) && !background) {
          if (status === "failed" || status === "review_required") {
            setTaskFailureActionStatus(polledTask);
          } else {
            setActionStatus("验证完成。", "success");
          }
        }
      }
      if (stopped || settledOnServerIdle || reachedTerminalStatus) {
        // Some focused source-level harnesses execute this poller in isolation.
        // Keep the secondary projection hook optional there, while the app
        // always supplies it.
        if (typeof refreshStrategyCandidateLabAfterSettled === "function") {
          await refreshStrategyCandidateLabAfterSettled(taskId, polledTask);
        }
        return polledTask;
      }

      // Status copy for in-flight polling is owned by taskActionStatusSnapshot()
      // via renderCurrentTask(); writing here too would alternate the pill text
      // between two sources every second.

      if (Date.now() - startedAt > timeoutMs) {
        if (taskRequests.current(selection) && isWorkbenchTaskId(taskId) && !background) {
          setActionStatus("验证仍在后台运行，请稍后刷新查看结果。", "error");
        }
        return polledTask;
      }
    }
  })().finally(() => releaseProgressPoll(progressPolls, taskId, pollState));
  pollState.promise = promise;
  return promise;
}

async function validateCurrentTask(options = {}) {
  const taskId = taskSession.taskId;
  if (!taskId) return;
  // A fresh notebook run produces a fresh reproducibility result; the entry
  // animation is allowed to play once for the new run.
  resetReproducibilityRenderSignatures();
  const result = await api(`api/tasks/${taskId}/notebook`, {
    method: "POST",
    body: JSON.stringify({}),
  });
  if (taskSession.taskId === taskId) {
    renderValidationResult(result);
    appendPendingReproducibilitySteps();
  }
  const finalTask = await pollValidationProgress(new Set(["executed", "failed", "scanned"]), taskId);
  if (taskSession.taskId !== taskId) return;
  if (finalTask?.status === "scanned" || taskSession.task?.status === "scanned") {
    setActionStatus("Notebook 已停止，可重新运行。", "stopped");
    return;
  }
  await loadReportFields(taskId);
  await loadTaskEvidence(taskId);
  if (taskSession.task?.status === "failed" || taskSession.task?.status === "review_required") {
    setTaskFailureActionStatus(taskSession.task || finalTask);
  } else {
    setActionStatus("验证完成。", "success");
    scrollToManualWorkflowSection("notebook");
  }
}

async function cancelCurrentNotebook() {
  const taskId = taskSession.taskId;
  if (!taskId) return;
  await api(`api/tasks/${taskId}/notebook/cancel`, { method: "POST" });
  if (taskSession.taskId === taskId) setActionStatus("正在停止 Notebook...", "busy");
  const finalTask = await pollValidationProgress(new Set(["scanned", "failed"]), taskId);
  if (taskSession.taskId !== taskId) return;
  await loadTaskEvidence(taskId);
  if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
    setTaskFailureActionStatus(finalTask || taskSession.task);
  } else {
    setActionStatus("Notebook 已停止，可重新运行。", "stopped");
  }
}

async function cancelCurrentMetrics() {
  const taskId = taskSession.taskId;
  if (!taskId) return;
  await api(`api/tasks/${taskId}/metrics/cancel`, { method: "POST" });
  if (taskSession.taskId === taskId) setActionStatus("正在停止指标生成...", "busy");
  const finalTask = await pollValidationProgress(new Set(["executed", "writing_artifacts", "failed"]), taskId);
  if (taskSession.taskId !== taskId) return;
  await loadTaskEvidence(taskId);
  if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
    setTaskFailureActionStatus(finalTask || taskSession.task);
  } else if (finalTask?.status === "writing_artifacts" || taskSession.task?.status === "writing_artifacts") {
    setActionStatus("指标与 Excel 已生成。", "success");
  } else {
    setActionStatus("指标生成已停止，可重新生成。", "stopped");
  }
}

async function cancelCurrentReport() {
  const taskId = taskSession.taskId;
  if (!taskId) return;
  await api(`api/tasks/${taskId}/report/cancel`, { method: "POST" });
  if (taskSession.taskId === taskId) setActionStatus("正在停止报告生成...", "busy");
  const finalTask = await pollValidationProgress(new Set(["writing_artifacts", "succeeded", "review_required", "failed"]), taskId);
  if (taskSession.taskId !== taskId) return;
  await loadTaskEvidence(taskId);
  if (finalTask?.status === "failed" || taskSession.task?.status === "failed") {
    setTaskFailureActionStatus(finalTask || taskSession.task);
  } else if ((finalTask?.report_available || taskSession.task?.report_available) === true) {
    setActionStatus("Word 报告已生成，可下载。", "success");
  } else {
    setActionStatus("报告生成已停止，可重新生成。", "stopped");
  }
}

async function generateMetrics() {
  const taskId = taskSession.taskId;
  if (!taskId) return;
  await api(`api/tasks/${taskId}/metrics`, { method: "POST" });
  if (taskSession.taskId === taskId) {
    appendPendingMetricSteps();
    $("metricPreview").innerHTML =
      '<div class="result-summary empty">指标与 Excel 正在生成...</div>';
  }
  const finalTask = await pollValidationProgress(new Set(["executed", "writing_artifacts", "failed"]), taskId);
  if (taskSession.taskId !== taskId) return;
  await loadReportFields(taskId);
  await loadTaskEvidence(taskId);
  if (taskSession.task?.status === "failed") {
    setTaskFailureActionStatus(taskSession.task);
  } else if (finalTask?.status === "executed" || taskSession.task?.status === "executed") {
    setActionStatus("指标生成已停止，可重新生成。", "stopped");
  } else {
    setActionStatus("指标与 Excel 已生成。", "success");
    scrollToManualWorkflowSection("metrics");
  }
}

async function loadReportFields(taskId = workbenchTaskId()) {
  if (taskId && !isWorkbenchTaskId(taskId)) return;
  if (!taskId || blindCustodyOnlyTask(taskSession.task) || (usesAgentValidationWorkbench(taskSession.task) && taskId === taskSession.taskId)) {
    renderMetricPreview({});
    return;
  }
  const request = taskRequests.begin("report-fields");
  try {
    const payload = await api(`api/tasks/${taskId}/report-fields`, { signal: request.signal });
    if (!taskRequests.accepts(request) || !isWorkbenchTaskId(taskId)) return;
    taskSession.panels.metrics.sectionsOwnerId = taskId;
    renderMetricPreview(
      payload.metric_values || {},
      payload.workbook_source,
      payload.metric_table_sections || [],
    );
  } catch (error) {
    if (taskRequests.accepts(request)) throw error;
  } finally {
    taskRequests.finish(request);
  }
}

async function generateReport() {
  const taskId = taskSession.taskId;
  if (!taskId) return;
  await api(`api/tasks/${taskId}/report`, { method: "POST" });
  await pollValidationProgress(terminalTaskStatuses, taskId);
  if (taskSession.taskId !== taskId) return;
  await loadReportFields(taskId);
  if (taskSession.task?.status === "failed") {
    setTaskFailureActionStatus(taskSession.task);
  } else {
    setActionStatus("Word 报告已生成，可下载。", "success");
    scrollToManualWorkflowSection("report");
  }
}

function downloadWordReport() {
  const taskId = workbenchTaskId();
  if (!taskId) return;
  window.location.href = `api/tasks/${taskId}/report/download`;
}

function downloadExcelAnalysis() {
  const taskId = workbenchTaskId();
  if (!taskId) return;
  window.location.href = `api/tasks/${taskId}/analysis/download`;
}

function previewWordReport() {
  openWordPreviewDialog();
}

const PURGE_SUMMARY_FIELDS = [
  ["datasets", "数据集"],
  ["joins", "JOIN"],
  ["plans", "计划"],
  ["experiments", "实验"],
  ["model_artifacts", "模型产物"],
  ["strategies", "策略"],
  ["child_tasks", "子验证任务"],
  ["owned_batch_material_trees", "平台持有的批次上传材料"],
];

function taskPurgeApiBase(task) {
  if (isValidationBatchTask(task)) return `api/validation-batches/${task.id}`;
  return `api/tasks/${task.id}`;
}

function validatedValidationBatchPurgeSummary(preview) {
  const invalid = () => {
    throw new Error("invalid validation batch purge preview");
  };
  if (!preview || typeof preview !== "object" || Array.isArray(preview)) invalid();
  const summary = preview.purge_summary;
  if (!summary || typeof summary !== "object" || Array.isArray(summary)) invalid();
  const requiredCounts = [
    preview.task_count,
    preview.child_task_count,
    preview.active_job_count,
    preview.owned_batch_material_tree_count,
    summary.child_tasks,
    summary.owned_batch_material_trees,
  ];
  if (!requiredCounts.every((value) => Number.isSafeInteger(value) && value >= 0)) {
    invalid();
  }
  if (
    preview.child_task_count < 1
    || preview.child_task_count > 10
    || preview.task_count !== preview.child_task_count + 1
    || preview.child_task_count !== summary.child_tasks
    || preview.owned_batch_material_tree_count !== summary.owned_batch_material_trees
    || preview.owned_batch_material_tree_count > 1
  ) {
    invalid();
  }
  if (
    !Object.values(summary).every(
      (value) => Number.isSafeInteger(value) && value >= 0,
    )
  ) {
    invalid();
  }
  return summary;
}

async function loadTaskPurgeSummary(task) {
  try {
    const preview = await api(`${taskPurgeApiBase(task)}/purge-preview`);
    const summary = isValidationBatchTask(task)
      ? validatedValidationBatchPurgeSummary(preview)
      : preview && preview.purge_summary ? preview.purge_summary : null;
    if (!summary) return [];
    // V3 UI-4: readable names behind each count (uploaded file names, plan
    // templates, model types); the dialog lists them instead of bare counts.
    const names = preview?.purge_names && typeof preview.purge_names === "object"
      ? preview.purge_names
      : {};
    const items = [];
    for (const [key, label] of PURGE_SUMMARY_FIELDS) {
      if (!summary[key]) continue;
      const item = { key, label, count: summary[key] };
      if (Array.isArray(names[key])) item.names = names[key];
      if (key === "datasets" && names.derived_datasets) item.extra = names.derived_datasets;
      items.push(item);
    }
    return items;
  } catch (error) {
    // A batch DELETE cascades to child tasks and owned uploads.  Never fall
    // back to an empty confirmation scope if its dedicated preview is down.
    if (isValidationBatchTask(task)) throw error;
    return [];
  }
}

async function reconcileTaskBeforeDelete(task) {
  // Local ownership cannot be disproved by a server read: a POST may still be
  // waiting to dispatch or return. Its own finally releases the lease.
  return task;
}

async function deleteTask(task) {
  if (!task) return;
  const targetTask = await reconcileTaskBeforeDelete(task);
  if (!targetTask) {
    setActionStatus("任务已不存在。", "success");
    return;
  }
  if (taskBusyAction(targetTask.id)) {
    setActionStatus("当前任务正在处理，请先停止或稍后再删除。", "error");
    return;
  }
  if (taskServerBusyAction(targetTask)) {
    setActionStatus("运行中的任务不能删除。", "error");
    return;
  }
  let purgeItems = [];
  try {
    purgeItems = await loadTaskPurgeSummary(targetTask);
  } catch (error) {
    setActionStatus(
      "无法读取批次删除范围，已停止删除。",
      "error",
      String(error?.message || error || "请稍后重试。"),
    );
    return;
  }
  const taskName = taskDisplayName(targetTask);
  const deletingBatch = isValidationBatchTask(targetTask);
  const childTaskCount = Number(
    purgeItems.find((item) => item.key === "child_tasks")?.count || 0,
  );
  const ownedMaterialTreeCount = Number(
    purgeItems.find((item) => item.key === "owned_batch_material_trees")?.count || 0,
  );
  const batchDeleteScope = deletingBatch
    ? `将级联删除 ${childTaskCount} 个子验证任务、任务记录和本地输出文件${
        ownedMaterialTreeCount ? "，以及平台持有的批次上传材料" : ""
      }；外部手动材料路径不会删除，操作不能撤销。`
    : "任务记录与本地输出文件将被移除，不能撤销。";
  const confirmed = await showPlatformConfirm({
    title: "删除任务",
    message: `确认删除${deletingBatch ? "验证批次" : "任务"}「${taskName}」？${batchDeleteScope}`,
    messageParts: [
      { text: deletingBatch ? "确认删除验证批次" : "确认删除任务" },
      { text: `「${taskName}」`, strong: true },
      { text: `？${batchDeleteScope}` },
    ],
    purgeItems,
    confirmText: "删除",
    cancelText: "取消",
    tone: "danger",
  });
  if (!confirmed) {
    setActionStatus("已取消删除。");
    return;
  }

  const busy = claimBusy("delete", "正在删除任务...", targetTask.id);
  if (!busy) return;
  try {
    setActionStatus("正在删除任务...", "busy");
    renderAll();
    await api(taskPurgeApiBase(targetTask), { method: "DELETE" });
    if (taskSession.taskId === targetTask.id) {
      setSelectedTask(null);
      rememberSelectedTaskId(null);
    }
    resultScrollPositionsByTask.delete(targetTask.id);
    persistResultScrollPositions();
    await refreshTasks();
    renderStoredStateSummaries();
    await loadReportFields();
    setActionStatus("任务已删除。", "success");
  } catch (error) {
    setActionStatus(error.message || "删除任务失败。", "error");
  } finally {
    releaseBusy(busy);
    renderAll();
  }
}

async function runAction(action, options = {}) {
  const actionId = options.actionId || null;
  const taskScoped = options.taskScoped !== false;
  const taskId = Object.prototype.hasOwnProperty.call(options, "taskId")
    ? options.taskId
    : taskSession.taskId;
  const selection = taskRequests.capture();
  let shouldRenderAfter = options.renderAfter !== false;
  const busy = actionId && taskScoped
    ? claimBusy(actionId, options.busyText || "正在处理...", taskId, options.operation || actionId)
    : null;
  if (actionId && taskScoped && !busy) return;
  try {
    await action();
  } catch (error) {
    if (taskScoped && !taskRequests.current(selection)) return;
    shouldRenderAfter = true;
    if (error?.name === "AbortError") {
      if (actionId && taskScoped) setActionStatus(actionCancelledStatusTitle(actionId), "stopped");
      return;
    }
    if (taskSession.taskId && taskScoped) {
      try {
        await refreshTasks();
      } catch (_) {
        // Keep the original action error visible when status refresh also fails.
      }
    }
    if (taskScoped && !taskRequests.current(selection)) return;
    const message = describeError(error, { localize: false });
    if (actionId === "agentMemory") setAgentMemoryStatus(message, "error");
    if (actionId === "draftTools") setDraftToolsStatus(message, "error");
    if (actionId && taskScoped) renderActionError(actionId, message);
    if (actionId && taskScoped) setActionStatus(actionFailureStatusTitle(actionId), "error", message);
    // The status pill only carries a label and is re-rendered right after;
    // a failed step button says why where the user is looking (eval S10).
    if (actionId && taskScoped && ["scan", "notebook", "metrics", "report"].includes(actionId)) {
      showComingSoonToast(`${actionFailureStatusTitle(actionId)}${humanizeActionError(error)}`, { durationMs: 5200 });
    }
    else if (!actionId) setCreateStatus(message, "error");
  } finally {
    releaseBusy(busy);
    if (shouldRenderAfter && (!taskScoped || taskRequests.current(selection))) renderAll();
  }
}

function handleTaskListKeydown(event) {
  if (!["ArrowDown", "ArrowUp"].includes(event.key)) return;
  const rows = Array.from(document.querySelectorAll(".task-row"));
  if (rows.length === 0) return;
  event.preventDefault();
  const currentIndex = rows.indexOf(document.activeElement);
  const nextIndex = event.key === "ArrowDown"
    ? Math.min(rows.length - 1, currentIndex + 1)
    : Math.max(0, currentIndex - 1);
  rows[nextIndex < 0 ? 0 : nextIndex].focus();
}

async function copyText(text) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    setActionStatus("路径已复制。", "success");
  } catch (_) {
    setActionStatus("浏览器不允许自动复制，请手动选择路径。", "error");
  }
}

function closeSidebarSettingsOnOutsideClick(event) {
  const settings = $("sidebarSettings");
  if (!settings?.open) return;
  const target = event.target;
  if (target instanceof Element && target.closest("#sidebarSettings")) return;
  settings.open = false;
}

function openGovernanceSettingsFromSidebar() {
  closeSidebarSettingsMenu();
  scheduleGovernanceSettingsFromSidebar();
}

function handleGovernanceSettingsPointerDown(event) {
  event.preventDefault();
  event.stopPropagation();
  closeSidebarSettingsMenu();
  scheduleGovernanceSettingsFromSidebar();
}

function workflowActionConfig(actionId) {
  if (actionId === "scan") {
    return { action: scanCurrentTask, busyText: "正在扫描材料..." };
  }
  if (actionId === "notebook") {
    return { action: validateCurrentTask, busyText: "正在运行 v2 验证..." };
  }
  if (actionId === "cancelNotebook") {
    return { action: cancelCurrentNotebook, busyText: "正在停止 Notebook..." };
  }
  if (actionId === "metrics") {
    return { action: generateMetrics, busyText: "正在生成指标与 Excel..." };
  }
  if (actionId === "cancelMetrics") {
    return { action: cancelCurrentMetrics, busyText: "正在停止指标生成..." };
  }
  if (actionId === "report") {
    return { action: generateReport, busyText: "正在生成 Word 报告..." };
  }
  if (actionId === "cancelReport") {
    return { action: cancelCurrentReport, busyText: "正在停止报告生成..." };
  }
  if (actionId === "downloadWordReport") {
    return { action: downloadWordReport, busyText: "" };
  }
  if (actionId === "downloadExcelAnalysis") {
    return { action: downloadExcelAnalysis, busyText: "" };
  }
  if (actionId === "previewWordReport") {
    return { action: previewWordReport, busyText: "正在打开 Word 预览..." };
  }
  return null;
}

// D17: a step jump lands on its card and briefly pulses it (neutral fill).
function flashLocated(element) {
  if (!element) return;
  element.classList.remove("is-located");
  void element.offsetWidth;
  element.classList.add("is-located");
  window.setTimeout(() => element.classList.remove("is-located"), 1400);
}

function scrollStepTarget(targetId) {
  if (!targetId) return;
  const target = $(targetId);
  conversationResultFolds.revealTarget(target);
  target?.scrollIntoView({ behavior: "smooth", block: "start" });
  flashLocated(target);
}

// Plan-rail substeps (data, feature, modeling, strategy, risk, portfolio):
// a finished, failed or waiting step jumps to the step's latest message
// (step_id, or the expected_step_id a decision message hands off to); a step
// with no message of its own lands on the plan's latest result message.
function planStepMessageAttrs(metadata = {}) {
  const stepId = String(metadata?.step_id || metadata?.expected_step_id || "");
  const planId = String(metadata?.plan_id || metadata?.expected_plan_id || "");
  return [
    stepId ? ` data-plan-step-message="${escapeHtml(stepId)}"` : "",
    planId ? ` data-plan-message="${escapeHtml(planId)}"` : "",
  ].join("");
}

function locatePlanStepMessage(stepId) {
  if (!stepId) return false;
  const visible = (selector) => [...($("resultScrollContent")?.querySelectorAll(selector) || [])]
    .filter((node) => node.offsetParent !== null);
  let matches = visible(`[data-plan-step-message="${CSS.escape(stepId)}"]`);
  if (!matches.length) {
    const planId = stepId.replace(/-step-\d+$/, "");
    matches = visible(`[data-plan-message="${CSS.escape(planId)}"]`);
  }
  const target = matches[matches.length - 1];
  if (!target) return false;
  conversationResultFolds.revealTarget(target);
  target.scrollIntoView({ behavior: "smooth", block: "start" });
  flashLocated(target);
  return true;
}

function planSubstepFromEvent(event) {
  const substep = event.target.closest(".notebook-step[data-plan-step-id]");
  if (!substep || !substep.closest(".plan-rail-substeps")) return null;
  return /\b(succeeded|skipped|failed|review)\b/.test(substep.className) ? substep : null;
}

function scrollToManualWorkflowSection(stepId) {
  if (!stepId) return;
  // Agent mode owns its own scroll behavior (follow-the-stream); reusing
  // the manual jump there would fight the typewriter auto-scroll.
  if (selectedTaskIsAgentMode()) return;
  const step = workflowSteps.find((candidate) => candidate.id === stepId);
  if (!step?.target) return;
  // Capture the task id at scheduling time so a deferred-frame scroll does
  // not jump the panel to the wrong section after the user switched tasks
  // mid-action.
  const targetTaskId = taskSession.taskId;
  window.requestAnimationFrame(() => {
    if (taskSession.taskId !== targetTaskId) return;
    scrollStepTarget(step.target);
  });
}

function handleWorkflowStepperClick(event) {
  if (planRailController.handleClick(event)) return;
  const actionButton = event.target.closest("[data-step-action]");
  if (actionButton) {
    event.preventDefault();
    event.stopPropagation();
    const actionId = actionButton.dataset.stepAction;
    const config = workflowActionConfig(actionId);
    if (config) runAction(config.action, { actionId, busyText: config.busyText });
    return;
  }
  const summary = event.target.closest("[data-validation-stage-expansion] > summary");
  if (summary) {
    const details = summary.parentElement;
    expandedValidationStages.set(details.dataset.validationStageExpansion, !details.open);
    return;
  }
  const substep = planSubstepFromEvent(event);
  if (substep && locatePlanStepMessage(substep.dataset.planStepId)) return;
  const step = event.target.closest(".step[data-step-target]");
  if (step) scrollStepTarget(step.dataset.stepTarget);
}

function handleWorkflowStepperKeydown(event) {
  if (event.target.closest("[data-validation-stage-expansion] > summary, [data-plan-phase-expansion] > summary")) return;
  if (!["Enter", " "].includes(event.key)) return;
  const substep = planSubstepFromEvent(event);
  if (substep) {
    event.preventDefault();
    locatePlanStepMessage(substep.dataset.planStepId);
    return;
  }
  const step = event.target.closest(".step[data-step-target]");
  if (!step || event.target.closest("[data-step-action]")) return;
  event.preventDefault();
  scrollStepTarget(step.dataset.stepTarget);
}

$("createTaskOpenButton").onclick = () => openTaskTypeWelcome({ focusComposer: true });
$("configureAgentModelButton").onclick = openLLMSettingsDialog;
$("homeConfigureAgentModelButton").onclick = openLLMSettingsDialog;
$("createConfigureAgentModelButton").onclick = openLLMSettingsDialog;
$("collapsedCreateTaskButton").onclick = () => openTaskTypeWelcome({ focusComposer: true });
$("welcomeTaskCards").onclick = pickWelcomeTaskType;
homeComposer.bind();
$("taskDialog").addEventListener("close", () => {
  homeAdvancedDraft = null;
});
$("closeTaskDialogButton").onclick = closeTaskDialog;
$("openGovernanceSettingsButton").addEventListener("pointerdown", handleGovernanceSettingsPointerDown, true);
$("openGovernanceSettingsButton").onclick = openGovernanceSettingsFromSidebar;
$("closeGovernanceSettingsButton").onclick = closeGovernanceSettingsDialog;
$("governanceSettingsDialog").addEventListener("click", handleGovernanceSettingsNavClick);
$("governanceSettingsDialog").addEventListener("close", () => productionGovernanceController.leave());
for (const type of ["click", "submit", "change", "input"]) {
  $("productionGovernancePanel").addEventListener(type, event => productionGovernanceController.handle(event));
}
$("governanceSettingsDialog").addEventListener("change", handleMemoryPolicyChange);
$("governanceSettingsSearch").oninput = handleGovernanceSettingsSearch;
$("governanceRefreshButton").onclick = refreshActiveGovernancePanel;
$("closeWordPreviewButton").onclick = closeWordPreviewDialog;
$("refreshExecutionEnvironmentOptionsButton").onclick = refreshExecutionEnvironmentOptions;
$("executionEnvironmentList").addEventListener("click", handleExecutionEnvironmentListClick);
$("executionEnvironmentList").addEventListener("keydown", handleExecutionEnvironmentListKeydown);
$("notebookMemoryLimitInput").addEventListener("change", handleNotebookMemoryLimitChange);
$("notebookNetworkModeSelect").addEventListener("change", handleNotebookNetworkModeChange);
$("addLLMModelButton").onclick = addLLMModelProfile;
$("closeLLMEngineEditButton").onclick = closeLLMEngineEdit;
$("cancelLLMEngineEditButton").onclick = closeLLMEngineEdit;
$("saveLLMEngineEditButton").onclick = () =>
  runAction(saveLLMEngineEdit, { actionId: "llmSettings", busyText: "正在保存模型...", taskScoped: false });
$("testLLMEngineConnectionButton").onclick = testLLMEngineConnection;
$("sidebarCollapseButton").onclick = toggleSidebarCollapsed;
$("sidebarBrandTrigger").onclick = expandSidebarFromBrand;
$("sidebarBrandTrigger").onkeydown = handleSidebarBrandKeydown;
$("createTaskButton").onclick = () =>
  runAction(createTaskFromDialog);
$("workflowStepper").onclick = handleWorkflowStepperClick;
$("taskArtifacts").onclick = handleWorkflowStepperClick;
$("workflowStepper").onkeydown = handleWorkflowStepperKeydown;
// The editable "编辑参数后重试" form now lives in the middle workspace
// (#planRetryPanel), not the rail. Route its clicks (submit / schema fields)
// through the same plan-rail controller handler so retryPlanStep runs.
$("planRetryPanel").onclick = (event) => {
  planRailController.handleClick(event);
};
$("taskSearchInput").oninput = (event) => {
  taskSearchQuery = event.target.value;
  renderTaskList();
};
$("taskSearchToggle").onclick = toggleTaskSearch;
// Mockup sidebar: ⌘K / Ctrl+K opens task search from anywhere.
// Many models: a vertical wheel scrolls the header's model chips sideways.
document.addEventListener(
  "wheel",
  (event) => {
    const list = event.target?.closest?.(".task-hero-top .validation-batch-switcher-list");
    if (!list || list.scrollWidth <= list.clientWidth) return;
    if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
    const previousLeft = list.scrollLeft;
    list.scrollLeft += event.deltaY;
    // At either end the wheel goes back to scrolling the page.
    if (list.scrollLeft !== previousLeft) event.preventDefault();
  },
  { passive: false },
);

const taskSearchShortcutIsMac = typeof navigator !== "undefined"
  && /Mac|iPhone|iPad/.test(String(navigator.platform || navigator.userAgent || ""));
document.addEventListener("keydown", (event) => {
  // ⌘K on macOS (Ctrl+K there edits text), Ctrl+K elsewhere; never behind a dialog.
  const modifier = taskSearchShortcutIsMac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
  if (!modifier || event.altKey || event.shiftKey || event.isComposing) return;
  if (String(event.key || "").toLowerCase() !== "k") return;
  if (document.querySelector("dialog[open]")) return;
  event.preventDefault();
  taskSearchController.openTaskSearch();
});
{
  const toggle = $("taskSearchToggle");
  toggle?.setAttribute("aria-keyshortcuts", taskSearchShortcutIsMac ? "Meta+K" : "Control+K");
  const hint = toggle?.querySelector(".list-search-kbd");
  if (hint) hint.textContent = taskSearchShortcutIsMac ? "⌘K" : "Ctrl K";
}
$("taskSearchClose").onclick = () => closeTaskSearch({ focusToggle: true });
$("searchScrim").onclick = () => closeTaskSearch({ focusToggle: true });
$("taskList").addEventListener("click", () => closeTaskSearch());
bindTaskRowPreview({
  list: $("taskList"),
  preview: $("taskRowPreview"),
  sidebar: document.querySelector(".task-sidebar"),
  getTask: (taskId) => taskCache.find((task) => task.id === taskId) || null,
  displayName: taskDisplayName,
  typeLabel: taskTypeLabel,
  ownerLabel: (task) => taskTypeDefinition(task.task_type).validatorLabel || "负责人",
  status: taskResolvedStatus,
});
$("settingsMenu").onchange = handleSettingsMenuChange;
$("agentMemoryList").addEventListener("click", handleAgentMemoryListClick);
document.addEventListener("click", handleAgentMemoryInlineInspect);
$("refreshAgentMemoryButton").onclick = () =>
  runAction(loadAgentMemoryItems, { actionId: "agentMemory", busyText: "正在读取 Agent 记忆...", taskScoped: false });
$("draftManageDetails").addEventListener("toggle", (event) => {
  if (event.target.open && !draftToolsPanel.hasLoaded()) {
    runAction(loadDraftTools, { actionId: "draftTools", busyText: "正在读取草稿工具...", taskScoped: false });
  }
});
$("draftStatusFilter").onchange = () =>
  runAction(loadDraftTools, { actionId: "draftTools", busyText: "正在读取草稿工具...", taskScoped: false });
$("draftToolsList").addEventListener("click", handleDraftToolsListClick);
$("draftToolsList").addEventListener("keydown", handleDraftToolsListKeydown);
$("runDraftButton").onclick = () =>
  runAction(runDraftTool, { actionId: "draftTools", busyText: "正在试运行草稿...", taskScoped: false });
$("promoteDraftButton").onclick = () =>
  runAction(promoteDraftTool, { actionId: "draftTools", busyText: "正在转正草稿...", taskScoped: false });
$("rejectDraftButton").onclick = () =>
  runAction(rejectDraftTool, { actionId: "draftTools", busyText: "正在拒绝草稿...", taskScoped: false });
$("llmModelProfiles").addEventListener("click", (event) => {
  if (event.target.closest("[data-add-llm-model]")) {
    addLLMModelProfile();
    return;
  }
  const removeButton = event.target.closest("[data-llm-remove]");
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
  const editItem = event.target.closest("[data-llm-edit]");
  if (editItem) openLLMEngineEdit(Number(editItem.dataset.llmEdit));
});
$("llmModelProfiles").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const editItem = event.target.closest("[data-llm-edit]");
  if (!editItem) return;
  event.preventDefault();
  openLLMEngineEdit(Number(editItem.dataset.llmEdit));
});
$("agentModelSelect").onchange = (event) => {
  agentSelectedModelId = event.target.value;
  setAgentComposerNotice("");
  persistCurrentAgentComposerPreference({ model_id: agentSelectedModelId });
  event.target.blur();
};
$("agentEffortSelect").onchange = (event) => {
  agentSelectedEffort = normalizeAgentEffort(event.target.value);
  event.target.value = agentSelectedEffort;
  persistCurrentAgentComposerPreference({ effort: agentSelectedEffort });
  event.target.blur();
};
$("agentAcceptanceModeSelect").onchange = (event) => {
  const previousMode = agentAcceptanceMode;
  agentAcceptanceMode = normalizeAgentAcceptanceMode(event.target.value);
  event.target.blur();
  // Phase 0B: AUTO only operates low-risk nodes.  Mandatory business decisions
  // and effect authorizations always stay with the local human principal.
  // V3 UI-23: switching into AUTO asks first (every task type and the home
  // composer, which mirrors this select); cancel returns to 默认权限.
  if (agentAcceptanceMode === "auto_accept" && previousMode !== "auto_accept") {
    applyAgentAcceptanceMode(previousMode, { persist: false });
    void confirmAutoAcceptanceMode();
    return;
  }
  applyAgentAcceptanceMode(agentAcceptanceMode);
};

async function confirmAutoAcceptanceMode() {
  const confirmed = await showPlatformConfirm({
    title: "开启自动审查",
    message: "自动模式仅处理低风险节点；强制业务决策与副作用授权始终需要人工操作。",
    confirmText: "开启",
    cancelText: "取消",
  });
  applyAgentAcceptanceMode(confirmed ? "auto_accept" : "normal");
}

function applyAgentAcceptanceMode(mode, { persist = true } = {}) {
  agentAcceptanceMode = normalizeAgentAcceptanceMode(mode);
  $("agentAcceptanceModeSelect").value = agentAcceptanceMode;
  renderAgentAcceptanceModePreference();
  syncHomeComposerChips();
  if (persist) persistCurrentAgentComposerPreference({ acceptance_mode: agentAcceptanceMode });
}

// Per-task overrides take precedence; without a selected task the change
// belongs in the global preference store (used as the seed for new tasks).
function persistCurrentAgentComposerPreference(patch) {
  if (taskSession.taskId) {
    updateAgentTaskComposerOverride(taskSession.taskId, patch);
  } else {
    saveAgentComposerPreferences();
  }
}
function blurChipSelectIfFocused() {
  const focused = document.activeElement;
  if (!focused) return;
  if (!agentComposerSelectIds.includes(focused.id)) return;
  focused.blur();
}
const agentComposerSelectIds = ["agentAcceptanceModeSelect", "agentModelSelect", "agentEffortSelect"];

// Mockup home composer (2026-10-19): its chips mirror the task composer's
// selects in both directions. A pick on the home screen goes through the task
// composer's own change handler, so it persists as the seed for the new task.
function syncHomeComposerChip(home) {
  const source = $(home?.dataset?.mirrors || "");
  if (!home || !source) return;
  const options = [...source.options].map((option) => [option.value, option.textContent]);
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
  const chip = home.closest(".agent-composer-chip");
  if (chip) {
    chip.hidden = !source.options.length;
    if (chip.classList.contains("agent-composer-acceptance")) chip.dataset.acceptanceMode = source.value;
  }
}

function bindHomeComposerChips() {
  document.querySelectorAll("#homeComposer select[data-mirrors]").forEach((home) => {
    const source = $(home.dataset.mirrors);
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
  if (typeof document === "undefined") return;
  document.querySelectorAll("#homeComposer select[data-mirrors]").forEach(syncHomeComposerChip);
}
bindHomeComposerChips();
document.addEventListener(
  "mousedown",
  (event) => {
    const focused = document.activeElement;
    if (!focused) return;
    if (!agentComposerSelectIds.includes(focused.id)) return;
    const chip = focused.closest(".agent-composer-chip");
    if (chip && !chip.contains(event.target)) focused.blur();
  },
  true,
);
window.addEventListener("focus", () => {
  setTimeout(blurChipSelectIfFocused, 0);
});
for (const id of agentComposerSelectIds) {
  $(id).addEventListener("keyup", (event) => {
    if (event.key === "Escape") event.currentTarget.blur();
  });
}
$("riskMaterialUploadButton").onclick = () => {
  if (
    (
      !selectedTaskIsRiskAnalysisAgent()
      && !selectedTaskNeedsManualRiskIntake()
    )
    || taskBusyAction(taskSession.taskId) === "agent"
  ) return;
  $("riskMaterialUploadInput")?.click();
};
$("riskMaterialUploadInput").addEventListener("change", (event) => {
  const files = event.currentTarget.files;
  if (!files?.length) return;
  runAction(
    () => uploadRiskAnalysisMaterials(files),
    { actionId: "agent", busyText: "正在上传并校验风险分析材料..." },
  );
});
$("sendAgentMessageButton").onclick = () => {
  if (agentSendIsStopMode()) {
    runAction(stopAgentValidation, {
      operation: "agent:stop",
      actionId: "agent",
      busyText: "Agent 正在停止...",
      taskId: workbenchTaskId(),
    });
    return;
  }
  runAction(startAgentValidation, {
    actionId: "agent",
    busyText: "Agent 正在处理...",
    taskId: workbenchTaskId(),
  });
};
$("agentComposerInput").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  if (agentSendIsStopMode()) {
    const content = event.currentTarget.value.trim();
    if (!agentComposerStopIntent(content)) {
      setAgentComposerNotice("Agent 正在执行中；此时可输入“停止当前动作”并按 Enter。", "info");
      return;
    }
    runAction(
      () => stopAgentValidationByMessage(content),
      { actionId: "agent", operation: "agent:stop", busyText: "Agent 正在停止...", taskId: workbenchTaskId() },
    );
    return;
  }
  if ($("sendAgentMessageButton")?.disabled) return;
  runAction(startAgentValidation, {
    actionId: "agent",
    busyText: "Agent 正在处理...",
    taskId: workbenchTaskId(),
  });
});
bindSuggestionAccept($("agentComposerInput"), () => $("agentComposerInput")?.dataset.suggestion || "");
bindSuggestionAccept($("homeComposerInput"), () => suggestionFromPlaceholder($("homeComposerInput")?.placeholder));
$("agentComposerInput").addEventListener("input", () => {
  autoGrowComposerInput();
  updateAgentSendDisabled();
});

function autoGrowComposerInput() {
  const input = $("agentComposerInput");
  if (!input) return;
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  requestAnimationFrame(syncAgentComposerClearance);
}

function agentSendIsStopMode() {
  return Boolean((selectedTaskIsAgentMode() || selectedTaskNeedsManualRiskIntake()) && (
    taskBusyAction(taskSession.taskId) === "agent"
    || taskBusyAction(workbenchTaskId()) === "agent"
  ));
}

function agentComposerStopIntent(value) {
  const text = String(value || "").trim().toLowerCase();
  if (!text) return false;
  const negated = [
    "不要停止", "不用停止", "无需停止", "别停止", "先别停止",
    "不要取消", "不用取消", "别取消", "先别取消", "不要中止", "别中止",
  ];
  if (negated.some((phrase) => text.includes(phrase))) return false;
  if (/[?？]|为什么|为何|怎么|如何|是否|有没有|停止了没|停止了吗/.test(text)) return false;
  if (/(?:(?:到|等到|待|运行到|执行到).{1,40}(?:处|后|时)?|在.{1,40}(?:处|时))(?:停止|停下|暂停|中止)/.test(text)) return false;
  return [
    "停止", "停下", "终止", "中止", "取消", "别跑", "不用跑",
    "stop", "cancel", "abort", "terminate",
  ].some((keyword) => text.includes(keyword));
}

function renderAgentSendButtonState() {
  const button = $("sendAgentMessageButton");
  if (!button) return false;
  const stopMode = agentSendIsStopMode();
  button.dataset.agentSendState = stopMode ? "stop" : "send";
  button.setAttribute("aria-label", stopMode ? "停止当前 Agent 动作" : "发送消息");
  button.title = stopMode ? "停止当前 Agent 动作" : "";
  return stopMode;
}

// Send is disabled until the user has typed something; while Agent is running,
// the same control becomes an always-enabled stop button.
function updateAgentSendDisabled() {
  const input = $("agentComposerInput");
  const button = $("sendAgentMessageButton");
  if (!input || !button) return;
  const stopMode = renderAgentSendButtonState();
  button.disabled = stopMode ? false : !input.value.trim();
  renderAgentQuickReplies();
}

// D11 quick replies: shown wherever the composer is (agent mode and the
// deterministic manual risk intake) while the platform waits for the user;
// hidden while it is working (the send button is then a stop button).
function renderAgentQuickReplies() {
  // D-10 §2.4: the reply-language hint follows the open task's latest typed
  // message; quick-reply commands are platform phrases and do not count.
  setQuickReplyCommands(quickReplyLabelsByCommand(taskSession.messages).keys());
  seedReplyLanguage(taskSession.messages, { taskId: taskSession.taskId });
  const box = $("agentQuickReplies");
  if (!box) return;
  const composer = $("agentComposer");
  const enabled = Boolean(composer) && !composer.classList.contains("hidden")
    && (selectedTaskIsAgentMode() || selectedTaskNeedsManualRiskIntake())
    && !agentSendIsStopMode();
  const replies = enabled ? agentQuickReplies(taskSession.messages) : [];
  const html = agentQuickRepliesHtml(replies);
  const shownHtml = localizeHtml(html, { context: box });
  const changed = box.innerHTML !== shownHtml || box.hidden !== !replies.length;
  if (box.innerHTML !== shownHtml) box.innerHTML = html;
  box.hidden = !replies.length;
  if (changed && typeof requestAnimationFrame === "function") requestAnimationFrame(syncAgentComposerClearance);
}

function handleAgentQuickReplyClick(event) {
  const chip = event.target?.closest?.("[data-agent-quick-reply]");
  if (!chip || !taskSession.taskId) return;
  event.preventDefault();
  const command = String(chip.dataset.agentQuickReply || "").trim();
  const input = $("agentComposerInput");
  if (!command || !input || agentSendIsStopMode()) return;
  input.value = command;
  autoGrowComposerInput();
  updateAgentSendDisabled();
  runAction(startAgentValidation, {
    actionId: "agent",
    busyText: "Agent 正在处理...",
    taskId: workbenchTaskId(),
  });
}
// V3 D-7: an Inspector quick action only opens that panel; nothing is sent.
function handleAgentInspectorActionClick(event) {
  const chip = event.target?.closest?.("[data-agent-inspector-item]");
  if (!chip) return;
  event.preventDefault();
  workbenchChrome.openInspectorItem(String(chip.dataset.agentInspectorItem || ""));
}
if (typeof document !== "undefined") {
  document.addEventListener("click", handleAgentQuickReplyClick);
  document.addEventListener("click", handleAgentInspectorActionClick);
}

updateAgentSendDisabled();

function agentEffort() {
  agentSelectedEffort = normalizeAgentEffort($("agentEffortSelect")?.value || agentSelectedEffort);
  return agentSelectedEffort;
}

function agentAcceptanceModeValue() {
  agentAcceptanceMode = normalizeAgentAcceptanceMode($("agentAcceptanceModeSelect")?.value || agentAcceptanceMode);
  return agentAcceptanceMode;
}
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
$("resultScrollContent").addEventListener("scroll", handleResultScroll, { passive: true });
document.addEventListener("wheel", routeWorkspaceWheelToResult, { passive: false });
// Note real user-driven scroll inputs so recomputeAgentAutoScrollFollow can
// distinguish them from typewriter/restore-driven programmatic scrolls.
document.addEventListener("wheel", noteAgentUserScrollInput, { passive: true });
document.addEventListener("touchstart", noteAgentUserScrollInput, { passive: true });
document.addEventListener("touchmove", noteAgentUserScrollInput, { passive: true });
window.addEventListener("resize", syncTaskHeroGlassLayout);
// The header row also re-wraps when the sidebar or the rail is toggled, which
// is not a window resize.
if (typeof ResizeObserver === "function") {
  const heroRow = document.querySelector("#resultWorkspace .task-hero-top");
  if (heroRow) new ResizeObserver(() => requestAnimationFrame(syncTaskHeroGlassLayout)).observe(heroRow);
}

$("taskHero")?.addEventListener("click", handleTaskHeroToggle);
// The details card floats over the conversation: a press anywhere outside the
// task header (or Escape) folds it again (2026-10-19 user feedback).
document.addEventListener("pointerdown", (event) => {
  const hero = $("taskHero");
  if (!hero || hero.classList.contains("is-collapsed")) return;
  if (event.target instanceof Node && hero.contains(event.target)) return;
  setTaskHeroCollapsed(true);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const hero = $("taskHero");
  if (!hero || hero.classList.contains("is-collapsed") || document.querySelector("dialog[open]")) return;
  setTaskHeroCollapsed(true);
});
// Re-measure once the fold animation settles so scroll padding and the glass
// tint reflect the hero's final height, not its mid-transition height.
$("taskHeroDetails")?.addEventListener("transitionend", () => syncTaskHeroGlassLayout());

$("taskList").onkeydown = handleTaskListKeydown;

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && taskSearchIsActive()) {
    closeTaskSearch({ focusToggle: true });
    return;
  }
  if (
    event.key === "Enter" &&
    event.target.closest("#taskDialog") &&
    event.target.tagName !== "TEXTAREA" &&
    !event.isComposing
  ) {
    event.preventDefault();
    runAction(createTaskFromDialog);
  }
});

document.addEventListener("click", (event) => {
  const copyButton = event.target.closest("[data-copy]");
  if (copyButton) {
    event.preventDefault();
    copyText(copyButton.dataset.copy);
  }
});
bindTaskSnapshotActions({
  getElementById: $,
  getTask: () => taskSession.task,
  revealDirectory: (taskId) => api(`/api/tasks/${encodeURIComponent(taskId)}/source-directory/reveal`, { method: "POST" }),
  onError: reportUiError,
});
document.addEventListener("click", closeSidebarSettingsOnOutsideClick);

// D-10: platform UI language (sidebar 中文 | English). Frontend text swaps in
// place; backend labels follow on the next fetch, so re-read the open task.
installUiFeedback();
let uiLocaleRenderGeneration = 0;
onUiLocaleChange(async (_locale, { initial = false } = {}) => {
  const generation = ++uiLocaleRenderGeneration;
  planRailController.invalidateLocale();
  const redrawLocalizedWidgets = () => {
    // Accessible row labels combine raw task names with localized status and
    // owner labels; rebuild those attributes even when task data is unchanged.
    renderSignatures.taskList = null;
    // The streaming fast path updates prose only. Fixed tables and widgets
    // need a structural render when their API-provided labels change.
    lastAgentRenderSignature = null;
    lastAgentStructuralSignature = null;
    lastDriverManualAnalysisSignature = null;
    renderAll();
  };
  redrawLocalizedWidgets();
  if (initial) return;
  if ($("wordPreviewDialog")?.open && workbenchTaskId()) {
    $("wordPreviewFrame").src = `api/tasks/${workbenchTaskId()}/report/preview?ui_locale=${getUiLocale()}&t=${Date.now()}`;
  }
  await Promise.allSettled([
    refreshTasks(),
    loadAgentMessages(undefined, { preserveOptimistic: true }),
  ]);
  if (generation === uiLocaleRenderGeneration) redrawLocalizedWidgets();
});
document.addEventListener(UI_LOCALE_LOAD_ERROR_EVENT, () => reportUiError({ code: "ui_locale_load_failed" }));
const uiLanguageReady = installUiLanguage();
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
if (taskSession.taskId) rememberSelectedTaskId(taskSession.taskId);
else rememberSelectedTaskId(null);
renderCurrentTask({ force: true });
renderMetricPreview({});
renderStoredStateSummaries();
initializeApp();

function enableAppAnimationsAfterBoot() {
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      document.body.classList.add("anim-ready");
    });
  });
}

function finishAppBoot() {
  if (!document.body.classList.contains("app-booting")) return;
  document.body.classList.remove("app-booting");
  enableAppAnimationsAfterBoot();
}

async function initializeApp() {
  let ready = false;
  let startupView = null;
  let startupTaskId = null;
  try {
    await uiLanguageReady;
    await Promise.all([refreshTasks(), brandingReady]);
    renderAll();
    finishAppBoot();
    startupView = taskRequests.capture({ includeModel: false, operation: "agent" });
    startupTaskId = taskSession.taskId;
    await reloadDataWorkspace(startupTaskId, { silent: true });
    if (!taskRequests.current(startupView)) return;
    const panelLoads = Promise.allSettled([
      validationBatchPanelController.selectTask(taskSession.task),
      strategyCandidateLabController.selectTask(taskSession.task),
    ]);
    void strategyHistoryMappingPanel.selectTask(taskSession.task);
    if (typeof dataHistoryMappingPanel !== "undefined") void dataHistoryMappingPanel.selectTask(taskSession.task);
    renderStoredStateSummaries();
    await loadReportFields();
    if (!taskRequests.current(startupView)) return;
    await loadTaskEvidence();
    if (!taskRequests.current(startupView)) return;
    await loadAgentMessages(undefined, { preserveOptimistic: true });
    const panelResults = await panelLoads;
    if (!taskRequests.current(startupView)) return;
    const failedPanel = panelResults.find((result) => result.status === "rejected");
    if (failedPanel) throw failedPanel.reason;
    ready = taskRequests.current(startupView);
  } catch (error) {
    if (startupView && !taskRequests.current(startupView)) return;
    const detail = error?.message || "";
    const needsLogin = error?.status === 401;
    const message = needsLogin ? "请在设置中的机构身份页面登录，登录后读取已授权任务。" : "服务连接失败，请检查后端是否运行。";
    setActionStatus(message, needsLogin ? "info" : "error", needsLogin ? "" : detail);
    setCreateStatus(needsLogin ? message : detail || message, needsLogin ? "info" : "error");
  } finally {
    if (!startupView || taskRequests.current(startupView)) {
      renderAll();
      await restoreResultScrollPositionAfterRender(startupTaskId);
      if (!startupView || taskRequests.current(startupView)) validationBatchPanelController.focusRequestedItem();
    }
    finishAppBoot();
  }
  if (ready && taskRequests.current(startupView)) maybeResumeAgentValidationBatch();
}

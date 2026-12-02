// @ts-check
import { createLabelingSetupPanel } from "./v2/labeling_setup_panel.js";
import { createPortfolioSetupPanel } from "./v2/portfolio_setup_panel.js";
import { $ } from "./ui-utils.js";
import { api } from "./api.js";
import { listDatasets } from "./v2/api_v2.js";
import { createModelMonitoringPanel } from "./v2/model_monitoring_panel.js";
import { createModelDiagnosticPanel } from "./v2/model_diagnostic_panel.js";
import { createPreprocessingInspector } from "./v2/feature_preprocessing_panel.js";
import { createFeatureDiagnosticPanel } from "./v2/feature_diagnostic_panel.js";
import { createCorrelationDiagnosticPanel, createPsiDiagnosticPanel } from "./v2/population_diagnostic_panels.js";
import { createRejectInferencePanel } from "./v2/reject_inference_panel.js";
import { createDataCleanupPanel } from "./v2/data_cleanup_panel.js";
import { createPostLoanPanel } from "./v2/post_loan_panel.js";
import { createBusinessContextPanel } from "./v2/business_context_panel.js";
import { createBadDefinitionPanel } from "./v2/bad_definition_panel.js";
import { createCalibrationPanel } from "./v2/calibration_panel.js";
import { createFeatureFactoryPanel } from "./v2/feature_factory_panel.js";

/** @typedef {ReturnType<typeof import('./task-session.js').createTaskSession>} TaskSession */
/** @typedef {ReturnType<TaskSession['requests']['capture']>} View */
/** @typedef {ReturnType<TaskSession['activities']['claim']>} Lease */

/**
 * @param {TaskSession} taskSession
 * @param {{acceptPlan: (plan: unknown) => void}} inspectors
 */
export function createWorkflowPlanProjection(taskSession, inspectors) {
  /** @param {View} view @param {string} taskId @param {object | null} plan */
  return (view, taskId, plan) => {
    if (!taskSession.acceptPlan(view, taskId, plan)) return false;
    inspectors.acceptPlan(plan);
    return true;
  };
}

/**
 * Connect reviewed workflow panels to the current task, busy indicator and plan updates.
 * @param {{
 *   taskSession: TaskSession, workspaceController: ReturnType<typeof import('./v2/data_workspace_controller.js').createDataWorkspaceController>,
 *   claimBusy: (action: string, text: string, id: string, operation: string) => Lease,
 *   releaseBusy: (lease: Lease) => void, renderAll: () => void, openWorkspace: () => void,
 *   reloadDataWorkspace: (id: string | null, options: {silent: boolean}) => Promise<unknown>,
 *   setActionStatus: (text: string, kind: string, detail?: string) => void
 * }} options
 */
export function createWorkflowInspectors({
  taskSession, workspaceController, claimBusy, releaseBusy, renderAll,
  reloadDataWorkspace, setActionStatus, openWorkspace,
}) {
  const requests = taskSession.requests;
  /** @param {string} busyText */
  function bindings(busyText) {
    return {
      getElementById: $, api, workspaceController,
      getSelectedTask: () => taskSession.task,
      captureView: () => requests.capture(),
      /** @param {View} view */
      isCurrentView: view => requests.current(view),
      /** @param {string} operation @param {string} taskId */
      beginActivity: (operation, taskId) => claimBusy("driver_execute", busyText, taskId, operation),
      endActivity: releaseBusy,
      /** @param {unknown[]} messages @param {View} view */
      onMessages: (messages, view) => taskSession.replaceMessages(view, messages),
    };
  }

  /** @param {{success: string, clarification?: string, reload?: boolean}} copy */
  function afterSubmission({ success, clarification, reload }) {
    /** @param {{status?: string}} result @param {View} view */
    return async (result, view) => {
      if (!requests.current(view)) return;
      renderAll();
      if (reload) await reloadDataWorkspace(taskSession.taskId, { silent: true });
      if (!requests.current(view)) return;
      if (clarification && result.status === "clarification_required") setActionStatus(clarification, "warning");
      else setActionStatus(success, "success");
    };
  }

  /** @param {unknown} _result @param {View} view */
  function renderSubmitted(_result, view) {
    if (requests.current(view)) renderAll();
  }

  /** @param {string} message */
  function datasetPrepared(message) {
    /** @param {View} view */
    return view => {
      if (!requests.current(view)) return;
      openWorkspace();
      setActionStatus(message, "warning");
    };
  }

  /** @param {unknown} error */
  function setupErrorDetail(error) {
    const detail = /** @type {{message?:unknown} | null} */ (error);
    return String(detail?.message || error || "");
  }
  const setupOptions = {
    ...bindings("正在提交口径…"),
    getAgentMessages: () => taskSession.messages,
  };
  const labelingSetupPanel = createLabelingSetupPanel({
    ...setupOptions,
    onSubmitted: afterSubmission({ success: "标签构造口径已更新。", reload: true }),
    /** @param {Error | string} error */
    onError: error => setActionStatus("标签构造口径处理失败。", "error", setupErrorDetail(error)),
  });
  const portfolioSetupPanel = createPortfolioSetupPanel({
    ...setupOptions,
    listDatasets,
    onSubmitted: afterSubmission({ success: "组合口径已校验，请确认逾期桶由好到坏的顺序。", reload: true }),
    /** @param {Error | string} error */
    onError: error => setActionStatus("组合分析口径提交失败。", "error", setupErrorDetail(error)),
  });
  const modelMonitoring = createModelMonitoringPanel({
    ...bindings("正在生成监控计划…"),
    onSubmitted: afterSubmission({ success: "监控计划已生成，请在对话中确认。", reload: true }),
  });
  const modelDiagnostic = createModelDiagnosticPanel({
    ...bindings("正在生成诊断计划…"),
    onSubmitted: afterSubmission({ success: "诊断计划已生成，请审阅后开始。", clarification: "请补充诊断口径。", reload: true }),
  });
  const featurePreprocessing = createPreprocessingInspector({
    ...bindings("正在生成预处理提案…"),
    onSubmitted: afterSubmission({ success: "预处理提案已生成，请在对话中审阅。", clarification: "请补充预处理口径。", reload: true }),
    onDatasetPrepared: datasetPrepared("已选择数据，请检查字段语义并保存数据工作区。"),
  });
  const featureDiagnostic = createFeatureDiagnosticPanel({
    ...bindings("正在生成分箱提案…"),
    onSubmitted: afterSubmission({ success: "分箱提案已生成，请在对话中审阅。", clarification: "请补充分箱口径。", reload: true }),
  });
  const psiDiagnostic = createPsiDiagnosticPanel({
    ...bindings("正在生成诊断提案…"),
    onSubmitted: afterSubmission({ success: "诊断提案已生成，请在对话中审阅。", clarification: "请补充诊断口径。", reload: true }),
  });
  const correlationDiagnostic = createCorrelationDiagnosticPanel({
    ...bindings("正在生成诊断提案…"),
    onSubmitted: afterSubmission({ success: "诊断提案已生成，请在对话中审阅。", clarification: "请补充诊断口径。", reload: true }),
  });
  const rejectInference = createRejectInferencePanel({
    ...bindings("正在生成拒绝推断提案…"),
    onSubmitted: afterSubmission({ success: "拒绝推断提案已生成，请在对话中审阅。", clarification: "请补充拒绝推断口径。", reload: true }),
    onDatasetPrepared: datasetPrepared("已选择数据，请检查字段语义并保存数据工作区。"),
  });
  const dataCleanup = createDataCleanupPanel({
    ...bindings("正在生成数据清理提案…"),
    onSubmitted: afterSubmission({ success: "数据清理提案已生成，请在对话中审阅。", clarification: "请补充数据清理口径。" }),
  });
  const postLoan = createPostLoanPanel({
    ...bindings("正在生成贷后分析提案…"),
    onSubmitted: renderSubmitted,
  });
  const businessContext = createBusinessContextPanel({
    ...bindings("正在生成业务上下文提案…"),
    onSubmitted: afterSubmission({ success: "业务上下文提案已生成，请在对话中审阅。", clarification: "请补充业务上下文口径。" }),
  });
  const badDefinition = createBadDefinitionPanel({
    ...bindings("正在生成坏定义建议提案…"),
    onSubmitted: afterSubmission({ success: "坏定义建议提案已生成，请在对话中审阅。", clarification: "请补充坏定义建议口径。" }),
  });
  const calibration = createCalibrationPanel({
    ...bindings("正在生成模型校准提案…"),
    onSubmitted: afterSubmission({ success: "模型校准提案已生成，请在对话中审阅。", clarification: "请补充模型校准口径。", reload: true }),
  });
  const featureFactory = createFeatureFactoryPanel({
    ...bindings("正在生成明细特征提案…"),
    onSubmitted: afterSubmission({ success: "明细特征提案已生成，请在对话中审阅。", clarification: "请补充明细特征口径。", reload: true }),
    onDatasetPrepared: datasetPrepared("已选择特征宽表，请检查字段语义并保存数据工作区。"),
    /** @param {Error} error */
    onError: error => setActionStatus(error.message || "选择失败，请刷新后重试。", "error"),
  });

  const panels = [
    modelMonitoring, modelDiagnostic, featureFactory, featurePreprocessing, featureDiagnostic,
    psiDiagnostic, correlationDiagnostic, rejectInference, calibration, badDefinition,
    dataCleanup, postLoan, businessContext,
  ];
  return {
    labelingSetupPanel,
    portfolioSetupPanel,
    renderAvailability() {
      for (const panel of panels) panel.renderAvailability();
    },
    /** @param {unknown} plan */
    acceptPlan(plan) {
      for (const panel of panels) panel.acceptPlan(plan);
    },
  };
}

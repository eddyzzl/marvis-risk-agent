// @ts-check
/** @typedef {{id: string, title: string}} PlannedStep */
/** @typedef {{readonly task: {status?: string} | null, panels: {notebook: {steps: Record<string, any>[]}}}} TaskSession */

/** @type {Record<string, PlannedStep[]>} */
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

const scoringSteps = {
  notebook: [
    ["system-repro-pmml", "PMML 打分"],
    ["system-repro-compare", "分数一致性对比"],
  ],
  pmml: [["system-repro-pmml", "PMML 全量评分"]],
};
const metricSteps = {
  notebook: [
    ["system-metrics-prepare", "指标数据准备"],
    ["system-metrics-score", "RMC_SCORE_FN 全量打分"],
    ["system-metrics-basic", "样本与变量概览"],
    ["system-metrics-ks", "KS 计算"],
    ["system-metrics-psi", "PSI 计算"],
    ["system-metrics-binning", "分箱计算"],
    ["system-metrics-stress", "压力测试"],
    ["system-metrics-output", "写入指标产物"],
  ],
  pmml: [
    ["system-metrics-prepare", "指标数据准备"],
    ["system-metrics-effectiveness", "效果与稳定性计算"],
    ["system-metrics-stress", "模型压力测试"],
  ],
};

/** @param {{notebook: string[][], pmml: string[][]}} plan @param {boolean} pmml */
function pendingSteps(plan, pmml) {
  return plan[pmml ? "pmml" : "notebook"].map(([id, title]) => ({
    id, title, status: "pending", cell_count: pmml ? 0 : 1,
    cell_indexes: [], source_previews: [], system: true,
  }));
}

/**
 * @param {{
 *   taskSession: TaskSession, taskBusyAction: () => string, notebookStepTone: (status?: string) => string,
 *   usesPmmlScoringWorkflow: () => boolean, renderWorkflowStepper: () => void
 * }} options
 */
export function createValidationStepModel({
  taskSession, taskBusyAction, notebookStepTone, usesPmmlScoringWorkflow, renderWorkflowStepper,
}) {
  /** @param {string} stageId */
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

  /** @param {Record<string, any>[]} notebookSteps */
  function mergePendingSystemSteps(notebookSteps = []) {
    const steps = Array.isArray(notebookSteps) ? [...notebookSteps] : [];
    const existingIds = new Set(steps.map((step) => step?.id).filter(Boolean));
    const plannedSteps = [
      ...(taskBusyAction() === "notebook" || taskSession.task?.status === "running"
        ? pendingSteps(scoringSteps, usesPmmlScoringWorkflow()) : []),
      ...(taskBusyAction() === "metrics" || taskSession.task?.status === "computing_metrics"
        ? pendingSteps(metricSteps, usesPmmlScoringWorkflow()) : []),
    ];
    for (const step of plannedSteps) {
      if (!existingIds.has(step.id)) steps.push(step);
    }
    return steps;
  }

  function appendPendingSystemSteps() {
    taskSession.panels.notebook.steps = mergePendingSystemSteps(taskSession.panels.notebook.steps);
    renderWorkflowStepper();
  }

  return { v2WorkflowSubsteps, mergePendingSystemSteps, appendPendingSystemSteps };
}

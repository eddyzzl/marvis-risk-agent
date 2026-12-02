// @ts-check

/** @typedef {{parentTaskId: string, childTaskId: string, itemId: string, modelName: string, modelVersion: string}} ContractItem */
/** @typedef {{status: string, itemCount?: number}} BatchStart */
/**
 * @param {{
 *   taskSession: {taskId: string | null, task: Record<string, any> | null},
 *   showPlatformConfirm: (options: {title: string, message: string, confirmText: string, cancelText: string}) => Promise<boolean>,
 *   selectedTaskIsValidationBatch: () => boolean,
 *   loadValidationInputContract: (id: string, options: {parentTaskId: string, item: {id: string, modelName: string, modelVersion: string}, throwOnError: boolean}) => Promise<unknown>,
 *   refreshTasks: () => Promise<unknown>, renderChangedValidationViews: () => void,
 *   taskServerBusyAction: (task: Record<string, any> | null) => string | null,
 *   pollScheduler: {hidden(): boolean}, applyProjectedValidationChild: (id: string | undefined, options: {force?: boolean}) => Promise<unknown>,
 * }} options
 */
export function createValidationBatchWorkbench({
  taskSession, showPlatformConfirm, selectedTaskIsValidationBatch, loadValidationInputContract,
  refreshTasks, renderChangedValidationViews, taskServerBusyAction, pollScheduler, applyProjectedValidationChild,
}) {
  return {
    /** @param {BatchStart} batch */
    confirmStart({ status, itemCount }) {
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
    /** @param {ContractItem} item */
    async openContract({ parentTaskId, childTaskId, itemId, modelName, modelVersion }) {
      if (taskSession.taskId !== parentTaskId || !selectedTaskIsValidationBatch()) return;
      await loadValidationInputContract(childTaskId, {
        parentTaskId,
        item: { id: itemId, modelName, modelVersion },
        throwOnError: true,
      });
    },
    /** @param {{parentTaskId?: string}} context */
    async refreshParentTask({ parentTaskId } = {}) {
      await refreshTasks();
      renderChangedValidationViews();
      if (!parentTaskId || taskSession.taskId !== parentTaskId) return true;
      return taskServerBusyAction(taskSession.task) !== "validation_batch";
    },
    /** @param {{childTaskId?: string, force?: boolean}} context */
    onProjectedChildChange({ childTaskId, force } = {}) {
      if (pollScheduler.hidden()) return;
      void applyProjectedValidationChild(childTaskId, { force });
    },
  };
}

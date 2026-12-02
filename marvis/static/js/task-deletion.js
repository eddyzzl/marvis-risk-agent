// @ts-check
import { isValidationBatchTask } from "./validation-batch.js";

/** @typedef {{id: string, task_type?: string, [field: string]: any}} Task */
/** @typedef {typeof import("./api.js").api} Api */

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

/** @param {Task} task */
function taskPurgeApiBase(task) {
  if (isValidationBatchTask(task)) return `api/validation-batches/${task.id}`;
  return `api/tasks/${task.id}`;
}

/** @param {Record<string, any>} preview */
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

/** @param {Task} task @param {Api} api */
export async function loadTaskPurgeSummary(task, api) {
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
      /** @type {{key: string, label: string, count: number, names?: string[], extra?: unknown}} */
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

/** @param {Task} task */
async function reconcileTaskBeforeDelete(task) {
  // Local ownership cannot be disproved by a server read: a POST may still be
  // waiting to dispatch or return. Its own finally releases the lease.
  return task;
}

/**
 * @param {{
 *   api: Api,
 *   taskBusyAction: (id: string) => unknown, taskServerBusyAction: (task: Task) => unknown,
 *   taskDisplayName: (task: Task) => string,
 *   setActionStatus: (message: string, kind?: string, detail?: string) => void,
 *   showPlatformConfirm: (options: Record<string, unknown>) => Promise<boolean>,
 *   claimBusy: (action: string, message: string, id: string) => unknown,
 *   releaseBusy: (lease: unknown) => void, renderAll: () => void,
 *   taskSession: {taskId: string | null, selectTask: (task: null) => void},
 *   rememberSelectedTaskId: (id: null) => void,
 *   resultScroll: {forgetPosition(id: string): unknown, persistResultScrollPositions(): void},
 *   refreshTasks: () => Promise<void>, renderStoredStateSummaries: () => void, loadReportFields: () => Promise<unknown>,
 * }} options
 * @returns {(task: Task | null) => Promise<void>}
 */
export function createTaskDeletionController({
  api, taskBusyAction, taskServerBusyAction, taskDisplayName, setActionStatus,
  showPlatformConfirm, claimBusy, releaseBusy, renderAll,
  taskSession, rememberSelectedTaskId, resultScroll, refreshTasks, renderStoredStateSummaries, loadReportFields,
}) {
  return async function deleteTask(task) {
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
      purgeItems = await loadTaskPurgeSummary(targetTask, api);
    } catch (error) {
      setActionStatus(
        "无法读取批次删除范围，已停止删除。",
        "error",
        String(/** @type {{message?: string} | null} */ (error)?.message || error || "请稍后重试。"),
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
        taskSession.selectTask(null);
        rememberSelectedTaskId(null);
      }
      resultScroll.forgetPosition(targetTask.id);
      resultScroll.persistResultScrollPositions();
      await refreshTasks();
      renderStoredStateSummaries();
      await loadReportFields();
      setActionStatus("任务已删除。", "success");
    } catch (error) {
      setActionStatus(/** @type {{message?: string}} */ (error).message || "删除任务失败。", "error");
    } finally {
      releaseBusy(busy);
      renderAll();
    }
  };
}

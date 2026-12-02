import { defaultTaskType, taskTypeDisplayOrder } from "./task-types.js";
import { localizeText } from "./i18n.js";
import { resolveTaskStatus, workflowStatusSnapshot } from "./task-status.js";
import { signatureFromParts } from "./ui-utils.js";
import { taskDisplayName, formatDate } from "./task-labels.js";

const taskSortModes = new Set(["created_desc", "created_asc", "name_asc", "name_desc"]);
const taskGroupModes = new Set(["attention", "none", "task_type", "validator", "created_month"]);
const TASK_ATTENTION_GROUPS = [
  { key: "attention:needs_you", name: "需要你" },
  { key: "attention:running", name: "进行中" },
  { key: "attention:recent", name: "最近" },
];

/** Owns task-list preferences and derives filters, groups and view fingerprints. */
export function createTaskListModel({ taskSession, getTasks, status, taskTypeDefinition }) {
  const { taskStatusContext, taskStatusLabel, taskStatusTone } = status;
  let taskSearchQuery = "";
  let taskSortMode = "created_desc";
  let taskGroupMode = "attention";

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

  function taskTypeLabel(taskOrType = taskSession.task) {
    const taskType = typeof taskOrType === "string" ? taskOrType : taskOrType?.task_type;
    return taskTypeDefinition(taskType).label;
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

  function taskOwnerLabel(task) {
    return taskTypeDefinition(task.task_type).validatorLabel || "负责人";
  }

  function taskRowAriaLabel(task) {
    const ownerLabel = taskOwnerLabel(task);
    const createdText = formatDate(task.created_at || task.updated_at);
    return [
      taskDisplayName(task),
      localizeText(taskStatusLabel(task)),
      `${localizeText(ownerLabel)} ${task.validator || "-"}`,
      createdText ? localizeText(`创建于 ${createdText}`) : "",
    ].filter(Boolean).join("，");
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

  function applyTaskFilters(tasks = getTasks()) {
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

  function taskAttentionGroupKey(task) {
    // Grouped from the list payload only: an open gate is only known for the
    // selected task, and a row must not jump groups when it is clicked.
    // The plan rail's live snapshot and a loaded batch payload exist only for
    // the selected task too, so the group reads the list's workflow_status and
    // batch_summary instead.
    const context = taskStatusContext(task);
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

  return {
    restoreTaskListSettings,
    taskTypeLabel,
    taskListSignature,
    taskRowContentSignature,
    taskOwnerLabel,
    taskRowAriaLabel,
    applyTaskFilters,
    taskListGroupPlan,
    getQuery: () => taskSearchQuery,
    setQuery(value) { taskSearchQuery = value; },
    getSortMode: () => taskSortMode,
    setSortMode(value) { taskSortMode = normalizeTaskSortMode(value); saveTaskListSettings(); },
    getGroupMode: () => taskGroupMode,
    setGroupMode(value) { taskGroupMode = normalizeTaskGroupMode(value); saveTaskListSettings(); },
  };
}

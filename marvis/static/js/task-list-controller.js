import { defaultTaskType } from "./task-types.js";
import { escapeHtml, setTextIfChanged } from "./ui-utils.js";
import { taskDisplayName } from "./task-labels.js";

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

/** Reconciles keyed task rows while preserving focus, hover and selected visibility. */
export function createTaskListController({
  $, taskSession, getTasks, status, model, requestTaskSelection, deleteTask, onRenderHome,
}) {
  const { taskStatusDot } = status;
  const { taskListSignature, taskRowContentSignature, taskRowAriaLabel, applyTaskFilters, taskListGroupPlan } = model;
  let lastRenderSignature = null;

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

  function renderTaskList(tasks = applyTaskFilters(getTasks()), { force = false } = {}) {
    // The home page's 接着做 list follows the same task list and status words;
    // it is only worked out while the home page shows (renderAll renders the
    // workspace first, so returning home refreshes it).
    if ($("validationWorkspace")?.classList.contains("is-empty")) {
      onRenderHome();
    }
    const nextSignature = taskListSignature(tasks, getTasks().length);
    if (!force && lastRenderSignature === nextSignature) return;
    lastRenderSignature = nextSignature;

    const list = $("taskList");
    if (getTasks().length === 0) {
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

  return {
    renderTaskList,
    taskKindIconHtml,
    handleTaskListKeydown,
    invalidate() { lastRenderSignature = null; },
  };
}

import { formatValidationBatchTaskName, isValidationBatchTask } from "./validation-batch.js";

export function taskDisplayName(task) {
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

export function displayModelVersion(value) {
  const version = String(value || "").trim();
  if (/^artifact_[0-9a-f]{8,}-challenger-backtest$/i.test(version)) return "挑战者回测";
  if (/^artifact_[0-9a-f]{8,}$/i.test(version)) return "交付验证";
  return version;
}

export function reportTitleForTask(task) {
  const displayName = taskDisplayName(task);
  return displayName ? `${displayName}模型验证文档` : "未选择任务";
}

export function formatDate(value) {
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

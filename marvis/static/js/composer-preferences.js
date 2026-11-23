// @ts-check
import { agentComposerPreferenceStorageKey, agentTaskComposerStorageKey } from "./state.js";
import { usesAgentValidationWorkbench } from "./validation-batch.js";

/** @param {string} value */
export function normalizeAgentEffort(value) {
  return ["low", "medium", "high"].includes(value) ? value : "high";
}

/** @param {string} value */
export function normalizeAgentAcceptanceMode(value) {
  return value === "auto_accept" ? "auto_accept" : "normal";
}

/** @typedef {{model_id: string, effort: string, acceptance_mode: string}} ComposerChoice */
/**
 * Owns the global composer seed and each task's independently stored choices.
 * @param {{taskSession: ReturnType<typeof import('./task-session.js').createTaskSession>, findTaskInCache: (id: string | null) => object | null}} options
 */
export function createComposerPreferences({ taskSession, findTaskInCache }) {
  const agentComposerPreferences = restoreAgentComposerPreferences();
  let agentSelectedModelId = agentComposerPreferences.model_id || "";
  let agentSelectedEffort = agentComposerPreferences.effort || "high";
  let agentAcceptanceMode = agentComposerPreferences.acceptance_mode || "normal";
  let agentTaskComposerOverrides = loadAgentTaskComposerOverrides();

  /** @returns {ComposerChoice} */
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

  /** @returns {Record<string, Partial<ComposerChoice>>} */
  function loadAgentTaskComposerOverrides() {
    try {
      const stored = JSON.parse(localStorage.getItem(agentTaskComposerStorageKey) || "{}");
      if (stored && typeof stored === "object" && !Array.isArray(stored)) return stored;
    } catch (_) {
      /* fall through */
    }
    return {};
  }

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

  /** @param {string | null} taskId */
  function getAgentTaskComposerOverride(taskId) {
    if (!taskId) return null;
    const entry = agentTaskComposerOverrides[taskId];
    if (!entry || typeof entry !== "object") return null;
    /** @type {Partial<ComposerChoice>} */
    const result = {};
    if (typeof entry.model_id === "string") result.model_id = entry.model_id;
    if (entry.effort) result.effort = normalizeAgentEffort(entry.effort);
    if (entry.acceptance_mode) {
      result.acceptance_mode = normalizeAgentAcceptanceMode(entry.acceptance_mode);
    }
    return result;
  }

  /** @param {string | null} taskId @param {Partial<ComposerChoice>} patch */
  function updateAgentTaskComposerOverride(taskId, patch) {
    if (!taskId || !patch) return;
    // Re-read from localStorage so a sibling tab's overrides for OTHER tasks
    // are not silently clobbered. We still own the entry for `taskId`.
    const latest = loadAgentTaskComposerOverrides();
    const current = latest[taskId] || {};
    agentTaskComposerOverrides = { ...latest, [taskId]: { ...current, ...patch } };
    persistAgentTaskComposerOverrides();
  }

  /** @param {string | null} taskId */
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

  // Per-task overrides take precedence; without a selected task the change
  // belongs in the global preference store (used as the seed for new tasks).
  /** @param {Partial<ComposerChoice>} patch */
  function persistCurrentAgentComposerPreference(patch) {
    if (taskSession.taskId) {
      updateAgentTaskComposerOverride(taskSession.taskId, patch);
    } else {
      saveAgentComposerPreferences();
    }
  }

  return {
    applyAgentTaskComposerPreferences, resetAgentComposerToGlobalDefaults, persistCurrentAgentComposerPreference,
    get modelId() { return agentSelectedModelId; },
    set modelId(value) { agentSelectedModelId = value; },
    get effort() { return agentSelectedEffort; },
    set effort(value) { agentSelectedEffort = value; },
    get acceptanceMode() { return agentAcceptanceMode; },
    set acceptanceMode(value) { agentAcceptanceMode = value; },
  };
}

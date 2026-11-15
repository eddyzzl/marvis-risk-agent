import { clamp } from "./ui-utils.js";
import { defaultPetPreference, explicitPetNoneStorageKey, petPositionStorageKey, petPreferenceStorageKey } from "./state.js";
import { taskUsesPlanRail } from "./v2/plan_rail_controller.js";

/** Owns companion choice, transient reactions, pointer drag and saved placement. */
export function createPetCompanion({ $, taskSession, taskStopped, selectedTaskIsBusy, latestOpenGateMessage, driverGateRedFlags }) {
  const petCatalog = globalThis.MarvisPetCatalog;
  const petDefinitions = petCatalog.definitions;
  const PET_REACTION_DURATION_MS = 6500;
  const petReactionMoods = new Set(["success", "failed", "complete", "review"]);
  let petPreference = defaultPetPreference;
  let petDragState = null;
  let petReactionMood = null;
  let petReactionKey = "";
  let petReactionTimer = null;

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

  return {
    applyPetPreference,
    restorePetPreference,
    restorePetPosition,
    renderPetState,
    startPetDrag,
    petIsPinnedToWorkspaceLeftEdge,
    pinPetToWorkspaceLeftEdge,
    ensurePetWithinViewport,
    getPreference: () => petPreference,
  };
}

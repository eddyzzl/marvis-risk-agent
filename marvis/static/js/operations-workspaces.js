import { createHistoricalReplayController } from "./historical-replay-controller.js";
import { createCollectionWorkspaceController } from "./collection-workspace-controller.js";
import { createRiskContextPanel } from "./risk-context-panel.js";
import { createInstitutionAdapterPanel } from "./institution-adapter-panel.js";
import { createOperationsExtensionsPanel } from "./operations-extensions-panel.js";

/** Connect the operations panels to the selected task and its current plan. */
export function createOperationsWorkspaces({ $, taskSession, isBusy, claimBusy, releaseBusy, refreshPlan, renderAll }) {
  const requests = taskSession.requests;
  const selection = {
    getTask: () => taskSession.task,
    captureView: () => requests.capture(),
    isCurrentView: view => requests.current(view),
  };
  const openIdentity = () => $("operationsOpenButton")?.click();
  const plan = {
    ...selection,
    getPlan: () => taskSession.plan,
    isBusy,
    openIdentity,
    refreshPlan,
    async onPlanCreated(plan, view) {
      if (!requests.current(view)) return;
      taskSession.acceptPlan(view, taskSession.taskId, plan);
      await refreshPlan(taskSession.taskId);
      if (requests.current(view)) renderAll();
    },
  };
  const historicalReplayController = createHistoricalReplayController({
    ...plan, getElement: () => $("historicalReplayPanel"),
    beginActivity: (operation, taskId) => claimBusy("historical_replay", "正在提交历史回放…", taskId, operation),
    endActivity: releaseBusy,
  });
  const collectionWorkspaceController = createCollectionWorkspaceController({
    ...plan, getElement: () => $("collectionWorkspacePanel"),
    beginActivity: (operation, taskId) => claimBusy("collection_workspace", "正在提交催收参考操作…", taskId, operation),
    endActivity: releaseBusy,
  });
  const riskContextPanel = createRiskContextPanel({ ...plan, getElement: () => $("riskContextPanel") });
  const institutionAdapterPanel = createInstitutionAdapterPanel({
    ...selection, openIdentity, isBusy, getElement: () => $("institutionAdapterPanel"),
  });
  const operationsExtensionsPanel = createOperationsExtensionsPanel({
    ...selection, getElement: () => $("operationsExtensionsPanel"),
  });
  return { historicalReplayController, collectionWorkspaceController, riskContextPanel, institutionAdapterPanel, operationsExtensionsPanel };
}

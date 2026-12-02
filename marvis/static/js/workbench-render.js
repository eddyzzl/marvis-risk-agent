// @ts-check
/** @typedef {{renderAvailability:()=>void}} AvailabilityPanel */
/** @typedef {{render:()=>void}} Panel */
/** @param {{
 *   taskSession: ReturnType<typeof import("./task-session.js").createTaskSession>,
 *   renderCurrentTask:(options?:{force:boolean})=>void, validationBatchPanelController:{renderVisibility:(task:object | null)=>void},
 *   renderReproducibilitySectionVisibility:()=>void, renderMetricSectionVisibility:()=>void,
 *   renderWorkflowStepper:(options?:{force:boolean})=>void, renderTaskList:()=>void, renderSettingsState:()=>void,
 *   renderAgentConversation:()=>void, strategyCandidateLabController:AvailabilityPanel, labelingSetupPanel:AvailabilityPanel,
 *   portfolioSetupPanel:AvailabilityPanel, workflowInspectors:AvailabilityPanel, historicalReplayController:Panel,
 *   riskContextPanel:Panel, institutionAdapterPanel:Panel, operationsExtensionsPanel:Panel, collectionWorkspaceController:Panel,
 *   renderPetState:()=>void, updateAgentSendDisabled:()=>void
 * }} options */
export function createWorkbenchRenderer({
  taskSession, renderCurrentTask, validationBatchPanelController, renderReproducibilitySectionVisibility,
  renderMetricSectionVisibility, renderWorkflowStepper, renderTaskList, renderSettingsState, renderAgentConversation,
  strategyCandidateLabController, labelingSetupPanel, portfolioSetupPanel, workflowInspectors,
  historicalReplayController, riskContextPanel, institutionAdapterPanel, operationsExtensionsPanel, collectionWorkspaceController,
  renderPetState, updateAgentSendDisabled,
}) {
  // The task header and step rail need a forced repaint on a full redraw.
  // A pulse leaves their signature checks enabled and retains unchanged DOM.
  /** @param {{force:boolean}} [options] */
  function paint(options) {
    renderCurrentTask(options);
    validationBatchPanelController.renderVisibility(taskSession.task);
    renderReproducibilitySectionVisibility();
    renderMetricSectionVisibility();
    renderWorkflowStepper(options);
    renderTaskList();
    renderSettingsState();
    renderAgentConversation();
    strategyCandidateLabController.renderAvailability();
    labelingSetupPanel.renderAvailability();
    portfolioSetupPanel.renderAvailability();
    workflowInspectors.renderAvailability();
    historicalReplayController.render();
    riskContextPanel.render();
    institutionAdapterPanel.render();
    operationsExtensionsPanel.render();
    collectionWorkspaceController.render();
    renderPetState();
    updateAgentSendDisabled();
  }

  return { renderAll: () => paint({ force: true }), renderChangedValidationViews: () => paint() };
}

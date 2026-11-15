// Explicit service/state boundaries; status interpretation is the real module.
export async function createWorkbenchStatusFixture(taskSession, {
  activities = taskSession.activities,
  workbenchTask = () => taskSession.model || taskSession.task,
  planStatusSnapshot = () => null,
  batchPayloadForTask = () => null,
  latestOpenGateMessage = () => null,
} = {}) {
  await import('../../marvis/static/js/pet_catalog.js');
  const { createWorkbenchStatus } = await import('../../marvis/static/js/workbench-status.js');
  const { createTaskActivityOwner } = await import('../../marvis/static/js/task-activity.js');
  // Older renderer fixtures own selected-task getters. Preserve those getters
  // and give the status model an actual activity owner at this boundary.
  const session = Object.create(taskSession, { activities: { value: activities || createTaskActivityOwner() } });
  return createWorkbenchStatus({
    taskSession: session, workbenchTask,
    planStatusSnapshot, batchPayloadForTask, latestOpenGateMessage,
  });
}

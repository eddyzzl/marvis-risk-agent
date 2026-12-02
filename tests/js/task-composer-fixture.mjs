import { createTaskComposer } from "../../marvis/static/js/task-composer.js";
import { createTaskSession } from "../../marvis/static/js/task-session.js";

export function taskComposerFixture(overrides = {}) {
  const taskSession = overrides.taskSession || createTaskSession();
  const input = {value: "", style: {}, dataset: {}, scrollHeight: 28, addEventListener() {}};
  const button = {dataset: {}, setAttribute() {}};
  const elements = {agentComposerInput: input, sendAgentMessageButton: button};
  const clickHandlers = [];
  globalThis.requestAnimationFrame = () => 0;
  const controller = createTaskComposer({
    $: id => elements[id] || null, taskSession, taskBusyAction: () => "",
    workbenchTaskId: () => taskSession.modelId || taskSession.taskId,
    selectedTaskIsAgentMode: () => true, selectedTaskNeedsManualRiskIntake: () => false,
    syncAgentComposerClearance() {}, ...overrides,
  });
  controller.bind({addEventListener: (type, fn) => { if (type === "click") clickHandlers.push(fn); }});
  const click = (dataset, preventDefault = () => {}) => {
    const attrs = {"[data-agent-quick-reply]": "agentQuickReply", "[data-agent-inspector-item]": "agentInspectorItem"};
    const target = {
      getAttribute: name => dataset[attrs[`[${name}]`]],
      closest: selector => attrs[selector] in dataset ? target : null,
    };
    for (const fn of clickHandlers) fn({target, preventDefault});
  };
  return {input, click};
}

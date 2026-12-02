import "../../marvis/static/js/pet_catalog.js";
import { createAgentMessageRenderer } from "../../marvis/static/js/agent-message-renderer.js";
import { createAgentMessageDisplay } from "../../marvis/static/js/agent-message-display.js";
import { createAgentMessageLabels } from "../../marvis/static/js/agent-message-labels.js";
import { createAgentGateBodyRenderer } from "../../marvis/static/js/agent-gate-content.js";
import { createConversationArtifacts } from "../../marvis/static/js/conversation-artifacts.js";

export function createMessageRendererFixture(taskSession, options = {}) {
  const empty = () => "";
  const labels = createAgentMessageLabels({ taskSession, getValidatorAliases: () => ({}), planRailController: { planStep: () => null } });
  return createAgentMessageRenderer({
    taskSession, labels, agentMessageDisplay: createAgentMessageDisplay(),
    agentVisibleContent: (message) => message.content || "", agentMessageTablesHtml: empty,
    driverGateMessageIsActionable: () => false, agentMessageGateButtonHtml: empty,
    agentMessageGateBodyHtml: createAgentGateBodyRenderer(empty),
    conversationArtifacts: createConversationArtifacts({ taskSession, completedReportReadyForDownloads: () => false }),
    ...options,
  });
}

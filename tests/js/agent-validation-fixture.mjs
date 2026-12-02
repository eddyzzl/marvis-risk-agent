import {createTaskSession} from "../../marvis/static/js/task-session.js";
import {createAgentValidationConversation} from "../../marvis/static/js/agent-validation-conversation.js";

// The real task session, request scope, activity owner and submission transport
// are shared by these consumer tests. DOM controls and HTTP responses are local.
export function validationConversationFixture(overrides = {}) {
  const taskSession = overrides.taskSession || createTaskSession();
  if (!overrides.taskSession) taskSession.selectTask({id:"task", task_type:"validation", run_mode:"agent"});
  const input = {value:"开始"}, model = {value:"model"}, posts = [], statuses = [];
  const ids = () => taskSession.modelId || taskSession.taskId;
  const noop = () => {};
  const deps = {
    taskSession, taskRequests:taskSession.requests, workbenchTaskId:ids,
    workbenchTask:()=>taskSession.model || taskSession.task, isWorkbenchTaskId:id=>id===ids(),
    $:id=>id==="agentComposerInput"?input:id==="agentModelSelect"?model:null,
    llmSettingsController:{settings:{enabled_models:[{model_id:"model"}]}}, reportDraftState:{get:()=>null},
    selectedTaskNeedsManualRiskIntake:()=>false, selectedTaskNeedsDeterministicPortfolioTurn:()=>false,
    agentModelUnavailableMessage:()=>"", showAgentModelGuidance:()=>false,
    claimBusy:(action,_text,id,op)=>taskSession.activities.claim(id,action,op),
    releaseBusy:claim=>taskSession.activities.release(claim),
    setAgentComposerNotice:noop, autoGrowComposerInput:noop, updateAgentSendDisabled:noop,
    setActionStatus:(...args)=>statuses.push(args), onOptimisticMessagesChanged:noop,
    agentEffort:()=>"high", agentAcceptanceModeValue:()=>"normal", renderAgentConversation:noop,
    api:async(path,options)=>{posts.push([path,JSON.parse(options.body)]);return {status:"done",messages:[]};},
    pollAgentMessagesUntilSettled:async()=>{}, invalidateAgentBatchAutoRun:noop,
    requireTaskId:id=>{if(!id)throw Error("missing task");return id;},
    ...overrides,
  };
  return {controller:createAgentValidationConversation(deps), input, model, posts, statuses, taskSession};
}

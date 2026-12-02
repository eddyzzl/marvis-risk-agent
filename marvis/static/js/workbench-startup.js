// @ts-check
import { installUiLanguage, onUiLocaleChange, UI_LOCALE_LOAD_ERROR_EVENT } from "./i18n.js";

/** @param {{
 *   invalidateRailLocale:()=>void, redrawLocalizedWidgets:()=>void, refreshWordPreviewLocale:()=>void,
 *   refreshTasks:()=>Promise<unknown>, refreshMessages:()=>Promise<unknown>, reportUiError:(e:{code:string})=>void
 * }} options */
export function installWorkbenchLanguage({ invalidateRailLocale, redrawLocalizedWidgets, refreshWordPreviewLocale, refreshTasks, refreshMessages, reportUiError }) {
  let uiLocaleRenderGeneration = 0;
  onUiLocaleChange(async (/** @type {string} */ _locale, { initial = false } = {}) => {
    const generation = ++uiLocaleRenderGeneration;
    invalidateRailLocale();
    redrawLocalizedWidgets();
    if (initial) return;
    refreshWordPreviewLocale();
    await Promise.allSettled([
      refreshTasks(),
      refreshMessages(),
    ]);
    if (generation === uiLocaleRenderGeneration) redrawLocalizedWidgets();
  });
  document.addEventListener(UI_LOCALE_LOAD_ERROR_EVENT, () => reportUiError({ code: "ui_locale_load_failed" }));
  return installUiLanguage();
}

function finishWorkbenchBoot() {
  if (!document.body.classList.contains("app-booting")) return;
  document.body.classList.remove("app-booting");
  requestAnimationFrame(() => {
    requestAnimationFrame(() => document.body.classList.add("anim-ready"));
  });
}

/** @typedef {{selectTask:(task:object | null)=>unknown}} TaskPanel */
/** @param {{
 *   uiLanguageReady:Promise<unknown>, brandingReady:Promise<unknown>, taskSession:ReturnType<typeof import("./task-session.js").createTaskSession>,
 *   refreshTasks:()=>Promise<unknown>, renderAll:()=>void, finishAppBoot?:()=>void,
 *   reloadDataWorkspace:(id:string | null,options:{silent:boolean})=>Promise<unknown>,
 *   validationBatchPanelController:TaskPanel & {focusRequestedItem:()=>void}, strategyCandidateLabController:TaskPanel,
 *   strategyHistoryMappingPanel:TaskPanel, dataHistoryMappingPanel:TaskPanel, renderStoredStateSummaries:()=>void,
 *   loadReportFields:()=>Promise<unknown>, loadTaskEvidence:()=>Promise<unknown>,
 *   loadAgentMessages:(id:undefined,options:{preserveOptimistic:boolean})=>Promise<unknown>,
 *   setActionStatus:(message:string,tone:string, detail:string)=>void, setCreateStatus:(message:string,tone:string)=>void,
 *   restoreResultScrollPositionAfterRender:(id:string | null)=>Promise<unknown>, maybeResumeAgentValidationBatch:()=>unknown
 * }} options */
export async function initializeApp({
  uiLanguageReady, brandingReady, taskSession, refreshTasks, renderAll, reloadDataWorkspace,
  validationBatchPanelController, strategyCandidateLabController, strategyHistoryMappingPanel, dataHistoryMappingPanel,
  renderStoredStateSummaries, loadReportFields, loadTaskEvidence, loadAgentMessages, setActionStatus, setCreateStatus,
  restoreResultScrollPositionAfterRender, maybeResumeAgentValidationBatch, finishAppBoot = finishWorkbenchBoot,
}) {
  const taskRequests = taskSession.requests;
  let ready = false;
  let startupView = null;
  let startupTaskId = null;
  try {
    await uiLanguageReady;
    await Promise.all([refreshTasks(), brandingReady]);
    renderAll();
    finishAppBoot();
    startupView = taskRequests.capture({ includeModel: false, operation: "agent" });
    startupTaskId = taskSession.taskId;
    await reloadDataWorkspace(startupTaskId, { silent: true });
    if (!taskRequests.current(startupView)) return;
    const panelLoads = Promise.allSettled([
      validationBatchPanelController.selectTask(taskSession.task),
      strategyCandidateLabController.selectTask(taskSession.task),
    ]);
    void strategyHistoryMappingPanel.selectTask(taskSession.task);
    void dataHistoryMappingPanel.selectTask(taskSession.task);
    renderStoredStateSummaries();
    await loadReportFields();
    if (!taskRequests.current(startupView)) return;
    await loadTaskEvidence();
    if (!taskRequests.current(startupView)) return;
    await loadAgentMessages(undefined, { preserveOptimistic: true });
    const panelResults = await panelLoads;
    if (!taskRequests.current(startupView)) return;
    const failedPanel = panelResults.find((result) => result.status === "rejected");
    if (failedPanel) throw failedPanel.reason;
    ready = taskRequests.current(startupView);
  } catch (error) {
    if (startupView && !taskRequests.current(startupView)) return;
    const failure = /** @type {{message?:string,status?:number} | null} */ (error);
    const detail = failure?.message || "";
    const needsLogin = failure?.status === 401;
    const message = needsLogin ? "请在设置中的机构身份页面登录，登录后读取已授权任务。" : "服务连接失败，请检查后端是否运行。";
    setActionStatus(message, needsLogin ? "info" : "error", needsLogin ? "" : detail);
    setCreateStatus(needsLogin ? message : detail || message, needsLogin ? "info" : "error");
  } finally {
    if (!startupView || taskRequests.current(startupView)) {
      renderAll();
      await restoreResultScrollPositionAfterRender(startupTaskId);
      if (!startupView || taskRequests.current(startupView)) validationBatchPanelController.focusRequestedItem();
    }
    finishAppBoot();
  }
  if (ready && taskRequests.current(startupView)) maybeResumeAgentValidationBatch();
}

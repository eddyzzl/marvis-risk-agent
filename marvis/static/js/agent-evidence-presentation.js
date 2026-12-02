function readOnlyHtml(html, document) {
  const template = document.createElement("template");
  template.innerHTML = String(html || "");
  template.content.querySelectorAll("script, iframe, object, embed").forEach(node => node.remove());
  template.content.querySelectorAll("*").forEach(node => {
    node.removeAttribute("id");
    for (const attr of [...node.attributes]) {
      if (/^on/i.test(attr.name)) node.removeAttribute(attr.name);
    }
    // A historical preview may show the result of a control, but cannot submit
    // a stale choice through the application's delegated handlers.
    if (node.matches("button, input, select, textarea")) {
      const text = document.createElement("span");
      text.className = "agent-frozen-control";
      text.textContent = node.matches("input, select, textarea") ? node.value : node.textContent;
      node.replaceWith(text);
    } else if (node.matches("a")) {
      node.removeAttribute("href");
      node.removeAttribute("download");
    }
  });
  template.content.querySelectorAll(".result-card-head, [data-scan-material-count]").forEach(node => node.remove());
  return template.innerHTML;
}

export function createFrozenEvidenceCard(snapshot, document = globalThis.document) {
  const card = document.createElement("details");
  card.className = "result-card agent-frozen-snapshot";
  card.dataset.agentFrozenSnapshot = "true";
  card.dataset.agentResult = "true";
  card.dataset.frozenStage = snapshot.stage || "";
  card.dataset.frozenTrigger = snapshot.triggerMessageId || "";
  const summary = document.createElement("summary");
  summary.className = "result-card-head";
  summary.textContent = snapshot.label || "历史结果";
  const content = document.createElement("div");
  content.className = String(snapshot.contentClassName || "");
  content.dataset.frozenSnapshotContent = "true";
  content.innerHTML = readOnlyHtml(snapshot.contentHtml, document);
  card.append(summary, content);
  card.open = Boolean(snapshot.expanded);
  card.addEventListener("toggle", () => {
    if (card.isConnected) snapshot.expanded = card.open;
  });
  return card;
}

/** @param {{document?: Document, isAgent?: boolean, snapshots?: {stage: string, triggerMessageId: string, contentId: string, contentHtml: string}[], messages?: readonly Record<string, any>[]}} options */
export function syncAgentEvidenceCards({ document = globalThis.document, isAgent, snapshots = [], messages = [] } = {}) {
  const pending = new Set();
  const latest = new Map();
  for (const snapshot of snapshots) latest.set(snapshot.stage, snapshot);
  for (const [stage, snapshot] of latest) {
    const trigger = messages.findIndex(message => String(message?.id || "") === snapshot.triggerMessageId);
    if (trigger < 0) continue;
    const content = document.getElementById(snapshot.contentId);
    const hasFreshOutput = messages.slice(trigger + 1).some(message => (
      message?.role === "assistant" && message.stage === stage
      && !message.metadata?.tool_call && !message.metadata?.optimistic
      && String(message.content || "").trim()
    ));
    if (content && content.innerHTML === snapshot.contentHtml && !hasFreshOutput) pending.add(stage);
  }
  for (const [stage, id] of [["scan", "scanSection"], ["reproducibility", "notebookSection"], ["metrics", "metricSection"]]) {
    const section = document.getElementById(id);
    if (!section) continue;
    const shell = isAgent && stage !== "metrics";
    section.classList.toggle("result-card", shell);
    section.classList.toggle("agent-evidence-card", shell);
    section.dataset.agentResult = "true";
    const waiting = isAgent && pending.has(stage);
    section.classList.toggle("agent-evidence-awaiting-refresh", waiting);
    // Trust and field confirmation remain the single live controls even when
    // the old evidence has moved to a collapsed historical card.
    const controls = stage === "scan" && ["notebookTrustPanel", "validationContractPanel"].some(id => {
      const node = document.getElementById(id);
      return node && !node.hidden && !node.classList.contains("hidden")
        && (id === "notebookTrustPanel" ? node.textContent.trim() : node.querySelector("form"));
    });
    section.classList.toggle("agent-evidence-awaiting-only", waiting && !controls);
    const heading = section.querySelector(":scope > h3");
    if (heading) heading.classList.toggle("result-card-head", shell);
    if (stage === "scan") {
      const count = section.dataset.materialCount;
      if (heading) heading.textContent = isAgent && count !== undefined ? `材料识别 · ${count} 个文件` : "材料识别";
    }
  }
}

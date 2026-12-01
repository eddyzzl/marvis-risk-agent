// Presentation-only grouping. The session retains every original audit record.
// Message objects are immutable, so expensive content/metadata comparisons are
// cached by receipt identity and never repeated by streaming animation ticks.
export function createAgentMessageDisplay() {
  const fingerprints = new WeakMap();
  let counts = new WeakMap();

  function fingerprint(message) {
    if (fingerprints.has(message)) return fingerprints.get(message);
    const value = JSON.stringify([message.stage || "", message.content, message.metadata || {}]);
    fingerprints.set(message, value);
    return value;
  }

  function plain(message, isExcluded) {
    if (message?.role !== "assistant" || !String(message.content || "").trim()) return false;
    const metadata = message.metadata || {};
    // Only ordinary chat prose is eligible. Stage output, gates, acknowledgments
    // and any typed control keep one carrier per source record.
    if (message.stage && message.stage !== "chat") return false;
    if (metadata.kind && metadata.kind !== "chat") return false;
    if (["streaming", "optimistic", "join_c1", "tool_call", "confirmation_snapshot",
      "awaiting_confirmation", "awaiting_next_stage", "ui_action", "execution_completed",
      "conversation_action", "reply_hint", "draft_values", "tables", "report_downloads", "reason_downloads",
      "post_loan_downloads", "report_download", "result_dataset", "model_delivery", "risk_analysis_report",
      "summary_download_url", "ingest_notices", "repair_report", "repair_undo",
      "feature_factory_result", "feature_factory_setup_required",
    ].some(key => Boolean(metadata[key]))) return false;
    return !isExcluded?.(message);
  }

  function project(messages = [], { isExcluded } = {}) {
    counts = new WeakMap();
    const displayed = [];
    let previousKey = null;
    for (const message of messages) {
      const key = plain(message, isExcluded) ? fingerprint(message) : null;
      const previous = displayed.at(-1);
      if (key !== null && key === previousKey) {
        counts.set(previous, (counts.get(previous) || 1) + 1);
      } else {
        displayed.push(message);
        counts.set(message, 1);
      }
      previousKey = key;
    }
    return displayed;
  }

  return { project, repeatCount: message => counts.get(message) || 1 };
}

// @ts-check
import { quickReplyBubbleText } from "./agent-quick-replies.js";
import { getUiLocale, t } from "./i18n.js";

/** @typedef {{id?: string, role?: string, content?: string, metadata?: {streaming?: boolean}}} AgentMessage */

const AGENT_TYPEWRITER_INTERVAL_MS = 12;
const AGENT_TYPEWRITER_CHARS_PER_TICK = 2;
// When the typewriter falls far behind a streamed message, drain the backlog
// across at most this many ticks so big late chunks still feel like a reveal
// instead of a dump, but finish in well under a second.
const AGENT_TYPEWRITER_CATCHUP_TICKS = 15;

/** @param {AgentMessage} message */
export function agentMessageIsStreaming(message) {
  const metadata = message?.metadata || {};
  return message?.role !== "user" && metadata.streaming === true;
}

/** @param {AgentMessage} message */
export function agentMessageIsThinking(message) {
  return agentMessageIsStreaming(message) && !String(message?.content || "").trim();
}

/**
 * Advances the visible text of streamed messages in the current conversation.
 * @param {{taskSession: {messages: AgentMessage[]}, onTick: () => void}} options
 */
export function createAgentTyping({ taskSession, onTick }) {
  /** @type {Map<string, {visible: string, target: string}>} */
  const agentTypingState = new Map();
  // messageId -> content as it appeared when the typewriter caught up and the
  // server stopped streaming. Lets a later streaming-resumed render seed
  // visible with the bytes the user already saw, instead of replaying from 0.
  /** @type {Map<string, string>} */
  const agentTypingCompleted = new Map();
  /** @type {number | null} */
  let agentTypingTimer = null;

  function resetAgentTypingState() {
    agentTypingState.clear();
    agentTypingCompleted.clear();
    if (agentTypingTimer !== null) {
      window.clearTimeout(agentTypingTimer);
      agentTypingTimer = null;
    }
  }

  /** @param {AgentMessage} message */
  function agentVisibleContent(message) {
    if (message?.role === "user" && getUiLocale() === "en") {
      // D-10: a quick-reply command shows its English chip label (display only).
      return quickReplyBubbleText(message, taskSession.messages, t);
    }
    const content = String(message?.content || "");
    const messageId = message?.id || "";
    if (!messageId) return content;
    let typing = agentTypingState.get(messageId);
    const streaming = agentMessageIsStreaming(message);
    if (!typing) {
      if (!streaming) return content;
      // A previously-completed id flipping back to streaming = server resumed
      // delta delivery. Seed visible with the bytes the user already saw so
      // the new tail appends, instead of visually clearing the message and
      // re-typing from byte 0. The startsWith guard below resets to empty if
      // the server actually rewrote the message instead of appending.
      const seedVisible = agentTypingCompleted.get(messageId) || "";
      typing = { visible: seedVisible, target: content };
      agentTypingState.set(messageId, typing);
    }
    if (!content.startsWith(typing.visible)) {
      typing.visible = "";
    }
    typing.target = content;
    if (typing.visible.length < typing.target.length) {
      scheduleAgentTyping();
      return typing.visible;
    }
    // Caught up. Only drop the state once the server has also signaled that
    // no further chunks are coming; remember the completion so a later resume
    // takes the seeded-visible path above instead of replaying from empty.
    if (!streaming) {
      agentTypingState.delete(messageId);
      agentTypingCompleted.set(messageId, content);
    }
    return content;
  }

  function scheduleAgentTyping() {
    if (agentTypingTimer !== null) return;
    agentTypingTimer = window.setTimeout(tickAgentTyping, AGENT_TYPEWRITER_INTERVAL_MS);
  }

  function tickAgentTyping() {
    agentTypingTimer = null;
    let changed = false;
    let pending = false;
    for (const typing of agentTypingState.values()) {
      if (typing.visible.length < typing.target.length) {
        const backlog = typing.target.length - typing.visible.length;
        const chunkSize = Math.max(
          AGENT_TYPEWRITER_CHARS_PER_TICK,
          Math.ceil(backlog / AGENT_TYPEWRITER_CATCHUP_TICKS),
        );
        const nextLength = typing.visible.length + chunkSize;
        typing.visible += typing.target.slice(typing.visible.length, nextLength);
        changed = true;
      }
      if (typing.visible.length < typing.target.length) {
        pending = true;
      }
    }
    if (changed) {
      onTick();
    }
    if (pending) scheduleAgentTyping();
  }

  return {
    resetAgentTypingState,
    agentVisibleContent,
    /** @param {string} messageId */
    isTyping: (messageId) => agentTypingState.has(messageId),
    signature: () => [...agentTypingState].map(([id, state]) => [id, state.visible.length]),
  };
}

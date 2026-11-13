// Messages are immutable session projections. Compare complete values when they
// arrive, then let animation/render ticks read small monotonic revision numbers.
// Exact serialized equality is intentional: a length/tail hash can miss edits.
export function createAgentMessageRevisions() {
  let serial = 0;
  let revision = 0;
  let previous = Object.freeze([]);
  let byId = new Map();
  const records = new WeakMap();

  function receive(values, copy) {
    const nextById = new Map();
    const next = values.map((value) => {
      const id = String(value?.id || "");
      const old = id ? byId.get(id) : null;
      if (old?.message === value) {
        nextById.set(id, old);
        return value;
      }
      const { content, ...presentation } = value;
      const contentKey = JSON.stringify(content);
      const presentationKey = JSON.stringify(presentation);
      if (old && old.contentKey === contentKey && old.presentationKey === presentationKey) {
        nextById.set(id, old);
        return old.message;
      }
      const message = copy(value);
      const record = Object.freeze({
        message, contentKey, presentationKey,
        content: old && old.contentKey === contentKey ? old.content : ++serial,
        presentation: old && old.presentationKey === presentationKey ? old.presentation : ++serial,
      });
      records.set(message, record);
      if (id) nextById.set(id, record);
      return message;
    });
    if (next.length !== previous.length || next.some((message, index) => message !== previous[index])) {
      revision += 1;
      previous = Object.freeze(next);
    }
    byId = nextById;
    return previous;
  }

  function clear() {
    if (previous.length) revision += 1;
    previous = Object.freeze([]);
    byId = new Map();
    return previous;
  }

  return Object.freeze({
    receive, clear,
    get revision() { return revision; },
    forMessage: message => records.get(message),
  });
}

// @ts-check
// One inert template owns both composers' settings. IDs remain stable for
// preference persistence, AUTO confirmation and the existing submit paths.

/** @param {Document} doc */
export function mountComposerControls(doc) {
  const template = doc.querySelector("#composerControlsTemplate");
  if (!(template instanceof HTMLTemplateElement)) throw new Error("Composer controls template missing");
  const ids = {
    home: ["homeAcceptanceModeSelect", "homeModelSelect", "homeEffortSelect", "homeConfigureAgentModelButton"],
    agent: ["agentAcceptanceModeSelect", "agentModelSelect", "agentEffortSelect", "configureAgentModelButton"],
  };
  for (const host of doc.querySelectorAll("[data-composer-controls]")) {
    const surface = host.getAttribute("data-composer-controls");
    if (surface !== "home" && surface !== "agent") throw new Error("Unknown composer surface");
    const names = ids[surface];
    const fragment = /** @type {DocumentFragment} */ (template.content.cloneNode(true));
    const selects = fragment.querySelectorAll("select");
    selects.forEach((select, index) => {
      select.id = names[index];
      if (surface === "home") select.dataset.mirrors = ids.agent[index];
    });
    const configure = fragment.querySelector("[data-composer-configure]");
    if (!configure) throw new Error("Composer configure control missing");
    configure.id = names[3];
    host.replaceChildren(fragment);
  }
}

/**
 * @param {HTMLSelectElement} select
 * @param {boolean} configured
 */
export function syncComposerModelControl(select, configured) {
  const chip = /** @type {HTMLElement | null} */ (select.closest(".agent-composer-model"));
  if (!chip) return;
  chip.dataset.modelConfigured = String(configured);
  select.hidden = !configured;
  const configure = chip.querySelector("[data-composer-configure]");
  if (configure instanceof HTMLElement) configure.hidden = configured;
}

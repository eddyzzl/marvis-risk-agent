import { createActionFeedback } from '../../marvis/static/js/action-feedback.js';
import { createWorkbenchStatusFixture } from './workbench-status-fixture.mjs';

/** DOM/layout boundaries around the actual status and feedback modules. */
export async function createActionFeedbackFixture(taskSession, { statusOptions = {} } = {}) {
  const writes = [], frames = [];
  const hero = { dataset: {} };
  const avatars = [{ dataset: { face: 'idle' } }, { dataset: { face: 'idle' } }];
  const detail = {
    attrs: {}, className: '', _html: '', _text: '',
    setAttribute(key, value) { this.attrs[key] = value; },
    get innerHTML() { return this._html; },
    set innerHTML(value) { this._html = value; this._text = ''; writes.push(value); },
    get textContent() { return this._text; },
    set textContent(value) { this._text = value; this._html = ''; writes.push(value); },
  };
  const elements = {
    actionStatus: { dataset: {}, textContent: '', className: '', closest: () => hero },
    taskStatusFace: { hidden: true, dataset: { face: 'idle' } },
    resultScrollContent: { querySelectorAll: () => avatars },
    actionErrorDetail: detail,
  };
  globalThis.requestAnimationFrame = callback => frames.push(callback);
  const status = await createWorkbenchStatusFixture(taskSession, statusOptions);
  const controller = createActionFeedback({
    $: id => elements[id] || null, taskSession, status,
    onLayout: () => {},
  });
  return { controller, status, elements, detail, avatars, hero, writes, frames,
    rendered: () => ({
      label: elements.actionStatus.textContent,
      tone: hero.dataset.tone,
      role: detail.attrs.role,
      detailHtml: detail.innerHTML,
    }),
  };
}

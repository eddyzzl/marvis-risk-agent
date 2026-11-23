import { makeDocument } from './dom-fixture.mjs';
import { createTaskListModel } from '../../marvis/static/js/task-list-model.js';
import { createTaskListController } from '../../marvis/static/js/task-list-controller.js';
import { defaultTaskType, taskTypeDefinitions } from '../../marvis/static/js/task-types.js';
import { createWorkbenchStatusFixture } from './workbench-status-fixture.mjs';

/** Recorded DOM/storage/navigation boundaries around the actual list modules. */
export async function createTaskListFixture(taskSession, {
  tasks = [], status = null, statusOptions = {},
} = {}) {
  const mini = makeDocument();
  const list = mini.createElement('div');
  const workspace = mini.createElement('main');
  const storage = new Map();
  const calls = [];
  const state = { tasks };
  const doc = {
    activeElement: null,
    createElement: mini.createElement,
    getElementById: id => id === 'taskList' ? list : id === 'validationWorkspace' ? workspace : null,
    querySelectorAll: selector => list.querySelectorAll(selector),
  };
  const html = Object.getOwnPropertyDescriptor(mini.El.prototype, 'innerHTML');
  Object.defineProperty(mini.El.prototype, 'innerHTML', {
    get: html.get,
    set(value) {
      this.sourceHtml = String(value);
      this.htmlWrites = (this.htmlWrites || 0) + 1;
      html.set.call(this, value);
    },
  });
  const matches = mini.El.prototype._match;
  mini.El.prototype._match = function(selector) {
    const compound = selector.match(/^(\.[\w-]+)\[([\w-]+)="([^"]*)"\]$/);
    return compound
      ? matches.call(this, compound[1]) && this.getAttribute(compound[2]) === compound[3]
      : matches.call(this, selector);
  };
  mini.El.prototype.focus = function() { doc.activeElement = this; };
  mini.El.prototype.scrollIntoView = function(options) { calls.push(['scroll', this, options]); };
  globalThis.document = doc;
  globalThis.localStorage = {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
  };
  const actualStatus = status || await createWorkbenchStatusFixture(taskSession, statusOptions);
  const model = createTaskListModel({
    taskSession, getTasks: () => state.tasks, status: actualStatus,
    taskTypeDefinition: type => taskTypeDefinitions[type] || taskTypeDefinitions[defaultTaskType],
  });
  const controller = createTaskListController({
    $: doc.getElementById, taskSession, getTasks: () => state.tasks, status: actualStatus, model,
    requestTaskSelection: task => calls.push(['select', task]),
    deleteTask: task => calls.push(['delete', task]),
    onRenderHome: () => calls.push(['home']),
  });
  return { controller, model, list, workspace, storage, calls, state, document: doc };
}

// @ts-check
/** @param {{
 *   $:(id:string)=>HTMLSelectElement | null,
 *   taskListModel:{getSortMode:()=>string,getGroupMode:()=>string,setSortMode:(mode:string)=>void,setGroupMode:(mode:string)=>void},
 *   themeController:{preference:string,applyTheme:(mode:string)=>void},
 *   petCompanion:{getPreference:()=>string,applyPetPreference:(id:string,options:{explicit:boolean})=>void},
 *   renderTaskList:()=>void, renderExecutionEnvironmentSummary:()=>void, renderLLMSettingsSummary:()=>void
 * }} options */
export function createSidebarDisplaySettings({
  $, taskListModel, themeController, petCompanion, renderTaskList, renderExecutionEnvironmentSummary, renderLLMSettingsSummary,
}) {
  function renderSettingsState() {
    const sort = $("settingsSortSelect");
    if (sort) sort.value = taskListModel.getSortMode();
    const group = $("settingsGroupSelect");
    if (group) group.value = taskListModel.getGroupMode();
    const theme = $("settingsThemeSelect");
    if (theme) theme.value = themeController.preference;
    const pet = $("settingsPetSelect");
    if (pet) pet.value = petCompanion.getPreference();
    renderExecutionEnvironmentSummary();
    renderLLMSettingsSummary();
  }

  /** @param {Event} event */
  function handleSettingsMenuChange(event) {
    const target = /** @type {HTMLSelectElement | null} */ (event.target);
    if (!target) return;
    if (target.id === "settingsSortSelect") {
      taskListModel.setSortMode(target.value);
      renderTaskList();
      renderSettingsState();
      return;
    }
    if (target.id === "settingsGroupSelect") {
      taskListModel.setGroupMode(target.value);
      renderTaskList();
      renderSettingsState();
      return;
    }
    if (target.id === "settingsThemeSelect") {
      themeController.applyTheme(target.value);
    }
    if (target.id === "settingsPetSelect") {
      petCompanion.applyPetPreference(target.value, { explicit: true });
    }
  }

  return { renderSettingsState, handleSettingsMenuChange };
}

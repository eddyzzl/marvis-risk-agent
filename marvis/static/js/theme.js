import { $ } from "./ui-utils.js";

const browserChromeThemeColors = {
  light: "#ffffff",
  dark: "#181818",
};
const themePreferenceKey = "marvis_theme";
const themePreferenceVersionKey = "marvis_theme_preference_version";

function restorePreference() {
  let stored;
  let migrated;
  try {
    stored = localStorage.getItem(themePreferenceKey);
    migrated = localStorage.getItem(themePreferenceVersionKey) === "1";
  } catch (_) {
    return "system";
  }
  let preference = ["light", "dark", "system"].includes(stored) ? stored : "system";
  if (!migrated) {
    // Older versions saved their light default even without a user choice.
    if (stored === "light") preference = "system";
    try {
      if (stored === "light") localStorage.removeItem(themePreferenceKey);
      localStorage.setItem(themePreferenceVersionKey, "1");
    } catch (_) {
      // The resolved preference still works when storage is unavailable.
    }
  }
  return preference;
}

function systemTheme() {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function syncBrowserChromeTheme(theme) {
  const resolvedTheme = theme === "dark" ? "dark" : "light";
  const isDark = resolvedTheme === "dark";
  const themeColor = $("appThemeColor") || document.querySelector('meta[name="theme-color"]');
  if (themeColor) themeColor.setAttribute("content", browserChromeThemeColors[resolvedTheme]);
  $("brandFavicon")?.setAttribute("media", isDark ? "not all" : "all");
  $("brandFaviconDark")?.setAttribute("media", isDark ? "all" : "not all");
  $("brandAppleTouchIcon")?.setAttribute("media", isDark ? "not all" : "all");
  $("brandAppleTouchIconDark")?.setAttribute("media", isDark ? "all" : "not all");
}

export function createThemeController({ onChange } = {}) {
  let preference = "system";
  let current = systemTheme();

  const notify = () => {
    if (typeof onChange === "function") {
      onChange({ preference, current });
    }
  };

  const renderTheme = (theme) => {
    preference = ["light", "dark", "system"].includes(theme) ? theme : "system";
    current = preference === "system" ? systemTheme() : preference;
    document.documentElement.dataset.theme = current;
    document.documentElement.style.colorScheme = current;
    document.documentElement.style.backgroundColor = browserChromeThemeColors[current];
    document.body.dataset.theme = current;
    syncBrowserChromeTheme(current);
    $("themeModeLabel").textContent = "设置";
    notify();
  };

  // This public action is called only by the appearance selector. Restoring
  // and following the OS render directly, without saving a default choice.
  const applyTheme = (theme) => {
    renderTheme(theme);
    try {
      localStorage.setItem(themePreferenceVersionKey, "1");
      localStorage.setItem(themePreferenceKey, preference);
    } catch (_) {
      // Local storage can be unavailable in restricted notebook browsers.
    }
  };

  const restoreTheme = () => {
    renderTheme(restorePreference());
  };

  const watchSystemTheme = () => {
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!media?.addEventListener) return;
    media.addEventListener("change", () => {
      if (preference === "system") renderTheme("system");
    });
  };

  return {
    applyTheme,
    restoreTheme,
    watchSystemTheme,
    get current() {
      return current;
    },
    get preference() {
      return preference;
    },
  };
}

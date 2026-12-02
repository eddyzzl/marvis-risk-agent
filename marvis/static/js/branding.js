// @ts-check
import { defaultBranding } from "./state.js";
import { $ } from "./ui-utils.js";

const defaultDarkFaviconUrl = "static/brand/marvis-favicon-dark.png?v=20260627-browser-chrome";
const defaultAppleTouchIconUrl = "static/brand/marvis-apple-touch-icon.png?v=20260627-browser-chrome";
const defaultDarkAppleTouchIconUrl = "static/brand/marvis-apple-touch-icon-dark.png?v=20260627-browser-chrome";

/** @param {Record<string,unknown>} payload */
export function normalizeBranding(payload = {}) {
  const branding = { ...defaultBranding };
  if (typeof payload.platformName === "string" && payload.platformName.trim()) {
    branding.platformName = payload.platformName.trim();
  }
  if (typeof payload.browserTitle === "string" && payload.browserTitle.trim()) {
    branding.browserTitle = payload.browserTitle.trim();
  }
  if (typeof payload.primaryColor === "string" && /^#[0-9a-fA-F]{6}$/.test(payload.primaryColor.trim())) {
    branding.primaryColor = payload.primaryColor.trim().toLowerCase();
  }
  if (typeof payload.logoUrl === "string" && isSafeAssetUrl(payload.logoUrl)) {
    branding.logoUrl = payload.logoUrl.trim();
  }
  if (typeof payload.workspaceLogoUrl === "string" && isSafeAssetUrl(payload.workspaceLogoUrl)) {
    branding.workspaceLogoUrl = payload.workspaceLogoUrl.trim();
  }
  if (typeof payload.faviconUrl === "string" && isSafeAssetUrl(payload.faviconUrl)) {
    branding.faviconUrl = payload.faviconUrl.trim();
  }
  branding.validatorAliases = normalizeValidatorAliases(payload.validatorAliases);
  return branding;
}

/** @param {unknown} value */
export function normalizeValidatorAliases(value) {
  /** @type {Record<string,string>} */
  const aliases = {};
  if (value && typeof value === "object" && !Array.isArray(value)) {
    for (const [name, alias] of Object.entries(value)) {
      if (typeof name === "string" && typeof alias === "string" && name.trim() && alias.trim()) {
        aliases[name.trim()] = alias.trim();
      }
    }
  }
  return aliases;
}

/** @param {string} url */
export function isSafeAssetUrl(url) {
  // Branding asset URLs are assigned to img.src / link.href. Allow explicit
  // http(s) and same-origin paths (absolute "/branding/assets/..." or relative
  // "static/brand/...", the default format) but reject protocol-relative URLs and
  // any other scheme (javascript:/data:/vbscript:/...). Unsafe values fall back to
  // the safe defaults.
  const value = String(url || "").trim();
  if (!value) return false;
  if (value.startsWith("//")) return false; // protocol-relative → external origin
  if (/^https?:\/\//i.test(value)) return true; // explicit http(s)
  if (/^[a-z][a-z0-9+.-]*:/i.test(value)) return false; // any other URL scheme
  return true; // same-origin absolute or relative asset path
}

/** @param {string} color */
export function brandHoverColor(color) {
  if (color === "#000000") return "#1f1f1f";
  if (color === "#1f1f1f") return "#303034";
  if (color === "#2b2b2d") return "#343438";
  if (color === "#303034") return "#3b3b42";
  if (color === "#343438") return "#3f3f46";
  const parts = [1, 3, 5].map((index) => parseInt(color.slice(index, index + 2), 16));
  return `#${parts.map((value) => Math.max(0, Math.round(value * 0.86)).toString(16).padStart(2, "0")).join("")}`;
}

/** @param {string} url */
export function imageMimeType(url) {
  const path = url.split("?")[0].toLowerCase();
  if (path.endsWith(".svg")) return "image/svg+xml";
  if (path.endsWith(".ico")) return "image/x-icon";
  if (path.endsWith(".webp")) return "image/webp";
  return "image/png";
}

/** @param {typeof defaultBranding} branding */
export function applyBranding(branding) {
  document.title = branding.browserTitle;
  const node = $("platformName");
  if (node) {
    // Mockup sidebar: "MARVIS" on top and the descriptor small underneath when
    // the configured name reads "MARVIS-全能风控智能体"; other names stay one line.
    // Only the first separator splits; the rest of the name stays as written.
    const match = /^(.+?)\s*[-—–·]\s*(.+)$/.exec(branding.platformName);
    const mark = match ? match[1].trim() : "";
    const descriptor = match ? match[2].trim() : "";
    node.textContent = "";
    if (descriptor && mark) {
      const markNode = document.createElement("b");
      markNode.textContent = mark;
      const small = document.createElement("small");
      small.textContent = descriptor;
      node.append(markNode, small);
    } else {
      node.textContent = branding.platformName;
    }
  }
  const logo = /** @type {HTMLImageElement | null} */ ($("brandLogo"));
  if (logo) {
    logo.src = branding.logoUrl;
    logo.alt = `${branding.platformName} logo`;
  }
  const workspaceLogo = /** @type {HTMLImageElement | null} */ ($("workspaceBrandLogo"));
  if (workspaceLogo) {
    workspaceLogo.src = branding.workspaceLogoUrl || branding.logoUrl;
    workspaceLogo.alt = `${branding.platformName} logo`;
  }
  const favicon = /** @type {HTMLLinkElement | null} */ ($("brandFavicon") || document.querySelector('link[rel="icon"]'));
  if (favicon) {
    favicon.href = branding.faviconUrl;
    favicon.type = imageMimeType(branding.faviconUrl);
  }
  const usesDefaultFavicon = branding.faviconUrl === defaultBranding.faviconUrl;
  const darkFavicon = /** @type {HTMLLinkElement | null} */ ($("brandFaviconDark"));
  if (darkFavicon) {
    darkFavicon.href = usesDefaultFavicon ? defaultDarkFaviconUrl : branding.faviconUrl;
    darkFavicon.type = usesDefaultFavicon ? "image/png" : imageMimeType(branding.faviconUrl);
  }
  const appleTouchIcon = /** @type {HTMLLinkElement | null} */ ($("brandAppleTouchIcon"));
  if (appleTouchIcon) {
    appleTouchIcon.href = usesDefaultFavicon ? defaultAppleTouchIconUrl : branding.faviconUrl;
  }
  const darkAppleTouchIcon = /** @type {HTMLLinkElement | null} */ ($("brandAppleTouchIconDark"));
  if (darkAppleTouchIcon) {
    darkAppleTouchIcon.href = usesDefaultFavicon ? defaultDarkAppleTouchIconUrl : branding.faviconUrl;
  }
  document.documentElement.style.setProperty("--brand-primary", branding.primaryColor);
  document.documentElement.style.setProperty("--brand-primary-hover", brandHoverColor(branding.primaryColor));
}

/** @param {typeof import("./api.js").api} api */
export function createWorkbenchBranding(api) {
  /** @type {Record<string,string>} */
  let validatorAliases = {};

  async function loadBranding() {
    try {
      const branding = normalizeBranding(await api("api/branding"));
      validatorAliases = branding.validatorAliases || {};
      applyBranding(branding);
    } catch {
      applyBranding(defaultBranding);
    }
  }

  return { loadBranding, getValidatorAliases: () => validatorAliases };
}

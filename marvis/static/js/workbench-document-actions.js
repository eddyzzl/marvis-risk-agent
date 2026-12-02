// @ts-check
/** @param {{root: Document, submitTask:()=>unknown, setActionStatus:(message:string,tone:string)=>void}} options */
export function bindWorkbenchDocumentActions({ root, submitTask, setActionStatus }) {
  /** @param {string | null} text */
  async function copyText(text) {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setActionStatus("路径已复制。", "success");
    } catch (_) {
      setActionStatus("浏览器不允许自动复制，请手动选择路径。", "error");
    }
  }

  root.addEventListener(
    "wheel",
    (event) => {
      const target = /** @type {Element | null} */ (event.target);
      const list = target?.closest?.(".task-hero-top .validation-batch-switcher-list");
      if (!list || list.scrollWidth <= list.clientWidth) return;
      if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
      const previousLeft = list.scrollLeft;
      list.scrollLeft += event.deltaY;
      // At either end the wheel goes back to scrolling the page.
      if (list.scrollLeft !== previousLeft) event.preventDefault();
    },
    { passive: false },
  );

  root.addEventListener("keydown", (event) => {
    const target = /** @type {Element | null} */ (event.target);
    if (
      event.key === "Enter" &&
      target?.closest?.("#taskDialog") &&
      target.tagName !== "TEXTAREA" &&
      !event.isComposing
    ) {
      event.preventDefault();
      submitTask();
    }
  });

  root.addEventListener("click", (event) => {
    const target = /** @type {Element | null} */ (event.target);
    const copyButton = target?.closest?.("[data-copy]");
    if (copyButton) {
      event.preventDefault();
      void copyText(copyButton.getAttribute("data-copy"));
    }
  });
}

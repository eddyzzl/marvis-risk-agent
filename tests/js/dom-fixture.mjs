
// Minimal DOM good enough for the task-list + plan-rail keyed reconcilers.
export function makeDocument() {
  class ClassList {
    constructor(el) { this._el = el; }
    _list() { return (this._el._className || "").split(/\s+/).filter(Boolean); }
    _set(list) { this._el._className = list.join(" "); }
    contains(c) { return this._list().includes(c); }
    add(c) { const l = this._list(); if (!l.includes(c)) { l.push(c); this._set(l); } }
    remove(c) { this._set(this._list().filter((x) => x !== c)); }
    toggle(c, force) {
      const has = this.contains(c);
      const want = force === undefined ? !has : force;
      if (want) this.add(c); else this.remove(c);
      return want;
    }
  }

  class El {
    constructor(tag) {
      this.tagName = String(tag || "div").toUpperCase();
      this._className = "";
      this.dataset = {};
      this.attributes = {};
      this.childNodes = [];
      this.parentNode = null;
      this.classList = new ClassList(this);
      this.onclick = null;
      this._textContent = "";
    }
    get className() { return this._className; }
    set className(v) { this._className = String(v == null ? "" : v); }
    get children() { return this.childNodes.filter((n) => n instanceof El); }
    get firstChild() { return this.childNodes[0] || null; }
    get firstElementChild() { return this.children[0] || null; }
    get nextSibling() {
      if (!this.parentNode) return null;
      const sibs = this.parentNode.childNodes;
      const i = sibs.indexOf(this);
      return i >= 0 ? sibs[i + 1] || null : null;
    }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    getAttribute(name) { return name in this.attributes ? this.attributes[name] : null; }
    appendChild(node) {
      if (node.parentNode) node.parentNode.removeChild(node);
      node.parentNode = this;
      this.childNodes.push(node);
      return node;
    }
    insertBefore(node, ref) {
      if (node.parentNode) node.parentNode.removeChild(node);
      node.parentNode = this;
      if (ref == null) { this.childNodes.push(node); return node; }
      const i = this.childNodes.indexOf(ref);
      if (i < 0) this.childNodes.push(node);
      else this.childNodes.splice(i, 0, node);
      return node;
    }
    removeChild(node) {
      const i = this.childNodes.indexOf(node);
      if (i >= 0) this.childNodes.splice(i, 1);
      node.parentNode = null;
      return node;
    }
    remove() { if (this.parentNode) this.parentNode.removeChild(this); }
    addEventListener() {}
    removeEventListener() {}
    contains() { return false; }
    getBoundingClientRect() { return { width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0 }; }
    focus() {}
    scrollIntoView() {}
    get textContent() { return this._textContent || this.children.map((c) => c.textContent).join(""); }
    set textContent(v) { this._textContent = String(v == null ? "" : v); this.childNodes = []; }
    set innerHTML(html) { this._textContent = ""; this.childNodes = parseHtml(String(html), this); }
    get innerHTML() { return serialize(this); }
    _match(sel) {
      sel = sel.trim();
      if (sel.startsWith(".")) return this.classList.contains(sel.slice(1));
      return this.tagName === sel.toUpperCase();
    }
    _descendants() {
      const out = [];
      for (const c of this.children) { out.push(c); out.push(...c._descendants()); }
      return out;
    }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
    querySelectorAll(sel) {
      sel = sel.trim();
      if (sel.startsWith(":scope >")) {
        const rest = sel.slice(":scope >".length).trim();
        return this.children.filter((c) => c._match(rest));
      }
      return this._descendants().filter((c) => c._match(sel));
    }
  }

  function parseHtml(html, ownerParent) {
    const nodes = [];
    let i = 0;
    const stack = [];
    let current = null;
    const push = (node) => {
      node.parentNode = current || ownerParent;
      if (current) current.childNodes.push(node);
      else nodes.push(node);
    };
    const voidTags = new Set(["br", "img", "input", "hr", "path", "circle", "rect"]);
    while (i < html.length) {
      if (html[i] === "<") {
        const close = html[i + 1] === "/";
        const end = html.indexOf(">", i);
        if (end < 0) break;
        const selfClose = html[end - 1] === "/";
        const tagContent = html.slice(i + (close ? 2 : 1), end).replace(/\/$/, "").trim();
        i = end + 1;
        if (close) { current = stack.pop() || null; continue; }
        const spaceIdx = tagContent.search(/\s/);
        const tag = (spaceIdx < 0 ? tagContent : tagContent.slice(0, spaceIdx)).toLowerCase();
        const el = new El(tag);
        const attrStr = spaceIdx < 0 ? "" : tagContent.slice(spaceIdx);
        const attrRe = /([a-zA-Z0-9_-]+)(?:="([^"]*)")?/g;
        let m;
        while ((m = attrRe.exec(attrStr))) {
          const name = m[1];
          const val = m[2] == null ? "" : m[2];
          if (name === "class") el.className = val;
          else if (name.startsWith("data-")) {
            const key = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
            el.dataset[key] = val;
          } else el.setAttribute(name, val);
        }
        push(el);
        if (!voidTags.has(tag) && !selfClose) { stack.push(current); current = el; }
      } else {
        const next = html.indexOf("<", i);
        const text = html.slice(i, next < 0 ? html.length : next);
        i = next < 0 ? html.length : next;
        if (text && current) current._textContent += text;
      }
    }
    return nodes;
  }

  function serialize(el) {
    let out = el._textContent || "";
    for (const n of el.childNodes) {
      if (!(n instanceof El)) continue;
      const cls = n._className ? ` class="${n._className}"` : "";
      out += `<${n.tagName.toLowerCase()}${cls}>${serialize(n)}</${n.tagName.toLowerCase()}>`;
    }
    return out;
  }

  return { createElement: (t) => new El(t), El };
}


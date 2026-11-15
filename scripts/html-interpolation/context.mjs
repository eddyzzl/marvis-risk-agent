// A deliberately small HTML lexical recognizer. Unsupported/ambiguous syntax
// never grants an encoding capability. This is not an HTML sanitizer.
const RAW = new Set(["script", "style", "xmp", "iframe", "noembed", "noframes", "plaintext"]);
const RCDATA = new Set(["textarea", "title"]);
const URL = new Set(["href", "src", "action", "formaction", "poster", "background", "cite", "data", "xlink:href", "srcset", "imagesrcset", "ping", "manifest", "profile", "codebase", "archive", "longdesc", "usemap"]);

export class HtmlContext {
  constructor() {
    this.state = "text";
    this.tag = "";
    this.attr = "";
    this.closing = false;
    this.raw = "";
    this.buffer = "";
    this.ambiguous = false;
  }

  context() {
    if (this.ambiguous) return "ambiguous";
    if (this.raw) return `${RCDATA.has(this.raw) ? "rcdata" : "raw"}:${this.raw}`;
    if (this.state === "text") return "text";
    if (this.state === "comment") return "comment";
    if (this.state === "dq" || this.state === "sq") {
      const category = this.attr.startsWith("on") ? "event" : this.attr === "style" ? "style"
        : this.attr === "srcdoc" ? "srcdoc" : URL.has(this.attr) ? "url" : "plain";
      return `attr:${category}:${this.state}:${this.attr}`;
    }
    return "structure";
  }

  hole(staticText = null) {
    if (staticText !== null) this.feed(staticText);
    else if (!["text", "dq", "sq"].includes(this.state) || this.raw) this.ambiguous = true;
    // Encoded text and complete SafeHtml fragments preserve the lexical state.
  }

  feed(value) {
    const input = this.buffer + value;
    this.buffer = "";
    for (let i = 0; i < input.length; i++) {
      const ch = input[i];
      if (this.raw) {
        if (this.raw === "plaintext") continue;
        if (ch !== "<") continue;
        const suffix = input.slice(i).toLowerCase();
        const close = `</${this.raw}`;
        if (close.startsWith(suffix)) { this.buffer = input.slice(i); break; }
        if (suffix.startsWith(close) && /[\s/>]/u.test(suffix[close.length] || "")) {
          this.raw = "";
          this.state = "open";
        }
        continue;
      }
      if (this.state === "comment") {
        if (input.startsWith("-->", i)) { this.state = "text"; i += 2; }
        else if (input.length - i < 3 && "-->".startsWith(input.slice(i))) { this.buffer = input.slice(i); break; }
        continue;
      }
      if (this.state === "declaration") {
        // CDATA/DOCTYPE/bogus comments have tokenizer-specific edge cases.
        // No dynamic capture inside them is accepted.
        if (ch === ">") this.state = "text";
        continue;
      }
      if (this.state === "text") {
        if (ch === "<") this.state = "open";
        continue;
      }
      if (this.state === "open") {
        if (ch === "!" && input.startsWith("!--", i)) { this.state = "comment"; i += 2; }
        else if (ch === "!" || ch === "?") this.state = "declaration";
        else if (ch === "/") { this.closing = true; this.tag = ""; this.state = "tag"; }
        else if (/[a-z]/iu.test(ch)) { this.closing = false; this.tag = ch.toLowerCase(); this.state = "tag"; }
        else { this.ambiguous = true; this.state = "text"; }
        continue;
      }
      if (this.state === "tag") {
        if (/[a-z0-9:_-]/iu.test(ch)) this.tag += ch.toLowerCase();
        else if (/\s/u.test(ch)) this.state = "before-attr";
        else if (ch === ">") this.endTag();
        else if (ch === "/") this.state = "before-attr";
        else this.ambiguous = true;
        continue;
      }
      if (this.state === "before-attr") {
        if (/\s/u.test(ch) || ch === "/") continue;
        if (ch === ">") { this.endTag(); continue; }
        this.attr = ch.toLowerCase(); this.state = "attr-name";
        if (/[<'"=]/u.test(ch)) this.ambiguous = true;
        continue;
      }
      if (this.state === "attr-name") {
        if (/\s/u.test(ch)) this.state = "after-attr";
        else if (ch === "=") this.state = "before-value";
        else if (ch === ">") this.endTag();
        else { this.attr += ch.toLowerCase(); if (/[<'"/]/u.test(ch)) this.ambiguous = true; }
        continue;
      }
      if (this.state === "after-attr") {
        if (/\s/u.test(ch)) continue;
        if (ch === "=") this.state = "before-value";
        else if (ch === ">") this.endTag();
        else if (ch === "/") this.state = "before-attr";
        else { this.attr = ch.toLowerCase(); this.state = "attr-name"; }
        continue;
      }
      if (this.state === "before-value") {
        if (/\s/u.test(ch)) continue;
        if (ch === '"') this.state = "dq";
        else if (ch === "'") this.state = "sq";
        else if (ch === ">") this.endTag();
        else this.state = "unquoted";
        continue;
      }
      if (this.state === "dq" || this.state === "sq") {
        if (ch === (this.state === "dq" ? '"' : "'")) this.state = "before-attr";
        continue;
      }
      if (this.state === "unquoted") {
        if (/\s/u.test(ch)) this.state = "before-attr";
        else if (ch === ">") this.endTag();
        else if (/[<'"`=]/u.test(ch)) this.ambiguous = true;
      }
    }
  }

  endTag() {
    if (!this.closing && (RAW.has(this.tag) || RCDATA.has(this.tag))) this.raw = this.tag;
    // Foreign-content and parser-insertion contexts require exact review.
    if (["svg", "math", "template"].includes(this.tag)) this.ambiguous = true;
    this.state = "text";
  }
}

export function analyzeTemplate(node, inherited = "text", staticValue = () => null) {
  if (inherited !== "text") return { contexts: node.expressions.map(() => inherited), complete: true };
  const parser = new HtmlContext();
  const contexts = node.expressions.map((expression, index) => {
    parser.feed(node.quasis[index].value.cooked ?? node.quasis[index].value.raw);
    const context = parser.context();
    parser.hole(staticValue(expression));
    return context;
  });
  parser.feed(node.quasis.at(-1).value.cooked ?? node.quasis.at(-1).value.raw);
  return { contexts, complete: parser.context() === "text" && !parser.buffer };
}

export function templateContexts(node, inherited = "text", staticValue = () => null) {
  return analyzeTemplate(node, inherited, staticValue).contexts;
}

export function isMarkupTemplate(node) {
  return node.quasis.some(part => /<[!/?a-z]|<$/iu.test(part.value.cooked ?? part.value.raw));
}

// Parse JavaScript copy without executing frontend modules or guessing where
// regexes, comments and nested template expressions end.
import fs from "node:fs";
import * as espree from "espree";

const CJK = /[㐀-䶿一-鿿豈-﫿]/u;
const MATCH_ARGUMENTS = new Set(["split", "includes", "startsWith", "endsWith", "match", "matchAll", "search"]);
const MARKUP_NAME = /(?:Html|HTML|Markup|markup|Svg|svg|Icon|Badge|Button)$|^render[A-Z]/u;
const TEXT_ESCAPERS = new Set(["escapeHtml", "esc", "escapeAttr"]);
const HTML_TAG = /<\/?[a-z][a-z0-9-]*(?:\s|\/?>)/iu;

function children(node) {
  return Object.entries(node).flatMap(([key, value]) => {
    if (["loc", "range", "comments", "tokens"].includes(key)) return [];
    if (Array.isArray(value)) return value.filter((entry) => entry?.type);
    return value?.type ? [value] : [];
  });
}

function calleeName(node) {
  if (node?.type === "Identifier") return node.name;
  if (node?.type === "MemberExpression") return node.property?.name || node.property?.value || "";
  return "";
}

function markupExpression(node) {
  if (!node) return false;
  // Escapers return a text capture even when their names end in Html.
  if (node.type === "CallExpression" && TEXT_ESCAPERS.has(calleeName(node.callee))) return false;
  if (node.type === "Literal" && typeof node.value === "string") return HTML_TAG.test(node.value);
  if (node.type === "TemplateLiteral" && node.quasis.some((item) => HTML_TAG.test(item.value.cooked || ""))) return true;
  if (node.type === "Identifier" && MARKUP_NAME.test(node.name)) return true;
  if (node.type === "CallExpression" && MARKUP_NAME.test(calleeName(node.callee))) return true;
  return children(node).some(markupExpression);
}

function translateCapture(node, source) {
  const text = source.slice(node.range[0], node.range[1]);
  return /(?:label|Label|status|Status|state|State|kind|Kind|stage|Stage|phase|Phase|verdict|Verdict)/u.test(text)
    || CJK.test(text);
}

function excludedReason(node, ancestors, classified) {
  const parent = ancestors.at(-1);
  if (parent?.type === "Property" && parent.key === node && !parent.computed) return "object-key";
  for (const ancestor of [...ancestors, node]) {
    if (classified.has(ancestor)) return classified.get(ancestor);
  }
  for (let index = ancestors.length - 1; index >= 0; index--) {
    const ancestor = ancestors[index];
    const child = index === ancestors.length - 1 ? node : ancestors[index + 1];
    if (ancestor.type === "BinaryExpression" && ["===", "!==", "==", "!="].includes(ancestor.operator)) return "value-comparison";
    if (ancestor.type === "SwitchCase" && ancestor.test === child) return "switch-discriminator";
    if (["CallExpression", "NewExpression"].includes(ancestor.type)) {
      const name = calleeName(ancestor.callee);
      if (name === "RegExp") return "regex-source";
      if (ancestor.arguments[0] === child && (MATCH_ARGUMENTS.has(name) || name === "replace" || name === "replaceAll")) return "matching-input";
      if (["querySelector", "querySelectorAll", "closest", "matches", "getElementById"].includes(name)) return "dom-selector";
    }
    // A literal nested inside a callback is not an argument to the outer call.
    if (/Function/u.test(ancestor.type)) break;
  }
  return null;
}

function frozenObject(node) {
  if (node?.type === "ObjectExpression") return node;
  if (node?.type === "CallExpression" && node.callee.type === "MemberExpression"
    && node.callee.object.name === "Object" && node.callee.property.name === "freeze") {
    return node.arguments[0]?.type === "ObjectExpression" ? node.arguments[0] : null;
  }
  return null;
}

function objectProperties(node) {
  return new Map(node.properties.map((property) => [property.key?.name ?? property.key?.value, property.value]));
}

function tokenContract(array) {
  if (array?.type !== "ArrayExpression") return null;
  const structure = [];
  for (const item of array.elements) {
    if (item?.type === "Literal" && typeof item.value === "string") continue;
    if (item?.type !== "ObjectExpression") return null;
    const values = objectProperties(item);
    if (values.has("file")) {
      structure.push({ file: values.get("file")?.value, multiple: values.get("multiple")?.value === true,
        role: values.get("role")?.value ?? values.get("label")?.value ?? null });
    } else if (values.has("slot")) {
      structure.push({ slot: true, key: values.get("key")?.value ?? null });
    } else return null;
  }
  return structure;
}

function parseSource({ path, source }) {
  const tree = espree.parse(source, { ecmaVersion: "latest", sourceType: "module", loc: true, range: true });
  const entries = [];
  const classified = new Map();
  const declarations = new Map();
  const allNodes = [];
  const localeAlternatives = [];
  const issues = [];
  function index(node, ancestors = []) {
    allNodes.push({ node, ancestors });
    if (node.type === "VariableDeclarator" && node.id.type === "Identifier") {
      const bindings = declarations.get(node.id.name) || [];
      bindings.push(node);
      declarations.set(node.id.name, bindings);
    }
    for (const child of children(node)) index(child, [...ancestors, node]);
  }
  index(tree);
  // Full-sentence token arrays intentionally have a separate English order.
  // Recognize an actual `locale === "en" ? NAME_EN : NAME` selection and
  // require the same workflow keys and file/slot contract on both sides.
  for (const { node } of allNodes) {
    if (node.type !== "ConditionalExpression" || node.test.type !== "BinaryExpression"
      || !["===", "=="].includes(node.test.operator)) continue;
    const testValues = [node.test.left, node.test.right];
    if (!testValues.some((value) => value.type === "Literal" && value.value === "en")) continue;
    const englishName = node.consequent?.name;
    const sourceName = node.alternate?.name;
    if (!sourceName || englishName !== `${sourceName}_EN`
      || declarations.get(sourceName)?.length !== 1 || declarations.get(englishName)?.length !== 1) continue;
    const original = frozenObject(declarations.get(sourceName)[0].init);
    const english = frozenObject(declarations.get(englishName)[0].init);
    if (!original || !english) continue;
    const left = objectProperties(original);
    const right = objectProperties(english);
    const failures = [];
    if (JSON.stringify([...left.keys()].sort()) !== JSON.stringify([...right.keys()].sort())) failures.push("workflow keys differ");
    for (const [key, value] of left) {
      const translated = right.get(key);
      const contract = tokenContract(value);
      if (!contract || JSON.stringify(contract) !== JSON.stringify(tokenContract(translated))) failures.push(`${key}: file/slot contract differs`);
      if (translated?.type !== "ArrayExpression"
        || !translated.elements.some((part) => part?.type === "Literal" && /[A-Za-z]/u.test(part.value))
        || allNodes.some(({ node: part, ancestors }) => part.type === "Literal"
          && typeof part.value === "string" && CJK.test(part.value)
          // `role` is the source-language attachment binding, checked above.
          && !(ancestors.at(-1)?.type === "Property"
            && (ancestors.at(-1).key?.name || ancestors.at(-1).key?.value) === "role")
          && ancestors.includes(translated))) failures.push(`${key}: English prose is missing`);
    }
    if (failures.length) {
      issues.push({ path, line: node.loc.start.line, reason: "locale-alternative-incomplete", binding: sourceName, details: failures });
    } else {
      classified.set(original, "explicit-locale-alternative");
      localeAlternatives.push({ path, line: node.loc.start.line, source: sourceName, english: englishName, keys: [...left.keys()] });
    }
  }
  // A named regex fragment is still input syntax, even when declared before
  // the RegExp constructor. Mark exact unique initializer nodes, not a file.
  const regexRoots = allNodes.filter(({ node }) => ["CallExpression", "NewExpression"].includes(node.type)
    && calleeName(node.callee) === "RegExp").flatMap(({ node }) => node.arguments);
  function usedOnlyInRegex(name) {
    const references = allNodes.filter(({ node, ancestors }) => node.type === "Identifier" && node.name === name
      && !(ancestors.at(-1)?.type === "VariableDeclarator" && ancestors.at(-1).id === node)
      && !(ancestors.at(-1)?.type === "Property" && ancestors.at(-1).key === node && !ancestors.at(-1).computed)
      && !(ancestors.at(-1)?.type === "MemberExpression" && ancestors.at(-1).property === node && !ancestors.at(-1).computed));
    return references.length > 0 && references.every(({ node, ancestors }) => regexRoots.includes(node)
      || ancestors.some(ancestor => regexRoots.includes(ancestor)));
  }
  function regexDependencies(node, visited = new Set()) {
    if (!node || visited.has(node)) return;
    visited.add(node);
    classified.set(node, "regex-source");
    if (node.type === "Identifier" && declarations.get(node.name)?.length === 1 && usedOnlyInRegex(node.name)) {
      regexDependencies(declarations.get(node.name)[0].init, visited);
    }
    for (const child of children(node)) regexDependencies(child, visited);
  }
  for (const { node } of allNodes) {
    if (["CallExpression", "NewExpression"].includes(node.type) && calleeName(node.callee) === "RegExp") {
      for (const argument of node.arguments) regexDependencies(argument);
    }
  }
  // These exported values and affix arrays define matching/input semantics;
  // they are not UI label declarations. Keep the exclusion on the exact AST
  // initializer so adjacent presentation copy is still checked.
  for (const { node, ancestors } of allNodes) {
    if (node.type !== "VariableDeclarator" || node.id.type !== "Identifier") continue;
    const owner = ancestors.findLast((ancestor) => ancestor.type === "FunctionDeclaration")?.id?.name;
    if (path === "js/raw-columns.js" && node.id.name === "RAW_COLUMN_HEADERS") {
      classified.set(node.init, "raw-column-matching-vocabulary");
    }
    if ((owner === "stripAgentAdvanceIntentAffixes" && ["prefixes", "suffixes"].includes(node.id.name))
      || (owner === "agentMessageIsAdvanceIntent" && node.id.name === "phrases")) {
      classified.set(node.init, "input-intent-vocabulary");
    }
    if (owner === "memoryCitationContent" && node.id.name === "appendix") {
      classified.set(node.init, "legacy-agent-appendix-matcher");
    }
  }
  function walk(node, ancestors = []) {
    if (node.type === "Literal" && typeof node.value === "string" && CJK.test(node.value)) {
      entries.push({ path, line: node.loc.start.line, column: node.loc.start.column + 1,
        kind: "string", value: node.value, excluded: excludedReason(node, ancestors, classified) });
    } else if (node.type === "TemplateLiteral" && node.quasis.some((item) => CJK.test(item.value.cooked || ""))) {
      const parts = [];
      for (let index = 0; index < node.quasis.length; index++) {
        parts.push({ kind: "literal", value: node.quasis[index].value.cooked || "" });
        const expression = node.expressions[index];
        if (expression) parts.push({ kind: "expression", markup: markupExpression(expression), translate: translateCapture(expression, source) });
      }
      entries.push({ path, line: node.loc.start.line, column: node.loc.start.column + 1,
        kind: "template", parts, excluded: excludedReason(node, ancestors, classified) });
    }
    for (const child of children(node)) walk(child, [...ancestors, node]);
  }
  walk(tree);
  return { entries, localeAlternatives, issues };
}

try {
  const request = JSON.parse(fs.readFileSync(0, "utf8"));
  const entries = [];
  const localeAlternatives = [];
  const issues = [];
  for (const source of request.sources) {
    try {
      const result = parseSource(source);
      entries.push(...result.entries);
      localeAlternatives.push(...result.localeAlternatives);
      issues.push(...result.issues);
    } catch (error) {
      throw new Error(`${source.path}:${error.lineNumber || "?"}:${error.column || "?"}: ${error.message}`);
    }
  }
  process.stdout.write(JSON.stringify({ entries, localeAlternatives, issues }));
} catch (error) {
  console.error(error.message);
  process.exitCode = 2;
}

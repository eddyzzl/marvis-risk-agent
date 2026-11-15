#!/usr/bin/env node
// Development-only, fail-closed HTML interpolation check. Frontend modules are
// parsed, never imported/executed. A review accepts one expression, not a file.
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";
import { Linter } from "eslint";
import { HtmlContext, analyzeTemplate, isMarkupTemplate, templateContexts } from "./html-interpolation/context.mjs";

const sha = value => crypto.createHash("sha256").update(value).digest("hex");
const canonical = value => JSON.stringify(value);
const isFunction = node => /^(?:FunctionDeclaration|FunctionExpression|ArrowFunctionExpression)$/u.test(node?.type || "");
const childNodes = node => Object.entries(node).flatMap(([key, value]) => {
  if (["parent", "loc", "range", "tokens", "comments"].includes(key)) return [];
  return Array.isArray(value) ? value.filter(item => item?.type) : value?.type ? [value] : [];
});
const member = node => node?.type === "MemberExpression"
  ? node.computed ? node.property.type === "Literal" ? node.property.value : null : node.property.name : null;
const returned = node => node?.type === "ArrowFunctionExpression" && node.expression ? node.body
  : node?.body?.body?.length === 1 && node.body.body[0].type === "ReturnStatement" ? node.body.body[0].argument : null;
const result = (ok, reason) => ({ ok, reason });

export function inspectHtml({ root, reviews = null }) {
  root = path.resolve(root);
  const modules = new Map(), diagnostics = [], entries = [], entryNodes = new Map(), entrySources = new Map();
  const linter = new Linter();
  const relative = file => path.relative(root, file).split(path.sep).join("/");
  const sourceText = (mod, node) => mod.source.slice(node.range[0], node.range[1]);
  const inside = file => file === root || file.startsWith(root + path.sep);
  function load(file) {
    file = path.resolve(file);
    if (modules.has(file)) return modules.get(file);
    if (!inside(file) || !fs.existsSync(file)) {
      diagnostics.push({ reason: "unresolved-local-module", file: relative(file) }); return null;
    }
    const source = fs.readFileSync(file, "utf8"), mod = { file, source, sourceSha256: sha(source), all: [], refs: new Map(), exports: new Map(), edges: new Set() };
    modules.set(file, mod);
    const messages = linter.verify(source, [{ languageOptions: { ecmaVersion: "latest", sourceType: "module" },
      plugins: { capture: { rules: { source: { create(context) { mod.code = context.sourceCode; return {}; } } } } },
      rules: { "capture/source": "error" } }], { filename: relative(file) });
    if (!mod.code || messages.some(message => message.fatal)) {
      diagnostics.push({ reason: "parse-error", file: relative(file), messages: messages.map(message => message.message) }); return mod;
    }
    mod.tree = mod.code.ast;
    function walk(node) { mod.all.push(node); for (const child of childNodes(node)) walk(child); }
    walk(mod.tree);
    for (const scope of mod.code.scopeManager.scopes) for (const ref of scope.references) mod.refs.set(ref.identifier, ref);
    for (const node of mod.tree.body) {
      if (node.type === "ExportNamedDeclaration") {
        const declaration = node.declaration;
        if (declaration?.type === "FunctionDeclaration") mod.exports.set(declaration.id.name, { alias: declaration.id.name });
        if (declaration?.type === "VariableDeclaration") for (const item of declaration.declarations) if (item.id.type === "Identifier") mod.exports.set(item.id.name, { alias: item.id.name });
        for (const item of node.specifiers) mod.exports.set(item.exported.name, { alias: item.local.name, reexport: node.source?.value });
      }
      if (node.type === "ExportDefaultDeclaration") mod.exports.set("default", node.declaration.id?.name ? { alias: node.declaration.id.name } : node.declaration);
    }
    for (const node of mod.all) {
      const importSource = ["ImportDeclaration", "ExportNamedDeclaration", "ExportAllDeclaration", "ImportExpression"].includes(node.type) ? node.source : null;
      if (!importSource) continue;
      const queryTemplate = importSource.type === "TemplateLiteral" ? importSource.quasis[0].value.cooked.match(/^(\.[^?#]*\.[cm]?js)[?#]/u)?.[1] : null;
      const sourcePath = typeof importSource.value === "string" ? importSource.value.split(/[?#]/u)[0] : queryTemplate;
      if (!sourcePath) {
        diagnostics.push({ file: relative(file), line: node.loc.start.line, reason: "dynamic-module-dependency" }); continue;
      }
      if (!sourcePath.startsWith(".")) continue;
      const dependency = path.resolve(path.dirname(file), sourcePath);
      // Non-JS assets are not executed modules, and cannot provide a binding.
      if (!/\.[cm]?js$/u.test(dependency)) {
        diagnostics.push({ file: relative(file), line: node.loc.start.line, reason: "unsupported-local-module", dependency: relative(dependency) }); continue;
      }
      const other = load(dependency);
      if (other) { mod.edges.add(other.file); other.edges.add(mod.file); }
    }
    return mod;
  }
  function walkFiles(directory) {
    if (!fs.existsSync(directory)) { diagnostics.push({ reason: "missing-source-directory", file: relative(directory) }); return; }
    for (const item of fs.readdirSync(directory, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      const file = path.join(directory, item.name);
      if (item.isDirectory()) walkFiles(file);
      else if (/\.[cm]?js$/u.test(item.name)) load(file);
    }
  }
  walkFiles(path.join(root, "marvis/static"));
  const binding = (mod, node) => node?.type === "Identifier" ? mod.refs.get(node)?.resolved : null;
  const stable = variable => variable?.defs.length === 1 && !variable.references.some(ref => ref.isWrite() && !ref.init);
  function exported(mod, name, seen) {
    if (!mod?.tree) return null;
    const node = mod.exports.get(name);
    if (!node) return null;
    if (node.alias) {
      if (node.reexport?.startsWith(".")) return exported(load(path.resolve(path.dirname(mod.file), node.reexport)), node.alias, seen);
      const variable = mod.code.scopeManager.scopes.find(scope => scope.type === "module")?.set.get(node.alias);
      return resolveVariable(mod, variable, seen);
    }
    if (node.type === "Identifier") return resolveVariable(mod, binding(mod, node), seen);
    return { mod, node, name };
  }
  function resolveVariable(mod, variable, seen = new Set()) {
    if (!stable(variable)) return null;
    const def = variable.defs[0], key = `${mod.file}:${def.node.range[0]}:${variable.name}`;
    if (seen.has(key)) return null;
    seen.add(key);
    if (def.type === "ImportBinding") {
      if (!def.parent.source.value.startsWith(".") || def.node.type === "ImportNamespaceSpecifier") return null;
      return exported(load(path.resolve(path.dirname(mod.file), def.parent.source.value)), def.node.imported?.name || "default", seen);
    }
    if (def.type === "FunctionName") return { mod, node: def.node, name: variable.name };
    if (def.type === "Variable" && def.parent.kind === "const" && def.node.init) {
      if (def.node.init.type === "Identifier") return resolveVariable(mod, binding(mod, def.node.init), seen);
      return { mod, node: def.node.init, name: variable.name };
    }
    return null;
  }
  const resolved = (mod, node) => node?.type === "Identifier" ? resolveVariable(mod, binding(mod, node)) : null;
  const unshadowed = (mod, node, name) => node?.type === "Identifier" && node.name === name && (!binding(mod, node) || binding(mod, node).defs.length === 0)
    && !mod.all.some(part => part.type === "Identifier" && part.name === name && mod.refs.get(part)?.isWrite());
  const intrinsicNames = new Set(["String", "Number", "Boolean", "parseInt", "parseFloat", "Math", "Array"]);
  const globalNames = new Set(["globalThis", "window", "self", "global"]);
  const globalBinding = (mod, node) => node?.type === "Identifier" && (!binding(mod, node) || binding(mod, node).defs.length === 0);
  function intrinsicRoot(mod, node, seen = new Set()) {
    if (!node) return null;
    if (node.type === "Identifier") {
      if (globalBinding(mod, node) && intrinsicNames.has(node.name)) return node.name;
      const variable = binding(mod, node), def = variable?.defs[0];
      if (def?.type === "Variable" && def.node.init && !seen.has(def.node)) {
        seen.add(def.node); return intrinsicRoot(mod, def.node.init, seen);
      }
      return null;
    }
    if (node.type === "MemberExpression") {
      if (globalBinding(mod, node.object) && globalNames.has(node.object.name)) {
        const property = member(node);
        return intrinsicNames.has(property) ? property : property === null ? "unknown-global-property" : null;
      }
      return intrinsicRoot(mod, node.object, seen);
    }
    return null;
  }
  function mutatorCall(mod, node) {
    let callee = node.callee;
    if (callee.type === "Identifier") { const target = resolved(mod, callee); if (target) { mod = target.mod; callee = target.node; } }
    if (callee.type !== "MemberExpression" || !globalBinding(mod, callee.object)) return null;
    const name = member(callee);
    if (callee.object.name === "Object" && ["assign", "defineProperty", "defineProperties", "setPrototypeOf"].includes(name)) return name;
    if (callee.object.name === "Reflect" && ["set", "defineProperty", "deleteProperty", "setPrototypeOf"].includes(name)) return name;
    return null;
  }
  for (const mod of modules.values()) for (const node of mod.all) {
    const written = node.type === "AssignmentExpression" ? node.left : node.type === "UpdateExpression" || node.type === "UnaryExpression" && node.operator === "delete" ? node.argument : null;
    let intrinsic = written && intrinsicRoot(mod, written);
    if (node.type === "CallExpression") {
      const mutator = mutatorCall(mod, node), target = node.arguments[0];
      if (mutator) {
        intrinsic ||= intrinsicRoot(mod, target);
        if (globalBinding(mod, target) && globalNames.has(target.name)) {
          if (["defineProperty", "set", "deleteProperty"].includes(mutator)) {
            const property = node.arguments[1];
            if (property?.type !== "Literal" || intrinsicNames.has(property.value)) intrinsic ||= property?.value || "unknown-global-property";
          } else if (["assign", "defineProperties"].includes(mutator)) {
            const sources = mutator === "assign" ? node.arguments.slice(1) : [node.arguments[1]];
            if (sources.some(value => value?.type !== "ObjectExpression" || value.properties.some(property => property.type === "SpreadElement" || property.computed || intrinsicNames.has(property.key.name || property.key.value)))) intrinsic ||= "global-intrinsic-property";
          } else intrinsic ||= "global-prototype";
        }
      }
    }
    if (intrinsic) diagnostics.push({ file: relative(mod.file), line: node.loc.start.line, reason: "mutated-standard-intrinsic", intrinsic, expression: sourceText(mod, node) });
  }
  function owner(node) { let cursor = node; while (cursor?.parent && !isFunction(cursor)) cursor = cursor.parent; return cursor; }
  const ownerName = node => node.type === "Program" ? "<module>" : node.id?.name || (node.parent?.type === "VariableDeclarator" ? node.parent.id.name : `<anonymous@${node.loc.start.line}>`);
  const nodeKey = (mod, node) => `${mod.file}:${node.range.join(":")}`;

  // Actual lexical references only. Caller preconditions belong in explicit
  // contracts; they must not turn an unrelated caller into a transitive waiver.
  const dependencySets = {}, dependencyCache = new Map();
  function dependencyFor(mod, node) {
    const container = owner(node), cacheKey = nodeKey(mod, container);
    if (dependencyCache.has(cacheKey)) return dependencyCache.get(cacheKey);
    const visited = new Set(), files = new Set([mod.file]);
    function visit(currentMod, currentNode) {
      const key = nodeKey(currentMod, currentNode); if (visited.has(key)) return; visited.add(key);
      files.add(currentMod.file);
      for (const part of [currentNode, ...childNodes(currentNode)]) {
        if (part.type === "Identifier" && currentMod.refs.has(part)) {
          const target = resolved(currentMod, part);
          if (target) visit(target.mod, target.node);
          else {
            const def = binding(currentMod, part)?.defs[0];
            if (def?.type === "ImportBinding" && def.parent.source.value.startsWith(".")) {
              const imported = modules.get(path.resolve(path.dirname(currentMod.file), def.parent.source.value));
              if (imported?.tree) visit(imported, imported.tree);
            }
          }
        }
        if (part !== currentNode) visit(currentMod, part);
      }
    }
    visit(mod, container);
    const snapshot = Object.fromEntries([...files].sort().map(file => [relative(file), modules.get(file).sourceSha256]));
    const digest = sha(canonical(snapshot)); dependencySets[digest] = snapshot; dependencyCache.set(cacheKey, digest); return digest;
  }
  const reviewInput = reviews ?? { schemaVersion: 1, dependencySets: {}, reviews: [], contracts: [] };
  const reviewErrors = [];
  if (reviewInput.schemaVersion !== 1 || !Array.isArray(reviewInput.reviews) || !Array.isArray(reviewInput.contracts ?? [])) reviewErrors.push({ reason: "invalid-review-document" });
  function dependencyValid(record) {
    const expected = dependencySets[record.dependencySetSha256], provided = reviewInput.dependencySets?.[record.dependencySetSha256];
    return expected && provided && canonical(Object.entries(expected).sort()) === canonical(Object.entries(provided).sort())
      && sha(canonical(Object.fromEntries(Object.entries(provided).sort()))) === record.dependencySetSha256;
  }
  const meaningfulReason = record => typeof record.reason === "string" && record.reason.trim().length >= 20;
  const contracts = new Map(), usedContracts = new Set();
  for (const contract of reviewInput.contracts ?? []) {
    const mod = modules.get(path.resolve(root, contract.file || ""));
    const node = mod?.all.find(part => isFunction(part) && canonical(part.range) === canonical(contract.definitionRange));
    const validParams = contract.parameters && Object.entries(contract.parameters).every(([index, capability]) => /^\d+$/u.test(index)
      && capability === "safe-html" && node?.params[Number(index)]?.type === "Identifier");
    // Some controllers consume reviewed callbacks or HTML options but return a
    // controller object. Audit their precise calls without granting an output
    // capability or treating arbitrary callback implementations as trusted.
    const validReturn = contract.returns === "safe-html"
      || contract.returns === "none" && contract.auditCalls === true;
    if (!node || contract.sourceSha256 !== mod.sourceSha256 || contract.definitionSha256 !== sha(sourceText(mod, node))
      || contract.dependencySetSha256 !== dependencyFor(mod, node) || !dependencyValid(contract)
      || !meaningfulReason(contract) || !validReturn || !validParams || node.async || node.generator || contracts.has(nodeKey(mod, node))) {
      reviewErrors.push({ reason: "invalid-or-stale-contract", file: contract.file, definitionRange: contract.definitionRange }); continue;
    }
    contracts.set(nodeKey(mod, node), { ...contract, mod, node });
  }
  // Namespace/dynamic access cannot enumerate the receiving argument bindings.
  // Keep these routes blocked for modules exposing a reviewed input contract;
  // otherwise a new namespace call could bypass its named-call audit entirely.
  const exposesContract = (mod, seen = new Set()) => {
    if (!mod?.tree || seen.has(mod.file)) return false;
    seen.add(mod.file);
    for (const name of mod.exports.keys()) {
      const target = exported(mod, name, new Set());
      if (target && contracts.has(nodeKey(target.mod, target.node))) return true;
    }
    return mod.tree.body.some(node => node.type === "ExportAllDeclaration"
      && typeof node.source.value === "string" && node.source.value.startsWith(".")
      && exposesContract(modules.get(path.resolve(path.dirname(mod.file), node.source.value)), seen));
  };
  for (const mod of modules.values()) for (const node of mod.all) {
    const opaqueImport = node.type === "ImportExpression" || node.type === "ExportAllDeclaration"
      || node.type === "ImportDeclaration" && node.specifiers.some(specifier => specifier.type === "ImportNamespaceSpecifier");
    if (!opaqueImport) continue;
    const importPath = typeof node.source?.value === "string" ? node.source.value.split(/[?#]/u)[0]
      : node.source?.type === "TemplateLiteral" ? node.source.quasis[0].value.cooked.match(/^(\.[^?#]*\.[cm]?js)[?#]/u)?.[1] : null;
    if (importPath?.startsWith(".") && exposesContract(modules.get(path.resolve(path.dirname(mod.file), importPath)))) {
      diagnostics.push({ file: relative(mod.file), line: node.loc.start.line, reason: "opaque-access-to-contracted-module", expression: sourceText(mod, node) });
    }
  }
  function addEntry(mod, node, kind, context = "text", forcedReason = null) {
    const container = owner(node), key = `${nodeKey(mod, node)}:${kind}:${context}`;
    if (entryNodes.has(key)) return entryNodes.get(key);
    const item = { file: relative(mod.file), line: node.loc.start.line, kind, context, owner: ownerName(container),
      ownerRange: container.range, relativeRange: node.range.map(value => value - container.range[0]), expression: sourceText(mod, node),
      expressionSha256: sha(sourceText(mod, node)), ownerSha256: sha(sourceText(mod, container)), sourceSha256: mod.sourceSha256,
      dependencySetSha256: dependencyFor(mod, container), ...(forcedReason ? { forcedReason } : {}) };
    item.reviewKey = sha(canonical([item.file, kind, context, item.owner, item.ownerRange, item.relativeRange, item.expressionSha256, item.ownerSha256, item.sourceSha256, item.dependencySetSha256]));
    entries.push(item); entryNodes.set(key, item); entrySources.set(item, { mod, node }); return item;
  }
  function staticString(mod, node, depth = 0) {
    if (!node || depth > 20) return null;
    if (node.type === "Literal" && ["string", "number", "boolean"].includes(typeof node.value)) return String(node.value);
    if (node.type === "Identifier") { const target = resolved(mod, node); return target && !isFunction(target.node) ? staticString(target.mod, target.node, depth + 1) : null; }
    return null;
  }
  function inheritedContext(mod, node) {
    let cursor = node.parent, child = node;
    while (cursor) {
      if (cursor.type === "TemplateLiteral") {
        const index = cursor.expressions.indexOf(child);
        if (index >= 0) return templateContexts(cursor, inheritedContext(mod, cursor), expression => staticString(mod, expression))[index];
      }
      child = cursor; cursor = cursor.parent;
    }
    return "text";
  }
  const discovered = new Set();
  function discover(mod, node, context = "text", depth = 0) {
    if (!node || depth > 24) return;
    const key = `${nodeKey(mod, node)}:${context}`; if (discovered.has(key)) return; discovered.add(key);
    if (node.type === "Identifier") { const target = resolved(mod, node); if (target && !isFunction(target.node)) discover(target.mod, target.node, context, depth + 1); return; }
    if (node.type === "TemplateLiteral") {
      const contexts = templateContexts(node, context, expression => staticString(mod, expression));
      node.expressions.forEach((expression, index) => { addEntry(mod, expression, "template-capture", contexts[index]); discover(mod, expression, contexts[index], depth + 1); });
    } else if (["ConditionalExpression", "LogicalExpression", "BinaryExpression", "ArrayExpression", "ChainExpression"].includes(node.type)) {
      for (const child of childNodes(node)) discover(mod, child, context, depth + 1);
    }
  }
  for (const mod of modules.values()) for (const node of mod.all) {
    if (node.type === "AssignmentExpression" && node.left.type === "MemberExpression") {
      const property = member(node.left);
      if (["innerHTML", "outerHTML"].includes(property)) {
        addEntry(mod, node.right, `${property}-value`, "text", ["=", "+="].includes(node.operator) ? null : "unsupported-sink-operator"); discover(mod, node.right);
      } else if (node.left.computed && property === null) addEntry(mod, node, "computed-write", "unknown", "dynamic-property-may-be-html-sink");
    }
    if (node.type === "CallExpression" && member(node.callee) === "insertAdjacentHTML") {
      const argument = node.arguments[1];
      if (!argument || node.arguments.some(arg => arg.type === "SpreadElement")) addEntry(mod, node, "insertAdjacentHTML-value", "unknown", "ambiguous-sink-arguments");
      else { addEntry(mod, argument, "insertAdjacentHTML-value"); discover(mod, argument); }
    }
    if (node.type === "CallExpression" && node.callee.type === "MemberExpression" && node.callee.computed && member(node.callee) === null) {
      addEntry(mod, node, "computed-call", "unknown", "dynamic-method-may-be-html-sink");
    }
    if (node.type === "MemberExpression" && member(node) === "insertAdjacentHTML" && !(node.parent?.type === "CallExpression" && node.parent.callee === node)) addEntry(mod, node, "sink-reference", "unknown", "indirect-html-sink-reference");
    if (node.type === "Property" && node.parent?.type === "ObjectPattern" && (node.key.name || node.key.value) === "insertAdjacentHTML") addEntry(mod, node, "sink-reference", "unknown", "destructured-html-sink-reference");
    if (node.type === "TemplateLiteral" && isMarkupTemplate(node)) {
      let ancestor = node.parent, nested = false;
      while (ancestor) { if (ancestor.type === "TemplateLiteral" && isMarkupTemplate(ancestor)) { nested = true; break; } ancestor = ancestor.parent; }
      discover(mod, node, nested ? inheritedContext(mod, node) : "text");
    }
    if (node.type === "CallExpression") {
      const target = resolved(mod, node.callee), contract = target && contracts.get(nodeKey(target.mod, target.node));
      if (contract) {
        usedContracts.add(nodeKey(target.mod, target.node));
        if (contract.auditCalls === true) addEntry(mod, node, "contract-call", "unknown", "call-inputs-require-exact-review");
        for (const index of Object.keys(contract.parameters)) {
          const argument = node.arguments[Number(index)];
          if (!argument || node.arguments.some(arg => arg.type === "SpreadElement")) addEntry(mod, node, "contract-argument", "unknown", "missing-or-spread-contract-argument");
          else { addEntry(mod, argument, "contract-argument"); discover(mod, argument); }
        }
      }
    }
  }
  for (const [key, contract] of contracts) {
    const returns = contract.node.type === "ArrowFunctionExpression" && contract.node.expression ? [contract.node.body]
      : contract.mod.all.filter(node => node.type === "ReturnStatement" && owner(node) === contract.node).map(node => node.argument).filter(Boolean);
    if (contract.returns === "safe-html") {
      if (!returns.length) reviewErrors.push({ reason: "contract-without-return", file: contract.file });
      for (const node of returns) { addEntry(contract.mod, node, "contract-return"); discover(contract.mod, node); }
    }
    for (const mod of modules.values()) for (const node of mod.all) {
      if (node.type !== "Identifier" || !mod.refs.get(node)?.isRead()) continue;
      const target = resolved(mod, node); if (!target || nodeKey(target.mod, target.node) !== key) continue;
      const parent = node.parent;
      if (parent?.type === "CallExpression" && parent.callee === node) continue;
      if (parent?.type === "VariableDeclarator" && parent.init === node && parent.parent.kind === "const") continue;
      if (parent?.type === "ExportSpecifier") continue;
      addEntry(mod, node, "contract-reference", "unknown", "contract-function-escapes-static-calls");
    }
  }
  const byReviewKey = new Map(entries.map(entry => [entry.reviewKey, entry]));
  const acceptedReviews = new Map();
  const identityFields = ["file", "kind", "context", "owner", "ownerRange", "relativeRange", "expressionSha256", "ownerSha256", "sourceSha256", "dependencySetSha256"];
  const contractRequirementsValid = review => Array.isArray(review.requiresContracts ?? [])
    && (review.requiresContracts ?? []).every(required => [...contracts.values()].some(contract =>
      required.file === contract.file && canonical(required.definitionRange) === canonical(contract.definitionRange)
      && required.definitionSha256 === contract.definitionSha256));
  for (const review of reviewInput.reviews ?? []) {
    const entry = byReviewKey.get(review.reviewKey);
    if (!entry || identityFields.some(field => canonical(review[field]) !== canonical(entry[field])) || !dependencyValid(review)
      || !contractRequirementsValid(review) || !meaningfulReason(review) || acceptedReviews.has(review.reviewKey)) {
      reviewErrors.push({ reason: "invalid-stale-duplicate-or-unused-review", reviewKey: review.reviewKey, file: review.file }); continue;
    }
    acceptedReviews.set(review.reviewKey, review);
  }
  // An exported helper can have no callers today while its body review still
  // relies on auditing any future caller. Such a contract is actively used by
  // that exact review, even before the first call is added.
  for (const [key, contract] of contracts) {
    const requiredByReview = [...acceptedReviews.values()].some(review => (review.requiresContracts ?? []).some(required =>
      required.file === contract.file && canonical(required.definitionRange) === canonical(contract.definitionRange)
      && required.definitionSha256 === contract.definitionSha256));
    if (!usedContracts.has(key) && !requiredByReview) reviewErrors.push({ reason: "unused-contract", file: contract.file, definitionRange: contract.definitionRange });
  }
  for (const digest of Object.keys(reviewInput.dependencySets ?? {})) if (![...acceptedReviews.values(), ...contracts.values()].some(record => record.dependencySetSha256 === digest)) reviewErrors.push({ reason: "unused-dependency-set", dependencySetSha256: digest });

  const escaperCache = new Map();
  function escaper(target, seen = new Set()) {
    if (!target || !isFunction(target.node)) return null;
    const key = nodeKey(target.mod, target.node);
    if (escaperCache.has(key)) return escaperCache.get(key);
    if (seen.has(key)) return null; seen.add(key);
    let value = returned(target.node); const characters = [];
    const replacements = { "&": ["&amp;"], "<": ["&lt;"], ">": ["&gt;"], '"': ["&quot;"], "'": ["&#039;", "&#39;", "&apos;"] };
    while (value?.type === "CallExpression" && ["replace", "replaceAll"].includes(member(value.callee))) {
      const [search, replacement] = value.arguments;
      const character = search?.regex?.flags === "g" ? search.regex.pattern : member(value.callee) === "replaceAll" && search?.type === "Literal" ? search.value : null;
      if (value.arguments.length !== 2 || !replacements[character]?.includes(replacement?.value)) { escaperCache.set(key, null); return null; }
      characters.unshift(character); value = value.callee.object;
    }
    let capability = null;
    if (characters[0] === "&" && ["&", "<", ">"].every(character => characters.includes(character))
      && value?.type === "CallExpression" && unshadowed(target.mod, value.callee, "String")) capability = new Set(characters);
    else if (!characters.length && value?.type === "CallExpression") capability = escaper(resolved(target.mod, value.callee), seen);
    escaperCache.set(key, capability); return capability;
  }
  function numeric(mod, node, depth = 0) {
    if (!node || depth > 20) return false;
    if (node.type === "Literal") return ["number", "bigint", "boolean"].includes(typeof node.value);
    if (node.type === "Identifier") { const target = resolved(mod, node); return Boolean(target && !isFunction(target.node) && numeric(target.mod, target.node, depth + 1)); }
    if (node.type === "UnaryExpression") return ["+", "-", "~", "!", "void", "typeof"].includes(node.operator);
    if (node.type === "BinaryExpression") return node.operator === "+" ? numeric(mod, node.left, depth + 1) && numeric(mod, node.right, depth + 1)
      : ["-", "*", "/", "%", "**", "<<", ">>", ">>>", "|", "^", "&", "===", "!==", "==", "!=", "<", "<=", ">", ">=", "in", "instanceof"].includes(node.operator);
    if (node.type === "MemberExpression" && member(node) === "length") return node.object.type === "ArrayExpression" || typeof node.object.value === "string";
    if (node.type === "CallExpression") {
      if (["Number", "parseInt", "parseFloat", "Boolean"].some(name => unshadowed(mod, node.callee, name))) return true;
      if (node.callee.type === "MemberExpression" && unshadowed(mod, node.callee.object, "Math") && ["round", "floor", "ceil", "trunc", "min", "max", "abs", "sign", "sqrt", "pow"].includes(member(node.callee))) return true;
      if (["toFixed", "toExponential", "toPrecision", "toString"].includes(member(node.callee))) return numeric(mod, node.callee.object, depth + 1);
    }
    return false;
  }
  const reviewedNodes = new Set([...acceptedReviews.keys()].map(key => {
    const entry = byReviewKey.get(key), { mod, node } = entrySources.get(entry); return `${nodeKey(mod, node)}:${entry.context}`;
  }));
  const reviewForNode = (mod, node, context) => reviewedNodes.has(`${nodeKey(mod, node)}:${context}`);
  function safe(mod, node, context = "text", depth = 0, seen = new Set(), useReview = true) {
    if (!node || depth > 24) return result(false, "proof-depth-or-missing-expression");
    if (useReview && reviewForNode(mod, node, context)) return result(true, "exact-reviewed-expression");
    if (node.type === "Literal" && !node.regex) {
      if (context === "text" && typeof node.value === "string") {
        const parser = new HtmlContext(); parser.feed(node.value);
        if (parser.context() !== "text" || parser.buffer) return result(false, "incomplete-or-special-html-fragment");
      }
      return result(true, "authored-literal");
    }
    if ((context === "text" || context.startsWith("attr:plain:")) && numeric(mod, node)) return result(true, "numeric-or-boolean");
    if (node.type === "Identifier") {
      const variable = binding(mod, node), def = variable?.defs[0];
      if (def?.type === "Parameter") {
        const functionNode = def.node, contract = contracts.get(nodeKey(mod, functionNode));
        const index = functionNode.params.findIndex(parameter => parameter.type === "Identifier" && parameter.name === node.name);
        if (contract?.parameters[index] === "safe-html") return result(context === "text", context === "text" ? "required-safe-html-parameter" : "html-parameter-in-attribute");
      }
      const target = resolved(mod, node);
      if (!target || isFunction(target.node) || target.node.type === "ArrayExpression" || target.node.type === "ObjectExpression") return result(false, "unproven-binding");
      const key = nodeKey(target.mod, target.node); if (seen.has(key)) return result(false, "cyclic-binding");
      return safe(target.mod, target.node, context, depth + 1, new Set([...seen, key]));
    }
    if (node.type === "ChainExpression") return safe(mod, node.expression, context, depth + 1, seen);
    if (["ConditionalExpression", "LogicalExpression"].includes(node.type)) {
      const parts = node.type === "ConditionalExpression" ? [node.consequent, node.alternate] : [node.left, node.right];
      return parts.every(part => safe(mod, part, context, depth + 1, seen).ok) ? result(true, "safe-branches") : result(false, "unproven-branch");
    }
    if (node.type === "BinaryExpression" && node.operator === "+") {
      const parts = []; const flatten = part => { if (part.type === "BinaryExpression" && part.operator === "+") { flatten(part.left); flatten(part.right); } else parts.push(part); }; flatten(node);
      const template = { expressions: parts, quasis: Array.from({ length: parts.length + 1 }, () => ({ value: { cooked: "" } })) };
      const analysis = analyzeTemplate(template, context, expression => staticString(mod, expression));
      return analysis.complete && parts.every((part, index) => staticString(mod, part) !== null || safe(mod, part, analysis.contexts[index], depth + 1, seen).ok)
        ? result(true, "safe-concatenation") : result(false, "unproven-concatenation");
    }
    if (node.type === "TemplateLiteral") {
      if (context !== "text" && isMarkupTemplate(node)) return result(false, "markup-in-non-html-context");
      const analysis = analyzeTemplate(node, context, expression => staticString(mod, expression));
      return analysis.complete && node.expressions.every((expression, index) => safe(mod, expression, analysis.contexts[index], depth + 1, seen).ok) ? result(true, "safe-template") : result(false, "unproven-template");
    }
    if (node.type === "CallExpression") {
      const target = resolved(mod, node.callee), encoded = escaper(target);
      if (encoded) {
        if (context === "text") return result(true, "bound-text-encoder");
        if (/^attr:plain:(?:dq|sq):/u.test(context) && encoded.has(context.startsWith("attr:plain:dq:") ? '"' : "'")) return result(true, "bound-attribute-encoder");
        return result(false, "encoder-does-not-cover-context");
      }
      const contract = target && contracts.get(nodeKey(target.mod, target.node));
      if (contract) {
        usedContracts.add(nodeKey(target.mod, target.node));
        if (contract.returns !== "safe-html") return result(false, "input-audit-does-not-prove-html-output");
        return context === "text" && !node.arguments.some(arg => arg.type === "SpreadElement")
          && Object.keys(contract.parameters).every(index => safe(mod, node.arguments[Number(index)], "text", depth + 1, seen).ok)
          ? result(true, "bound-renderer-contract") : result(false, "renderer-contract-precondition");
      }
      if (member(node.callee) === "join" && node.arguments.length <= 1 && (!node.arguments.length || node.arguments[0].type === "Literal")) {
        const array = node.callee.object;
        if (array.type === "ArrayExpression" && array.elements.every(item => item && item.type !== "SpreadElement")) {
          const separator = node.arguments.length ? String(node.arguments[0].value) : ",";
          const template = { expressions: array.elements, quasis: Array.from({ length: array.elements.length + 1 }, (_, index) => ({ value: { cooked: index && index < array.elements.length ? separator : "" } })) };
          const analysis = analyzeTemplate(template, context, expression => staticString(mod, expression));
          if (analysis.complete && array.elements.every((item, index) => staticString(mod, item) !== null || safe(mod, item, analysis.contexts[index], depth + 1, seen).ok)) return result(true, "immediate-array-join");
        }
        if (array.type === "CallExpression" && member(array.callee) === "map" && array.callee.object.type === "ArrayExpression"
          && array.callee.object.elements.every(item => item && item.type !== "SpreadElement") && array.arguments.length === 1) {
          const value = returned(array.arguments[0]);
          if (value && safe(mod, value, context, depth + 1, seen).ok) return result(true, "immediate-array-map-join");
        }
        return result(false, "unproven-collection-join");
      }
      return result(false, "unreviewed-call");
    }
    return result(false, `unproven-${node.type}`);
  }
  for (const item of entries) {
    const { mod, node } = entrySources.get(item);
    item.classification = item.forcedReason ? result(false, item.forcedReason) : safe(mod, node, item.context, 0, new Set(), false);
    if (acceptedReviews.has(item.reviewKey)) {
      const review = acceptedReviews.get(item.reviewKey);
      item.review = { reason: review.reason, ...(review.requiresContracts ? { requiresContracts: review.requiresContracts } : {}) };
    }
  }
  const pending = entries.filter(entry => !entry.classification.ok && !entry.review);
  const by = field => Object.fromEntries([...entries.reduce((counts, entry) => counts.set(entry[field], (counts.get(entry[field]) || 0) + 1), new Map())].sort());
  const bindings = [...modules.values()].flatMap(mod => mod.all.filter(node => isFunction(node) && (node.id || node.parent?.type === "VariableDeclarator")).map(node => ({ file: relative(mod.file), name: ownerName(node),
    definitionRange: node.range, definitionSha256: sha(sourceText(mod, node)), sourceSha256: mod.sourceSha256,
    dependencySetSha256: dependencyFor(mod, node), parameters: node.params.map(parameter => parameter.type === "Identifier" ? parameter.name : null),
    async: node.async, generator: node.generator })));
  return { schemaVersion: 1, engine: "finite-binding-aware-html-guard", root, dependencyPolicy: "recursive-referenced-bindings",
    dependencySets, bindings, diagnostics, reviewErrors, entries,
    summary: { files: modules.size, entries: entries.length, byKind: by("kind"), automaticPass: entries.filter(entry => entry.classification.ok).length,
      reviewedPass: entries.filter(entry => entry.review).length, needsReview: pending.length, diagnostics: diagnostics.length, reviewErrors: reviewErrors.length },
    ok: !pending.length && !diagnostics.length && !reviewErrors.length };
}

function main() {
  const args = process.argv.slice(2), options = { root: path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..") };
  let inventory = null, inventoryOnly = false;
  for (let index = 0; index < args.length; index++) {
    const flag = args[index];
    if (flag === "--inventory-only") inventoryOnly = true;
    else if (["--root", "--inventory", "--reviews"].includes(flag) && args[index + 1]) {
      const value = args[++index]; if (flag === "--root") options.root = value; else if (flag === "--inventory") inventory = value; else options.reviews = JSON.parse(fs.readFileSync(value, "utf8"));
    } else throw new Error(`Unknown or incomplete argument: ${flag}`);
  }
  const report = inspectHtml(options);
  if (inventory) fs.writeFileSync(inventory, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report.summary));
  if (!inventoryOnly && !report.ok) {
    for (const item of [...report.diagnostics, ...report.reviewErrors].slice(0, 20)) console.error(`${item.file || "review document"}${item.line ? `:${item.line}` : ""}: ${item.reason}`);
    for (const item of report.entries.filter(entry => !entry.classification.ok && !entry.review).slice(0, 20)) console.error(`${item.file}:${item.line}: ${item.kind} (${item.context}): ${item.classification.reason}`);
    console.error("Inspect all findings with --inventory <path>; changed reviews require a fresh source/caller review.");
    process.exitCode = 1;
  }
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { main(); } catch (error) { console.error(`HTML guard failed: ${error.message}`); process.exitCode = 2; }
}

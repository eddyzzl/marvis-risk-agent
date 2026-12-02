import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const root = fileURLToPath(new URL("../../", import.meta.url));
const eslint = path.join(root, "node_modules/eslint/bin/eslint.js");
const tsc = path.join(root, "node_modules/typescript/bin/tsc");

function lint(source, filename = "marvis/static/js/__guard_probe__.js") {
  const result = spawnSync(process.execPath, [
    eslint, "--stdin", "--stdin-filename", filename, "--format", "json",
  ], { cwd: root, input: source, encoding: "utf8" });
  assert.equal(result.signal, null, result.stderr);
  assert.ok([0, 1].includes(result.status), result.stderr);
  return { status: result.status, messages: JSON.parse(result.stdout)[0].messages };
}

test("browser globals are accepted and undefined variables fail in the entry and modules", () => {
  for (const filename of ["marvis/static/app.js", "marvis/static/js/__guard_probe__.js"]) {
    assert.deepEqual(lint("export const title = document.title;\n", filename).messages, []);
    const result = lint("export const title = marvisUndefinedGuardProbe;\n", filename);
    assert.equal(result.status, 1, filename);
    assert.deepEqual(result.messages.map((message) => message.ruleId), ["no-undef"], filename);
  }
});

test("unused locals, duplicate keys and unreachable statements fail", () => {
  for (const [rule, source] of [
    ["no-unused-vars", "const forgotten = 1;\n"],
    ["no-dupe-keys", "export const record = { value: 1, value: 2 };\n"],
    ["no-unreachable", "export function value() { return 1; document.title = 'unreachable'; }\n"],
  ]) {
    const result = lint(source);
    assert.equal(result.status, 1, rule);
    assert.ok(result.messages.some((message) => message.ruleId === rule), rule);
  }
});

test("only explicitly ignored bindings bypass unused checks", () => {
  const result = lint("export function attempt(_unused) { try { document.title; } catch (_error) {} }\n");
  assert.equal(result.status, 0);
  assert.deepEqual(result.messages, []);
});

test("type checking remains opt-in and catches an opted-in type error without emitting", () => {
  const directory = mkdtempSync(path.join(tmpdir(), "marvis-js-typecheck-"));
  try {
    const source = path.join(directory, "probe.js");
    const config = path.join(directory, "jsconfig.json");
    writeFileSync(config, JSON.stringify({
      extends: path.join(root, "jsconfig.json"),
      include: [source],
      exclude: [],
    }));
    writeFileSync(source, "export const value = parseFloat(123);\n");
    execFileSync(process.execPath, [tsc, "--project", config, "--pretty", "false"], { cwd: root });
    const checked = "// @ts-check\nexport const value = parseFloat(123);\n";
    writeFileSync(source, checked);
    const result = spawnSync(process.execPath, [tsc, "--project", config, "--pretty", "false"], {
      cwd: root,
      encoding: "utf8",
    });
    assert.notEqual(result.status, 0);
    assert.match(result.stdout, /TS2345/);
    assert.equal(readFileSync(source, "utf8"), checked);
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});

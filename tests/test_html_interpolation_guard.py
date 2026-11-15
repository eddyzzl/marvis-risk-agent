"""Finite guard checks run against isolated source fixtures, never app code."""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "scripts/check_html_interpolation.mjs"
ENCODER = r'''export function encode(value) {
  return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;");
}
'''


def source(tmp_path: Path, code: str, *, encoder: str = ENCODER) -> Path:
    static = tmp_path / "marvis/static"
    static.mkdir(parents=True, exist_ok=True)
    (static / "encode.js").write_text(encoder)
    main = static / "main.js"
    main.write_text('import { encode as esc } from "./encode.js";\n' + code)
    return main


def run_guard(tmp_path: Path, *, reviews=None, inventory_only=False):
    inventory = tmp_path / "inventory.json"
    args = ["node", str(GUARD), "--root", str(tmp_path), "--inventory", str(inventory)]
    if reviews is not None:
        review_file = tmp_path / "reviews.json"
        review_file.write_text(json.dumps(reviews))
        args += ["--reviews", str(review_file)]
    if inventory_only:
        args += ["--inventory-only"]
    process = subprocess.run(args, text=True, capture_output=True, check=False, timeout=30)
    assert process.returncode in (0, 1), process.stderr
    return process.returncode, json.loads(inventory.read_text())


def review_document(report, entries):
    fields = (
        "reviewKey", "file", "kind", "context", "owner", "ownerRange", "relativeRange",
        "expressionSha256", "ownerSha256", "sourceSha256", "dependencySetSha256",
    )
    records = [{**{field: entry[field] for field in fields},
                "reason": "Fixture-only reviewed fragment with an explicit source boundary."}
               for entry in entries]
    dependencies = {entry["dependencySetSha256"]: report["dependencySets"][entry["dependencySetSha256"]]
                    for entry in entries}
    return {"schemaVersion": 1, "dependencySets": dependencies, "reviews": records, "contracts": []}


@pytest.mark.parametrize("code", [
    'node.innerHTML = `<b>${esc(value)}</b>`;',
    'const alias = esc; node.innerHTML = `<b title="${alias(value)}">${Number(raw)}</b>`;',
    'node["innerHTML"] = `<b>${flag ? esc(a) : esc(b)}</b>`;',
    'node.insertAdjacentHTML("beforeend", `<b>${(+raw).toFixed(2)}</b>`);',
    'node.innerHTML = "<b>" + esc(value) + "</b>";',
    'node.innerHTML = ["<b>", esc(value), "</b>"].join("");',
    'node.innerHTML = [1, 2].map(value => `<b>${esc(value)}</b>`).join("");',
    'node.innerHTML = `<b title="a > ${esc(value)}">${esc(other)}</b>`;',
    "node.innerHTML = `<b title='${esc(value)}'>safe</b>`;",
])
def test_proven_bindings_and_compositions(tmp_path, code):
    source(tmp_path, code)
    status, report = run_guard(tmp_path)
    assert status == 0, report
    assert report["ok"]


@pytest.mark.parametrize("code", [
    'function f(esc) { node.innerHTML = `<b>${esc(value)}</b>`; }',
    'let alias = esc; alias = raw; node.innerHTML = `<b>${alias(value)}</b>`;',
    'function renderSafeHtml(value) { return value; } node.innerHTML = renderSafeHtml(raw);',
    'function f(Number) { node.innerHTML = `<b>${Number(raw)}</b>`; }',
    'node.innerHTML = `<b>${raw.length}</b>`;',
    'node.innerHTML = `<b>${raw.toFixed(2)}</b>`;',
    'node.innerHTML = `<a href="${esc(raw)}">link</a>`;',
    'node.innerHTML = `<a href="${`prefix${esc(raw)}`}">link</a>`;',
    'node.innerHTML = `<a href="a > ${esc(raw)}">link</a>`;',
    'node.innerHTML = `<b title=${esc(raw)}>text</b>`;',
    'node.innerHTML = `<b ${esc(raw)}="value">text</b>`;',
    'node.innerHTML = `<${esc(raw)}>text</x>`;',
    'node.innerHTML = `<b onclick="${esc(raw)}">text</b>`;',
    'node.innerHTML = `<b style="${esc(raw)}">text</b>`;',
    'node.innerHTML = `<iframe srcdoc="${esc(raw)}"></iframe>`;',
    'node.innerHTML = `<script>${Number(raw)}</script>`;',
    'node.innerHTML = `<textarea>${esc(raw)}</textarea>`;',
    'node.innerHTML = `<!-- ${esc(raw)} -->`;',
    'node.innerHTML = `<svg><text>${esc(raw)}</text></svg>`;',
    'node.innerHTML = rows.map(value => esc(value)).join("");',
    'const rows = []; rows.push(raw); node.innerHTML = rows.join("");',
    r'node.innerHTML = "<a href=\"" + esc(raw) + "\">link</a>";',
    r'node.innerHTML = ["<a href=\"", esc(raw), "\">link</a>"].join("");',
    r'node.innerHTML = "<div title=\"";',
])
def test_unknown_or_context_mismatched_values_fail_closed(tmp_path, code):
    source(tmp_path, code)
    status, report = run_guard(tmp_path)
    assert status == 1
    assert report["summary"]["needsReview"] > 0


def test_four_character_encoder_does_not_cover_single_quotes(tmp_path):
    encoder = ENCODER.replace('.replace(/\'/g, "&#039;")', "")
    source(tmp_path, "node.innerHTML = `<b title='${esc(raw)}'>text</b>`;", encoder=encoder)
    status, report = run_guard(tmp_path)
    assert status == 1
    assert any(entry["classification"]["reason"] == "encoder-does-not-cover-context"
               for entry in report["entries"])


@pytest.mark.parametrize("declaration", ["function", "let"])
def test_reassigned_exported_encoder_is_not_trusted(tmp_path, declaration):
    encoder = ENCODER if declaration == "function" else ENCODER.replace(
        "export function encode(value)", "export let encode = (value) =>")
    encoder += ";\nencode = value => value;\n"
    source(tmp_path, 'node.innerHTML = `<b>${esc(raw)}</b>`;', encoder=encoder)
    status, report = run_guard(tmp_path)
    assert status == 1
    assert report["summary"]["needsReview"] == 2


@pytest.mark.parametrize("mutation", [
    "Math.abs = value => value;",
    "const alias = Math; alias.abs = value => value;",
    "globalThis.Math.abs = value => value;",
    "Object.assign(Math, {abs: value => value});",
    'Object.defineProperty(Math, "abs", {value: value => value});',
    'Reflect.set(Math, "abs", value => value);',
    'const set = Reflect.set; set(Math, "abs", value => value);',
    "String.prototype.replace = value => value;",
    "Number.prototype.toFixed = () => raw;",
    "globalThis.Number = value => value;",
])
def test_explicit_standard_intrinsic_mutation_blocks_proofs(tmp_path, mutation):
    source(tmp_path, mutation + '\nnode.innerHTML = `<b>${Math.abs(raw)}</b>`;')
    status, report = run_guard(tmp_path)
    assert status == 1
    assert any(item["reason"] == "mutated-standard-intrinsic" for item in report["diagnostics"])


def test_local_object_named_like_an_intrinsic_is_not_a_global_mutation(tmp_path):
    source(tmp_path, '''function local(Math) { Math.abs = value => value; }
      node.innerHTML = `<b>${esc(raw)}</b>`;''')
    status, report = run_guard(tmp_path)
    assert status == 0, report


def test_nested_map_templates_are_independent_entries(tmp_path):
    source(tmp_path, '''node.innerHTML = `<select>${rows.map(([value, text]) =>
      `<option value="${value}">${esc(text)}</option>`).join("")}</select>`;''')
    status, report = run_guard(tmp_path)
    assert status == 1
    captures = {(entry["expression"], entry["context"]): entry for entry in report["entries"]
                if entry["kind"] == "template-capture"}
    assert ("value", "attr:plain:dq:value") in captures
    assert ("esc(text)", "text") in captures
    assert not captures[("value", "attr:plain:dq:value")]["classification"]["ok"]
    assert captures[("esc(text)", "text")]["classification"]["ok"]


def test_sink_variants_and_indirect_calls_remain_visible(tmp_path):
    source(tmp_path, '''node["innerHTML"] = raw; node.outerHTML = raw;
      node.insertAdjacentHTML(...args); const insert = node.insertAdjacentHTML;
      node[property] = raw; node[method]("beforeend", raw);
      const { insertAdjacentHTML: delegated } = node;''')
    status, report = run_guard(tmp_path)
    assert status == 1
    assert report["summary"]["byKind"] == {
        "computed-call": 1, "computed-write": 1, "innerHTML-value": 1, "insertAdjacentHTML-value": 1,
        "outerHTML-value": 1, "sink-reference": 2,
    }


def test_parse_failure_and_dynamic_module_fail_closed(tmp_path):
    source(tmp_path, "node.innerHTML = ;")
    status, report = run_guard(tmp_path)
    assert status == 1
    assert report["diagnostics"][0]["reason"] == "parse-error"
    source(tmp_path, "import(path); node.innerHTML = 'static';")
    status, report = run_guard(tmp_path)
    assert status == 1
    assert report["diagnostics"][0]["reason"] == "dynamic-module-dependency"


def test_review_pins_expression_owner_and_referenced_dependency(tmp_path):
    main = source(tmp_path, 'import { output } from "./dependency.js"; node.innerHTML = output();')
    dependency = main.parent / "dependency.js"
    dependency.write_text("export function output() { return raw; }")
    _, report = run_guard(tmp_path)
    document = review_document(report, report["entries"])
    assert run_guard(tmp_path, reviews=document)[0] == 0
    dependency.write_text("export function output() { return changed; }")
    status, updated = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert updated["reviewErrors"]


@pytest.mark.parametrize("mutation", ["empty_reason", "missing_dependency", "duplicate", "unused", "changed_expression"])
def test_reviews_cannot_be_blank_stale_duplicated_or_incomplete(tmp_path, mutation):
    main = source(tmp_path, 'import { output } from "./dependency.js"; node.innerHTML = output();')
    (main.parent / "dependency.js").write_text("export function output() { return raw; }")
    _, report = run_guard(tmp_path)
    document = review_document(report, report["entries"])
    if mutation == "empty_reason":
        document["reviews"][0]["reason"] = ""
    elif mutation == "missing_dependency":
        next(iter(document["dependencySets"].values())).pop("marvis/static/dependency.js")
    elif mutation == "duplicate":
        document["reviews"].append(copy.deepcopy(document["reviews"][0]))
    elif mutation == "unused":
        document["reviews"][0]["reviewKey"] = "unused"
    else:
        main.write_text(main.read_text().replace("output();", "output(raw);"))
    status, updated = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert updated["reviewErrors"]


def test_unrelated_module_change_does_not_invalidate_a_review(tmp_path):
    main = source(tmp_path, "node.innerHTML = value;")
    unrelated = main.parent / "unrelated.js"
    unrelated.write_text("export const value = 1;")
    _, report = run_guard(tmp_path)
    document = review_document(report, report["entries"])
    unrelated.write_text("export const value = 2;")
    assert run_guard(tmp_path, reviews=document)[0] == 0


def test_one_review_cannot_match_identical_functions_in_different_scopes(tmp_path):
    source(tmp_path, '''function first() { function render() { node.innerHTML = raw; } }
      function second() { function render() { node.innerHTML = raw; } }''')
    _, report = run_guard(tmp_path)
    assert len(report["entries"]) == 2
    assert report["entries"][0]["reviewKey"] != report["entries"][1]["reviewKey"]
    document = review_document(report, report["entries"][:1])
    status, verified = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert verified["summary"]["reviewedPass"] == 1
    assert verified["summary"]["needsReview"] == 1


def contract_document(report, function_name):
    binding = next(item for item in report["bindings"] if item["name"] == function_name)
    fields = ("file", "definitionRange", "definitionSha256", "sourceSha256", "dependencySetSha256")
    contract = {**{field: binding[field] for field in fields}, "returns": "safe-html",
                "parameters": {"0": "safe-html"},
                "reason": "Fixture renderer requires a proven HTML fragment at parameter zero."}
    return {"schemaVersion": 1, "dependencySets": {
        binding["dependencySetSha256"]: report["dependencySets"][binding["dependencySetSha256"]]},
        "reviews": [], "contracts": [contract]}


def test_safe_html_contract_checks_parameter_and_all_call_sites(tmp_path):
    main = source(tmp_path, '''function card(body) { return `<b>${body}</b>`; }
      node.innerHTML = card(esc(value));''')
    _, report = run_guard(tmp_path)
    document = contract_document(report, "card")
    status, verified = run_guard(tmp_path, reviews=document)
    assert status == 0, verified
    assert verified["summary"]["byKind"]["contract-argument"] == 1
    assert verified["summary"]["byKind"]["contract-return"] == 1
    main.write_text(main.read_text() + "\ncard(raw);")
    _, changed = run_guard(tmp_path)
    # Re-pin the reviewed function/source snapshot to isolate precondition checks.
    document = contract_document(changed, "card")
    status, verified = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(entry["kind"] == "contract-argument" and not entry["classification"]["ok"]
               for entry in verified["entries"])


def test_contract_does_not_hide_function_body_or_escaping_reference(tmp_path):
    source(tmp_path, '''function card(body) { return `<b>${body}${raw}</b>`; }
      node.innerHTML = card(esc(value)); consume(card);''')
    _, report = run_guard(tmp_path)
    document = contract_document(report, "card")
    status, verified = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(entry["expression"] == "raw" and not entry["classification"]["ok"]
               for entry in verified["entries"])
    assert any(entry["kind"] == "contract-reference" for entry in verified["entries"])


def test_const_renderer_declaration_is_not_an_escaping_reference(tmp_path):
    main = source(tmp_path, '''const card = body => `<b>${body}</b>`;
      node.innerHTML = card(esc(value));''')
    _, report = run_guard(tmp_path)
    document = contract_document(report, "card")
    status, verified = run_guard(tmp_path, reviews=document)
    assert status == 0, verified
    assert not any(entry["kind"] == "contract-reference" for entry in verified["entries"])
    # Its later read still exposes the callback and must be reviewed.
    main.write_text(main.read_text() + "\nconsume(card);")
    _, report = run_guard(tmp_path)
    document = contract_document(report, "card")
    status, verified = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(entry["kind"] == "contract-reference" for entry in verified["entries"])


def audited_controller(tmp_path):
    main = source(tmp_path, '''import { install } from "./controller.js";
      install(node, { render: () => esc(value) });''')
    (main.parent / "controller.js").write_text('''export function install(node, {render}) {
      node.innerHTML = render(); return {ready: true};
    }''')
    _, report = run_guard(tmp_path)
    document = contract_document(report, "install")
    document["contracts"][0].update(returns="none", auditCalls=True, parameters={})
    _, report = run_guard(tmp_path, reviews=document)
    reviewed = review_document(report, report["entries"])
    reviewed["contracts"] = document["contracts"]
    reviewed["dependencySets"].update(document["dependencySets"])
    for record in reviewed["reviews"]:
        if record["file"].endswith("controller.js"):
            record["requiresContracts"] = [{key: document["contracts"][0][key]
                                            for key in ("file", "definitionRange", "definitionSha256")}]
    assert run_guard(tmp_path, reviews=reviewed)[0] == 0
    return main, reviewed


def test_input_audit_requires_every_call_without_granting_output_safety(tmp_path):
    main, document = audited_controller(tmp_path)
    # A new caller outside the original dependency closure must still be audited.
    extra = main.parent / "extra.js"
    extra.write_text('import {install} from "./controller.js"; install(node, {render: () => raw});')
    status, report = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert not report["reviewErrors"]
    assert any(entry["kind"] == "contract-call" and not entry.get("review")
               for entry in report["entries"] if entry["file"].endswith("extra.js"))

    extra.write_text('import {install} from "./controller.js"; node.innerHTML=install(node, {render: () => raw});')
    _, report = run_guard(tmp_path, reviews=document)
    extra_calls = [entry for entry in report["entries"]
                   if entry["file"].endswith("extra.js") and entry["kind"] == "contract-call"]
    additional = review_document(report, extra_calls)
    document["reviews"].extend(additional["reviews"])
    document["dependencySets"].update(additional["dependencySets"])
    status, report = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(entry["kind"] == "innerHTML-value"
               and entry["classification"]["reason"] == "input-audit-does-not-prove-html-output"
               for entry in report["entries"] if entry["file"].endswith("extra.js"))


@pytest.mark.parametrize("opaque", [
    'import * as controller from "./controller.js"; controller.install(node, {render: () => raw});',
    'const controller=await import("./controller.js"); controller.install(node, {render: () => raw});',
    'export * from "./controller.js";',
    'export * as controller from "./controller.js";',
])
def test_namespace_dynamic_and_star_access_cannot_bypass_call_audit(tmp_path, opaque):
    main, document = audited_controller(tmp_path)
    (main.parent / "opaque.js").write_text(opaque)
    status, report = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(item["reason"] == "opaque-access-to-contracted-module" for item in report["diagnostics"])


def test_changed_audited_argument_and_escaped_controller_are_not_approved(tmp_path):
    main, document = audited_controller(tmp_path)
    main.write_text(main.read_text().replace("() => esc(value)", "() => raw"))
    status, report = run_guard(tmp_path, reviews=document)
    assert status == 1 and report["reviewErrors"]
    main.write_text(main.read_text().replace("() => raw", "() => esc(value)"))
    (main.parent / "escape.js").write_text('import {install} from "./controller.js"; consume(install);')
    status, report = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(entry["kind"] == "contract-reference" and not entry.get("review")
               for entry in report["entries"])


def test_conditional_body_review_cannot_outlive_its_call_audit(tmp_path):
    _, document = audited_controller(tmp_path)
    document["contracts"] = []
    document["reviews"] = [record for record in document["reviews"] if record["kind"] != "contract-call"]
    needed = {record["dependencySetSha256"] for record in document["reviews"]}
    document["dependencySets"] = {key: value for key, value in document["dependencySets"].items() if key in needed}
    status, report = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(item["reason"] == "invalid-stale-duplicate-or-unused-review" for item in report["reviewErrors"])


def test_uncalled_export_contract_still_audits_the_first_future_caller(tmp_path):
    main = source(tmp_path, 'export const card = body => `<b>${body}</b>`;')
    _, report = run_guard(tmp_path)
    document = contract_document(report, "card")
    document["contracts"][0].update(returns="none", auditCalls=True, parameters={})
    status, initial = run_guard(tmp_path, reviews=document)
    assert status == 1
    assert any(error["reason"] == "unused-contract" for error in initial["reviewErrors"])
    body = review_document(report, report["entries"])
    body["contracts"] = document["contracts"]
    body["dependencySets"].update(document["dependencySets"])
    for record in body["reviews"]:
        record["requiresContracts"] = [{key: document["contracts"][0][key]
                                        for key in ("file", "definitionRange", "definitionSha256")}]
    assert run_guard(tmp_path, reviews=body)[0] == 0
    (main.parent / "later.js").write_text('import {card} from "./main.js"; card(raw);')
    status, changed = run_guard(tmp_path, reviews=body)
    assert status == 1
    assert not changed["reviewErrors"]
    assert any(entry["kind"] == "contract-call" and not entry.get("review")
               for entry in changed["entries"])

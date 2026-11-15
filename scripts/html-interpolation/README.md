# HTML interpolation gate

`scripts/check` and `npm run check:html` scan every JavaScript module below
`marvis/static`. Install the locked development dependencies with `npm ci`.
The scanner parses source; it never imports or executes application modules.
It is development tooling and adds no browser/runtime dependency.

The finite automatic proof recognizes actual lexical bindings, the inspected
five-character encoder body, limited numeric expressions and recursively safe
compositions. It retains text, quoted-attribute, URL, style, RCDATA and other
HTML contexts. An HTML encoder alone does not prove a URL or CSS value safe.
Unsupported expressions stay pending. Parse and dependency errors also fail.

`reviews.json` records individual reviewed expressions, their exact context,
expression/owner/file SHA-256 and recursively referenced source dependencies.
Each reason describes the value producer and its transformations. A review
cannot approve the rest of a file or hide nested callback templates. These
records include explicit exclusions for computed writes to ordinary data
objects; those exclusions do not certify arbitrary object-key behavior.

Functions accepting authored HTML, raw attributes or renderer callbacks have
binding-specific input contracts. `auditCalls: true` requires a separate exact
review of every statically bound call and escaping reference; `returns: none`
grants no safe-HTML result capability. Conditional body reviews name their
required contracts, so deleting the call audit cannot leave the body approved.
An uncalled exported helper can retain a body-dependent contract to ensure its
first future caller is audited. Namespace, dynamic and star-export access to
contracted modules is blocked where argument bindings cannot be enumerated.

To investigate a failure:

```bash
node scripts/check_html_interpolation.mjs \
  --reviews scripts/html-interpolation/reviews.json \
  --inventory /tmp/marvis-html-inventory.json
```

The inventory contains exact findings, bindings and dependency snapshots.
`--inventory-only` is for discovery: it may exit successfully while `ok` is
false; never use that option as a gate.

For an ordinary data value, encode it at the output boundary and validate URL
or CSS policy where needed. For intentional markup, inspect its complete
producer, current callers, context and nested callbacks. Update only the
reviewed records using the new inventory identities, retaining specific
reasons and required contracts. A dependency change also requires reviewing
its effect; do not bulk refresh hashes or approve the inventory as a baseline.
Missing, duplicate, stale and unused records fail the gate.

Run `pytest -q tests/test_html_interpolation_guard.py` in the project's Python
environment when changing the engine. Tests include encoder shadowing and
mutation, intrinsic mutation, unsafe contexts, exact-review invalidation,
callback escapes, newly added callers and missing required contracts.

This is a conservative finite source check plus explicit code review, not a
complete JavaScript information-flow analyzer, general sanitizer, sandbox or
proof of backend authorization. Source-authored static HTML and approved
records remain code-review responsibilities. CSP and actual DOM/browser
checks are complementary evidence. `automaticPass` can overlap `reviewedPass`
when an exact review also lets a containing composition be proved; use the
entry flags for disjoint counts rather than adding those two totals.

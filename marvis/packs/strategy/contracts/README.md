# Strategy declaration sources

These three files own the generated strategy declarations:

- `versions.json`: schema IDs and the Python module names that publish them. Each literal value appears once in this catalogue. Existing imports and public constant names stay valid. Two existing Python aliases are checked against their governed source constants.
- `fragments.json`: explicitly shared schema contracts. These are authoring fragments, not runtime JSON Schema references.
- `manifest.source.json`: tool declarations and their differences. The generated `../manifest.json` remains a standalone plugin manifest.

Run from the repository root:

```bash
conda run -n py_313 python scripts/generate_strategy_contracts.py --write
conda run -n py_313 python scripts/generate_strategy_contracts.py --check
```

`scripts/check` runs the check by default. A source or generated-output change must be committed together. Generation is a development command; application startup and installed wheels do not read this directory or run the generator.

## Authoring rules

Use a whole-value reference where a shared contract applies:

```json
{
  "artifact_id": {"$use": "sha256"},
  "schema_version": {"const": {"$version": "STRATEGY_SAMPLE_DESIGN_V1"}}
}
```

`$use` and `$version` cannot have sibling keys. Expansion preserves ordinary JSON Schema `$ref`, property order, required-field order, nullability, bounds and `additionalProperties` exactly. It returns independent JSON trees for each occurrence. Unknown/cyclic references, duplicate keys, nonfinite values and uncatalogued strategy schema IDs are rejected.

Shared fragments express a shared contract, not merely coincidentally equal bytes. If one consumer's contract diverges, give it a distinct fragment or spell out the changed schema. Do not add generic overlay merging or silently supply default fields. Dataset, membership, artifact and lifecycle identities remain separate contracts.

Python generation updates only the string expression of each catalogue-listed module assignment. It preserves the surrounding code, comments, existing aliases and function bodies. A new/missing/duplicate assignment or changed alias target fails the check until explicitly added to the catalogue. No pack module is executed by generation; the completed manifest is validated using the runtime parser and JSON Schema dialect before any output is written.

Schema IDs are immutable compatibility identities. For a new schema, add a new catalogue entry and deliberately select the new ID in the relevant bindings and manifest source; retain old entries still consumed by readers. Do not rename an existing schema value to masquerade as a new compatible version. Producer versions and domain implementation logic remain with their existing owners; changing a declaration does not establish that the implementation supports it.

## Migration boundary

The initial migration owns 191 literal assignments and two existing aliases across 74 modules, plus all 73 strategy schema IDs used by the 67-tool manifest. The catalogue contains 182 distinct IDs, including IDs that occur only in that manifest. The generated manifest changed whitespace only: all tool metadata and all 134 input/output schemas are unchanged. Builtin manifest storage and tool receipt hashes use parsed declarations, so this formatting change does not alter their contract identity.

The 17 shared fragments cover hashes, basic scalar bounds, the exact reference shapes, sample-design controls and the existing evidence-only policy. The generated manifest is checked in for runtime and packaging consumers. This removes duplicate manual ownership; it does not eliminate generated declaration lines from the repository or rewrite historical artifacts.

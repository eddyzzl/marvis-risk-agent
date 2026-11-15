#!/usr/bin/env python3
"""Generate strategy declarations from the checked-in contract catalogue.

The runtime still reads plain manifest.json and ordinary Python constants. This
build-time expander never executes a pack, changes domain logic or resolves a
JSON Schema $ref; $use/$version exist only in the authoring sources.
"""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACK = Path('marvis/packs/strategy')
SOURCE = PACK / 'contracts'


class ContractSourceError(ValueError):
    """An ambiguous source or undeclared generated assignment."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractSourceError(f'duplicate contract key: {key}')
        result[key] = value
    return result


def read_json(path: Path) -> Any:
    def nonfinite(value):
        raise ContractSourceError(f'nonfinite contract value: {value}')
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique_object,
                      parse_constant=nonfinite)


def format_json(value: Any, depth: int = 0) -> str:
    """Deterministic, readable JSON; bounded leaf objects stay on one line."""

    compact = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(', ', ': '))
    if not isinstance(value, (dict, list)) or not value:
        return compact
    children = list(value.values()) if isinstance(value, dict) else value
    if all(not isinstance(item, (dict, list)) for item in children) and len(compact) + 2 * depth <= 110:
        return compact
    prefix = '  ' * (depth + 1)
    if isinstance(value, dict):
        items = [prefix + json.dumps(key, ensure_ascii=False) + ': ' + format_json(item, depth + 1)
                 for key, item in value.items()]
        return '{\n' + ',\n'.join(items) + '\n' + '  ' * depth + '}'
    return '[\n' + ',\n'.join(prefix + format_json(item, depth + 1) for item in value) + '\n' + '  ' * depth + ']'


def expand(value: Any, *, fragments: dict, versions: dict, stack: tuple[str, ...] = ()) -> Any:
    """Expand whole-value references, keeping existing JSON Schema $ref intact."""

    if isinstance(value, dict):
        if '$use' in value:
            if set(value) != {'$use'} or not isinstance(value['$use'], str):
                raise ContractSourceError('$use must be an isolated string reference')
            name = value['$use']
            if name not in fragments:
                raise ContractSourceError(f'unknown fragment: {name}')
            if name in stack:
                raise ContractSourceError('fragment cycle: ' + ' -> '.join((*stack, name)))
            return expand(fragments[name], fragments=fragments, versions=versions, stack=(*stack, name))
        if '$version' in value:
            if set(value) != {'$version'} or not isinstance(value['$version'], str):
                raise ContractSourceError('$version must be an isolated string reference')
            name = value['$version']
            if name not in versions:
                raise ContractSourceError(f'unknown schema version: {name}')
            return versions[name]
        return {key: expand(item, fragments=fragments, versions=versions, stack=stack)
                for key, item in value.items()}
    if isinstance(value, list):
        return [expand(item, fragments=fragments, versions=versions, stack=stack) for item in value]
    if isinstance(value, str) and re.fullmatch(r'strategy[.-][\w.-]+\.v[0-9]+', value):
        raise ContractSourceError(f'strategy version must use the catalogue: {value}')
    return value


def _module_path(filename: str) -> Path:
    path = Path(filename)
    if path.is_absolute() or path.suffix != '.py' or any(part in {'..', '.'} for part in path.parts):
        raise ContractSourceError(f'invalid generated module: {filename}')
    if not path.parts or path.as_posix() != filename:
        raise ContractSourceError(f'invalid generated module: {filename}')
    return PACK / path


def _version_assignments(source: str) -> dict[str, ast.Assign | ast.AnnAssign]:
    result = {}
    for node in ast.parse(source).body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = [item.id for item in targets if isinstance(item, ast.Name) and 'SCHEMA_VERSION' in item.id]
        if names and (len(targets) != 1 or len(names) != 1):
            raise ContractSourceError('schema versions require a single named assignment')
        for name in names:
            if name in result:
                raise ContractSourceError(f'duplicate schema version assignment: {name}')
            result[name] = node
    return result


def render_python_versions(source: bytes, bindings: dict, aliases: dict, versions: dict) -> bytes:
    """Update only declared literal expressions, preserving every other byte."""

    text = source.decode('utf-8')
    nodes = _version_assignments(text)
    if set(nodes) != set(bindings) | set(aliases) or set(bindings) & set(aliases):
        raise ContractSourceError('schema version assignment coverage changed')
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    edits = []
    for name, key in bindings.items():
        if key not in versions:
            raise ContractSourceError(f'unknown schema version: {key}')
        value = nodes[name].value
        if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
            raise ContractSourceError(f'generated version must remain a string literal: {name}')
        if value.value != versions[key]:
            start = offsets[value.lineno - 1] + value.col_offset
            end = offsets[value.end_lineno - 1] + value.end_col_offset
            edits.append((start, end, json.dumps(versions[key], ensure_ascii=False).encode('utf-8')))
    for name, alias in aliases.items():
        if not isinstance(alias, dict) or set(alias) != {'target', 'version'} or alias['version'] not in versions:
            raise ContractSourceError(f'invalid schema alias: {name}')
        value = nodes[name].value
        if not isinstance(value, ast.Name) or value.id != alias['target']:
            raise ContractSourceError(f'schema alias target changed: {name}')
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    compile(source, '<generated-schema-versions>', 'exec')
    return source


def _resolve_alias(root: Path, filename: str, name: str, bindings: dict, aliases: dict, seen=()):
    key = (filename, name)
    if key in seen:
        raise ContractSourceError(f'schema alias cycle: {key}')
    if name in bindings.get(filename, {}):
        return bindings[filename][name]
    if name in aliases.get(filename, {}):
        target = aliases[filename][name]['target']
        return _resolve_alias(root, filename, target, bindings, aliases, (*seen, key))
    source = (root / _module_path(filename)).read_text(encoding='utf-8')
    for node in ast.parse(source).body:
        if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or '').startswith('marvis.packs.strategy.'):
            for entry in node.names:
                if (entry.asname or entry.name) == name:
                    module = node.module.removeprefix('marvis.packs.strategy.').replace('.', '/') + '.py'
                    return _resolve_alias(root, module, entry.name, bindings, aliases, (*seen, key))
    raise ContractSourceError(f'schema alias source not governed: {key}')


def generate(root: Path = ROOT) -> dict[Path, bytes]:
    catalogue = read_json(root / SOURCE / 'versions.json')
    if not isinstance(catalogue, dict) or set(catalogue) != {'format_version', 'versions', 'python_bindings', 'python_aliases'} or catalogue['format_version'] != 1:
        raise ContractSourceError('unsupported version catalogue')
    versions, bindings, aliases = (catalogue[name] for name in ('versions', 'python_bindings', 'python_aliases'))
    if not all(isinstance(value, dict) for value in (versions, bindings, aliases)):
        raise ContractSourceError('version catalogue mappings are required')
    if any(not isinstance(key, str) or not key.isidentifier() or not isinstance(value, str) or not value
           for key, value in versions.items()) or len(set(versions.values())) != len(versions):
        raise ContractSourceError('schema version names and values must be unique strings')
    fragments = read_json(root / SOURCE / 'fragments.json')
    if not isinstance(fragments, dict):
        raise ContractSourceError('contract fragments must be an object')
    # Validate every definition, including currently unused ones.
    for name in fragments:
        expand({'$use': name}, fragments=fragments, versions=versions)
    manifest = expand(read_json(root / SOURCE / 'manifest.source.json'), fragments=fragments, versions=versions)
    outputs = {PACK / 'manifest.json': (format_json(manifest) + '\n').encode('utf-8')}
    governed = set(bindings) | set(aliases)
    found = {str(path.relative_to(root / PACK)) for path in (root / PACK).rglob('*.py')
             if _version_assignments(path.read_text(encoding='utf-8'))}
    if governed != found:
        raise ContractSourceError(f'schema module coverage changed: {sorted(governed ^ found)}')
    for filename in sorted(governed):
        path = _module_path(filename)
        if not isinstance(bindings.get(filename, {}), dict) or not isinstance(aliases.get(filename, {}), dict):
            raise ContractSourceError(f'invalid module bindings: {filename}')
        outputs[path] = render_python_versions((root / path).read_bytes(), bindings.get(filename, {}), aliases.get(filename, {}), versions)
        for name, alias in aliases.get(filename, {}).items():
            resolved = _resolve_alias(root, filename, name, bindings, aliases)
            if resolved != alias['version']:
                raise ContractSourceError(f'schema alias version changed: {filename}:{name}')
    return outputs


def validate_manifest(content: bytes) -> None:
    """Use the runtime's parser and schema dialect before publishing output."""

    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError
    from marvis.plugins.errors import ManifestError
    from marvis.plugins.manifest import parse_manifest

    try:
        manifest = parse_manifest(json.loads(content), builtin=True)
        for tool in manifest.tools:
            Draft202012Validator.check_schema(tool.input_schema)
            Draft202012Validator.check_schema(tool.output_schema)
    except (SchemaError, ManifestError) as error:
        raise ContractSourceError(f'generated manifest is invalid: {error}') from error


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Check generated declarations without writing (default).')
    mode.add_argument('--write', action='store_true', help='Write generated manifest and changed version literals.')
    args = parser.parse_args(argv)
    try:
        outputs = generate()
        validate_manifest(outputs[PACK / 'manifest.json'])
        changed = [path for path, content in outputs.items()
                   if not (ROOT / path).is_file() or (ROOT / path).read_bytes() != content]
        if args.write:
            for path in changed:
                (ROOT / path).write_bytes(outputs[path])
        elif changed:
            print('Generated strategy declarations drifted; run scripts/generate_strategy_contracts.py --write:', file=sys.stderr)
            for path in changed:
                print(path, file=sys.stderr)
            return 1
        print(f'Strategy contracts: {len(outputs) - 1} Python modules and manifest checked; {len(changed)} ' + ('written.' if args.write else 'drifted.'))
        return 0
    except (ContractSourceError, OSError, SyntaxError, UnicodeError, json.JSONDecodeError) as error:
        print(f'Strategy contract generation failed: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())

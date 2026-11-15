"""Generated contract drift and runtime schema/constant consumption."""

import ast
import importlib
import json
import shutil
import subprocess
import sys

import pytest

from marvis.plugins.loader import load_manifest
from marvis.plugins.manifest import manifest_to_dict, parse_manifest
from scripts.generate_strategy_contracts import (
    ContractSourceError,
    PACK,
    ROOT,
    SOURCE,
    expand,
    format_json,
    generate,
    read_json,
    render_python_versions,
    validate_manifest,
)


def test_checked_in_declarations_match_authoring_sources_and_runtime_contract():
    outputs = generate()
    for path, content in outputs.items():
        assert (ROOT / path).read_bytes() == content, f'Run the generator for {path}'
    raw = outputs[PACK / 'manifest.json']
    validate_manifest(raw)
    parsed = parse_manifest(json.loads(raw), builtin=True)
    loaded = load_manifest(ROOT / PACK, builtin=True)
    assert manifest_to_dict(parsed) == manifest_to_dict(loaded)
    assert len(parsed.tools) == len({tool.name for tool in parsed.tools})


def test_all_catalogued_constants_are_consumed_at_their_existing_python_names():
    catalogue = read_json(ROOT / SOURCE / 'versions.json')
    versions = catalogue['versions']
    for filename, bindings in catalogue['python_bindings'].items():
        module = importlib.import_module('marvis.packs.strategy.' + filename[:-3].replace('/', '.'))
        for name, key in bindings.items():
            assert getattr(module, name) == versions[key], (filename, name)
    for filename, aliases in catalogue['python_aliases'].items():
        module = importlib.import_module('marvis.packs.strategy.' + filename[:-3].replace('/', '.'))
        for name, alias in aliases.items():
            assert getattr(module, name) == versions[alias['version']] == getattr(module, alias['target'])


def test_fragment_expansion_keeps_local_schema_refs_and_independent_results():
    fragment = {'type': 'object', 'properties': {'id': {'$ref': '#/$defs/hash'}},
                'required': ['id'], 'additionalProperties': False}
    fragments = {'ref': fragment, 'array': {'type': 'array', 'items': {'$use': 'ref'}}}
    source = {'left': {'$use': 'array'}, 'right': {'$use': 'array'}, 'schema': {'$version': 'EXACT_V1'}}
    result = expand(source, fragments=fragments, versions={'EXACT_V1': 'strategy.exact.v1'})
    assert result['left']['items'] == fragment and result['schema'] == 'strategy.exact.v1'
    assert result['left']['items']['properties']['id'] == {'$ref': '#/$defs/hash'}
    result['left']['items']['required'].append('mutated')
    assert result['right']['items']['required'] == fragment['required'] == ['id']
    assert source['left'] == {'$use': 'array'}


@pytest.mark.parametrize('value, fragments, versions, match', [
    ({'$use': 'absent'}, {}, {}, 'unknown fragment'),
    ({'$version': 'absent'}, {}, {}, 'unknown schema version'),
    ({'$use': 'x', 'required': []}, {'x': {}}, {}, 'isolated'),
    ({'$version': 'x', 'default': None}, {}, {'x': 'strategy.x.v1'}, 'isolated'),
    ({'$use': []}, {}, {}, 'isolated'),
    ({'$use': 'a'}, {'a': {'$use': 'b'}, 'b': {'$use': 'a'}}, {}, 'cycle'),
    ('strategy.unguarded.v1', {}, {}, 'catalogue'),
])
def test_authoring_errors_cannot_silently_expand(value, fragments, versions, match):
    with pytest.raises(ContractSourceError, match=match):
        expand(value, fragments=fragments, versions=versions)


@pytest.mark.parametrize('raw', ['{"x": 1, "x": 2}', '{"x": NaN}', '{"x": Infinity}'])
def test_source_parser_rejects_ambiguous_or_nonfinite_json(tmp_path, raw):
    path = tmp_path / 'source.json'
    path.write_text(raw)
    with pytest.raises(ContractSourceError):
        read_json(path)


def test_version_generation_changes_only_the_declared_utf8_literal():
    source = '标签 = "中文"; SCHEMA_VERSION = ("strategy.old.v1")  # keep\n\ndef compute(x):\n    return x * 2\n'.encode()
    actual = render_python_versions(source, {'SCHEMA_VERSION': 'CURRENT'}, {}, {'CURRENT': 'strategy.new.v2'})
    assert actual == source.replace(b'strategy.old.v1', b'strategy.new.v2')
    assert ast.dump(ast.parse(actual).body[-1]) == ast.dump(ast.parse(source).body[-1])
    assert render_python_versions(actual, {'SCHEMA_VERSION': 'CURRENT'}, {}, {'CURRENT': 'strategy.new.v2'}) == actual


@pytest.mark.parametrize('source, bindings, aliases, match', [
    ('SCHEMA_VERSION="one"\nNEW_SCHEMA_VERSION="two"\n', {'SCHEMA_VERSION': 'V'}, {}, 'coverage'),
    ('SCHEMA_VERSION=make_version()\n', {'SCHEMA_VERSION': 'V'}, {}, 'string literal'),
    ('SCHEMA_VERSION="one"\nSCHEMA_VERSION="two"\n', {'SCHEMA_VERSION': 'V'}, {}, 'duplicate'),
    ('A_SCHEMA_VERSION=SCHEMA_VERSION="one"\n', {'SCHEMA_VERSION': 'V'}, {}, 'single named'),
    ('SCHEMA_VERSION=OTHER\n', {}, {'SCHEMA_VERSION': {'target': 'EXPECTED', 'version': 'V'}}, 'target changed'),
])
def test_version_generation_refuses_unreviewed_assignment_changes(source, bindings, aliases, match):
    with pytest.raises(ContractSourceError, match=match):
        render_python_versions(source.encode(), bindings, aliases, {'V': 'strategy.v1'})


def _fixture_root(tmp_path):
    pack = tmp_path / PACK
    pack.mkdir(parents=True)
    catalogue = read_json(ROOT / SOURCE / 'versions.json')
    # Small complete project, so no current checkout mutation is required.
    (pack / 'sample.py').write_text('SCHEMA_VERSION = "strategy.old.v1"\n')
    sources = tmp_path / SOURCE
    sources.mkdir()
    catalogue['versions'] = {'V': 'strategy.new.v2'}
    catalogue['python_bindings'] = {'sample.py': {'SCHEMA_VERSION': 'V'}}
    catalogue['python_aliases'] = {}
    (sources / 'versions.json').write_text(json.dumps(catalogue))
    (sources / 'fragments.json').write_text('{}')
    (sources / 'manifest.source.json').write_text('{"schema_version":{"$version":"V"}}')
    return pack, sources


def test_generate_is_read_only_and_detects_unregistered_modules(tmp_path):
    pack, _ = _fixture_root(tmp_path)
    before = (pack / 'sample.py').read_bytes()
    outputs = generate(tmp_path)
    assert (pack / 'sample.py').read_bytes() == before
    assert b'strategy.new.v2' in outputs[PACK / 'sample.py']
    (pack / 'extra.py').write_text('EXTRA_SCHEMA_VERSION = "unregistered"\n')
    with pytest.raises(ContractSourceError, match='module coverage changed'):
        generate(tmp_path)


def test_generate_rejects_source_escape_and_dangling_alias(tmp_path):
    _, sources = _fixture_root(tmp_path)
    catalogue = read_json(sources / 'versions.json')
    catalogue['python_bindings']['../escaped.py'] = {'SCHEMA_VERSION': 'V'}
    (sources / 'versions.json').write_text(json.dumps(catalogue))
    with pytest.raises(ContractSourceError):
        generate(tmp_path)
    catalogue['python_bindings'] = {'sample.py': {}}
    catalogue['python_aliases'] = {'sample.py': {'SCHEMA_VERSION': {'target': 'ABSENT', 'version': 'V'}}}
    (tmp_path / PACK / 'sample.py').write_text('SCHEMA_VERSION = ABSENT\n')
    (sources / 'versions.json').write_text(json.dumps(catalogue))
    with pytest.raises(ContractSourceError, match='not governed'):
        generate(tmp_path)


def test_generated_manifest_uses_runtime_schema_validation():
    manifest = json.loads((ROOT / PACK / 'manifest.json').read_text())
    manifest['tools'][0]['input_schema']['type'] = 'not-a-schema-type'
    with pytest.raises(ContractSourceError, match='generated manifest is invalid'):
        validate_manifest(json.dumps(manifest).encode())


def test_cli_check_and_write_are_deterministic_and_do_not_rewrite_pack_code(tmp_path):
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    shutil.copyfile(ROOT / 'scripts/generate_strategy_contracts.py', scripts / 'generate_strategy_contracts.py')
    # Real runtime parser/schema check imports the installed checkout in this
    # subprocess. All generated source/output paths remain in the temp root.
    pack, sources = _fixture_root(tmp_path)
    manifest = json.loads((ROOT / PACK / 'manifest.json').read_text())
    catalogue = read_json(ROOT / SOURCE / 'versions.json')
    catalogue['python_bindings'] = {'sample.py': {'SCHEMA_VERSION': 'STRATEGY_SAMPLE_DESIGN_V1'}}
    catalogue['python_aliases'] = {}
    (sources / 'versions.json').write_text(json.dumps(catalogue))
    shutil.copyfile(ROOT / SOURCE / 'fragments.json', sources / 'fragments.json')
    shutil.copyfile(ROOT / SOURCE / 'manifest.source.json', sources / 'manifest.source.json')
    import os
    env = {**os.environ, 'PYTHONPATH': str(ROOT)}
    command = [sys.executable, str(scripts / 'generate_strategy_contracts.py')]
    checked = subprocess.run([*command, '--check'], env=env, capture_output=True, text=True, timeout=30)
    assert checked.returncode == 1 and not (pack / 'manifest.json').exists()
    written = subprocess.run([*command, '--write'], env=env, capture_output=True, text=True, timeout=30)
    assert written.returncode == 0, written.stdout + written.stderr
    assert json.loads((pack / 'manifest.json').read_text()) == manifest
    content = (pack / 'manifest.json').read_bytes()
    checked = subprocess.run([*command, '--check'], env=env, capture_output=True, text=True, timeout=30)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert (pack / 'manifest.json').read_bytes() == content
    assert (pack / 'sample.py').read_text() == 'SCHEMA_VERSION = "strategy.sample-design.v1"\n'


def test_formatter_round_trips_unicode_order_and_existing_schema_refs():
    source = {'中文': {'enum': ['a', 'b']}, 'schema': {'$ref': '#/$defs/x'}, 'empty': {}}
    output = format_json(source)
    assert json.loads(output) == source
    assert list(json.loads(output)) == list(source)
    assert format_json(json.loads(output)) == output


def test_local_check_runs_generation_gate_and_propagates_drift(tmp_path):
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    shutil.copyfile(ROOT / 'scripts/check', scripts / 'check')
    # Controlled generator exercises the real shell gate without duplicating
    # catalogue expansion tests or building an unrelated runtime in this fixture.
    (scripts / 'generate_strategy_contracts.py').write_text(
        'import sys\nassert sys.argv[1:] == ["--check"]\nraise SystemExit(1)\n'
    )
    import os
    env = {**os.environ, 'PYTHON': sys.executable}
    command = ['bash', str(scripts / 'check'), '--skip-pytest', '--skip-ruff',
               '--skip-node', '--skip-diff', '--skip-bandit']
    failed = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
    assert failed.returncode == 1 and 'generated strategy declarations' in failed.stdout
    skipped = subprocess.run([*command, '--skip-contracts'], env=env, capture_output=True, text=True, timeout=30)
    assert skipped.returncode == 0

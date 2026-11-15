"""Project-context receipt isolation, frozen loader errors and report consumers."""

from collections import Counter
from copy import copy, deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import pickle
from types import SimpleNamespace

import pytest

from marvis.packs.strategy.errors import StrategyError
import marvis.packs.strategy.project_context_tools as context_tools
import marvis.packs.strategy.report_bundle_adapters as adapters
from marvis.packs.strategy.report_bundle import StrategyReportBundleError
from marvis.packs.strategy.report_projection_session import (
    AuthenticatedProjectContext,
    ProjectionReadSession,
)
from test_strategy_project_context_tool import _setup as context_setup
from test_strategy_report_projection_session import (
    _projection_kwargs,
    _sources,
)
import test_strategy_report_bundle_tools as report_fixtures
from test_strategy_impact_cube_tools import _setup_native


def _materialized_context(tmp_path):
    fx = context_setup(tmp_path)
    context_tools.run_materialize_project_context(fx['request'], fx['ctx'], fx['runtime'])
    return fx


def _legacy_loader():
    frozen = json.loads((Path(__file__).parent / 'fixtures/project_context_loader_before_h1.json').read_text())
    namespace = dict(vars(context_tools))
    exec(compile('\n\n'.join(frozen['functions'].values()), '<frozen-before-H1>', 'exec'), namespace)
    return namespace['load_current_strategy_project_context_artifact']


def _project(sources, session):
    kwargs = _projection_kwargs(sources)
    kwargs.pop('project_context')
    return adapters.build_strategy_report_bundle_source_inputs_from_session(
        session=session, project_context_value=sources.project_context_projection,
        impact_cube_value=sources.impact_cube_projection, **kwargs,
    )


def _failure(call):
    try:
        call()
    except Exception as error:
        cause = error.__cause__
        return type(error), str(error), None if cause is None else (type(cause), str(cause))
    raise AssertionError('mutated source was accepted')


@pytest.mark.parametrize('mutation', ['none', 'bytes', 'hash', 'kind', 'origin', 'provenance', 'symlink'])
def test_capture_preserves_frozen_loader_output_and_errors(tmp_path, mutation):
    fx = _materialized_context(tmp_path)
    runtime, task_id = fx['runtime'], fx['task'].id
    before = _legacy_loader()(runtime, task_id=task_id)
    record = runtime.task_artifacts.get_for_task(task_id, before.artifact_id)
    if mutation == 'bytes':
        before.artifact_path.write_bytes(before.artifact_path.read_bytes() + b'\n')
    elif mutation == 'symlink':
        target = before.artifact_path.with_suffix('.captured')
        before.artifact_path.rename(target)
        before.artifact_path.symlink_to(target)
    elif mutation in {'hash', 'kind', 'origin', 'provenance'}:
        column, value = {
            'hash': ('content_hash', '0' * 64),
            'kind': ('kind', 'wrong-kind'),
            'origin': ('origin_tool', 'wrong-origin'),
            'provenance': ('provenance_json', json.dumps({**record['provenance'], 'task_id': 'another-task'})),
        }[mutation]
        with runtime.task_artifacts.transaction() as conn:
            conn.execute('DROP TRIGGER trg_task_artifacts_immutable_update')
            conn.execute(f'UPDATE task_artifacts SET {column} = ? WHERE id = ?', (value, before.artifact_id))
            conn.commit()
    with ProjectionReadSession(runtime, task_id=task_id) as session:
        if mutation == 'none':
            receipt = session.authenticate_project_context()
            actual = session.project_context_binding(receipt)
            assert vars(actual) == vars(before)
            assert vars(context_tools.load_current_strategy_project_context_artifact(runtime, task_id=task_id)) == vars(before)
        else:
            expected = _failure(lambda: _legacy_loader()(runtime, task_id=task_id))
            assert _failure(session.authenticate_project_context) == expected
            assert _failure(lambda: context_tools.load_current_strategy_project_context_artifact(runtime, task_id=task_id)) == expected


def test_missing_context_stays_missing_and_each_request_reauthenticates(tmp_path):
    fx = context_setup(tmp_path)
    with ProjectionReadSession(fx['runtime'], task_id=fx['task'].id) as session:
        assert session.authenticate_project_context() is None
        assert _legacy_loader()(fx['runtime'], task_id=fx['task'].id) is None
    context_tools.run_materialize_project_context(fx['request'], fx['ctx'], fx['runtime'])
    with ProjectionReadSession(fx['runtime'], task_id=fx['task'].id) as session:
        receipt = session.authenticate_project_context()
        binding = session.project_context_binding(receipt)
        binding.artifact_path.write_bytes(binding.artifact_path.read_bytes() + b'\n')
        assert session.project_context_binding(receipt).revision == binding.revision
        with pytest.raises(StrategyError, match='bytes'):
            session.authenticate_project_context()
    with ProjectionReadSession(fx['runtime'], task_id=fx['task'].id) as later:
        with pytest.raises(StrategyError, match='bytes'):
            later.authenticate_project_context()


def test_context_receipt_is_opaque_session_bound_and_deeply_immutable(tmp_path):
    fx = _materialized_context(tmp_path)
    session = ProjectionReadSession(fx['runtime'], task_id=fx['task'].id)
    receipt = session.authenticate_project_context()
    binding = session.project_context_binding(receipt)
    expected = deepcopy(vars(binding))
    snapshot = session._registered[id(receipt)][1]
    assert hashlib.sha256(snapshot.raw).hexdigest() == binding.artifact_content_hash
    assert snapshot.record['id'] == binding.artifact_id
    assert snapshot.expected_ref['expected_revision_id'] == binding.revision['revision_id']
    assert snapshot.context['read_mode'] == 'current_with_live_refs'
    binding.revision['state']['current_project_snapshot']['scope']['value'] = 'forged'
    binding.provenance['task_id'] = 'forged'
    assert vars(session.project_context_binding(receipt)) == expected
    with pytest.raises(TypeError):
        snapshot.binding['revision']['state']['current_project_snapshot']['scope']['value'] = 'forged'
    with pytest.raises(TypeError):
        snapshot.record['provenance']['task_id'] = 'forged'
    for value in [AuthenticatedProjectContext(session), replace(receipt), object.__new__(AuthenticatedProjectContext), {}, binding]:
        with pytest.raises(StrategyError, match='not registered'):
            session.project_context_binding(value)
    for operation in (copy, deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match='cannot be serialized'):
            operation(receipt)
    with ProjectionReadSession(fx['runtime'], task_id=fx['task'].id) as other:
        with pytest.raises(StrategyError, match='not registered'):
            other.project_context_binding(receipt)
    session.close()
    for operation in (session.authenticate_project_context, lambda: session.project_context_binding(receipt)):
        with pytest.raises(StrategyError, match='closed'):
            operation()


@pytest.mark.parametrize('mode', ['legacy', 'native', 'pool-impact'])
def test_report_projection_uses_captured_context_without_changing_output_or_combinations(tmp_path, monkeypatch, mode):
    if mode == 'native':
        def native_setup(path):
            fx = _setup_native(path)
            return {**fx, 'sample_ref': fx['impact_request']['sample_design_ref']}
        monkeypatch.setattr(report_fixtures, '_cube_setup', native_setup)
    fixture = (report_fixtures._setup if mode == 'pool-impact' else report_fixtures._setup_impact_cube_report)(tmp_path)
    with ProjectionReadSession(fixture['runtime'], task_id=fixture['task'].id) as session:
        sources = _sources(fixture, session)
        expected = adapters.build_strategy_report_bundle_source_inputs(
            **_projection_kwargs(sources), impact_cube=sources.impact_cube,
        )
        counts = Counter()
        validate = adapters._authenticated_project_context
        combine = adapters._require_same_task

        def counted_validate(value):
            counts['same_value'] += 1
            return validate(value)

        def counted_combine(*args, **kwargs):
            counts['combination'] += 1
            return combine(*args, **kwargs)

        monkeypatch.setattr(adapters, '_authenticated_project_context', counted_validate)
        monkeypatch.setattr(adapters, '_require_same_task', counted_combine)
        assert json.dumps(_project(sources, session), ensure_ascii=False) == json.dumps(expected, ensure_ascii=False)
        combination_count = counts['combination']
        assert combination_count > 0 and counts['same_value'] == 0
        # Legacy views and projected JSON cannot change captured context.
        sources.project_context.revision['state']['current_project_snapshot']['scope']['value'] = 'forged'
        sources.project_context.provenance['task_id'] = 'forged'
        output = _project(sources, session)
        assert output == expected
        output.clear()
        assert _project(sources, session) == expected
        assert counts == {'combination': 3 * combination_count}
        with pytest.raises(StrategyError, match='snapshot_id does not match content'):
            adapters.build_strategy_report_bundle_source_inputs(
                **_projection_kwargs(sources), impact_cube=sources.impact_cube,
            )
        kwargs = _projection_kwargs(sources)
        kwargs.pop('project_context')
        kwargs['sample_design'] = replace(sources.sample_design, task_id='different-task')
        with pytest.raises(StrategyReportBundleError, match='task'):
            adapters.build_strategy_report_bundle_source_inputs_from_session(
                session=session, project_context_value=sources.project_context_projection,
                impact_cube_value=sources.impact_cube_projection, **kwargs,
            )
        with pytest.raises(StrategyReportBundleError, match='only its project-context receipt'):
            adapters.build_strategy_report_bundle_source_inputs_from_session(
                session=session, project_context_value=sources.project_context_projection,
                **_projection_kwargs(sources),
            )
        with pytest.raises(StrategyError, match='registered read session'):
            adapters.build_strategy_report_bundle_source_inputs_from_session(
                session=SimpleNamespace(project_context_binding=lambda _: sources.project_context),
                project_context_value=sources.project_context_projection, **kwargs,
            )


@pytest.mark.parametrize('boundary', ['render', 'registration'])
def test_report_rechecks_context_bytes_and_rolls_back_at_each_publication_boundary(tmp_path, monkeypatch, boundary):
    fixture = report_fixtures._setup(tmp_path)
    binding = context_tools.load_current_strategy_project_context_artifact(
        fixture['runtime'], task_id=fixture['task'].id,
    )
    if boundary == 'render':
        original = report_fixtures.report_tools.render_strategy_report_bundle

        def tamper(*args, **kwargs):
            result = original(*args, **kwargs)
            binding.artifact_path.write_bytes(b'{}')
            return result

        monkeypatch.setattr(report_fixtures.report_tools, 'render_strategy_report_bundle', tamper)
    else:
        repository = fixture['runtime'].task_artifacts
        original = repository.register_on_connection

        def tamper(*args, **kwargs):
            result = original(*args, **kwargs)
            binding.artifact_path.write_bytes(b'{}')
            return result

        monkeypatch.setattr(repository, 'register_on_connection', tamper)
    with pytest.raises(StrategyError, match='artifact.*bytes'):
        report_fixtures._run(fixture)
    assert report_fixtures._report_rows(fixture) == []
    assert report_fixtures._audit_rows(fixture) == []
    report_root = fixture['settings'].tasks_dir / fixture['task'].id / 'strategy_reports'
    assert not list(report_root.rglob('report.*'))

"""Share immutable runtime originals across their independent consumers.

Fixtures are registered once by conftest, rather than imported into each test
module. Both normal and explicit-refit archives live for the whole pytest
session; tests that mutate evidence copy it to their own temporary directory.
"""

import pytest


@pytest.fixture(scope="session")
def core_originals(tmp_path_factory):
    from tests.support.runtime_archive_builders import build_core_originals

    return build_core_originals(tmp_path_factory)


@pytest.fixture(scope="session", params=["modeling", "monitoring", "strategy"])
def actual_archive(tmp_path_factory, request):
    from tests.support.runtime_archive_builders import build_actual_archive

    return build_actual_archive(tmp_path_factory, request.param)


@pytest.fixture(scope="session", params=["modeling", "monitoring"])
def actual_refit_archive(tmp_path_factory, request):
    from tests.support.runtime_archive_builders import build_actual_archive

    return build_actual_archive(tmp_path_factory, request.param, development_refit=True)

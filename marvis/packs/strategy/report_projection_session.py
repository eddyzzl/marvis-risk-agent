"""Request-local, identity-registered report source snapshots.

Only the governed loader can populate a session. A receipt is neither a public
Binding nor a serialized authorization. Its private snapshot describes captured
historical evidence; it never replaces the report's locked freshness rechecks.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any

from marvis.packs.strategy.errors import StrategyError
from marvis.packs.strategy.impact_cube_binding import (
    StrategyImpactCubeArtifactBinding,
    _capture_strategy_impact_cube_artifact,
)

from marvis.packs.strategy.project_context_tools import (
    StrategyProjectContextArtifactBinding,
    _capture_current_strategy_project_context_artifact,
)


_PROJECT_CONTEXT_PROJECTION_POLICY = "strategy-report-project-context-captured.v1"
_IMPACT_CUBE_PROJECTION_POLICY = "strategy-report-impact-cube-captured.v1"


@dataclass(frozen=True, slots=True, eq=False)
class AuthenticatedImpactCube:
    """Opaque receipt; construction alone never grants session membership."""

    _owner: object

    def __reduce__(self):
        raise TypeError("ImpactCube projection receipts cannot be serialized")


@dataclass(frozen=True, slots=True, eq=False)
class AuthenticatedProjectContext:
    """Opaque current-context receipt, registered only by its owning session."""

    _owner: object

    def __reduce__(self):
        raise TypeError("project-context projection receipts cannot be serialized")


@dataclass(frozen=True, slots=True)
class _ArtifactSnapshot:
    context: Mapping[str, Any]
    expected_ref: Mapping[str, Any]
    record: Mapping[str, Any]
    record_fingerprint: str
    provenance_fingerprint: str
    raw: bytes
    binding: Mapping[str, Any]


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if value is None or isinstance(value, (str, bool, int, float, bytes, Path)):
        return value
    raise TypeError("projection snapshot contains a non-JSON mutable value")


def _independent_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _independent_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_independent_json(item) for item in value]
    return value


class ProjectionReadSession:
    """One task/read scope with no cross-request cache or trust conversion."""

    def __init__(self, runtime, *, task_id: str):
        self._runtime = runtime
        self._context = _freeze({
            "task_id": task_id,
            "db_path": str(Path(runtime.settings.db_path).absolute()),
            "tasks_root": str(Path(runtime.settings.tasks_dir).absolute()),
            "datasets_root": str(Path(runtime.settings.datasets_dir).absolute()),
            "read_mode": "captured",
            "policy": _IMPACT_CUBE_PROJECTION_POLICY,
        })
        self._registered: dict[
            int, tuple[AuthenticatedImpactCube | AuthenticatedProjectContext, _ArtifactSnapshot]
        ] = {}
        self._closed = False

    def __enter__(self):
        self._require_open()
        return self

    def __exit__(self, *_exc):
        self.close()

    def __reduce__(self):
        raise TypeError("projection read sessions cannot be serialized")

    def close(self) -> None:
        self._registered.clear()
        self._closed = True

    def authenticate_project_context(self) -> AuthenticatedProjectContext | None:
        """Capture a current revision and live references using the governed loader.

        Inputs originate from private SQLite rows and parsed file bytes. No
        caller-owned Binding can be promoted into a registered receipt.
        """

        self._require_open()
        captured = _capture_current_strategy_project_context_artifact(
            self._runtime, task_id=self._context["task_id"],
        )
        if captured is None:
            return None
        binding, raw, record = captured
        if any(
            str(getattr(binding, field)) != self._context[field]
            for field in ("db_path", "tasks_root", "datasets_root")
        ):
            raise StrategyError("project-context projection read scope changed")
        snapshot = _ArtifactSnapshot(
            context=_freeze({
                **self._context,
                "policy": _PROJECT_CONTEXT_PROJECTION_POLICY,
                "read_mode": "current_with_live_refs",
                "schema_version": binding.revision["schema_version"],
                "artifact_schema_version": binding.provenance["schema_version"],
            }),
            expected_ref=_freeze({
                "artifact_id": binding.artifact_id,
                "expected_artifact_content_hash": binding.artifact_content_hash,
                "expected_revision": binding.revision["revision"],
                "expected_revision_id": binding.revision["revision_id"],
                "expected_state_hash": binding.revision["state_hash"],
            }),
            record=_freeze(record),
            record_fingerprint=hashlib.sha256(
                json.dumps(record, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("utf-8")
            ).hexdigest(),
            provenance_fingerprint=hashlib.sha256(
                json.dumps(binding.provenance, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("utf-8")
            ).hexdigest(),
            raw=raw,
            binding=_freeze(vars(binding)),
        )
        value = AuthenticatedProjectContext(self)
        self._registered[id(value)] = (value, snapshot)
        return value

    def project_context_binding(
        self, value: AuthenticatedProjectContext,
    ) -> StrategyProjectContextArtifactBinding:
        """Return a fresh legacy view; only the registered receipt conveys trust."""

        self._require_open()
        entry = self._registered.get(id(value))
        if (
            type(value) is not AuthenticatedProjectContext
            or getattr(value, "_owner", None) is not self
            or entry is None
            or entry[0] is not value
        ):
            raise StrategyError("project-context projection receipt is not registered in this session")
        return StrategyProjectContextArtifactBinding(**_independent_json(entry[1].binding))

    def authenticate_impact_cube(
        self, ref: Mapping[str, Any],
    ) -> AuthenticatedImpactCube:
        """Load new private inputs, retain the full loader policy, then freeze."""

        self._require_open()
        # Accepted ref fields are immutable scalar identifiers/hashes. A
        # recursive pre-copy would introduce errors before the loader's checks.
        expected_ref = dict(ref)
        binding, raw, record = _capture_strategy_impact_cube_artifact(
            self._runtime,
            task_id=self._context["task_id"],
            **expected_ref,
        )
        if (
            str(binding.db_path) != self._context["db_path"]
            or str(binding.tasks_root) != self._context["tasks_root"]
            or str(Path(self._runtime.settings.datasets_dir).absolute())
            != self._context["datasets_root"]
        ):
            raise StrategyError("ImpactCube projection read scope changed")
        snapshot = _ArtifactSnapshot(
            context=_freeze({
                **self._context,
                "schema_version": binding.cube["schema_version"],
                "artifact_schema_version": binding.artifact_provenance["schema_version"],
                "producer_version": binding.artifact_provenance["producer_version"],
            }),
            expected_ref=_freeze(expected_ref),
            record=_freeze(record),
            record_fingerprint=hashlib.sha256(
                json.dumps(record, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("utf-8")
            ).hexdigest(),
            provenance_fingerprint=hashlib.sha256(
                binding.artifact_provenance_json.encode("utf-8")
            ).hexdigest(),
            raw=raw,
            binding=_freeze({
                "task_id": binding.task_id,
                "artifact_id": binding.artifact_id,
                "artifact_path": binding.artifact_path,
                "artifact_content_hash": binding.artifact_content_hash,
                "artifact_provenance": binding.artifact_provenance,
                "artifact_provenance_json": binding.artifact_provenance_json,
                "cube": binding.cube,
                "tasks_root": binding.tasks_root,
                "db_path": binding.db_path,
            }),
        )
        value = AuthenticatedImpactCube(self)
        self._registered[id(value)] = (value, snapshot)
        return value

    def impact_cube_binding(
        self, value: AuthenticatedImpactCube,
    ) -> StrategyImpactCubeArtifactBinding:
        """Return an independent JSON view, never an alias into the snapshot.

        The returned legacy Binding has no trust privilege by itself. Only the
        session entry point may omit the same-value adapter validation after
        this identity/ownership lookup. Every source relationship still runs.
        """

        self._require_open()
        entry = self._registered.get(id(value))
        if (
            type(value) is not AuthenticatedImpactCube
            or getattr(value, "_owner", None) is not self
            or entry is None
            or entry[0] is not value
        ):
            raise StrategyError("ImpactCube projection receipt is not registered in this session")
        return StrategyImpactCubeArtifactBinding(**_independent_json(entry[1].binding))

    def _require_open(self) -> None:
        if self._closed:
            raise StrategyError("ImpactCube projection session is closed")

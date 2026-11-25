from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
import hmac
import re
import shutil
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Callable

import pandas as pd

from marvis.artifacts import ArtifactUnitOfWork
from marvis.modeling_holdout.guards import exposure_connection
from marvis.data.dataset_identity import dataset_identity_equal
from marvis.data.backend import DataBackend
from marvis.data.authenticated_snapshot import (
    AuthenticatedSnapshotError,
    materialize_authenticated_file_snapshot,
    read_authenticated_parquet_metadata,
    read_authenticated_parquet_snapshot,
    verify_content_addressed_file_snapshot,
)
from marvis.data.contracts import Dataset
from marvis.data.csv_ingest import CsvIngestReport, read_csv_with_fallback_encoding
from marvis.data.errors import DataBackendError, DatasetContentDriftError
from marvis.data.excel_ingest import (
    detect_excel_container_format,
    ingest_sheet,
    list_sheets,
    require_excel_format,
)
from marvis.data.profiler import profile_dataset
from marvis.data.schema_infer import detect_target_column
from marvis.files import sha256_file, write_json_atomic
from marvis.state_machine import ConflictError

import logging

logger = logging.getLogger(__name__)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_VERIFIED_FILE_CACHE_MAX = 512
_VERIFIED_FILE_CACHE: OrderedDict[
    tuple[str, str],
    tuple[int, int, int, int, int],
] = OrderedDict()
_VERIFIED_FILE_CACHE_LOCK = Lock()
_INFER_TARGET = object()


@dataclass(frozen=True)
class AuthenticatedDatasetBinding:
    """One registered dataset bound to verified content-addressed bytes.

    ``relative_path`` is the exact persisted ``_cas/<sha>/<sha>.parquet``
    identity.  The binding is intentionally small and immutable so setup code
    can carry it across semantic review without falling back to an unresolved
    mutable upload path.
    """

    dataset_id: str
    task_id: str
    content_hash: str
    relative_path: str
    path: Path
    row_count: int


class DatasetRegistry:
    def __init__(self, repo, backend: DataBackend, datasets_root: Path):
        self._repo = repo
        self._backend = backend
        self._root = Path(datasets_root)
        self._root.mkdir(parents=True, exist_ok=True)
        # GAP-1: side-channel for the most recent CSV encoding/dtype-defense
        # decision, populated during register_from_upload/_write_upload_as_parquet.
        # A router handling a single upload request calls register_from_upload
        # once and reads this immediately after -- mirrors the existing
        # single-request-scoped usage pattern of this registry instance.
        self.last_csv_ingest_report: CsvIngestReport | None = None
        self._pending_ingest_notice: dict | None = None
        self._ingest_notices_by_task: dict[str, list[dict]] = {}

    def consume_ingest_notices(self, task_id: str) -> list[dict]:
        """Return and clear user-facing material recovery notices for a task."""

        notices = self._ingest_notices_by_task.pop(str(task_id), [])
        unique: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for notice in notices:
            key = (str(notice.get("code") or ""), str(notice.get("file") or ""))
            if key in seen:
                continue
            seen.add(key)
            unique.append(dict(notice))
        return unique

    def register_from_upload(
        self,
        task_id: str,
        source_path: Path,
        *,
        role: str = "unknown",
        seed: int = 0,
        max_excel_rows: int | None = None,
        audit_factory: Callable[[Dataset], dict] | None = None,
    ) -> Dataset:
        if audit_factory is not None:
            self._require_atomic_upload_audit_support()
        source_path = Path(source_path)
        source_identity = _source_file_identity(source_path)
        self._holdout_guard(source_path, exposure=True, content_hash=source_identity['sha256'])
        dataset_dir = self._dataset_dir(task_id)
        dataset_dir.mkdir(parents=True, exist_ok=True)
        uow = ArtifactUnitOfWork()
        final_name = f"{source_path.stem}_{uuid.uuid4().hex[:8]}.parquet"
        artifact = uow.stage_file(dataset_dir, final_name)
        pending_notice: dict | None = None
        identity_path: Path | None = None
        try:
            self.last_csv_ingest_report = None
            self._pending_ingest_notice = None
            sheet = self._write_upload_as_parquet(
                source_path, artifact.path, max_excel_rows=max_excel_rows
            )
            if self._pending_ingest_notice is not None:
                pending_notice = dict(self._pending_ingest_notice)
            content_hash = sha256_file(artifact.path)
            self._holdout_guard(artifact.path, exposure=True, content_hash=content_hash)
            self._validate_blind_frame(artifact.path, task_id)
            find_by_hash = getattr(self._repo, "find_dataset_by_content_hash", None)
            existing = find_by_hash(content_hash) if callable(find_by_hash) else None
            if existing is not None:
                profiles = existing.columns
                target = existing.target_col if existing.has_target else None
                row_count = existing.row_count
            else:
                profiles = profile_dataset(self._backend, artifact.path, seed=seed)
                sample = self._backend.sample_rows(artifact.path, 1000, seed=seed)
                target = detect_target_column(profiles, sample)
                row_count = self._backend.row_count(artifact.path)
            dataset = Dataset(
                id=_new_dataset_id(),
                task_id=task_id,
                role=role,
                source_path=self._relative_path(artifact.final_path),
                format="parquet",
                sheet=sheet,
                row_count=row_count,
                columns=tuple(profiles),
                has_target=target is not None,
                target_col=target,
                created_at=_now_iso(),
                content_hash=content_hash,
            )
            # A normalized parquet name deliberately loses the original suffix.
            # Persist the source-file identity before the database write so a
            # partial setup retry can reconcile exact uploads instead of
            # guessing that ``vars.csv`` and ``vars.xlsx`` are interchangeable.
            identity_path = self._source_identity_path(task_id, dataset.id)
            write_json_atomic(identity_path, source_identity)
            atomic_result = self._register_upload_atomically(
                uow,
                dataset,
                audit_factory=audit_factory,
            )
            if atomic_result is not None:
                result = atomic_result
            else:
                create_on_connection = getattr(
                    self._repo,
                    "create_dataset_on_connection",
                    None,
                )
                transaction = getattr(self._repo, "transaction", None)
                if callable(create_on_connection) and callable(transaction):
                    result = uow.finalize_with_connection(
                        transaction,
                        lambda conn: _create_dataset_on_connection(
                            create_on_connection,
                            conn,
                            dataset,
                        ),
                    )
                else:
                    result = uow.finalize(
                        lambda: _create_dataset(self._repo.create_dataset, dataset)
                    )
            if pending_notice is not None:
                self._ingest_notices_by_task.setdefault(str(task_id), []).append(
                    pending_notice
                )
            return result
        except Exception:
            uow.rollback()
            self._pending_ingest_notice = None
            if identity_path is not None:
                identity_path.unlink(missing_ok=True)
                try:
                    identity_path.parent.rmdir()
                except OSError:
                    pass
            raise

    def source_identity(self, dataset_id: str) -> dict | None:
        """Return the immutable original-upload identity for ``dataset_id``.

        Legacy/derived datasets have no such record and return ``None``.  Their
        generated parquet stem is intentionally not treated as source identity.
        """

        import json

        dataset = self.get(dataset_id)
        path = self._source_identity_path(dataset.task_id, dataset.id)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return None
        if not isinstance(payload, dict):
            return None
        required = ("resolved_path", "original_name", "suffix", "sha256")
        if any(not str(payload.get(key) or "").strip() for key in required):
            return None
        return {key: str(payload[key]) for key in required}

    def _register_upload_atomically(
        self,
        uow: ArtifactUnitOfWork,
        dataset: Dataset,
        *,
        audit_factory: Callable[[Dataset], dict] | None = None,
    ) -> Dataset | None:
        transaction = getattr(self._repo, "transaction", None)
        find_on_connection = getattr(
            self._repo,
            "find_dataset_by_content_hash_on_connection",
            None,
        )
        create_on_connection = getattr(self._repo, "create_dataset_on_connection", None)
        create_with_audit_on_connection = getattr(
            self._repo,
            "create_dataset_with_audit_on_connection",
            None,
        )
        write_audit_on_connection = getattr(
            self._repo,
            "write_audit_on_connection",
            None,
        )
        required_methods = (
            transaction,
            find_on_connection,
            create_on_connection,
            create_with_audit_on_connection,
        )
        if audit_factory is not None:
            required_methods += (write_audit_on_connection,)
        if not all(callable(method) for method in required_methods):
            if audit_factory is not None:
                self._require_atomic_upload_audit_support()
            return None

        promoted = False
        try:
            with transaction() as conn:
                # Serialize the content-hash lookup and reference insertion with
                # task purge. A WAL read followed by a later write can otherwise
                # retain a source_path that purge has already removed.
                conn.execute("BEGIN IMMEDIATE")
                existing = find_on_connection(conn, dataset.content_hash)
                if existing is None:
                    uow.promote_all()
                    promoted = True
                    create_on_connection(conn, dataset)
                    result = dataset
                else:
                    result = _dedup_reference_dataset(dataset, existing)
                    create_with_audit_on_connection(
                        conn,
                        result,
                        audit=_dedup_reference_audit(result, existing),
                    )
                if audit_factory is not None:
                    write_audit_on_connection(conn, **audit_factory(result))
        except Exception:
            uow.rollback()
            raise
        if promoted:
            uow.commit()
        else:
            uow.rollback()
        return result

    def _require_atomic_upload_audit_support(self) -> None:
        required_methods = (
            "transaction",
            "find_dataset_by_content_hash_on_connection",
            "create_dataset_on_connection",
            "create_dataset_with_audit_on_connection",
            "write_audit_on_connection",
        )
        missing = [
            name
            for name in required_methods
            if not callable(getattr(self._repo, name, None))
        ]
        if missing:
            raise DataBackendError(
                "dataset repository does not support atomic audited upload registration; "
                f"missing connection-scoped methods: {', '.join(missing)}"
            )

    def register_existing(
        self,
        parquet_path: Path,
        *,
        task_id: str,
        role: str,
        anchor_target: str | None = None,
        seed: int = 0,
    ) -> Dataset:
        parquet_path = self._ensure_under_root(Path(parquet_path), task_id)
        dataset = self._dataset_from_existing(
            parquet_path,
            task_id=task_id,
            role=role,
            anchor_target=anchor_target,
            seed=seed,
        )
        self._repo.create_dataset(dataset)
        return dataset

    @exposure_connection
    def register_existing_on_connection(
        self,
        conn,
        parquet_path: Path,
        *,
        task_id: str,
        role: str,
        anchor_target: str | None = None,
        target_col_override: str | None | object = _INFER_TARGET,
        seed: int = 0,
        upload_source: Path | None = None,
        sheet: str | None = None,
        artifact_uow: ArtifactUnitOfWork | None = None,
    ) -> Dataset:
        if upload_source is not None and (not sheet or artifact_uow is None):
            raise DataBackendError("original workbook registration requires sheet and artifact transaction")
        if upload_source is None and (sheet is not None or artifact_uow is not None):
            raise DataBackendError("workbook provenance requires original upload")
        parquet_path = self._ensure_under_root(Path(parquet_path), task_id, conn=conn)
        dataset = self._dataset_from_existing(
            parquet_path,
            task_id=task_id,
            role=role,
            anchor_target=anchor_target,
            target_col_override=target_col_override,
            seed=seed,
            holdout_connection=conn,
        )
        if upload_source is not None:
            dataset = replace(dataset, sheet=sheet)
            identity_path = self._source_identity_path(task_id, dataset.id)
            identity = artifact_uow.stage_file(identity_path.parent, identity_path.name)
            write_json_atomic(identity.path, _source_file_identity(Path(upload_source)))
            # The caller has already promoted sheet files and opened its DB
            # transaction. Track this late-created identity in that same unit
            # so a later sheet failure or DB commit failure rolls it back too.
            identity.promote()
        create_on_connection = getattr(self._repo, "create_dataset_on_connection", None)
        if not callable(create_on_connection):
            raise DataBackendError("dataset repository does not support connection-scoped dataset writes")
        create_on_connection(conn, dataset)
        return dataset

    @exposure_connection
    def register_existing_with_audit_on_connection(
        self,
        conn,
        parquet_path: Path,
        *,
        audit_factory: Callable[[Dataset], dict],
        task_id: str,
        role: str,
        anchor_target: str | None = None,
        seed: int = 0,
    ) -> Dataset:
        parquet_path = self._ensure_under_root(Path(parquet_path), task_id, conn=conn)
        dataset = self._dataset_from_existing(
            parquet_path,
            task_id=task_id,
            role=role,
            anchor_target=anchor_target,
            seed=seed,
            holdout_connection=conn,
        )
        audit = audit_factory(dataset)
        create_with_audit_on_connection = getattr(
            self._repo,
            "create_dataset_with_audit_on_connection",
            None,
        )
        if not callable(create_with_audit_on_connection):
            raise DataBackendError("dataset repository does not support connection-scoped audited dataset writes")
        create_with_audit_on_connection(conn, dataset, audit=audit)
        return dataset

    def register_existing_with_audit(
        self,
        parquet_path: Path,
        *,
        audit_factory: Callable[[Dataset], dict],
        task_id: str,
        role: str,
        anchor_target: str | None = None,
        seed: int = 0,
    ) -> Dataset:
        parquet_path = self._ensure_under_root(Path(parquet_path), task_id)
        dataset = self._dataset_from_existing(
            parquet_path,
            task_id=task_id,
            role=role,
            anchor_target=anchor_target,
            seed=seed,
        )
        audit = audit_factory(dataset)
        try:
            self._repo.create_dataset_with_audit(dataset, audit=audit)
        except Exception:
            parquet_path.unlink(missing_ok=True)
            raise
        return dataset

    def register_join_result_with_audit(
        self,
        parquet_path: Path,
        *,
        join_plan_id: str,
        audit_factory: Callable[[Dataset], dict],
        task_id: str,
        role: str,
        anchor_target: str | None = None,
        target_col_override: str | None | object = _INFER_TARGET,
        seed: int = 0,
    ) -> Dataset:
        parquet_path = self._ensure_under_root(Path(parquet_path), task_id)
        dataset = self._dataset_from_existing(
            parquet_path,
            task_id=task_id,
            role=role,
            anchor_target=anchor_target,
            target_col_override=target_col_override,
            seed=seed,
        )
        audit = audit_factory(dataset)
        try:
            self._repo.record_join_result_with_audit(
                join_plan_id,
                dataset,
                audit=audit,
            )
        except Exception:
            parquet_path.unlink(missing_ok=True)
            raise
        return dataset

    @exposure_connection
    def register_join_result_with_audit_on_connection(
        self,
        conn,
        parquet_path: Path,
        *,
        join_plan_id: str,
        audit_factory: Callable[[Dataset], dict],
        task_id: str,
        role: str,
        anchor_target: str | None = None,
        target_col_override: str | None | object = _INFER_TARGET,
        seed: int = 0,
    ) -> Dataset:
        parquet_path = self._ensure_under_root(Path(parquet_path), task_id, conn=conn)
        dataset = self._dataset_from_existing(
            parquet_path,
            task_id=task_id,
            role=role,
            anchor_target=anchor_target,
            target_col_override=target_col_override,
            seed=seed,
            holdout_connection=conn,
        )
        audit = audit_factory(dataset)
        record_on_connection = getattr(
            self._repo,
            "record_join_result_with_audit_on_connection",
            None,
        )
        if not callable(record_on_connection):
            raise DataBackendError("dataset repository does not support connection-scoped join result writes")
        record_on_connection(
            conn,
            join_plan_id,
            dataset,
            audit=audit,
        )
        return dataset

    def transaction(self):
        return self._repo.transaction()

    def get(self, dataset_id: str) -> Dataset:
        dataset = self._repo.get_dataset(dataset_id)
        if dataset is None:
            raise KeyError(dataset_id)
        self._holdout_guard(self._root / dataset.source_path, content_hash=dataset.content_hash)
        return dataset

    def list_for_task(self, task_id: str) -> list[Dataset]:
        return self._repo.list_datasets(task_id)

    @property
    def datasets_root(self) -> Path:
        """Governed root used by retained-descriptor dataset snapshot reads."""

        return self._root

    def pin_authenticated_snapshot(
        self,
        dataset_id: str,
        *,
        expected_task_id: str | None = None,
        expected_content_hash: str | None = None,
    ) -> Dataset:
        """Bind a dataset id to read-only bytes named by its registered hash.

        This is the filesystem half of the DataWorkspace trust boundary.  It
        first publishes one retained-descriptor copy under ``_cas/<sha>/`` and
        only then compare-and-swaps the dataset row to that immutable path.
        Workspace commits can authenticate the pinned object without racing the
        mutable upload path that originally produced it.
        """

        for attempt in range(2):
            dataset = self.get(dataset_id)
            expected_hash = dataset.content_hash
            if (
                expected_task_id is not None
                and dataset.task_id != str(expected_task_id)
            ):
                raise DatasetContentDriftError(
                    dataset_id,
                    reason="registered dataset no longer belongs to the expected task",
                )
            if (
                expected_content_hash is not None
                and (
                    not isinstance(expected_hash, str)
                    or not hmac.compare_digest(
                        expected_hash,
                        str(expected_content_hash),
                    )
                )
            ):
                raise DatasetContentDriftError(
                    dataset_id,
                    reason="registered content hash changed before authentication",
                )
            if (
                not isinstance(expected_hash, str)
                or _SHA256_RE.fullmatch(expected_hash) is None
            ):
                raise DatasetContentDriftError(
                    dataset_id,
                    reason="registered content hash is missing or invalid",
                )
            destination = (
                self._root
                / "_cas"
                / expected_hash
                / f"{expected_hash}.parquet"
            )
            source = self._root / dataset.source_path
            try:
                pinned_path = materialize_authenticated_file_snapshot(
                    source,
                    root=self._root,
                    expected_sha256=expected_hash,
                    destination=destination,
                )
                pinned_relative = self._relative_path(pinned_path)

                def validate_pinned_path() -> None:
                    verify_content_addressed_file_snapshot(
                        pinned_path,
                        root=self._root,
                        expected_sha256=expected_hash,
                    )

                self._repo.pin_dataset_source_path(
                    dataset.id,
                    expected_source_path=dataset.source_path,
                    expected_content_hash=expected_hash,
                    content_addressed_source_path=pinned_relative,
                    validate_content_addressed_source=validate_pinned_path,
                )
            except AuthenticatedSnapshotError as exc:
                if attempt == 0:
                    continue
                raise DatasetContentDriftError(
                    dataset_id,
                    reason=f"content-addressed pin failed: {exc.reason.value}",
                ) from exc
            except (ConflictError, KeyError, OSError, ValueError) as exc:
                raise DatasetContentDriftError(
                    dataset_id,
                    reason="dataset identity changed while pinning",
                ) from exc
            pinned = self.get(dataset.id)
            if (
                pinned.source_path != pinned_relative
                or pinned.content_hash != expected_hash
            ):
                raise DatasetContentDriftError(
                    dataset_id,
                    reason="dataset row did not retain its content-addressed identity",
                )
            return pinned
        raise AssertionError("content-addressed pin retry loop did not return")

    def authenticate_dataset_binding(
        self,
        dataset_id: str,
        *,
        expected_task_id: str,
        expected_content_hash: str,
    ) -> AuthenticatedDatasetBinding:
        """Authenticate and pin one exact registered dataset identity.

        The expected task/hash come from the C1 snapshot shown to the user.
        Authentication therefore fails when either the database identity or
        normalized Parquet bytes changed while the semantic review was in
        progress.  Returning a content-addressed binding prevents downstream
        setup from reopening the original mutable normalized path.
        """

        expected_task = str(expected_task_id)
        expected_hash = str(expected_content_hash)
        if _SHA256_RE.fullmatch(expected_hash) is None:
            raise DatasetContentDriftError(
                dataset_id,
                reason="expected registered content hash is missing or invalid",
            )
        dataset = self.pin_authenticated_snapshot(
            dataset_id,
            expected_task_id=expected_task,
            expected_content_hash=expected_hash,
        )
        expected_relative = f"_cas/{expected_hash}/{expected_hash}.parquet"
        if (
            dataset.task_id != expected_task
            or not isinstance(dataset.content_hash, str)
            or not hmac.compare_digest(dataset.content_hash, expected_hash)
            or dataset.source_path != expected_relative
        ):
            raise DatasetContentDriftError(
                dataset_id,
                reason="authenticated dataset binding changed while it was created",
            )
        try:
            path = self.resolve_verified_path(dataset.id)
        except (OSError, ValueError) as exc:
            raise DatasetContentDriftError(
                dataset_id,
                reason="authenticated dataset path changed before binding",
            ) from exc
        if self._relative_path(path) != expected_relative:
            raise DatasetContentDriftError(
                dataset_id,
                reason="authenticated dataset path does not match its content identity",
            )
        return AuthenticatedDatasetBinding(
            dataset_id=dataset.id,
            task_id=dataset.task_id,
            content_hash=expected_hash,
            relative_path=expected_relative,
            path=path,
            row_count=int(dataset.row_count),
        )

    def verify_dataset_binding(
        self,
        binding: AuthenticatedDatasetBinding,
    ) -> AuthenticatedDatasetBinding:
        """Re-authenticate a previously returned binding before setup reads."""

        return self.authenticate_dataset_binding(
            binding.dataset_id,
            expected_task_id=binding.task_id,
            expected_content_hash=binding.content_hash,
        )

    def verify_dataset_binding_on_connection(
        self, conn, binding: AuthenticatedDatasetBinding,
    ) -> Dataset:
        """Validate DB identity and pinned bytes without a nested connection."""
        dataset = self._repo.get_dataset_on_connection(conn, binding.dataset_id)
        if dataset is None or (
            dataset.task_id != binding.task_id
            or dataset.content_hash != binding.content_hash
            or dataset.source_path != binding.relative_path
            or dataset.row_count != binding.row_count
        ):
            raise DatasetContentDriftError(binding.dataset_id, reason="dataset binding changed before commit")
        self.verify_authenticated_binding_snapshot(binding)
        return dataset

    def verify_authenticated_binding_snapshot(
        self,
        binding: AuthenticatedDatasetBinding,
    ) -> Path:
        """Verify pinned bytes without opening another database transaction.

        This is the filesystem-only half of ``verify_dataset_binding``.  It is
        safe to call from a repository callback that already owns SQLite's
        write lock; the surrounding transaction separately validates the
        dataset row and content hash before committing its reference.
        """

        expected_relative = (
            f"_cas/{binding.content_hash}/{binding.content_hash}.parquet"
        )
        if binding.relative_path != expected_relative:
            raise DatasetContentDriftError(
                binding.dataset_id,
                reason="authenticated binding path no longer matches its content identity",
            )
        try:
            verified = verify_content_addressed_file_snapshot(
                binding.path,
                root=self._root,
                expected_sha256=binding.content_hash,
            )
        except (AuthenticatedSnapshotError, OSError, ValueError) as exc:
            raise DatasetContentDriftError(
                binding.dataset_id,
                reason="authenticated content-addressed snapshot changed",
            ) from exc
        if self._relative_path(verified) != expected_relative:
            raise DatasetContentDriftError(
                binding.dataset_id,
                reason="verified binding path no longer matches its content identity",
            )
        return verified

    def authenticated_binding_column_names(
        self,
        binding: AuthenticatedDatasetBinding,
    ) -> tuple[str, ...]:
        """Read the schema from the exact CAS bytes represented by ``binding``."""

        verified = self.verify_authenticated_binding_snapshot(binding)
        return tuple(str(item) for item in self._backend.column_names(verified))

    def persist_authenticated_target_on_connection(
        self,
        conn,
        binding: AuthenticatedDatasetBinding,
        target_col: str | None,
    ) -> None:
        """Persist explicit C1 target semantics under the authenticated CAS identity."""

        normalized_target = str(target_col or "").strip() or None
        columns = self.authenticated_binding_column_names(binding)
        if normalized_target is not None and normalized_target not in columns:
            raise DatasetContentDriftError(
                binding.dataset_id,
                reason="confirmed target is absent from authenticated anchor bytes",
            )
        persist = getattr(
            self._repo,
            "set_authenticated_target_on_connection",
            None,
        )
        if not callable(persist):
            raise DataBackendError(
                "dataset repository does not support authenticated target persistence"
            )
        persist(
            conn,
            dataset_id=binding.dataset_id,
            expected_task_id=binding.task_id,
            expected_content_hash=binding.content_hash,
            expected_source_path=binding.relative_path,
            target_col=normalized_target,
            validate_authenticated_source=lambda: (
                self.verify_authenticated_binding_snapshot(binding)
            ),
        )

    def authenticated_parquet_column_names(self, dataset_id: str) -> tuple[str, ...]:
        """Authenticate modeling's canonical schema without repinning the dataset."""
        dataset = self.get(dataset_id)
        path = self.resolve_verified_path(dataset_id)
        try:
            names, row_count = read_authenticated_parquet_metadata(
                path, root=self._root, expected_sha256=dataset.content_hash,
                canonical_names=True,
            )
        except AuthenticatedSnapshotError as exc:
            raise DatasetContentDriftError(
                dataset_id, reason=f"authenticated metadata failed: {exc.reason.value}",
            ) from exc
        if row_count != dataset.row_count or not dataset_identity_equal(self.get(dataset_id), dataset):
            raise DatasetContentDriftError(
                dataset_id, reason="authenticated metadata differs from registration",
            )
        return names

    def read_authenticated_parquet_snapshot(
        self,
        dataset_id: str,
        *,
        columns: list[str] | tuple[str, ...] | None = None,
        preserve_integer_values: bool = False,
    ) -> pd.DataFrame:
        """Return bytes authenticated against the registered dataset identity.

        ``resolve_verified_path`` alone cannot bind a later backend read to the
        bytes it verified.  This boundary retains and hashes one descriptor,
        parses a private snapshot, and rechecks the visible source before the
        frame is returned.
        """

        dataset = self.get(dataset_id)
        expected_hash = dataset.content_hash
        if (
            not isinstance(expected_hash, str)
            or _SHA256_RE.fullmatch(expected_hash) is None
        ):
            raise DatasetContentDriftError(
                dataset_id,
                reason="registered content hash is missing or invalid",
            )
        path = self.resolve_verified_path(dataset_id)
        try:
            frame = read_authenticated_parquet_snapshot(
                path,
                root=self._root,
                expected_sha256=expected_hash,
                columns=columns,
                preserve_integer_values=preserve_integer_values,
            )
        except AuthenticatedSnapshotError as exc:
            raise DatasetContentDriftError(
                dataset_id,
                reason=f"authenticated snapshot failed: {exc.reason.value}",
            ) from exc
        if len(frame) != int(dataset.row_count):
            raise DatasetContentDriftError(
                dataset_id,
                reason="authenticated snapshot row count differs from registration",
            )
        return frame

    def read_authenticated_binding_snapshot(
        self,
        binding: AuthenticatedDatasetBinding,
        *,
        columns: list[str] | tuple[str, ...] | None = None,
    ) -> pd.DataFrame:
        """Read the exact task/hash binding without reopening its database row."""

        expected_relative = (
            f"_cas/{binding.content_hash}/{binding.content_hash}.parquet"
        )
        if binding.relative_path != expected_relative:
            raise DatasetContentDriftError(
                binding.dataset_id,
                reason="authenticated binding path no longer matches its content identity",
            )
        try:
            if self._relative_path(binding.path) != expected_relative:
                raise ValueError("authenticated binding escaped its content path")
            frame = read_authenticated_parquet_snapshot(
                binding.path,
                root=self._root,
                expected_sha256=binding.content_hash,
                columns=columns,
            )
        except (AuthenticatedSnapshotError, OSError, ValueError) as exc:
            reason = (
                exc.reason.value
                if isinstance(exc, AuthenticatedSnapshotError)
                else "binding_path_changed"
            )
            raise DatasetContentDriftError(
                binding.dataset_id,
                reason=f"authenticated binding snapshot failed: {reason}",
            ) from exc
        if len(frame) != int(binding.row_count):
            raise DatasetContentDriftError(
                binding.dataset_id,
                reason="authenticated binding row count differs from registration",
            )
        return frame

    def resolve_path(self, dataset_id: str) -> Path:
        return self._root / self.get(dataset_id).source_path

    def resolve_verified_path(self, dataset_id: str) -> Path:
        """Resolve an immutable dataset and fail closed on out-of-band drift.

        Dataset hashes identify the canonical parquet bytes, not merely the
        database row.  Workspace reads use this boundary before returning any
        preview or accepting a semantic snapshot so an in-place file change
        cannot silently reuse the previous analysis generation.
        """

        dataset = self.get(dataset_id)
        expected_hash = dataset.content_hash
        if (
            not isinstance(expected_hash, str)
            or _SHA256_RE.fullmatch(expected_hash) is None
        ):
            raise DatasetContentDriftError(
                dataset_id,
                reason="registered content hash is missing or invalid",
            )
        candidate = self._root / dataset.source_path
        try:
            resolved_root = self._root.resolve(strict=True)
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(resolved_root)
            if candidate.is_symlink() or not resolved.is_file():
                raise OSError("dataset path is not a regular workspace file")
            _verify_stable_file_hash(
                resolved,
                expected_hash=expected_hash,
                dataset_id=dataset_id,
            )
        except (OSError, ValueError) as exc:
            raise DatasetContentDriftError(
                dataset_id,
                reason="registered file is missing or outside the dataset workspace",
            ) from exc
        return resolved

    def set_role(self, dataset_id: str, role: str) -> None:
        self._repo.set_dataset_role(dataset_id, role)

    def _normalize_to_parquet(self, source_path: Path, dataset_dir: Path) -> tuple[Path, str | None]:
        out_path = dataset_dir / f"{source_path.stem}_{uuid.uuid4().hex[:8]}.parquet"
        sheet = self._write_upload_as_parquet(source_path, out_path)
        return out_path, sheet

    def _write_upload_as_parquet(
        self,
        source_path: Path,
        out_path: Path,
        *,
        max_excel_rows: int | None = None,
    ) -> str | None:
        suffix = source_path.suffix.lower()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if suffix == ".parquet":
            if source_path.resolve() == out_path.resolve():
                return None
            shutil.copy2(source_path, out_path)
            return None
        if suffix == ".csv":
            if detect_excel_container_format(source_path) is not None:
                detected_excel_format = require_excel_format(source_path)
                sheet = self._write_excel_upload_as_parquet(
                    source_path,
                    out_path,
                    max_excel_rows=max_excel_rows,
                    copy_to_xlsx=True,
                )
                self._pending_ingest_notice = {
                    "code": "extension_content_mismatch",
                    "severity": "warning",
                    "file": source_path.name,
                    "declared_format": "csv",
                    "detected_format": detected_excel_format,
                    "message": (
                        f"`{source_path.name}` 扩展名是 `.csv`，但内容是 "
                        f"{detected_excel_format.upper()} Excel 工作簿；"
                        "已按 Excel 工作簿读取，原文件未修改。"
                    ),
                }
                return sheet
            frame, report = read_csv_with_fallback_encoding(source_path)
            self.last_csv_ingest_report = report
            if report.encoding_used != "utf-8-sig":
                logger.info(
                    "CSV %s decoded with fallback encoding %s",
                    source_path.name,
                    report.encoding_used,
                )
            if report.long_id_columns:
                logger.info(
                    "CSV %s: %d long numeric id column(s) read as string to avoid "
                    "float64 precision truncation: %s",
                    source_path.name,
                    len(report.long_id_columns),
                    ", ".join(report.long_id_columns),
                )
            frame.to_parquet(out_path, index=False)
            return None
        if suffix == ".feather":
            frame = pd.read_feather(source_path)
            frame.to_parquet(out_path, index=False)
            return None
        if suffix in {".xls", ".xlsx", ".xlsm"}:
            return self._write_excel_upload_as_parquet(
                source_path,
                out_path,
                max_excel_rows=max_excel_rows,
                copy_to_xlsx=False,
            )
        raise DataBackendError(f"unsupported dataset upload format: {suffix}")

    def _write_excel_upload_as_parquet(
        self,
        source_path: Path,
        out_path: Path,
        *,
        max_excel_rows: int | None,
        copy_to_xlsx: bool,
    ) -> str:
        with tempfile.TemporaryDirectory(
            prefix=".xlsx_ingest_", dir=out_path.parent
        ) as temp_name:
            temp_dir = Path(temp_name)
            workbook_path = source_path
            if copy_to_xlsx:
                workbook_path = temp_dir / f"{source_path.stem}.xlsx"
                shutil.copy2(source_path, workbook_path)
            sheets = list_sheets(workbook_path)
            if not sheets:
                raise DataBackendError(f"workbook has no sheets: {source_path}")
            parquet_path, report = ingest_sheet(
                workbook_path,
                sheets[0],
                temp_dir / "normalized",
                max_rows=max_excel_rows,
            )
            shutil.move(parquet_path, out_path)
        return report.sheet

    def _holdout_guard(self, path, *, conn=None, exposure=False, content_hash=None):
        from marvis.modeling_holdout.guards import assert_source_public, record_exposure
        function = record_exposure if exposure else assert_source_public
        function(getattr(self._repo, 'db_path', None), self._root.parent, path,
                 conn=conn, content_hash=content_hash)

    def _validate_blind_frame(self, path, task_id, conn=None):
        from marvis.modeling_holdout.guards import assert_development_frame, cohort_for_task, cohort_tx
        db_path = getattr(self._repo, 'db_path', None)
        cohort = cohort_tx(conn, task_id) if conn is not None else cohort_for_task(db_path, task_id)
        if cohort is None:
            return
        if conn is None:
            from marvis.db_schema import connect
            with connect(db_path) as connection:
                return self._validate_blind_frame(path, task_id, connection)
        if conn.execute('SELECT 1 FROM blind_oot_freezes WHERE cohort_id=?', (cohort['id'],)).fetchone():
            from marvis.modeling_holdout.contracts import HoldoutError
            raise HoldoutError('blind_development_is_frozen')
        # The development guard only inspects split membership. Preserve its
        # exact pandas semantics without decoding every result column/row into
        # one frame after a streamed SQL import.
        import json
        import pyarrow.parquet as pq

        split = json.loads(cohort['contract'])['split_col']
        with pq.ParquetFile(path) as source:
            if split not in source.schema_arrow.names:
                return
            for batch in source.iter_batches(batch_size=8192, columns=[split]):
                assert_development_frame(conn, task_id, batch.to_pandas())

    def _ensure_under_root(self, parquet_path: Path, task_id: str, *, conn=None) -> Path:
        self._holdout_guard(parquet_path, conn=conn, exposure=True)
        if parquet_path.suffix.lower() != ".parquet":
            raise DataBackendError("register_existing requires a parquet file")
        try:
            parquet_path.resolve().relative_to(self._root.resolve())
            return parquet_path
        except ValueError:
            dataset_dir = self._dataset_dir(task_id)
            dataset_dir.mkdir(parents=True, exist_ok=True)
            out_path = dataset_dir / f"{parquet_path.stem}_{uuid.uuid4().hex[:8]}.parquet"
            shutil.copy2(parquet_path, out_path)
            return out_path

    def _dataset_dir(self, task_id: str) -> Path:
        return self._root / task_id

    def _source_identity_path(self, task_id: str, dataset_id: str) -> Path:
        return self._dataset_dir(task_id) / ".source-identities" / f"{dataset_id}.json"

    def _relative_path(self, path: Path) -> str:
        return path.resolve().relative_to(self._root.resolve()).as_posix()

    def _dataset_from_existing(
        self,
        parquet_path: Path,
        *,
        task_id: str,
        role: str,
        anchor_target: str | None,
        target_col_override: str | None | object = _INFER_TARGET,
        seed: int,
        holdout_connection=None,
    ) -> Dataset:
        self._holdout_guard(parquet_path, conn=holdout_connection, exposure=True)
        self._validate_blind_frame(parquet_path, task_id, holdout_connection)
        profiles = profile_dataset(self._backend, parquet_path, seed=seed)
        profile_names = {profile.name for profile in profiles}
        if target_col_override is not _INFER_TARGET:
            if target_col_override is not None and (
                not isinstance(target_col_override, str)
                or target_col_override not in profile_names
            ):
                raise DataBackendError(
                    "target_col_override must be null or an existing output column"
                )
            target = target_col_override
        else:
            target = None
            if anchor_target:
                anchor = self.get(anchor_target)
                inherited = anchor.target_col if anchor.has_target else None
                if inherited in profile_names:
                    target = inherited
            if target is None:
                sample = self._backend.sample_rows(parquet_path, 1000, seed=seed)
                target = detect_target_column(profiles, sample)
        return Dataset(
            id=_new_dataset_id(),
            task_id=task_id,
            role=role,
            source_path=self._relative_path(parquet_path),
            format="parquet",
            sheet=None,
            row_count=self._backend.row_count(parquet_path),
            columns=tuple(profiles),
            has_target=target is not None,
            target_col=target,
            created_at=_now_iso(),
            content_hash=sha256_file(parquet_path),
        )


def _new_dataset_id() -> str:
    return f"ds_{uuid.uuid4().hex}"


def _verify_stable_file_hash(
    path: Path,
    *,
    expected_hash: str,
    dataset_id: str,
) -> None:
    """Hash once per stable file identity and re-hash after any stat change."""

    before = path.stat()
    signature = _file_signature(before)
    cache_key = (str(path), expected_hash)
    with _VERIFIED_FILE_CACHE_LOCK:
        if _VERIFIED_FILE_CACHE.get(cache_key) == signature:
            _VERIFIED_FILE_CACHE.move_to_end(cache_key)
            return

    actual_hash = sha256_file(path)
    after_signature = _file_signature(path.stat())
    if after_signature != signature:
        _forget_verified_path(path)
        raise DatasetContentDriftError(
            dataset_id,
            reason="registered file changed during integrity verification",
        )
    if not hmac.compare_digest(actual_hash, expected_hash):
        _forget_verified_path(path)
        raise DatasetContentDriftError(dataset_id)

    with _VERIFIED_FILE_CACHE_LOCK:
        for key in tuple(_VERIFIED_FILE_CACHE):
            if key[0] == str(path) and key != cache_key:
                del _VERIFIED_FILE_CACHE[key]
        _VERIFIED_FILE_CACHE[cache_key] = signature
        _VERIFIED_FILE_CACHE.move_to_end(cache_key)
        while len(_VERIFIED_FILE_CACHE) > _VERIFIED_FILE_CACHE_MAX:
            _VERIFIED_FILE_CACHE.popitem(last=False)


def _file_signature(stat_result) -> tuple[int, int, int, int, int]:
    return (
        int(stat_result.st_dev),
        int(stat_result.st_ino),
        int(stat_result.st_size),
        int(stat_result.st_mtime_ns),
        int(stat_result.st_ctime_ns),
    )


def _forget_verified_path(path: Path) -> None:
    path_text = str(path)
    with _VERIFIED_FILE_CACHE_LOCK:
        for key in tuple(_VERIFIED_FILE_CACHE):
            if key[0] == path_text:
                del _VERIFIED_FILE_CACHE[key]


def _source_file_identity(source_path: Path) -> dict[str, str]:
    path = Path(source_path).resolve()
    return {
        "resolved_path": str(path),
        "original_name": path.name,
        "suffix": path.suffix.lower(),
        "sha256": sha256_file(path),
    }


def _create_dataset(create_dataset, dataset: Dataset) -> Dataset:
    create_dataset(dataset)
    return dataset


def _create_dataset_on_connection(create_dataset_on_connection, conn, dataset: Dataset) -> Dataset:
    create_dataset_on_connection(conn, dataset)
    return dataset


def _dedup_reference_dataset(dataset: Dataset, existing: Dataset) -> Dataset:
    return Dataset(
        id=dataset.id,
        task_id=dataset.task_id,
        role=dataset.role,
        source_path=existing.source_path,
        format=existing.format,
        sheet=existing.sheet,
        row_count=existing.row_count,
        columns=existing.columns,
        has_target=existing.has_target,
        target_col=existing.target_col,
        created_at=dataset.created_at,
        content_hash=dataset.content_hash,
    )


def _dedup_reference_audit(dataset: Dataset, existing: Dataset) -> dict:
    return {
        "kind": "dataset.dedup_reference",
        "target_ref": dataset.id,
        "outcome": "succeeded",
        "detail": {
            "task_id": dataset.task_id,
            "content_hash": dataset.content_hash,
            "reused_dataset_id": existing.id,
            "reused_task_id": existing.task_id,
            "source_path": dataset.source_path,
        },
    }


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


__all__ = ["DatasetRegistry"]

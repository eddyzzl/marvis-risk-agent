"""Frozen dual-dataset requests and atomic publication for detail features."""

from dataclasses import asdict
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import tempfile
import time
import uuid

import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from marvis.artifacts import ArtifactUnitOfWork
from marvis.data.authenticated_snapshot import authenticated_file_snapshot
from marvis.data.backend import DataBackend
from marvis.data.errors import DatasetContentDriftError
from marvis.data.registry import AuthenticatedDatasetBinding, DatasetRegistry
from marvis.db_schema import connect
from marvis.decision_twin._canonical import canonical_json, content_hash
from marvis.files import sha256_file
from marvis.institution.policy import actor_context, authorize_on_connection, current_actor
from marvis.modeling_holdout.guards import cohort_tx, record_exposure
from marvis.repositories.audit import _write_audit_row
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.task_artifacts import TaskArtifactRepository
from marvis.risk_context.event_contracts import Hash, Id
from marvis.risk_context.feature_factory_contracts import DetailFeatureFactoryContract
from marvis.risk_context.feature_factory_inputs import FeatureInputError
from marvis.risk_context.feature_factory_kernel import FactoryBudget, build_feature_table
from marvis.risk_context.source_repository import require_actor


ORIGIN = "feature.build_detail_features.v1"
TABLE_KIND = "detail_feature_table"
EVIDENCE_KIND = "detail_feature_evidence"
SOURCE_BYTES = 4 * 1024**3
PROPOSAL_TTL = 900


class FeatureFactoryError(ValueError):
    def __init__(self, code, status=409):
        self.code, self.status = code, status
        super().__init__(code)


class FeatureFactoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    observation_dataset_id: Id
    observation_content_hash: Hash
    detail_dataset_id: Id
    detail_content_hash: Hash
    workspace_revision: StrictInt = Field(ge=0)
    contract: DetailFeatureFactoryContract


class FeatureFactoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: Id
    proposal_hash: Hash


class _FactoryBackend(DataBackend):
    """Profile a bounded sample even in the legacy 5k–200k middle range."""

    def _sample_rows_uncached(self, path, n, *, seed):
        # Factory artifacts are Parquet. The base implementation reads the full
        # middle-sized frame before sampling, which defeats a streaming output.
        query = (f"SELECT * FROM {self._duckdb_rel(path)} "
                 f"USING SAMPLE reservoir({int(n)} ROWS) REPEATABLE ({int(seed)})")
        with self._connect() as conn:
            return conn.execute(query).df()


def _safe_directory(root, *parts):
    root = Path(root).absolute()
    path = root
    for part in parts:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", part):
            raise FeatureFactoryError("feature_path_invalid")
        path = path / part
    # Reject symlink traversal, including an existing .staging supplied by a
    # concurrent writer. Do not resolve away the evidence before checking it.
    for candidate in (path, *path.parents):
        if candidate.is_symlink():
            raise FeatureFactoryError("feature_path_symlink")
        if candidate == root:
            break
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (path / ".staging").is_symlink():
        raise FeatureFactoryError("feature_path_symlink")
    return path


class FeatureFactoryService:
    def __init__(self, settings, *, initialize=True):
        self.settings = settings
        self.registry = DatasetRegistry(DatasetRepository(settings.db_path), _FactoryBackend(settings.datasets_dir), settings.datasets_dir)
        self.artifacts = TaskArtifactRepository(settings.db_path)
        self.secret = settings.plugin_admin_token_path.read_bytes().strip()
        if not self.secret:
            raise FeatureFactoryError("feature_authority_unavailable")
        if not initialize:
            return  # Read guards already own a database snapshot; never nest DDL.
        with connect(settings.db_path) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS feature_factory_requests(
                id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                actor_id TEXT NOT NULL, payload TEXT NOT NULL, signature TEXT NOT NULL)""")
            conn.execute("""CREATE TRIGGER IF NOT EXISTS feature_factory_request_immutable
                BEFORE UPDATE ON feature_factory_requests BEGIN
                SELECT RAISE(ABORT,'feature request is immutable'); END""")
            conn.execute("""CREATE TRIGGER IF NOT EXISTS feature_factory_request_no_delete
                BEFORE DELETE ON feature_factory_requests
                WHEN EXISTS(SELECT 1 FROM tasks WHERE id=OLD.task_id) BEGIN
                SELECT RAISE(ABORT,'feature request is immutable'); END""")
            conn.execute("""CREATE TABLE IF NOT EXISTS feature_factory_executions(
                request_id TEXT PRIMARY KEY REFERENCES feature_factory_requests(id) ON DELETE CASCADE,
                proposal_hash TEXT NOT NULL, owner_token TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('running','completed','failed')),
                started_at REAL NOT NULL, ended_at REAL, receipt TEXT, signature TEXT, error_code TEXT)""")

    def _sign(self, payload):
        return hmac.new(self.secret, (ORIGIN + canonical_json(payload)).encode(), hashlib.sha256).hexdigest()

    def _access(self, conn, task_id, actor_id, *, write=False):
        if current_actor(self.settings.db_path) not in (None, actor_id):
            raise FeatureFactoryError("feature_actor_binding_mismatch", 403)
        principal = conn.execute("SELECT status,expires_at FROM local_principals WHERE id=?", (actor_id,)).fetchone()
        if not principal or principal["status"] != "active" or datetime.fromisoformat(principal["expires_at"]).timestamp() <= time.time():
            raise FeatureFactoryError("feature_session_required", 403)
        production = conn.execute("SELECT status FROM production_principals WHERE local_principal_id=?", (actor_id,)).fetchone()
        if production and production["status"] != "active":
            raise FeatureFactoryError("feature_actor_inactive", 403)
        if not conn.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone():
            raise FeatureFactoryError("feature_task_not_found", 404)
        for action in (("read", "write", "execute") if write else ("read",)):
            authorize_on_connection(conn, "task", task_id, action, actor_id=actor_id)
        cohort = cohort_tx(conn, task_id)
        if cohort:
            require_actor(conn, actor_id, {"maker"})
            if cohort["developer_id"] != actor_id:
                raise FeatureFactoryError("feature_blind_developer_required", 403)
            if write and conn.execute("SELECT 1 FROM blind_oot_freezes WHERE cohort_id=?", (cohort["id"],)).fetchone():
                raise FeatureFactoryError("feature_blind_development_frozen")

    @staticmethod
    def _revision(conn, task_id, expected):
        row = conn.execute("SELECT revision FROM data_workspaces WHERE task_id=?", (task_id,)).fetchone()
        if (row[0] if row else 0) != expected:
            raise FeatureFactoryError("feature_workspace_revision_changed")

    def _binding(self, task_id, item):
        digest = item["content_hash"]
        relative = f"_cas/{digest}/{digest}.parquet"
        return AuthenticatedDatasetBinding(item["dataset_id"], task_id, digest, relative,
                                           self.settings.datasets_dir / relative, item["row_count"])

    def _verify_sources(self, conn, body):
        for item in body["bindings"].values():
            binding = self._binding(body["task_id"], item)
            authorize_on_connection(conn, "dataset", binding.dataset_id, "read", actor_id=body["actor_id"])
            dataset = self.registry.verify_dataset_binding_on_connection(conn, binding)
            if dataset.target_col != item["target_col"] or dataset.role != item["role"]:
                raise FeatureFactoryError("feature_dataset_semantics_changed")
            record_exposure(self.settings.db_path, self.settings.workspace, binding.path, conn=conn, content_hash=binding.content_hash)
            self.registry._validate_blind_frame(binding.path, body["task_id"], conn)

    def prepare(self, task_id, payload: FeatureFactoryRequest, actor_id):
        payload = FeatureFactoryRequest.model_validate(payload.model_dump())
        with connect(self.settings.db_path) as conn:
            self._access(conn, task_id, actor_id, write=True)
            self._revision(conn, task_id, payload.workspace_revision)
        with actor_context(self.settings.db_path, actor_id, task_id):
            bindings = {}
            total_bytes = 0
            for name, identifier, digest, columns in (
                ("observations", payload.observation_dataset_id, payload.observation_content_hash, payload.contract.observation),
                ("details", payload.detail_dataset_id, payload.detail_content_hash, payload.contract.detail),
            ):
                try:
                    binding = self.registry.authenticate_dataset_binding(identifier, expected_task_id=task_id, expected_content_hash=digest)
                except (DatasetContentDriftError, KeyError):
                    raise FeatureFactoryError("feature_dataset_binding_changed") from None
                total_bytes += binding.path.stat().st_size
                if total_bytes > SOURCE_BYTES:
                    raise FeatureFactoryError("feature_source_byte_budget", 422)
                dataset = self.registry.get(identifier)
                with authenticated_file_snapshot(binding.path, root=self.settings.datasets_dir, expected_sha256=digest) as stream:
                    with pq.ParquetFile(stream) as parquet:
                        schema = parquet.schema_arrow
                        if parquet.metadata.num_rows != binding.row_count or len(set(schema.names)) != len(schema.names) or not set(columns.model_dump().values()) <= set(schema.names):
                            raise FeatureFactoryError("feature_source_schema_mismatch", 422)
                        if name == "observations" and set(n.casefold() for n in schema.names) & set(n.casefold() for n in payload.contract.output_columns()):
                            raise FeatureFactoryError("feature_output_column_collision", 422)
                        schema_hash = hashlib.sha256(schema.serialize().to_pybytes()).hexdigest()
                bindings[name] = {"dataset_id": identifier, "content_hash": digest, "row_count": binding.row_count,
                                  "schema_hash": schema_hash, "target_col": dataset.target_col, "role": dataset.role}
            body = {"schema_version": "detail-feature-request.v1", "request_id": uuid.uuid4().hex,
                    "task_id": task_id, "actor_id": actor_id, "request": payload.model_dump(mode="json"), "bindings": bindings,
                    "created_at": time.time(), "expires_at": time.time() + PROPOSAL_TTL,
                    "budget": asdict(FactoryBudget()), "source_bytes": SOURCE_BYTES}
            with connect(self.settings.db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")
                self._access(conn, task_id, actor_id, write=True)
                self._revision(conn, task_id, payload.workspace_revision)
                self._verify_sources(conn, body)
                conn.execute("INSERT INTO feature_factory_requests VALUES(?,?,?,?,?)",
                             (body["request_id"], task_id, actor_id, canonical_json(body), self._sign(body)))
            return self._proposal(body)

    @staticmethod
    def _proposal(body):
        return {"status": "needs_confirmation", "execution_started": False, "request_id": body["request_id"],
                "proposal_hash": content_hash(body), "request": body["request"], "bindings": body["bindings"],
                "expires_at": body["expires_at"], "budget": body["budget"], "source_bytes": body["source_bytes"],
                "definitions": DetailFeatureFactoryContract.model_validate(body["request"]["contract"]).statistic_definitions(),
                "activate_output": False, "historical_platform_visibility": "unverified"}

    def _request(self, conn, task_id, inputs, actor_id):
        self._access(conn, task_id, actor_id)
        row = conn.execute("SELECT * FROM feature_factory_requests WHERE id=? AND task_id=?", (inputs.request_id, task_id)).fetchone()
        if not row or row["actor_id"] != actor_id:
            raise FeatureFactoryError("feature_request_not_found", 404)
        try:
            body = json.loads(row["payload"])
            valid = (hmac.compare_digest(row["signature"], self._sign(body))
                     and body["schema_version"] == "detail-feature-request.v1"
                     and body["request_id"] == inputs.request_id and body["task_id"] == task_id and body["actor_id"] == actor_id
                     and content_hash(body) == inputs.proposal_hash)
        except (ValueError, TypeError, KeyError):
            valid = False
        if not valid:
            raise FeatureFactoryError("feature_reviewed_request_mismatch")
        return body

    def authorize_inputs(self, conn, task_id, inputs, actor_id):
        return self._request(conn, task_id, FeatureFactoryInput.model_validate(inputs), actor_id)

    def review_on_connection(self, conn, task_id, inputs, actor_id):
        """Recheck the exact frozen proposal within the caller's publication transaction."""
        body = self._request(conn, task_id, inputs, actor_id)
        self._access(conn, task_id, actor_id, write=True)
        self._revision(conn, task_id, body["request"]["workspace_revision"])
        if time.time() >= body["expires_at"]:
            raise FeatureFactoryError("feature_proposal_expired")
        with actor_context(self.settings.db_path, actor_id, task_id):
            self._verify_sources(conn, body)
        return self._proposal(body)

    def read(self, task_id, inputs: FeatureFactoryInput, actor_id):
        """Recover an authenticated proposal/status/result without computing."""
        inputs = FeatureFactoryInput.model_validate(inputs.model_dump())
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN")
            body = self._request(conn, task_id, inputs, actor_id)
            execution = conn.execute("SELECT * FROM feature_factory_executions WHERE request_id=?", (inputs.request_id,)).fetchone()
            if execution is None:
                proposal = self._proposal(body)
                if time.time() >= body["expires_at"]:
                    proposal["status"] = "expired"
                return proposal
            if execution["proposal_hash"] != inputs.proposal_hash:
                raise FeatureFactoryError("feature_execution_identity_mismatch")
            if execution["state"] == "completed":
                return self._replay(conn, body, execution)
            return {"status": execution["state"], "request_id": inputs.request_id,
                    "proposal_hash": inputs.proposal_hash, "error_code": execution["error_code"],
                    "execution_started": True, "new_proposal_required": execution["state"] == "failed",
                    "automatic_retry_allowed": False, "state_basis": "durable_claim_not_process_liveness"}

    def download_snapshot(self, task_id, inputs, actor_id, kind):
        """Return authenticated bytes, retaining no mutable source pathname in the response."""
        if kind not in {"table", "evidence"}:
            raise FeatureFactoryError("feature_download_kind_invalid", 404)
        snapshot = tempfile.SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
        try:
            with connect(self.settings.db_path) as conn:
                conn.execute("BEGIN")
                body = self._request(conn, task_id, inputs, actor_id)
                execution = conn.execute("SELECT * FROM feature_factory_executions WHERE request_id=?", (inputs.request_id,)).fetchone()
                if execution is None or execution["state"] != "completed" or execution["proposal_hash"] != inputs.proposal_hash:
                    raise FeatureFactoryError("feature_download_not_completed")
                result = self._replay(conn, body, execution)
                identifier = result["table_artifact_id" if kind == "table" else "evidence_artifact_id"]
                row = conn.execute("SELECT path FROM task_artifacts WHERE id=? AND task_id=?", (identifier, task_id)).fetchone()
                root = self.settings.datasets_dir if kind == "table" else self.settings.tasks_dir
                expected = result["content_hash" if kind == "table" else "evidence_hash"]
                digest, size = hashlib.sha256(), 0
                with authenticated_file_snapshot(Path(row["path"]), root=root, expected_sha256=expected) as source:
                    while chunk := source.read(64 * 1024):
                        snapshot.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                if not hmac.compare_digest(digest.hexdigest(), expected):
                    raise FeatureFactoryError("feature_download_content_changed")
            # A long copy must not retain access revoked while it was reading.
            with connect(self.settings.db_path) as conn:
                self._request(conn, task_id, inputs, actor_id)
                authorize_on_connection(conn, "artifact", identifier, "read", actor_id=actor_id)
            snapshot.seek(0)
            return snapshot, size
        except Exception:
            snapshot.close()
            raise

    def execute(self, task_id, inputs: FeatureFactoryInput, actor_id, *, invocation=None):
        inputs = FeatureFactoryInput.model_validate(inputs.model_dump())
        # This transaction claims the single computation before touching private
        # input copies. A crashed running claim never implicitly reruns.
        replay, replay_uow = None, ArtifactUnitOfWork()
        try:
            with connect(self.settings.db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")
                body = self._request(conn, task_id, inputs, actor_id)
                existing = conn.execute("SELECT * FROM feature_factory_executions WHERE request_id=?", (inputs.request_id,)).fetchone()
                if existing:
                    if existing["proposal_hash"] != inputs.proposal_hash:
                        raise FeatureFactoryError("feature_execution_identity_mismatch")
                    if existing["state"] != "completed":
                        raise FeatureFactoryError("feature_execution_in_progress" if existing["state"] == "running" else "feature_execution_failed_new_proposal_required")
                    replay = self._replay(conn, body, existing)
                    self._record_invocation(conn, replay_uow, body, replay, invocation)
                else:
                    self._access(conn, task_id, actor_id, write=True)
                    self._revision(conn, task_id, body["request"]["workspace_revision"])
                    if time.time() >= body["expires_at"]:
                        raise FeatureFactoryError("feature_proposal_expired")
                    owner = uuid.uuid4().hex
                    conn.execute("INSERT INTO feature_factory_executions(request_id,proposal_hash,owner_token,state,started_at) VALUES(?,?,?,'running',?)",
                                 (inputs.request_id, inputs.proposal_hash, owner, time.time()))
        except Exception:
            replay_uow.rollback()
            raise
        if replay is not None:
            replay_uow.commit()
            return replay
        try:
            with actor_context(self.settings.db_path, actor_id, task_id):
                return self._execute(body, owner, invocation)
        except Exception as exc:
            code = exc.code if isinstance(exc, (FeatureFactoryError, FeatureInputError)) else "feature_factory_execution_failed"
            with connect(self.settings.db_path) as conn:
                conn.execute("UPDATE feature_factory_executions SET state='failed',ended_at=?,error_code=? WHERE request_id=? AND owner_token=? AND state='running'",
                             (time.time(), code, inputs.request_id, owner))
            raise FeatureFactoryError(code, getattr(exc, "status", 422)) from None

    def _record_invocation(self, conn, uow, body, result, invocation):
        if invocation is None:
            return
        artifact = conn.execute("SELECT * FROM task_artifacts WHERE id=? AND task_id=? AND kind=?",
                                (result["evidence_artifact_id"], body["task_id"], EVIDENCE_KIND)).fetchone()
        if artifact is None:
            raise FeatureFactoryError("feature_native_artifact_missing")
        invocation.record(conn, uow, artifact=dict(artifact), output=result,
                          authority={"actor_id": body["actor_id"], "factory_request": {
                              "request_id": body["request_id"], "proposal_hash": content_hash(body)}})

    def _execute(self, body, owner, invocation):
        task_id = body["task_id"]
        request = FeatureFactoryRequest.model_validate(body["request"])
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._access(conn, task_id, body["actor_id"], write=True)
            self._revision(conn, task_id, request.workspace_revision)
            self._verify_sources(conn, body)
        table_root = _safe_directory(self.settings.datasets_dir, task_id, "feature_factory")
        evidence_root = _safe_directory(self.settings.tasks_dir, task_id, "feature_factory")
        if (table_root / (body["request_id"] + ".parquet")).exists() or (evidence_root / (body["request_id"] + ".json")).exists():
            raise FeatureFactoryError("feature_unregistered_output_exists")
        uow = ArtifactUnitOfWork()
        try:
            table = uow.stage_file(table_root, body["request_id"] + ".parquet")
            evidence = uow.stage_file(evidence_root, body["request_id"] + ".json")
            with tempfile.TemporaryDirectory(prefix=".feature-private-", dir=table_root) as folder:
                paths = {}
                copied = 0
                for name, item in body["bindings"].items():
                    binding = self._binding(task_id, item)
                    path = Path(folder) / f"{name}.parquet"
                    with authenticated_file_snapshot(binding.path, root=self.settings.datasets_dir, expected_sha256=binding.content_hash) as stream:
                        with path.open("xb") as target:
                            while block := stream.read(1024**2):
                                copied += len(block)
                                if copied > body["source_bytes"]:
                                    raise FeatureFactoryError("feature_source_byte_budget", 422)
                                target.write(block)
                    if sha256_file(path) != binding.content_hash:
                        raise FeatureFactoryError("feature_private_snapshot_changed")
                    paths[name] = path
                result = build_feature_table(paths["observations"], paths["details"], table.path,
                                             request.contract, budget=FactoryBudget(**body["budget"]))
                if (result.observation_rows != body["bindings"]["observations"]["row_count"]
                        or result.detail_rows != body["bindings"]["details"]["row_count"]):
                    raise FeatureFactoryError("feature_calculated_input_identity_changed")
            evidence_body = {"schema_version": "detail-feature-evidence.v1", "request_id": body["request_id"],
                             "proposal_hash": content_hash(body), "task_id": task_id, "actor_id": body["actor_id"],
                             "bindings": body["bindings"], "contract": request.contract.model_dump(mode="json"),
                             "definitions": request.contract.statistic_definitions(), "result": asdict(result),
                             "workspace_revision": request.workspace_revision, "activate_output": False}
            _safe_directory(self.settings.tasks_dir, task_id, "feature_factory")
            descriptor = os.open(evidence.path, os.O_WRONLY | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(canonical_json({"body": evidence_body, "signature": self._sign(evidence_body)}).encode())
            evidence_hash = sha256_file(evidence.path)
            for staged, expected in ((table, result.content_hash), (evidence, evidence_hash)):
                if staged.path.is_symlink() or not staged.path.is_file() or sha256_file(staged.path) != expected or staged.final_path.exists() or staged.final_path.is_symlink():
                    raise FeatureFactoryError("feature_staging_changed")
            _safe_directory(self.settings.datasets_dir, task_id, "feature_factory")
            _safe_directory(self.settings.tasks_dir, task_id, "feature_factory")

            def persist(conn):
                conn.execute("BEGIN IMMEDIATE")
                self._access(conn, task_id, body["actor_id"], write=True)
                self._request(conn, task_id, FeatureFactoryInput(request_id=body["request_id"], proposal_hash=content_hash(body)), body["actor_id"])
                self._revision(conn, task_id, request.workspace_revision)
                self._verify_sources(conn, body)
                dataset = self.registry.register_existing_on_connection(conn, table.final_path, task_id=task_id, role="sample",
                                                                        target_col_override=body["bindings"]["observations"]["target_col"])
                if dataset.row_count != result.observation_rows or dataset.content_hash != result.content_hash:
                    raise FeatureFactoryError("feature_registered_output_changed")
                provenance = {"request_id": body["request_id"], "proposal_hash": content_hash(body),
                              "dataset_id": dataset.id, "bindings": body["bindings"], "availability_mode": result.availability_mode}
                artifacts = {}
                for kind, staged, digest in ((TABLE_KIND, table, result.content_hash), (EVIDENCE_KIND, evidence, evidence_hash)):
                    if staged.final_path.is_symlink() or sha256_file(staged.final_path) != digest:
                        raise FeatureFactoryError("feature_published_output_changed")
                    artifacts[kind] = self.artifacts.register_on_connection(conn, task_id=task_id, kind=kind,
                        path=str(staged.final_path), content_hash=digest, origin_tool=ORIGIN, provenance=provenance)
                receipt = {"request_id": body["request_id"], "proposal_hash": content_hash(body), "task_id": task_id,
                           "actor_id": body["actor_id"], "dataset_id": dataset.id, "content_hash": result.content_hash,
                           "row_count": result.observation_rows, "detail_rows": result.detail_rows,
                           "table_artifact_id": artifacts[TABLE_KIND]["id"], "evidence_artifact_id": artifacts[EVIDENCE_KIND]["id"],
                           "evidence_hash": evidence_hash, "workspace_revision": request.workspace_revision,
                           "availability_mode": result.availability_mode, "historical_platform_visibility": "unverified",
                           "activate_output": False, "status_counts": result.status_counts}
                changed = conn.execute("UPDATE feature_factory_executions SET state='completed',ended_at=?,receipt=?,signature=? WHERE request_id=? AND owner_token=? AND proposal_hash=? AND state='running'",
                                       (time.time(), canonical_json(receipt), self._sign(receipt), body["request_id"], owner, content_hash(body))).rowcount
                if changed != 1:
                    raise FeatureFactoryError("feature_execution_claim_changed")
                _write_audit_row(conn, kind="feature.factory.completed", target_ref=body["request_id"], actor=body["actor_id"],
                                 inputs_hash=content_hash(body), outcome="succeeded", detail={"receipt": receipt, "signature": self._sign(receipt)})
                output = {"status": "completed", "replayed": False, **receipt}
                self._record_invocation(conn, uow, body, output, invocation)
                self._verify_sources(conn, body)
                for staged, digest in ((table, result.content_hash), (evidence, evidence_hash)):
                    if staged.final_path.is_symlink() or sha256_file(staged.final_path) != digest:
                        raise FeatureFactoryError("feature_published_output_changed")
                return output

            return uow.finalize_with_connection(lambda: connect(self.settings.db_path), persist)
        except Exception:
            uow.rollback()
            raise

    def _replay(self, conn, body, execution):
        try:
            receipt = json.loads(execution["receipt"])
            valid = (hmac.compare_digest(execution["signature"], self._sign(receipt))
                     and receipt["proposal_hash"] == content_hash(body) and receipt["task_id"] == body["task_id"]
                     and receipt["actor_id"] == body["actor_id"] and receipt["request_id"] == body["request_id"])
        except (ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            raise FeatureFactoryError("feature_receipt_authentication_failed")
        with actor_context(self.settings.db_path, body["actor_id"], body["task_id"]):
            dataset = self.registry._repo.get_dataset_on_connection(conn, receipt["dataset_id"])
            if dataset is None or dataset.task_id != body["task_id"] or dataset.content_hash != receipt["content_hash"] or dataset.row_count != receipt["row_count"]:
                raise FeatureFactoryError("feature_completed_dataset_changed")
            path = self.settings.datasets_dir / dataset.source_path
            with authenticated_file_snapshot(path, root=self.settings.datasets_dir, expected_sha256=receipt["content_hash"]):
                pass
            for key, kind, digest in (("table_artifact_id", TABLE_KIND, receipt["content_hash"]),
                                      ("evidence_artifact_id", EVIDENCE_KIND, receipt["evidence_hash"])):
                authorize_on_connection(conn, "artifact", receipt[key], "read", actor_id=body["actor_id"])
                artifact = conn.execute("SELECT * FROM task_artifacts WHERE id=? AND task_id=? AND kind=?", (receipt[key], body["task_id"], kind)).fetchone()
                if not artifact or artifact["content_hash"] != digest or artifact["origin_tool"] != ORIGIN:
                    raise FeatureFactoryError("feature_completed_artifact_changed")
                root = self.settings.datasets_dir if kind == TABLE_KIND else self.settings.tasks_dir
                with authenticated_file_snapshot(Path(artifact["path"]), root=root, expected_sha256=digest):
                    pass
        return {"status": "completed", "replayed": True, **receipt}

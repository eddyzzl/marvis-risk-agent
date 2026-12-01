"""Signed, append-only local randomization for a predeclared fixed cohort."""

from datetime import UTC, datetime
import hashlib
import hmac
import json
import re

from marvis.data.backend import DataBackend
from marvis.data.registry import DatasetRegistry
from marvis.db_schema import connect
from marvis.decision_twin._canonical import canonical_json, content_hash, iso_z
from marvis.decision_twin.batch_material import MAX_BATCH_ROWS, scalar, timestamp
from marvis.decision_twin.trial_design import TrialDesign, sample_plan
from marvis.institution.policy import authorize_on_connection
from marvis.packs.strategy.dsl import strategy_spec_hash
from marvis.repositories.datasets import DatasetRepository
from marvis.repositories.strategy import _strategy_spec_from_row
from marvis.repositories.tasks import TaskRepository
from marvis.reference_decision.contracts import DecisionError
from marvis.risk_context.source_repository import require_actor


def _error(code, status=409):
    raise DecisionError("randomized_trial_" + code, status)


class RandomizedTrials:
    def __init__(self, settings, task_id):
        self.settings = settings
        self.task = task_id
        TaskRepository(settings.db_path).get_task(task_id)
        self.registry = DatasetRegistry(
            DatasetRepository(settings.db_path),
            DataBackend(settings.datasets_dir),
            settings.datasets_dir,
        )
        self.secret = settings.plugin_admin_token_path.read_bytes().strip()
        if not self.secret:
            _error("authentication_unavailable", 503)
        with connect(settings.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS decision_trial_evidence (
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    trial_id TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL,
                    digest TEXT NOT NULL, signature TEXT NOT NULL,
                    PRIMARY KEY(task_id,trial_id,kind)
                );
                CREATE TRIGGER IF NOT EXISTS decision_trial_immutable_update BEFORE UPDATE ON decision_trial_evidence
                    BEGIN SELECT RAISE(ABORT,'immutable trial evidence'); END;
                CREATE TRIGGER IF NOT EXISTS decision_trial_immutable_delete BEFORE DELETE ON decision_trial_evidence
                    WHEN EXISTS(SELECT 1 FROM tasks WHERE id=OLD.task_id)
                    BEGIN SELECT RAISE(ABORT,'immutable trial evidence'); END;
            """)

    def _mac(self, payload):
        return hmac.new(
            self.secret,
            canonical_json(["decision-trial.v1", self.task, *payload]).encode(),
            hashlib.sha256,
        ).hexdigest()

    def _get(self, conn, trial_id, kind, *, required=True):
        row = conn.execute(
            "SELECT * FROM decision_trial_evidence WHERE task_id=? AND trial_id=? AND kind=?",
            (self.task, trial_id, kind),
        ).fetchone()
        if row is None:
            if required:
                _error("evidence_missing", 404)
            return None
        body = json.loads(row["body"])
        if content_hash(body) != row["digest"] or not hmac.compare_digest(
            row["signature"], self._mac([trial_id, kind, row["digest"]])
        ):
            _error("evidence_integrity_failed")
        return body

    def _put(self, conn, trial_id, kind, body):
        digest = content_hash(body)
        conn.execute(
            "INSERT INTO decision_trial_evidence VALUES(?,?,?,?,?,?)",
            (
                self.task,
                trial_id,
                kind,
                canonical_json(body),
                digest,
                self._mac([trial_id, kind, digest]),
            ),
        )

    def _guard(self, conn, actor, roles, action):
        authorize_on_connection(conn, "task", self.task, action)
        return require_actor(conn, actor, roles)

    def _owner(self, conn, trial_id, actor, roles, action):
        role = self._guard(conn, actor, roles, action)
        design = self._get(conn, trial_id, "design")
        if role == "maker" and actor != design["maker_id"]:
            _error("actor_forbidden", 403)
        frozen = design["design"]
        authorize_on_connection(
            conn, "dataset", frozen["population"]["dataset_id"], "read"
        )
        for arm in ("champion", "challenger"):
            authorize_on_connection(
                conn, "strategy", frozen[arm]["strategy_id"], "read"
            )
        return design

    def _policies(self, conn, design):
        semantic = set()
        for policy in (design.champion, design.challenger):
            authorize_on_connection(conn, "strategy", policy.strategy_id, "read")
            row = conn.execute(
                "SELECT * FROM strategies WHERE id=? AND task_id=?",
                (policy.strategy_id, self.task),
            ).fetchone()
            if (
                not row
                or not row["dsl_json"]
                or row["version"] != policy.version
                or row["dsl_content_hash"] != policy.strategy_hash
                or row["asset_status"] == "retired"
            ):
                _error("policy_binding_changed")
            spec = _strategy_spec_from_row(row)
            semantic.add(strategy_spec_hash(spec))
        if len(semantic) != 2:
            _error("equivalent_policies")

    def _population(self, design, at):
        pop = design.population
        columns = [
            pop.decision_id_col,
            pop.subject_key_col,
            pop.eligible_col,
            pop.primary_member_col,
            pop.eligibility_available_at_col,
        ]
        binding = self.registry.get(pop.dataset_id)
        if binding.task_id != self.task or binding.content_hash != pop.content_hash:
            _error("dataset_binding_changed")
        if not 0 < binding.row_count <= MAX_BATCH_ROWS:
            _error("cohort_exceeds_local_row_capacity")
        frame = self.registry.read_authenticated_parquet_snapshot(
            pop.dataset_id, columns=columns
        )
        rows, ids, units = [], set(), {}
        for raw in frame[columns].itertuples(index=False, name=None):
            decision, subject, eligible, primary = (scalar(value) for value in raw[:4])
            if (
                not isinstance(decision, str)
                or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", decision)
                or not isinstance(subject, str)
                or not re.fullmatch(r"[0-9a-f]{64}", subject)
                or type(eligible) is not bool
                or type(primary) is not bool
                or (not eligible and primary)
            ):
                _error("invalid_frozen_member")
            available = timestamp(raw[4], "trial_eligibility_available_at")
            if available > at:
                _error("eligibility_not_available_at_freeze")
            if decision in ids:
                _error("duplicate_decision_identity")
            ids.add(decision)
            payload = {
                "decision_id": decision,
                "subject_key": subject,
                "eligible": eligible,
                "primary_member": primary,
                "eligibility_available_at": iso_z(available),
            }
            rows.append(payload)
            if eligible:
                units[subject] = units.get(subject, 0) + primary
        if not units or any(count != 1 for count in units.values()):
            _error("one_eligible_primary_member_per_unit_required")
        rows.sort(key=lambda row: row["decision_id"])
        stats = {
            "source_rows": len(rows),
            "eligible_rows": sum(r["eligible"] for r in rows),
            "eligible_units": len(units),
            "membership_hash": content_hash(rows),
        }
        return rows, stats

    def propose(self, design, actor):
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._guard(conn, actor, {"maker"}, "write")
            old = self._get(conn, design.trial_id, "design", required=False)
            if old:
                if old["maker_id"] != actor:
                    _error("actor_forbidden", 403)
                if old["design"] != design.model_dump():
                    _error("design_conflict")
                return old
            self._policies(conn, design)
            now = datetime.now(UTC)
            _, population = self._population(design, now)
            plan = sample_plan(design)
            body = {
                "schema_version": "decision-trial.design.v1",
                "task_id": self.task,
                "trial_id": design.trial_id,
                "maker_id": actor,
                "frozen_at": iso_z(now),
                "design": design.model_dump(),
                "sample_plan": plan,
                "population": population,
                "assignment_method": "preregistered_complete_randomization_hmac_sha256",
            }
            # This commitment binds a hidden deterministic seed before assignment or checker approval.
            seed = self._mac(["shuffle", content_hash(body)])
            body["seed_commitment"] = hashlib.sha256(bytes.fromhex(seed)).hexdigest()
            body["design_hash"] = content_hash(body)
            self._put(conn, design.trial_id, "design", body)
            return body

    def approve(self, trial_id, approval, actor):
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            design = self._owner(conn, trial_id, actor, {"checker"}, "approve")
            if (
                approval.design_hash != design["design_hash"]
                or actor == design["maker_id"]
            ):
                _error("approval_binding_invalid")
            previous = self._get(conn, trial_id, "approval", required=False)
            if previous:
                if (
                    previous["checker_id"] != actor
                    or previous["approval"] != approval.model_dump()
                ):
                    _error("approval_conflict")
                return previous
            if approval.decision == "approve":
                self._check_frozen(conn, design)
                seats = sum(
                    arm["enrolled_units"]
                    for arm in design["sample_plan"]["arms"].values()
                )
                if design["population"]["eligible_units"] < seats:
                    _error("insufficient_eligible_units")
            body = {
                "schema_version": "decision-trial.approval.v1",
                "task_id": self.task,
                "trial_id": trial_id,
                "checker_id": actor,
                "approved_at": iso_z(datetime.now(UTC)),
                "approval": approval.model_dump(),
            }
            body["approval_hash"] = content_hash(body)
            self._put(conn, trial_id, "approval", body)
            return body

    def _check_frozen(self, conn, design):
        spec = TrialDesign.model_validate(design["design"])
        self._policies(conn, spec)
        return self._frozen_population(design, spec)

    def _frozen_population(self, design, spec):
        rows, current = self._population(
            spec, timestamp(design["frozen_at"], "trial_frozen_at")
        )
        if current != design["population"]:
            _error("population_changed")
        return rows

    def enroll(self, trial_id, request, actor):
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            design = self._owner(conn, trial_id, actor, {"maker"}, "execute")
            approval = self._get(conn, trial_id, "approval")
            if (
                approval["approval"]["decision"] != "approve"
                or request.approval_hash != approval["approval_hash"]
                or request.design_hash != design["design_hash"]
                or approval["approval"]["design_hash"] != request.design_hash
            ):
                _error("enrollment_not_approved")
            previous = self._get(conn, trial_id, "enrollment", required=False)
            if previous is not None:
                return self._enrollment_summary(previous)
            rows = self._check_frozen(conn, design)
            members = self._allocate(design, approval, rows, iso_z(datetime.now(UTC)))
            counts = {
                arm: sum(r["arm"] == arm and r["primary_member"] for r in members)
                for arm in ("champion", "challenger")
            }
            body = {
                "schema_version": "decision-trial.enrollment.v1",
                "task_id": self.task,
                "trial_id": trial_id,
                "design_hash": request.design_hash,
                "approval_hash": request.approval_hash,
                "member_count": len(members),
                "unit_counts": counts,
                "membership_hash": content_hash(members),
                "members": members,
                "status": "enrolled_fixed_sample",
                "winner": None,
                "external_execution_verified": False,
            }
            self._put(conn, trial_id, "enrollment", body)
            return self._enrollment_summary(body)

    def _allocate(self, design, approval, rows, assigned_at):
        original = {
            k: v
            for k, v in design.items()
            if k not in {"seed_commitment", "design_hash"}
        }
        seed = bytes.fromhex(self._mac(["shuffle", content_hash(original)]))
        if hashlib.sha256(seed).hexdigest() != design["seed_commitment"]:
            _error("randomization_commitment_invalid")
        ranked = sorted(
            {row["subject_key"] for row in rows if row["eligible"]},
            key=lambda value: (hmac.digest(seed, value.encode(), "sha256"), value),
        )
        targets = design["sample_plan"]["arms"]
        champion_stop = targets["champion"]["enrolled_units"]
        total = champion_stop + targets["challenger"]["enrolled_units"]
        if total > len(ranked):
            _error("insufficient_eligible_units")
        arms = {
            subject: ("champion" if i < champion_stop else "challenger")
            for i, subject in enumerate(ranked[:total])
        }
        members = []
        for row in rows:
            arm = arms.get(row["subject_key"]) if row["eligible"] else None
            if arm is None:
                continue
            policy = design["design"][arm]
            identity = content_hash(
                [
                    "decision-trial.assignment.v1",
                    self.task,
                    design["trial_id"],
                    design["design_hash"],
                    row["decision_id"],
                ]
            )
            record = {
                "assignment_id": identity,
                "task_id": self.task,
                "trial_id": design["trial_id"],
                "design_hash": design["design_hash"],
                "approval_hash": approval["approval_hash"],
                "decision_id": row["decision_id"],
                "subject_key": row["subject_key"],
                "arm": arm,
                "strategy_id": policy["strategy_id"],
                "strategy_version": policy["version"],
                "strategy_hash": policy["strategy_hash"],
                "assigned_at": assigned_at,
                "primary_member": row["primary_member"],
            }
            members.append({**record, "receipt_hash": content_hash(record)})
        return members

    def replay(self, trial_id, actor):
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN")
            design = self._owner(
                conn, trial_id, actor, {"maker", "checker", "admin"}, "read"
            )
            approval = self._get(conn, trial_id, "approval")
            enrollment = self._get(conn, trial_id, "enrollment")
            if (
                approval["approval"]["decision"] != "approve"
                or approval["approval"]["design_hash"] != design["design_hash"]
                or enrollment["design_hash"] != design["design_hash"]
                or enrollment["approval_hash"] != approval["approval_hash"]
                or not enrollment["members"]
            ):
                _error("enrollment_binding_invalid")
            # Historical assignment uses the policy references signed during enrollment.
            # A later retirement is valid and has no effect on the frozen allocation.
            frozen = self._frozen_population(
                design, TrialDesign.model_validate(design["design"])
            )
            calculated = self._allocate(
                design, approval, frozen, enrollment["members"][0]["assigned_at"]
            )
            if (
                calculated != enrollment["members"]
                or content_hash(calculated) != enrollment["membership_hash"]
            ):
                _error("enrollment_replay_mismatch")
            return {
                "status": "replayed",
                "task_id": self.task,
                "trial_id": trial_id,
                "design_hash": design["design_hash"],
                "membership_hash": content_hash(calculated),
                "unit_counts": enrollment["unit_counts"],
            }

    @staticmethod
    def _enrollment_summary(value):
        return {k: v for k, v in value.items() if k != "members"}

    def read(self, trial_id, actor, *, require_enrollment=False):
        """For outcome reconciliation, require_enrollment returns authenticated row-level receipts."""
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN")
            design = self._owner(
                conn, trial_id, actor, {"maker", "checker", "admin"}, "read"
            )
            approval = self._get(conn, trial_id, "approval", required=False)
            enrollment = self._get(
                conn, trial_id, "enrollment", required=require_enrollment
            )
            if enrollment is not None:
                if (
                    approval is None
                    or approval["approval"]["decision"] != "approve"
                    or enrollment["approval_hash"] != approval["approval_hash"]
                    or enrollment["design_hash"] != design["design_hash"]
                    or content_hash(enrollment["members"])
                    != enrollment["membership_hash"]
                ):
                    _error("enrollment_binding_invalid")
                if not require_enrollment:
                    enrollment = self._enrollment_summary(enrollment)
            return {"design": design, "approval": approval, "enrollment": enrollment}

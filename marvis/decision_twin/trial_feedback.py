"""Link a preregistered assignment to a native decision and append-only accounting sources."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json

import pandas as pd

from marvis.artifacts import ArtifactUnitOfWork
from marvis.data.registry import AuthenticatedDatasetBinding
from marvis.db_schema import connect
from marvis.decision_twin._canonical import canonical_json, content_hash, iso_z
from marvis.decision_twin.batch_material import MAX_BATCH_ROWS, scalar, timestamp
from marvis.decision_twin.trial_accounting import AccountingEvent, flow_totals, summarize_member
from marvis.decision_twin.trials import RandomizedTrials
from marvis.institution.policy import authorize_on_connection
from marvis.operations.decision_feedback import authenticated_decision, package_for_task
from marvis.packs.strategy.dsl import canonical_strategy_json


class TrialFeedback:
    def __init__(self, settings, task_id, *, clock=None):
        self.settings = settings
        self.task = task_id
        self.trials = RandomizedTrials(settings, task_id)
        self.registry = self.trials.registry
        self.clock = clock or (lambda: datetime.now(UTC))
        with connect(settings.db_path) as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS decision_trial_accounting(
                task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                trial_id TEXT NOT NULL, source TEXT NOT NULL, event_id TEXT NOT NULL,
                revision INTEGER NOT NULL, payload TEXT NOT NULL, signature TEXT NOT NULL,
                PRIMARY KEY(task_id,source,event_id,revision));
            CREATE INDEX IF NOT EXISTS decision_trial_accounting_trial ON decision_trial_accounting(task_id,trial_id);
            CREATE TRIGGER IF NOT EXISTS decision_trial_accounting_no_update BEFORE UPDATE ON decision_trial_accounting
              BEGIN SELECT RAISE(ABORT,'immutable trial accounting'); END;
            CREATE TRIGGER IF NOT EXISTS decision_trial_accounting_no_delete BEFORE DELETE ON decision_trial_accounting
              WHEN EXISTS(SELECT 1 FROM tasks WHERE id=OLD.task_id) BEGIN SELECT RAISE(ABORT,'immutable trial accounting'); END;
            """)

    def _enrollment(self, trial, actor, expected):
        detail = self.trials.read(trial, actor, require_enrollment=True)
        if detail["enrollment"]["membership_hash"] != expected:
            raise ValueError("trial enrollment hash differs")
        if not detail["design"]["design"].get("accounting"):
            raise ValueError("trial accounting policy was not preregistered")
        return detail

    def _verify_record(self, row, trial):
        body = json.loads(row["payload"])
        e = AccountingEvent.model_validate(body["event"])
        if (
            (
                row["task_id"],
                row["trial_id"],
                row["source"],
                row["event_id"],
                row["revision"],
            )
            != (self.task, trial, e.source_id, e.event_id, e.revision)
            or body["trial_id"] != trial
            or not hmac.compare_digest(
                self.trials._mac(["accounting", body]), row["signature"]
            )
        ):
            raise ValueError("trial accounting receipt integrity failed")
        return e, body

    def _execution(
        self, conn, member, environment, packages, *, output=None, package=None, known_by=None
    ):
        found = conn.execute(
            "SELECT 1 FROM reference_decisions WHERE environment=? AND request_id=? AND status='completed'",
            (environment, member["decision_id"]),
        ).fetchone()
        if not found:
            return None, "execution_missing"
        row, response = authenticated_decision(
            conn,
            environment,
            member["decision_id"],
            output_hash=output,
            package_hash=package,
        )
        completed = timestamp(response["created_at"], "decision_at")
        if known_by is not None and completed > known_by:
            return None, "execution_missing"
        digest = row["package_hash"]
        if digest not in packages:
            manifest = package_for_task(self.settings, digest, self.task)
            policy = manifest["strategy"]
            packages[digest] = (
                policy["id"],
                policy["version"],
                hashlib.sha256(
                    canonical_strategy_json(manifest["strategy_spec"]).encode()
                ).hexdigest(),
            )
        if (
            packages[digest]
            != (
                member["strategy_id"],
                member["strategy_version"],
                member["strategy_hash"],
            )
            or response["status"] != "decided"
            or response.get("slot") != "production"
        ):
            return None, "assigned_policy_not_executed"
        if min(timestamp(row["created_at"], "request_started_at"), completed) < timestamp(member["assigned_at"], "assigned_at"):
            return None, "execution_precedes_assignment"
        return response, None

    def import_events(self, trial, request, actor):
        detail = self._enrollment(trial, actor, request.enrollment_hash)
        policy = detail["design"]["design"]["accounting"]
        members = {m["assignment_id"]: m for m in detail["enrollment"]["members"]}
        with connect(self.settings.db_path) as conn:
            self.trials._owner(conn, trial, actor, {"maker"}, "write")
            authorize_on_connection(conn, "dataset", request.dataset_id, "read")
        binding = self.registry.authenticate_dataset_binding(
            request.dataset_id, expected_task_id=self.task, expected_content_hash=request.dataset_content_hash
        )
        if not 0 < binding.row_count <= MAX_BATCH_ROWS:
            raise ValueError("trial accounting source row budget exceeded")
        frame = self.registry.read_authenticated_binding_snapshot(binding)
        if (
            not frame.columns.is_unique
            or set(frame.columns) != AccountingEvent.model_fields.keys()
        ):
            raise ValueError("trial accounting source requires its exact event columns")
        parsed = []
        for row in frame.itertuples(index=False, name=None):
            body = {
                col: scalar(v)
                if col not in {"event_at", "available_at"}
                else iso_z(timestamp(v, col))
                for col, v in zip(frame.columns, row, strict=True)
            }
            # Nullable integer columns can be represented as float in Parquet/pandas.
            for key in ("revision", "minor_unit_exponent", "amount_minor"):
                v = body[key]
                if isinstance(v, float) and v.is_integer() and abs(v) <= 2**53:
                    body[key] = int(v)
            parsed.append(AccountingEvent.model_validate(body))
        receipts, replayed, packages = [], 0, {}
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self.trials._owner(conn, trial, actor, {"maker"}, "write")
            authorize_on_connection(conn, "dataset", request.dataset_id, "read")
            now = self.clock()
            live_decisions = {}
            for e in sorted(
                parsed, key=lambda x: (x.source_id, x.event_id, x.revision)
            ):
                member = members.get(e.assignment_id)
                if (
                    not member
                    or member["decision_id"] != e.decision_id
                    or e.source_id not in policy["expected_sources"]
                ):
                    raise ValueError(
                        "accounting source or assignment differs from trial"
                    )
                if (e.currency, e.minor_unit_exponent) != (
                    policy["currency"],
                    policy["minor_unit_exponent"],
                ):
                    raise ValueError("accounting event currency unit differs")
                execution_key = (
                    e.assignment_id,
                    e.decision_output_hash,
                    e.package_hash,
                )
                if execution_key not in live_decisions:
                    decision, reason = self._execution(
                        conn,
                        member,
                        request.environment,
                        packages,
                        output=e.decision_output_hash,
                        package=e.package_hash,
                    )
                    if reason:
                        raise ValueError(reason)
                    live_decisions[execution_key] = timestamp(
                        decision["created_at"], "decision_at"
                    )
                start = live_decisions[execution_key]
                end = start + timedelta(days=policy["measurement_days"])
                event_at, available = (
                    timestamp(e.event_at, "event_at"),
                    timestamp(e.available_at, "available_at"),
                )
                if not start <= event_at <= end or available > now:
                    raise ValueError(
                        "accounting event outside decision window or future knowledge"
                    )
                close_id = "close-" + e.assignment_id
                if (e.kind == "close") != (e.event_id == close_id) or (
                    e.kind == "close" and event_at != end
                ):
                    raise ValueError("invalid trial source close identity or cutoff")
                rows = conn.execute(
                    "SELECT * FROM decision_trial_accounting WHERE task_id=? AND source=? AND event_id=? ORDER BY revision DESC LIMIT 1",
                    (self.task, e.source_id, e.event_id),
                ).fetchone()
                unchanged = conn.execute(
                    "SELECT * FROM decision_trial_accounting WHERE task_id=? AND source=? AND event_id=? AND revision=?",
                    (self.task, e.source_id, e.event_id, e.revision),
                ).fetchone()
                if unchanged:
                    existing, _ = self._verify_record(unchanged, trial)
                    if existing != e:
                        raise ValueError("conflicting trial accounting event revision")
                    replayed += 1
                else:
                    if rows:
                        prior, _ = self._verify_record(rows, trial)
                        if (
                            e.assignment_id != prior.assignment_id
                            or e.kind != prior.kind
                            or e.reverses_event_id != prior.reverses_event_id
                            or e.revision != prior.revision + 1
                            or e.previous_hash != prior.content_hash
                            or available
                            < timestamp(prior.available_at, "prior_available_at")
                        ):
                            raise ValueError(
                                "accounting correction does not bind prior event version"
                            )
                    elif e.revision != 1:
                        raise ValueError("missing prior accounting event version")
                    entry = {
                        "trial_id": trial,
                        "event": e.model_dump(),
                        "enrollment_hash": request.enrollment_hash,
                        "dataset_id": binding.dataset_id,
                        "dataset_hash": binding.content_hash,
                        "source_row_count": binding.row_count,
                        "recorded_at": iso_z(now),
                        "actor_id": actor,
                    }
                    conn.execute(
                        "INSERT INTO decision_trial_accounting VALUES(?,?,?,?,?,?,?)",
                        (
                            self.task,
                            trial,
                            e.source_id,
                            e.event_id,
                            e.revision,
                            canonical_json(entry),
                            self.trials._mac(["accounting", entry]),
                        ),
                    )
                receipts.append(
                    {
                        "source_id": e.source_id,
                        "event_id": e.event_id,
                        "revision": e.revision,
                        "event_hash": e.content_hash,
                    }
                )
            if len(receipts) != replayed:
                visible, _, _ = self._visible(conn, trial, request, now)
                for aid in {e.assignment_id for e in parsed}:
                    flow_totals([e for e in visible[aid] if e.kind != "close"])
            self.registry.verify_dataset_binding_on_connection(conn, binding)
        return {
            "inserted": len(receipts) - replayed,
            "replayed": replayed,
            "receipts": receipts,
            "execution_assurance": "native_local_reference",
            "accounting_assurance": "publisher_declared",
        }

    def _visible(self, conn, trial, request, cutoff):
        bindings, latest = {}, {}
        for row in conn.execute(
            "SELECT * FROM decision_trial_accounting WHERE task_id=? AND trial_id=? ORDER BY source,event_id,revision",
            (self.task, trial),
        ):
            event, body = self._verify_record(row, trial)
            if body["enrollment_hash"] != request.enrollment_hash:
                raise ValueError("accounting evidence enrollment mismatch")
            if (
                timestamp(body["recorded_at"], "recorded_at") > cutoff
                or timestamp(event.available_at, "available_at") > cutoff
            ):
                continue
            key = (body["dataset_id"], body["dataset_hash"])
            if key not in bindings:
                authorize_on_connection(conn, "dataset", key[0], "read")
                relative = f"_cas/{key[1]}/{key[1]}.parquet"
                binding = AuthenticatedDatasetBinding(
                    dataset_id=key[0], task_id=self.task, content_hash=key[1],
                    relative_path=relative, path=self.settings.datasets_dir / relative,
                    row_count=body["source_row_count"],
                )
                self.registry.verify_dataset_binding_on_connection(conn, binding)
                bindings[key] = binding
            latest[(event.source_id, event.event_id)] = event
        per_member = defaultdict(list)
        for e in latest.values():
            per_member[e.assignment_id].append(e)
        return (
            per_member,
            sorted(e.content_hash for e in latest.values()),
            sorted(bindings),
        )

    def _snapshot(self, conn, trial, request, detail):
        cutoff = timestamp(request.evaluated_at, "evaluated_at")
        if cutoff > self.clock() or cutoff < timestamp(
            detail["enrollment"]["members"][0]["assigned_at"], "assigned_at"
        ):
            raise ValueError("trial monitoring cutoff outside known enrollment history")
        design = detail["design"]["design"]
        policy = design["accounting"]
        events, hashes, sources = self._visible(conn, trial, request, cutoff)
        rows, packages = [], {}
        for member in detail["enrollment"]["members"]:
            if not member["primary_member"]:
                continue
            execution, reason = self._execution(
                conn, member, request.environment, packages, known_by=cutoff
            )
            measured = None
            if execution:
                at = timestamp(execution["created_at"], "decision_at")
                if at + timedelta(days=policy["measurement_days"]) > cutoff:
                    reason = "immature_window"
                else:
                    flows = events.get(member["assignment_id"], ())
                    if any(
                        e.decision_output_hash != execution["output_hash"]
                        or e.package_hash != execution["package_hash"]
                        for e in flows
                    ):
                        raise ValueError("cashflow no longer binds the executed policy")
                    reason, measured = summarize_member(
                        flows,
                        policy["expected_sources"],
                        at,
                        policy["measurement_days"],
                    )
            rows.append(
                {
                    "assignment_id": member["assignment_id"],
                    "subject_key": member["subject_key"],
                    "arm": member["arm"],
                    "accounting_status": reason,
                    "realized_net_cashflow_minor": None,
                    "realized_profit_minor": None,
                    **(measured or {}),
                }
            )
        arms = {}
        for arm in ("champion", "challenger"):
            group = [r for r in rows if r["arm"] == arm]
            mature = [r for r in group if r["accounting_status"] == "mature"]
            arms[arm] = {
                "assigned_units": len(group),
                "mature_units": len(mature),
                "coverage": len(mature) / len(group) if group else None,
                "status_counts": dict(Counter(r["accounting_status"] for r in group)),
                **{
                    k: sum(r[k] for r in mature) if mature else None
                    for k in ("realized_net_cashflow_minor", "realized_profit_minor")
                },
            }
        metric = design["primary_metric"]["name"]
        targets = detail["design"]["sample_plan"]["arms"]
        # Enrollment was inflated by the declared attrition so that each arm
        # reaches its pre-registered analyzable count of mature units. Requiring
        # every assigned unit to mature would make that allowance unusable: one
        # lost unit would block the estimate forever. The estimate is therefore
        # a complete-case mean over mature units, and the report says so.
        complete = all(
            arms[k]["mature_units"] >= targets[k]["analyzable_units"] for k in arms
        )
        estimate = None
        if complete and metric in {
            "realized_net_cashflow_minor",
            "realized_profit_minor",
        }:
            estimate = (
                arms["challenger"][metric] / arms["challenger"]["mature_units"]
                - arms["champion"][metric] / arms["champion"]["mature_units"]
            )
        report = {
            "schema_version": "decision-trial.accounting-monitor.v1",
            "trial_id": trial,
            "membership_hash": request.enrollment_hash,
            "design_hash": detail["design"]["design_hash"],
            "evaluated_at": iso_z(cutoff),
            "currency": policy["currency"],
            "minor_unit_exponent": policy["minor_unit_exponent"],
            "arms": arms,
            "observed_totals_denominator": "mature_primary_members_only",
            "primary_metric": metric,
            "fixed_sample_and_coverage_complete": complete,
            "estimate_population": "mature_units_complete_case",
            "attrition_assumption": "missing_maturity_unrelated_to_arm_declared_not_verified",
            "unsupported_primary_metric": metric not in {
                "realized_net_cashflow_minor", "realized_profit_minor"},
            "challenger_minus_champion_primary_mean": estimate,
            "automatic_winner_or_action": False,
            "source_versions_hash": content_hash(hashes),
            "source_bindings": sources,
            "execution_assurance": "native_local_reference",
            "accounting_assurance": "publisher_declared",
        }
        return report, rows

    def monitor(self, trial, request, actor):
        detail = self._enrollment(trial, actor, request.enrollment_hash)
        with connect(self.settings.db_path) as conn:
            conn.execute("BEGIN")
            self.trials._owner(
                conn, trial, actor, {"maker", "checker", "admin"}, "read"
            )
            return self._snapshot(conn, trial, request, detail)[0]

    def development_dataset(self, trial, request, actor):
        detail = self._enrollment(trial, actor, request.enrollment_hash)
        uow = ArtifactUnitOfWork()
        try:
            with connect(self.settings.db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")
                self.trials._owner(conn, trial, actor, {"maker"}, "write")
                report, rows = self._snapshot(conn, trial, request, detail)
                identity = content_hash({"monitor": report, "rows": rows})
                kind = "development-" + identity
                existing = self.trials._get(conn, trial, kind, required=False)
                if existing:
                    # Pinning can take a writer transaction. The signed snapshot is immutable.
                    conn.commit()
                    self.registry.authenticate_dataset_binding(
                        existing["dataset_id"],
                        expected_task_id=self.task,
                        expected_content_hash=existing["dataset_content_hash"],
                    )
                    return existing
                if not any(r["accounting_status"] == "mature" for r in rows):
                    raise ValueError(
                        "next-round development requires measured trial members"
                    )
                root = self.settings.datasets_dir / self.task
                name = "trial-accounting-" + identity + ".parquet"
                if root.resolve() != root.absolute() or (root / name).exists():
                    raise ValueError("trial development output path conflict")
                staged = uow.stage_file(root, name)
                frame = pd.DataFrame(rows)
                for col in frame:
                    if col.endswith("_minor") or col in {
                        "principal_advanced",
                        "principal_repaid",
                        "principal_written_off",
                        "written_off_principal_recovered",
                        "interest_received",
                        "fees_received",
                        "funding_paid",
                        "operating_paid",
                    }:
                        frame[col] = pd.array([r.get(col) for r in rows], dtype="Int64")
                frame.to_parquet(staged.path, index=False)
                uow.promote_all()
                ds = self.registry.register_existing_on_connection(
                    conn,
                    root / name,
                    task_id=self.task,
                    role="trial_accounting_outcomes",
                    target_col_override=None,
                )
                receipt = {
                    "schema_version": "decision-trial.development-outcomes.v1",
                    "dataset_id": ds.id,
                    "dataset_content_hash": ds.content_hash,
                    "snapshot_hash": identity,
                    "source_report": report,
                    "member_count": len(rows),
                }
                self.trials._put(conn, trial, kind, receipt)
            uow.commit()
            return receipt
        finally:
            uow.rollback()

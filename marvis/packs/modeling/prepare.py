from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from marvis.artifacts import ArtifactUnitOfWork
from marvis.feature.candidates import candidate_numeric_features
from marvis.feature.preprocessing import sidecar_path, write_preprocessing_chain
from marvis.data.preprocessing_evidence import load_preprocessing_state, register_preprocessing_evidence
from marvis.data.feature_time import feature_time_evidence
from marvis.data.inferred_labels import (
    INFERENCE_PROVENANCE_COLUMNS, inferred_label_mask, require_inferred_training_membership,
)
from marvis.packs.modeling.defaults import DEFAULT_RANDOM_SEED
from marvis.packs.modeling.errors import ModelingError
from marvis.modeling_split import (
    SplitConfigurationError, effective_split_column, existing_split_values,
    validate_split_configuration,
)


DEFAULT_TEST_SIZE = 0.30
DEFAULT_OOT_SIZE = 0.20
SPLIT_COLUMN = "split"

VALID_SPLIT_ASSIGNMENTS = ("train", "test", "oot")
_RULE_OPS = ("eq", "ne", "in", "lt", "le", "gt", "ge")


def prepare_modeling_frame(
    registry,
    backend,
    dataset_id: str,
    *,
    target_col: str,
    feature_cols: list[str],
    split_col: str | None,
    split_config: dict | None,
    passthrough_cols: list[str] | None = None,
    seed: int = DEFAULT_RANDOM_SEED,
    audit_kind: str | None = None,
    audit_detail: dict[str, Any] | None = None,
):
    dataset = registry.get(dataset_id)
    dataset_path = registry.resolve_path(dataset.id)
    split_config = _admit_split_configuration(
        split_config, columns={profile.name for profile in dataset.columns},
        split_col=split_col, require_existing_binding=True,
    )
    if not feature_cols:
        feature_cols = candidate_numeric_features(
            backend,
            dataset_path,
            target_col=target_col,
            split_col=split_col,
        )
    if not feature_cols:
        raise ModelingError("未找到可用候选特征列;请检查拼接结果或指定特征列。")
    # A declared isolation key is a requirement. Dropping a missing key silently
    # changes the requested evaluation population and can leak entities across splits.
    if split_config.get("group_cols") is not None:
        split_config["group_cols"] = _require_group_columns(
            {profile.name for profile in dataset.columns}, split_config["group_cols"]
        )
    passthrough = [str(col) for col in (passthrough_cols or []) if str(col).strip()]
    provenance = [col for col in INFERENCE_PROVENANCE_COLUMNS
                  if col in {profile.name for profile in dataset.columns}]
    passthrough = _unique([*passthrough, *provenance])
    requested = _requested_columns(feature_cols, target_col, split_col, split_config, passthrough)
    _assert_columns_exist(dataset, requested)

    # Only new partition controls override uploaded membership. An explicit
    # existing descriptor retains the same streaming projection as empty config.
    override_existing_split = bool(split_config and split_config.get("method") != "existing")
    effective_split_col = effective_split_column(split_col, split_config)
    prepared_columns = _unique([*feature_cols, *passthrough, target_col, effective_split_col])
    prepared = None
    if split_col and not override_existing_split:
        if split_config.get("method") == "existing":
            _validate_existing_split(backend, dataset_path, split_col)
        # An existing train/test/OOT column only needs a projection.  Stream it
        # directly to parquet so wide production datasets are not materialized
        # twice in a worker process merely to preserve an unchanged split.
        project_columns = None if provenance else getattr(backend, "project_columns_to_parquet", None)
    else:
        project_columns = None
        frame = backend.read_frame(dataset_path, columns=requested)
        prepared = _make_split(frame, split_config, seed=seed)
        prepared = prepared[prepared_columns].copy()

    out_path = _output_path(registry, dataset)
    uow = ArtifactUnitOfWork()
    artifact = uow.stage_file(out_path.parent, out_path.name)
    try:
        if callable(project_columns):
            project_columns(dataset_path, artifact.path, prepared_columns)
        else:
            if prepared is None:
                frame = backend.read_frame(dataset_path, columns=requested)
                prepared = frame[prepared_columns].copy()
                if provenance:
                    try:
                        train_value = existing_split_values(prepared[effective_split_col].unique())["train"]
                    except SplitConfigurationError as exc:
                        raise ModelingError(str(exc)) from exc
                    require_inferred_training_membership(prepared, effective_split_col, train_value)
            prepared.to_parquet(artifact.path, index=False)
        # PREP-2: the modeling frame is a derived (narrowed/split) view of ``dataset``;
        # carry its accumulated preprocessing chain forward unchanged so training can
        # collect it into the model artifact for scoring-time replay. Staged via the
        # same unit of work as the parquet so both promote/commit atomically.
        source_state = load_preprocessing_state(registry, dataset.id)
        source_chain = source_state.steps
        source_time = feature_time_evidence(registry, dataset.id, feature_cols)
        preserve_evidence = bool(source_state.artifact_id or source_time["artifact_ids"])
        if source_chain or preserve_evidence:
            sidecar_name = sidecar_path(Path(out_path.name)).name
            sidecar_artifact = uow.stage_file(out_path.parent, sidecar_name)
            write_preprocessing_chain(sidecar_artifact.path, source_chain)
        register_kwargs = {
            "task_id": dataset.task_id,
            "role": "derived",
            "anchor_target": dataset.id,
            "seed": seed,
        }
        def with_preprocessing_receipt(conn, registered):
            if preserve_evidence:
                register_preprocessing_evidence(
                    registry, conn, dataset=registered, source=dataset,
                    path=sidecar_artifact.final_path, steps=source_chain,
                    source_state=source_state, fit=None,
                )
            return registered
        if audit_kind:
            detail = {
                "source_dataset_id": dataset.id,
                "target_col": target_col,
                "feature_count": len(feature_cols),
                "split_col": effective_split_col,
                **dict(audit_detail or {}),
            }
            def audit_factory(registered):
                return {
                    "kind": audit_kind,
                    "target_ref": registered.id,
                    "outcome": "succeeded",
                    "detail": detail,
                }

            register_with_audit_on_connection = getattr(
                registry,
                "register_existing_with_audit_on_connection",
                None,
            )
            transaction = getattr(registry, "transaction", None)
            if callable(register_with_audit_on_connection) and callable(transaction):
                return uow.finalize_with_connection(
                    transaction,
                    lambda conn: with_preprocessing_receipt(conn, register_with_audit_on_connection(
                        conn,
                        artifact.final_path,
                        audit_factory=audit_factory,
                        **register_kwargs,
                    )),
                )
            return uow.finalize(
                lambda: registry.register_existing_with_audit(
                    artifact.final_path,
                    audit_factory=audit_factory,
                    **register_kwargs,
                )
            )
        register_on_connection = getattr(registry, "register_existing_on_connection", None)
        transaction = getattr(registry, "transaction", None)
        if callable(register_on_connection) and callable(transaction):
            return uow.finalize_with_connection(
                transaction,
                lambda conn: with_preprocessing_receipt(
                    conn, register_on_connection(conn, artifact.final_path, **register_kwargs),
                ),
            )
        return uow.finalize(lambda: registry.register_existing(artifact.final_path, **register_kwargs))
    except Exception:
        uow.rollback()
        raise


def _make_split(df: pd.DataFrame, split_config: dict[str, Any] | None, seed: int) -> pd.DataFrame:
    """Deterministically build a train/test/oot split column.

    OOT is carved out first (by a time cutoff, the credit-risk standard; or by an
    explicit random_oot request). Test is then drawn from the non-OOT remainder.
    Both random draws are GROUP-AWARE when ``group_cols`` is given: whole groups
    (e.g. same person + same day) are assigned to one side so near-duplicate samples
    never straddle train/test — the anti-leakage guardrail (spec §2). Fixed seed →
    reproducible. Empties that were expected are blocked with a clear error.
    """
    config = _admit_split_configuration(
        split_config, columns=df.columns, split_col=SPLIT_COLUMN,
        require_existing_binding=True,
    )
    out = df.copy()
    if config.get("method") == "existing":
        try:
            train_value = existing_split_values(out[SPLIT_COLUMN].unique().tolist())["train"]
        except SplitConfigurationError as exc:
            raise ModelingError(str(exc)) from exc
        require_inferred_training_membership(out, SPLIT_COLUMN, train_value)
        return out
    inferred = inferred_label_mask(out)
    if inferred.any():
        # Draw holdouts from observed rows only: augmentation must not change
        # either membership or the sample count of a fixed-seed evaluation set.
        if rules := config.get("rules"):
            rule_columns = {condition["col"] for rule in rules for condition in rule["when"]}
            candidates = out.loc[inferred, sorted(rule_columns)].copy()
            candidates[SPLIT_COLUMN] = "train"
            _apply_rules(candidates, rules)
            if candidates[SPLIT_COLUMN].ne("train").any():
                raise ModelingError("推断样本与规则指定的训练分区不符，请仅使用开发期拒绝样本。")
        time_col = config.get("oot_by_time")
        synthetic_times = out.loc[inferred, time_col] if time_col else None
        observed = _split_observed(out.loc[~inferred].copy(), config, seed, synthetic_times=synthetic_times)
        out[SPLIT_COLUMN] = "train"
        out.loc[~inferred, SPLIT_COLUMN] = observed[SPLIT_COLUMN].to_numpy()
        group_cols = _valid_group_cols(out, config.get("group_cols"))
        if group_cols:
            _guard_group_disjoint(out, _group_ids(out, group_cols))
        return out
    return _split_observed(out, config, seed)


def _split_observed(
    out: pd.DataFrame, config: dict, seed: int, *, synthetic_times: pd.Series | None = None,
) -> pd.DataFrame:
    out[SPLIT_COLUMN] = "train"
    rng = np.random.RandomState(int(seed))
    group_cols = _valid_group_cols(out, config.get("group_cols"))
    groups = _group_ids(out, group_cols)

    # 0) Rule set (optional). Any-condition rules (e.g. channel A → train, channel B
    #    before a cutoff → test, channel C → oot) are applied first, in order: the first
    #    matching rule wins and that row is FROZEN — excluded from later rules and from
    #    every random draw below. Pure condition logic, no RNG, so it is deterministic.
    rule_mask = _apply_rules(out, config.get("rules"))
    free = ~rule_mask  # rows still eligible for the legacy random/time split

    # 1) OOT — restricted to rule-free rows so a rule assignment is never overwritten.
    time_col = config.get("oot_by_time")
    oot_size = float(config.get("oot_size", DEFAULT_OOT_SIZE))
    expect_oot = bool(rule_mask.any() and (out.loc[rule_mask, SPLIT_COLUMN] == "oot").any())
    if time_col and oot_size > 0:
        time_col = str(time_col)
        if time_col not in out.columns:
            raise ModelingError(f"missing columns: {time_col}")
        free_time = out.loc[free, time_col]
        oot_times = free_time.iloc[:0]
        if not free_time.empty:
            # Rank first, then quantile the (numeric) ranks rather than the raw
            # values. Time columns are frequently text (e.g. "2025-10" apply-month
            # strings) and pandas/pyarrow string dtypes have no quantile kernel;
            # dense rank is a monotonic, dtype-agnostic stand-in that preserves
            # chronological order for numeric AND lexicographically-sortable
            # string time columns alike.
            ranked = free_time.rank(method="dense")
            cutoff = ranked.quantile(1 - oot_size)
            oot_mask = (ranked >= cutoff).reindex(out.index, fill_value=False)
            out.loc[free & oot_mask, SPLIT_COLUMN] = "oot"
            expect_oot = True
            if synthetic_times is not None:
                oot_times = free_time[ranked >= cutoff]
        if synthetic_times is not None:
            # Use the first actual OOT value. Match dense rank's lexical ordering
            # for unordered categoricals and its declared order for ordered ones.
            if isinstance(oot_times.dtype, pd.CategoricalDtype) and not oot_times.cat.ordered:
                oot_times = oot_times.astype(object)
                synthetic_times = synthetic_times.astype(object)
            if oot_times.empty or synthetic_times.isna().any() or not synthetic_times.lt(oot_times.min()).all():
                raise ModelingError(
                    "推断标签样本的时间无法全部确认为开发期。"
                    "请仅保留早于已观测 OOT 起点且时间明确的开发期拒绝样本后重试。"
                )
    elif config.get("random_oot") and oot_size > 0:
        # OOT means out-of-time; only fabricate a random OOT when explicitly asked.
        train_mask = ((out[SPLIT_COLUMN] == "train") & free).to_numpy()
        chosen = _sample_groups_by_rows(groups, train_mask, int(round(train_mask.sum() * oot_size)), rng)
        out.loc[np.isin(groups, list(chosen)) & free, SPLIT_COLUMN] = "oot"
        expect_oot = True

    # 2) test from the non-OOT, rule-free remainder (test_size is a fraction of that
    #    remainder, preserving the original contract), whole groups together.
    test_size = float(config.get("test_size", DEFAULT_TEST_SIZE))
    if test_size > 0:
        train_mask = ((out[SPLIT_COLUMN] == "train") & free).to_numpy()
        chosen = _sample_groups_by_rows(groups, train_mask, int(train_mask.sum() * test_size), rng)
        out.loc[np.isin(groups, list(chosen)) & free, SPLIT_COLUMN] = "test"

    expect_test = bool(test_size > 0 or (rule_mask.any() and (out.loc[rule_mask, SPLIT_COLUMN] == "test").any()))
    if group_cols:
        _guard_group_disjoint(out, groups)
    _guard_non_empty(out, expect_test=expect_test, expect_oot=expect_oot)
    return out


def _admit_split_configuration(value, **bindings):
    try:
        return validate_split_configuration(value, **bindings)
    except SplitConfigurationError as exc:
        raise ModelingError(str(exc)) from exc


def _validate_existing_split(backend, path, column):
    # Read only the partition column. Keep the existing streaming projection
    # contract for wide Parquet sources; backend resolution authenticates access.
    path = backend._resolve_path(path)
    values = set()
    if path.suffix.lower() == ".parquet":
        import pyarrow.parquet as pq

        parquet = pq.ParquetFile(path)
        canonical_to_raw = dict(zip(backend.column_names(path), parquet.schema_arrow.names, strict=True))
        for batch in parquet.iter_batches(columns=[canonical_to_raw[column]], batch_size=65536):
            values.update(batch.column(0).unique().to_pylist())
            if len(values) > 3:
                raise ModelingError("现有切分成员标签无效，请确认后再建模。")
    else:
        values.update(backend.read_frame(path, columns=[column])[column].unique().tolist())
    try:
        existing_split_values(values)
    except SplitConfigurationError as exc:
        raise ModelingError(str(exc)) from exc


def _apply_rules(out: pd.DataFrame, rules) -> np.ndarray:
    """Apply an ordered rule set, returning a boolean mask of rule-assigned rows.

    Each rule is ``{"when": [{"col", "op", "val"}, ...], "assign": "train"|"test"|"oot"}``
    where the ``when`` conditions are AND-combined. Rules apply in order and the first
    match wins — a row claimed by an earlier rule is never re-evaluated. Returns an
    all-False mask when no rules are given (legacy behaviour, untouched).
    """
    assigned = np.zeros(len(out), dtype=bool)
    if not rules:
        return assigned
    if not isinstance(rules, list):
        raise ModelingError("split rules must be a list of rule objects")
    for index, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise ModelingError(f"split rule #{index} must be an object")
        assign = rule.get("assign")
        if assign not in VALID_SPLIT_ASSIGNMENTS:
            raise ModelingError(
                f"split rule #{index} has invalid assign {assign!r}; "
                f"expected one of {VALID_SPLIT_ASSIGNMENTS}"
            )
        match = _rule_condition_mask(out, rule.get("when"), index)
        fresh = match & ~assigned
        if fresh.any():
            out.loc[fresh, SPLIT_COLUMN] = assign
            assigned |= fresh
    return assigned


def _rule_condition_mask(out: pd.DataFrame, conditions, rule_index: int) -> np.ndarray:
    """AND-combine the conditions of one rule into a boolean row mask."""
    if not conditions or not isinstance(conditions, list):
        raise ModelingError(f"split rule #{rule_index} must have a non-empty 'when' list")
    mask = np.ones(len(out), dtype=bool)
    for condition in conditions:
        if not isinstance(condition, dict):
            raise ModelingError(f"split rule #{rule_index} has a non-object condition")
        col = condition.get("col")
        op = condition.get("op")
        val = condition.get("val")
        if col is None or str(col) not in out.columns:
            raise ModelingError(f"missing columns: {col}")
        if op not in _RULE_OPS:
            raise ModelingError(
                f"split rule #{rule_index} uses unknown op {op!r}; expected one of {_RULE_OPS}"
            )
        mask &= _condition_values(out[str(col)], op, val)
    return mask


def _condition_values(series: pd.Series, op: str, val) -> np.ndarray:
    if op == "eq":
        return (series == val).to_numpy()
    if op == "ne":
        return (series != val).to_numpy()
    if op == "in":
        if not isinstance(val, (list, tuple, set)):
            raise ModelingError("op 'in' requires a list value")
        return series.isin(list(val)).to_numpy()
    if op == "lt":
        return (series < val).to_numpy()
    if op == "le":
        return (series <= val).to_numpy()
    if op == "gt":
        return (series > val).to_numpy()
    if op == "ge":
        return (series >= val).to_numpy()
    raise ModelingError(f"unknown op {op!r}")


def _valid_group_cols(out: pd.DataFrame, group_cols) -> list[str]:
    return _require_group_columns(out.columns, group_cols)


def _require_group_columns(columns, group_cols) -> list[str]:
    if group_cols is None:
        return []
    cols = [group_cols] if isinstance(group_cols, str) else group_cols
    if not isinstance(cols, list) or any(
        not isinstance(col, str) or not col.strip() for col in cols
    ):
        raise ModelingError("分组列必须是非空字段名或字段名列表。")
    missing = [col for col in cols if col not in columns]
    if missing:
        raise ModelingError(f"分组列缺失: {', '.join(missing)}；请补充隔离键后重新切分。")
    return list(dict.fromkeys(cols))


def _group_ids(out: pd.DataFrame, group_cols: list[str]) -> np.ndarray:
    """A group id per row. With group_cols, rows sharing those values form one group
    (so they never split across sets); without, each row is its own group."""
    if group_cols:
        for column in group_cols:
            values = out[column]
            if values.isna().any() or values.map(
                lambda value: isinstance(value, str) and not value.strip()
            ).any():
                raise ModelingError(f"分组列 {column} 存在缺失身份，无法验证主体隔离。")
        return out.groupby(group_cols, sort=False, observed=True, dropna=False).ngroup().to_numpy()
    return np.arange(len(out))


def _guard_group_disjoint(out: pd.DataFrame, groups: np.ndarray) -> None:
    assignment = pd.DataFrame({"group": groups, "split": out[SPLIT_COLUMN].to_numpy()})
    conflicting = int(assignment.groupby("group")["split"].nunique().gt(1).sum())
    if conflicting:
        raise ModelingError(
            f"所选分组有 {conflicting} 个跨分区；时间切分或规则与主体隔离冲突，"
            "请调整隔离键或切分规则后重试。"
        )


def _sample_groups_by_rows(groups: np.ndarray, mask: np.ndarray, target_rows: int, rng) -> set:
    """Pick whole groups (restricted to ``mask``) until ~``target_rows`` rows are
    covered. Deterministic given the seeded ``rng``."""
    idx = np.where(mask)[0]
    if len(idx) == 0 or target_rows <= 0:
        return set()
    masked_groups = groups[idx]
    unique_groups = np.unique(masked_groups)
    rng.shuffle(unique_groups)
    chosen: set = set()
    covered = 0
    for group in unique_groups:
        if covered >= target_rows:
            break
        chosen.add(int(group))
        covered += int((masked_groups == group).sum())
    return chosen


def _guard_non_empty(out: pd.DataFrame, *, expect_test: bool, expect_oot: bool) -> None:
    counts = out[SPLIT_COLUMN].value_counts().to_dict()
    empty = []
    if counts.get("train", 0) == 0:
        empty.append("train")
    if expect_test and counts.get("test", 0) == 0:
        empty.append("test")
    if expect_oot and counts.get("oot", 0) == 0:
        empty.append("oot")
    if empty:
        raise ModelingError(
            f"切分后这些集合为空:{empty}(当前 {counts});请调整切分规则或比例。"
        )


def _requested_columns(
    feature_cols: list[str],
    target_col: str,
    split_col: str | None,
    split_config: dict,
    passthrough_cols: list[str] | None = None,
) -> list[str]:
    columns = [*feature_cols, *(passthrough_cols or []), target_col]
    if split_col:
        columns.append(split_col)
    time_col = split_config.get("oot_by_time")
    if time_col:
        columns.append(str(time_col))
    for group_col in split_config.get("group_cols") or []:
        columns.append(str(group_col))
    for rule in split_config.get("rules") or []:
        if isinstance(rule, dict):
            for condition in rule.get("when") or []:
                if isinstance(condition, dict) and condition.get("col") is not None:
                    columns.append(str(condition["col"]))
    return _unique(columns)


def _assert_columns_exist(dataset, columns: list[str]) -> None:
    existing = {profile.name for profile in dataset.columns}
    missing = [column for column in columns if column not in existing]
    if missing:
        raise ModelingError(f"missing columns: {', '.join(missing)}")


def _output_path(registry, dataset) -> Path:
    root = _registry_root(registry, dataset)
    return root / dataset.task_id / "modeling" / f"{dataset.id}_modeling_{uuid.uuid4().hex[:8]}.parquet"


def _registry_root(registry, dataset) -> Path:
    root = registry.resolve_path(dataset.id)
    for _part in Path(dataset.source_path).parts:
        root = root.parent
    return root


def _unique(values: list[Any]) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values))


__all__ = [
    "DEFAULT_OOT_SIZE",
    "DEFAULT_TEST_SIZE",
    "ModelingError",
    "SPLIT_COLUMN",
    "prepare_modeling_frame",
]

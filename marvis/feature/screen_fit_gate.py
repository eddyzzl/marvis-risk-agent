"""Platform-owned approval boundary for full-pool feature screening."""

from pathlib import Path

FULL_FIT_SCREEN_QUESTION = "当前数据没有可用切分，是否用全量数据筛选特征（结果会偏乐观）？"
FULL_FIT_SCREEN_WARNING = "使用全量数据筛选特征，结果可能偏乐观，不能作为独立留出集评估依据。"


def is_full_fit_screen(tool_ref, inputs) -> bool:
    return (
        getattr(tool_ref, "plugin", None) in {"feature", "modeling"}
        and getattr(tool_ref, "tool", None) == "screen_features"
        and isinstance(inputs, dict)
        and inputs.get("allow_full_fit") is True
    )


def check_screen_fit_scope(inputs, *, db_path: Path, datasets_root: Path, task_id: str) -> None:
    """Reject an unavailable fit partition before a worker can write evidence.

    The worker repeats the same check on its authenticated snapshot. This early
    check only establishes a safe rejection; it never certifies tool success.
    Dataset ownership is checked first so this path cannot expose another task.
    """
    from marvis.data.backend import DataBackend
    from marvis.data.registry import DatasetRegistry
    from marvis.feature.errors import FitRequiresSplitError
    from marvis.feature.screen import _fit_mask
    from marvis.repositories.datasets import DatasetRepository

    registry = DatasetRegistry(
        DatasetRepository(db_path), DataBackend(datasets_root), datasets_root
    )
    dataset = registry.get(str(inputs["dataset_id"]))
    if str(dataset.task_id) != str(task_id):
        raise PermissionError("dataset does not belong to the active task")
    split_col = inputs.get("split_col")
    if not split_col or split_col not in {column.name for column in dataset.columns}:
        raise FitRequiresSplitError(tool="screen_features", dataset_id=dataset.id)
    frame = registry.read_authenticated_parquet_snapshot(dataset.id, columns=[split_col])
    holdout = inputs.get("holdout_values")
    try:
        _fit_mask(frame, split_col, tuple(str(value) for value in holdout) if holdout else ("oot",))
    except FitRequiresSplitError as exc:
        raise FitRequiresSplitError(tool="screen_features", dataset_id=dataset.id) from exc

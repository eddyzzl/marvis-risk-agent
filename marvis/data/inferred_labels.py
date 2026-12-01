"""Row provenance for synthetic supervision; it is never evaluation truth."""

from __future__ import annotations

import pandas as pd

IS_INFERRED_COL = "is_inferred"
INFERENCE_SOURCE_COL = "__reject_inference_source__"
INFERENCE_PROVENANCE_COLUMNS = (IS_INFERRED_COL, INFERENCE_SOURCE_COL)
INFERENCE_EVALUATION_NOTE = "评估仅用真实标签样本；拒绝推断样本仅用于训练。"


def inferred_label_mask(frame: pd.DataFrame) -> pd.Series:
    """Recognize current flags and legacy reject-inference artifacts together."""
    mask = pd.Series(False, index=frame.index)
    if IS_INFERRED_COL in frame:
        values = frame[IS_INFERRED_COL].astype("string").str.strip().str.lower()
        if not values.isin(["true", "false", "1", "0", "1.0", "0.0"]).all():
            raise ValueError("is_inferred must contain explicit boolean row provenance")
        mask |= values.isin(["true", "1", "1.0"])
    if INFERENCE_SOURCE_COL in frame:
        values = frame[INFERENCE_SOURCE_COL].astype("string")
        mask |= values.str.startswith("rejected_inferred", na=False)
    return mask


def observed_label_rows(frame: pd.DataFrame) -> pd.DataFrame:
    mask = inferred_label_mask(frame)
    return frame.loc[~mask] if mask.any() else frame


def require_inferred_training_membership(frame: pd.DataFrame, split_col: str, train_value) -> None:
    """A persisted split is a declaration, including for legacy synthetic rows."""
    inferred = inferred_label_mask(frame)
    if not inferred.any():
        return
    outside = inferred & ~frame[split_col].eq(train_value).fillna(False)
    if outside.any():
        raise ValueError(
            f"有 {int(outside.sum())} 条推断标签样本不属于训练分区。"
            "请按已确认的开发期重新准备拒绝推断样本。"
        )

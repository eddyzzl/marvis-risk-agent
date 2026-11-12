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


def assign_inferred_to_train(frame: pd.DataFrame, split_col: str, train_value) -> pd.DataFrame:
    mask = inferred_label_mask(frame)
    if not mask.any():
        return frame
    result = frame.copy()
    result.loc[mask, split_col] = train_value
    return result

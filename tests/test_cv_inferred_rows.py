"""Reject-inference rows never become cross-validation evaluation rows."""
import numpy as np
import pandas as pd
import pytest

from marvis.packs.modeling import tune
from marvis.packs.modeling.errors import ModelingError


def augmented(n_observed=40, n_inferred=12):
    rng = np.random.default_rng(0)
    observed = pd.DataFrame({"x": rng.normal(size=n_observed), "bad": [0, 1] * (n_observed // 2),
                             "cust": [f"c{i}" for i in range(n_observed)], "is_inferred": False})
    inferred = pd.DataFrame({"x": rng.normal(size=n_inferred), "bad": [0, 1] * (n_inferred // 2),
                             "cust": [f"r{i // 2}" for i in range(n_inferred)], "is_inferred": True})
    return pd.concat([observed, inferred], ignore_index=True)


@pytest.mark.parametrize("group_cols", [None, ["cust"]])
def test_held_out_folds_cover_exactly_the_observed_rows(group_cols):
    frame = augmented()
    layout = tune._cv_fold_layout(frame, cv_folds=5, seed=7, group_cols=group_cols)
    heldout = np.concatenate([positions for _fit, positions in layout])
    inferred = set(np.flatnonzero(frame["is_inferred"]))
    assert sorted(heldout) == list(range(40))
    for fit, positions in layout:
        assert inferred <= set(fit)
        assert not set(fit) & set(positions)
        assert len(fit) + len(positions) == len(frame)


def test_without_inferred_rows_folds_are_unchanged():
    frame = augmented(n_inferred=0)
    folds = tune._cv_folds(frame, cv_folds=4, seed=3, group_cols=None)
    layout = tune._cv_fold_layout(frame, cv_folds=4, seed=3, group_cols=None)
    for fold, (fit, heldout) in enumerate(layout):
        assert np.array_equal(heldout, folds[fold])
        assert np.array_equal(fit, np.concatenate([folds[i] for i in range(4) if i != fold]))


def test_inferred_rows_sharing_a_held_out_group_are_refused():
    frame = augmented()
    frame.loc[frame["is_inferred"], "cust"] = "c0"
    with pytest.raises(ModelingError, match="inferred"):
        tune._cv_fold_layout(frame, cv_folds=5, seed=7, group_cols=["cust"])

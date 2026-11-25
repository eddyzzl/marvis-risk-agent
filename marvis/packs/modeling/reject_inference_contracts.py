"""User-owned assumptions for training-only reject inference."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr, model_validator

from marvis.feature.preprocessing_contracts import ClosedModel, Finite, FitDefinition, Name


class RejectInferenceRequest(ClosedModel):
    dataset_id: Name
    content_hash: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    workspace_revision: Annotated[StrictInt, Field(ge=0)]
    target_col: Name
    label_encoding: Literal["1=bad,0=good"]
    label_origin: Literal["observed"]
    label_source: Annotated[StrictStr, Field(min_length=1, max_length=1000)]
    decision_col: Name
    accepted_values: Annotated[list[Name], Field(min_length=1)]
    rejected_values: Annotated[list[Name], Field(min_length=1)]
    decision_source: Annotated[StrictStr, Field(min_length=1, max_length=1000)]
    fit: FitDefinition
    method: Literal["parceling", "fuzzy_augmentation"]
    reject_bad_rate: Annotated[Finite, Field(ge=0, le=1)]
    reject_weight: Annotated[Finite, Field(gt=0)]
    score_mode: Literal["column", "none"]
    score_col: Name | None = None
    score_direction: Literal["higher_is_riskier", "higher_is_better"] | None = None
    unscored_policy: Literal["source_order_parceling", "uniform_fuzzy"] | None = None
    holdout_rejected_policy: Literal["exclude_unobserved"]
    acknowledgement: Literal["inferred_training_only_not_observed"]

    @model_validator(mode="after")
    def explicit_roles(self):
        if self.fit.scope != "training":
            raise ValueError("Reject inference requires explicit training membership.")
        roles = [self.target_col, self.decision_col, self.fit.split_col]
        if self.score_mode == "column":
            if not self.score_col or not self.score_direction or self.unscored_policy is not None:
                raise ValueError("A score column requires its explicit direction.")
            roles.append(self.score_col)
        elif (self.score_col is not None or self.score_direction is not None
              or self.unscored_policy != ("source_order_parceling" if self.method == "parceling" else "uniform_fuzzy")):
            raise ValueError("Unscored inference requires the method's explicit fallback policy.")
        if len(set(roles)) != len(roles):
            raise ValueError("Label, decision, partition and score fields must be distinct.")
        accepted, rejected = self.accepted_values, self.rejected_values
        if (len(set(accepted)) != len(accepted) or len(set(rejected)) != len(rejected)
                or set(accepted) & set(rejected) or any(value != value.strip() for value in [*accepted, *rejected])
                or not self.label_source.strip() or not self.decision_source.strip()):
            raise ValueError("Decision values must be explicit, unique and disjoint; declarations cannot be blank.")
        return self

    def tool_inputs(self):
        return {"dataset_id": self.dataset_id, "target_col": self.target_col,
                "decision_col": self.decision_col, "method": self.method,
                "reject_bad_rate": self.reject_bad_rate, "reject_weight": self.reject_weight,
                **({"score_col": self.score_col, "score_direction": self.score_direction} if self.score_col else {})}

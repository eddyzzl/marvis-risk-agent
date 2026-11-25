"""Explicit, source-bound intake for a candidate bad-definition review."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr, model_validator

from marvis.feature.preprocessing_contracts import ClosedModel, Name


class BadDefinitionRequest(ClosedModel):
    source_plan_id: Name
    source_step_id: Name
    source_output_ref: Name
    workspace_revision: Annotated[StrictInt, Field(ge=0)]
    mob_col: Name
    at_mob: Annotated[StrictInt, Field(ge=1, le=1200)]
    roll_back_threshold: Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
    min_transitions: Annotated[StrictInt, Field(ge=1, le=10000000)]
    mob_source: Annotated[StrictStr, Field(min_length=1, max_length=1000)]
    state_semantics: Literal["first_good_remaining_delinquent_best_to_worst"]
    use_acknowledgement: Literal["candidate_only_adoption_requires_confirmation"]

    @model_validator(mode="after")
    def explicit_source(self):
        if not self.mob_source.strip():
            raise ValueError("MOB source declaration must not be blank.")
        if not self.source_output_ref.startswith(f"metrics:{self.source_step_id}:v"):
            raise ValueError("Source output version must belong to the selected step.")
        return self

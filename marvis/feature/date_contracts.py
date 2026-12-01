"""Closed, explicit requests for row-local date derivation."""
from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr, model_validator

from marvis.feature.preprocessing_contracts import ClosedModel, Name


class DateRecipe(ClosedModel):
    kind: Literal["month", "datediff", "tenure_months"]
    col: Name
    output_col: Name
    date_format: Name
    invalid_dates: Literal["reject", "missing"]
    anchor_kind: Literal["column", "literal"] | None = None
    anchor: Name | None = None
    anchor_format: Name | None = None
    anchor_invalid_dates: Literal["reject", "missing"] | None = None
    unit: Literal["days", "months"] | None = None

    @model_validator(mode="after")
    def explicit_reference(self):
        if self.kind == "month":
            if any(value is not None for value in (self.anchor_kind, self.anchor, self.anchor_format,
                                                   self.anchor_invalid_dates, self.unit)):
                raise ValueError("Calendar month cannot contain reference-date parameters.")
        else:
            if not self.anchor_kind or not self.anchor:
                raise ValueError("Date differences require an explicit reference.")
            if self.anchor_kind == "column":
                if not self.anchor_format or not self.anchor_invalid_dates:
                    raise ValueError("Reference column requires its own parsing policy.")
            elif self.anchor_format is not None or self.anchor_invalid_dates is not None:
                raise ValueError("Literal references use ISO date format and reject invalid values.")
            if self.kind == "datediff" and self.unit is None:
                raise ValueError("Date difference requires an explicit unit.")
            if self.kind == "tenure_months" and self.unit is not None:
                raise ValueError("Average-month duration has a fixed unit.")
        return self


class DateTransform(ClosedModel):
    operation: Literal["derive_date_features"]
    recipe: Annotated[list[DateRecipe], Field(min_length=1, max_length=100)]


class DateDerivationRequest(ClosedModel):
    dataset_id: Name
    content_hash: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    workspace_revision: Annotated[StrictInt, Field(ge=0)]
    transform: DateTransform
    time_use_declaration: Annotated[StrictStr, Field(min_length=1, max_length=1000)]

    @model_validator(mode="after")
    def output_names(self):
        outputs = [item.output_col for item in self.transform.recipe]
        if len(outputs) != len(set(outputs)) or not self.time_use_declaration.strip():
            raise ValueError("Outputs must be unique and time use must be declared.")
        return self

    def tool_inputs(self):
        return self.transform.operation, {"dataset_id": self.dataset_id,
                                          "recipe": [item.model_dump(exclude_none=True) for item in self.transform.recipe]}

"""Explicit post-training calibration definitions and mutation consent."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr, model_validator

from marvis.feature.preprocessing_contracts import ClosedModel, Name


class CalibrationRequest(ClosedModel):
    experiment_id: Name
    dataset_id: Name
    content_hash: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    workspace_revision: Annotated[StrictInt, Field(ge=0)]
    target_col: Name
    label_encoding: Literal["1=bad,0=good"]
    label_origin: Literal["observed"]
    label_source: Annotated[StrictStr, Field(min_length=1, max_length=1000)]
    missing_label_policy: Literal["reject", "exclude"]
    input_space: Literal["model_features", "raw_replay"]
    source_declaration: Annotated[StrictStr, Field(min_length=1, max_length=1000)]
    split_col: Name
    fit_values: Annotated[list[Name], Field(min_length=1, max_length=100)]
    evaluation_mode: Literal["separate", "fit_sample"]
    evaluation_values: Annotated[list[Name], Field(max_length=100)]
    method: Literal["sigmoid", "isotonic"]
    min_samples: Annotated[StrictInt, Field(ge=2, le=10000000)]
    n_bins: Annotated[StrictInt, Field(ge=2, le=1000)]
    score_semantics: Literal["model_probability_1_bad"]
    independence_acknowledgement: Literal["calibration_does_not_establish_model_independence"]
    mutation_acknowledgement: Literal["update_existing_model_pmml_unchanged"]

    @model_validator(mode="after")
    def explicit_roles(self):
        if self.target_col == self.split_col:
            raise ValueError("Label and partition columns must be distinct.")
        for values in (self.fit_values, self.evaluation_values):
            if len(set(values)) != len(values) or any(value != value.strip() for value in values):
                raise ValueError("Partition values must be unique and must not have surrounding whitespace.")
        if self.evaluation_mode == "separate":
            if not self.evaluation_values or set(self.fit_values) & set(self.evaluation_values):
                raise ValueError("Separate evaluation requires explicit disjoint partitions.")
        elif self.evaluation_values:
            raise ValueError("In-sample evaluation must not declare separate evaluation partitions.")
        if not self.label_source.strip() or not self.source_declaration.strip():
            raise ValueError("Source declarations must not be blank.")
        return self

"""Explicit user definitions for reviewed, replayable feature preprocessing."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StrictStr, model_validator


Name = Annotated[StrictStr, Field(min_length=1, max_length=256)]
Finite = Annotated[StrictFloat | StrictInt, Field(allow_inf_nan=False)]
Columns = Annotated[list[Name], Field(min_length=1, max_length=500)]


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FitDefinition(ClosedModel):
    scope: Literal["training", "exploratory_full"]
    split_col: Name | None = None
    train_values: list[Name] | None = None
    holdout_values: list[Name] | None = None
    full_fit_acknowledgement: Literal["exploratory_only_not_independent_evaluation"] | None = None

    @model_validator(mode="after")
    def explicit_membership(self):
        if self.scope == "training":
            if not self.split_col or not self.train_values or self.holdout_values is None or self.full_fit_acknowledgement:
                raise ValueError("Training fit requires a split column and explicit training/held-out identities.")
            train, heldout = self.train_values, self.holdout_values
            if len(set(train)) != len(train) or len(set(heldout)) != len(heldout) or set(train) & set(heldout):
                raise ValueError("Partition identities must be unique and disjoint.")
            if any(value.casefold() in {"test", "oot", "validation", "valid", "holdout"} for value in train):
                raise ValueError("Evaluation partitions cannot be used for fitting.")
            if any(value != value.strip() for value in (*train, *heldout)):
                raise ValueError("Partition identities must not contain surrounding whitespace.")
        elif (not self.full_fit_acknowledgement or self.split_col is not None
              or self.train_values is not None or self.holdout_values is not None):
            raise ValueError("Full-pool exploration requires its own acknowledgement and no partition claims.")
        return self

    def tool_inputs(self):
        if self.scope == "exploratory_full":
            return {"allow_full_fit": True}
        return {"split_col": self.split_col, "train_values": self.train_values,
                "holdout_values": self.holdout_values, "allow_full_fit": False}


class LabelDefinition(ClosedModel):
    target_col: Name
    encoding: Literal["1=bad,0=good"]
    origin: Literal["observed"]
    source_declaration: Annotated[StrictStr, Field(min_length=1, max_length=1000)]
    missing_policy: Literal["reject", "exclude_from_label_statistics"]


class NumericWoe(ClosedModel):
    operation: Literal["woe_encode"]
    method: Literal["equal_frequency", "quantile", "equal_width", "manual", "chimerge", "tree"]
    max_bins: Annotated[StrictInt, Field(ge=1, le=1000)]
    breakpoints: list[Finite] | None = None
    min_bin_pct: Annotated[Finite, Field(ge=0, le=1)] = 0.05

    @model_validator(mode="after")
    def manual_boundaries(self):
        if self.method == "manual":
            if not self.breakpoints or self.breakpoints != sorted(set(self.breakpoints)):
                raise ValueError("Manual WOE requires unique increasing finite breakpoints.")
        elif self.breakpoints is not None:
            raise ValueError("Breakpoints belong only to manual binning.")
        return self


class CategoricalWoe(ClosedModel):
    operation: Literal["woe_encode_categorical"]
    min_count: Annotated[StrictInt, Field(ge=1)]
    smoothing: Annotated[Finite, Field(gt=0)]


class OneHot(ClosedModel):
    operation: Literal["onehot_encode"]
    max_categories: Annotated[StrictInt, Field(ge=1, le=10000)]


class Normalize(ClosedModel):
    operation: Literal["normalize"]
    method: Literal["minmax", "zscore"]
    feature_range: Annotated[list[Finite], Field(min_length=2, max_length=2)] | None = None

    @model_validator(mode="after")
    def ordered_range(self):
        if self.method == "minmax":
            if self.feature_range is None or self.feature_range[0] >= self.feature_range[1]:
                raise ValueError("Min-max normalization requires an explicit increasing range.")
        elif self.feature_range is not None:
            raise ValueError("Z-score normalization does not accept a feature range.")
        return self


class Impute(ClosedModel):
    operation: Literal["impute_missing"]
    strategy: Literal["mean", "median", "mode", "constant"]
    fill_value: Finite | StrictStr | None = None
    add_indicators: bool
    indicator_policy: Literal["all_selected"] = "all_selected"

    @model_validator(mode="after")
    def explicit_constant(self):
        if self.strategy == "constant":
            if self.fill_value is None:
                raise ValueError("Constant imputation requires an explicit non-null value.")
        elif "fill_value" in self.model_fields_set:
            raise ValueError("Statistical imputation cannot also specify a constant.")
        return self


class CapOutliers(ClosedModel):
    operation: Literal["cap_outliers"]
    method: Literal["iqr", "quantile"]
    lower_q: Annotated[Finite, Field(ge=0, le=1)] | None = None
    upper_q: Annotated[Finite, Field(ge=0, le=1)] | None = None

    @model_validator(mode="after")
    def ordered_quantiles(self):
        if self.method == "quantile":
            if self.lower_q is None or self.upper_q is None or self.lower_q >= self.upper_q:
                raise ValueError("Quantile capping requires two explicit increasing quantiles.")
        elif self.lower_q is not None or self.upper_q is not None:
            raise ValueError("IQR capping does not accept quantile overrides.")
        return self


Operation = Annotated[NumericWoe | CategoricalWoe | OneHot | Normalize | Impute | CapOutliers, Field(discriminator="operation")]


class PreprocessingRequest(ClosedModel):
    dataset_id: Name
    content_hash: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    workspace_revision: Annotated[StrictInt, Field(ge=0)]
    columns: Columns
    fit: FitDefinition
    transform: Operation
    labels: LabelDefinition | None = None
    sentinel_values: dict[Name, list[Finite]] | None = None

    @model_validator(mode="after")
    def coherent_roles(self):
        if len(set(self.columns)) != len(self.columns) or self.fit.split_col in self.columns:
            raise ValueError("Transform columns must be unique and cannot overwrite partition identity.")
        supervised = self.transform.operation in {"woe_encode", "woe_encode_categorical"}
        if supervised != (self.labels is not None):
            raise ValueError("Only WOE requires an explicit observed-label declaration.")
        if self.labels and (self.labels.target_col in self.columns or self.labels.target_col == self.fit.split_col):
            raise ValueError("Label and partition fields cannot also be transform inputs.")
        if self.sentinel_values is not None:
            if (self.transform.operation in {"onehot_encode", "woe_encode_categorical"}
                    or not set(self.sentinel_values).issubset(self.columns)
                    or any(not values or len(set(values)) != len(values) for values in self.sentinel_values.values())):
                raise ValueError("Sentinels require supported selected columns and unique finite values.")
        return self

    def tool_inputs(self):
        inputs = self.transform.model_dump(exclude_none=True)
        operation = inputs.pop("operation")
        inputs.update(dataset_id=self.dataset_id, **self.fit.tool_inputs())
        inputs["features" if self.labels else "columns"] = list(self.columns)
        if self.labels:
            inputs.update(target_col=self.labels.target_col, drop_nan_labels=self.labels.missing_policy == "exclude_from_label_statistics")
        if self.sentinel_values is not None:
            inputs["sentinel_values"] = self.sentinel_values
        return operation, inputs

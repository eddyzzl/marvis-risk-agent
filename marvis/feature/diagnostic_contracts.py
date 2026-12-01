"""Explicit, source-bound definitions for read-only feature diagnostics."""
from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr, TypeAdapter, model_validator

from marvis.feature.preprocessing_contracts import ClosedModel, Finite, FitDefinition, LabelDefinition, Name


class BinningDefinition(ClosedModel):
    method: Literal["equal_frequency", "quantile", "equal_width", "manual", "chimerge", "tree"]
    max_bins: Annotated[StrictInt, Field(ge=2, le=1000)] | None = None
    breakpoints: Annotated[list[Finite], Field(min_length=1, max_length=999)] | None = None
    min_bin_pct: Annotated[Finite, Field(ge=0, le=0.5)] | None = None
    monotonic: Literal["none", "auto", "increasing", "decreasing"]
    seed: Annotated[StrictInt, Field(ge=0, le=2147483647)] | None = None

    @model_validator(mode="after")
    def method_parameters(self):
        if self.method == "manual":
            if not self.breakpoints or self.breakpoints != sorted(set(self.breakpoints)) or self.max_bins is not None:
                raise ValueError("Manual binning needs unique increasing finite cuts and no max_bins.")
        elif self.max_bins is None or self.breakpoints is not None:
            raise ValueError("Non-manual binning needs max_bins and cannot contain manual cuts.")
        if (self.method in {"equal_frequency", "quantile", "chimerge"}) != (self.min_bin_pct is not None):
            raise ValueError("Only equal-frequency or ChiMerge requires a minimum bin share.")
        if (self.method == "tree") != (self.seed is not None):
            raise ValueError("Only tree binning requires an explicit random seed.")
        return self


class FeatureDiagnosticRequest(ClosedModel):
    operation: Literal["bin_feature"]
    dataset_id: Name
    content_hash: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    workspace_revision: Annotated[StrictInt, Field(ge=0)]
    feature: Name
    fit: FitDefinition
    labels: LabelDefinition
    binning: BinningDefinition
    sentinel_values: Annotated[list[Finite], Field(min_length=1, max_length=100)] | None = None

    @model_validator(mode="after")
    def distinct_roles(self):
        if not self.labels.source_declaration.strip():
            raise ValueError("Label source declaration must not be blank.")
        if self.feature in {self.fit.split_col, self.labels.target_col} or self.fit.split_col == self.labels.target_col:
            raise ValueError("Feature, label and partition fields must be distinct.")
        if self.sentinel_values is not None and len(set(self.sentinel_values)) != len(self.sentinel_values):
            raise ValueError("Sentinel values must be unique.")
        return self

    def tool_inputs(self):
        parameters = self.binning.model_dump(exclude_none=True)
        direction = parameters.pop("monotonic")
        parameters.update(dataset_id=self.dataset_id, feature=self.feature, target_col=self.labels.target_col,
                          enforce_monotonic=direction != "none",
                          drop_nan_labels=self.labels.missing_policy == "exclude_from_label_statistics")
        if direction != "none":
            parameters["monotonic_direction"] = direction
        if self.sentinel_values is not None:
            parameters["sentinel_values"] = list(self.sentinel_values)
        return parameters


Values = Annotated[list[Name], Field(min_length=1, max_length=1000)]
Sentinels = Annotated[list[Finite], Field(min_length=1, max_length=100)]
SourceHash = Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
Revision = Annotated[StrictInt, Field(ge=0)]


class PopulationDefinition(ClosedModel):
    """Rows whose ``column`` text equals one of ``values``; nulls are never members."""

    column: Name
    values: Values

    @model_validator(mode="after")
    def exact_values(self):
        if len(set(self.values)) != len(self.values):
            raise ValueError("Population values must be unique.")
        if any(value != value.strip() for value in self.values):
            raise ValueError("Population values must not contain surrounding whitespace.")
        return self

    def tool_filter(self):
        return {"column": self.column, "values": list(self.values)}


def _unique_sentinels(values):
    if values is not None and len(set(values)) != len(values):
        raise ValueError("Sentinel values must be unique.")


class PsiDiagnosticRequest(ClosedModel):
    """Two explicitly defined populations of one task dataset, never an implicit full pool."""

    operation: Literal["compute_psi"]
    dataset_id: Name
    content_hash: SourceHash
    workspace_revision: Revision
    feature: Name
    base: PopulationDefinition
    compare: PopulationDefinition
    bins: Annotated[StrictInt, Field(ge=2, le=100)]
    min_population_rows: Annotated[StrictInt, Field(ge=1, le=1_000_000_000)]
    sentinel_values: Sentinels | None = None

    @model_validator(mode="after")
    def distinct_populations(self):
        if self.feature in {self.base.column, self.compare.column}:
            raise ValueError("The compared feature cannot define a population.")
        if self.base.column == self.compare.column and set(self.base.values) == set(self.compare.values):
            raise ValueError("Base and comparison populations must be defined differently.")
        _unique_sentinels(self.sentinel_values)
        return self

    def tool_inputs(self):
        inputs = {"dataset_id": self.dataset_id, "feature": self.feature, "bins": self.bins,
                  "base_population": self.base.tool_filter(), "compare_population": self.compare.tool_filter(),
                  "min_population_rows": self.min_population_rows}
        if self.sentinel_values is not None:
            inputs["sentinel_values"] = list(self.sentinel_values)
        return inputs


class CorrelationDiagnosticRequest(ClosedModel):
    """Pairwise correlation over explicit members; unknown correlation is never reported as zero."""

    operation: Literal["correlation_analysis"]
    dataset_id: Name
    content_hash: SourceHash
    workspace_revision: Revision
    features: Annotated[list[Name], Field(min_length=2, max_length=50)]
    method: Literal["pearson", "spearman"]
    threshold: Annotated[Finite, Field(gt=0, lt=1)]
    min_pair_rows: Annotated[StrictInt, Field(ge=3, le=1_000_000_000)]
    population: PopulationDefinition | None = None
    all_rows_acknowledgement: Literal["all_rows_of_this_dataset"] | None = None
    sentinel_values: Sentinels | None = None

    @model_validator(mode="after")
    def explicit_members(self):
        if len(set(self.features)) != len(self.features):
            raise ValueError("Correlation features must be unique.")
        if (self.population is None) == (self.all_rows_acknowledgement is None):
            raise ValueError("Choose either one explicit population or all rows, not both or neither.")
        if self.population is not None and self.population.column in self.features:
            raise ValueError("A population column cannot also be a correlated feature.")
        _unique_sentinels(self.sentinel_values)
        return self

    def tool_inputs(self):
        inputs = {"dataset_id": self.dataset_id, "features": list(self.features), "method": self.method,
                  "threshold": self.threshold, "min_pair_rows": self.min_pair_rows}
        if self.population is not None:
            inputs["population"] = self.population.tool_filter()
        if self.sentinel_values is not None:
            inputs["sentinel_values"] = list(self.sentinel_values)
        return inputs


AnyFeatureDiagnosticRequest = Annotated[
    FeatureDiagnosticRequest | PsiDiagnosticRequest | CorrelationDiagnosticRequest,
    Field(discriminator="operation"),
]
_REQUEST_ADAPTER = TypeAdapter(AnyFeatureDiagnosticRequest)


def parse_feature_diagnostic_request(value):
    """Validate any reviewed feature diagnostic by its explicit ``operation``."""
    return _REQUEST_ADAPTER.validate_python(value)

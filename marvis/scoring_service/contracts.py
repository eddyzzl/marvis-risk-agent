from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

Identifier = Annotated[
    str, Field(min_length=1, max_length=160, pattern=r"^[a-zA-Z0-9_.-]+$")
]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class ScoringError(ValueError):
    def __init__(self, code, status=422):
        super().__init__(code)
        self.code = code
        self.status = status


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class DatasetRef(Contract):
    id: Identifier
    sha256: Digest


class ModelVersion(Contract):
    artifact_id: Identifier
    experiment_id: Identifier
    native_receipt_id: Identifier
    native_receipt_sha256: Digest
    pmml_sha256: Digest


class BatchRequest(Contract):
    request_id: Identifier
    model: ModelVersion
    dataset: DatasetRef
    dictionary: DatasetRef | None = None
    output_field: str = Field(min_length=1, max_length=200)
    decimals: int = Field(ge=0, le=12)
    reason_top_n: int = Field(ge=1, le=20)


class PredictionRequest(Contract):
    features: dict[
        Annotated[str, Field(min_length=1, max_length=256)],
        Annotated[str, Field(max_length=4096)] | bool | int | FiniteFloat | None,
    ] = Field(min_length=1, max_length=2048)

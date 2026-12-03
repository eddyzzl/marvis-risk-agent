"""Train and apply a frozen observational offer response model inside a strategy task."""

import logging

from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from marvis.api_task_helpers import get_task_or_404
from marvis.data.authenticated_snapshot import AuthenticatedSnapshotError
from marvis.data.errors import DatasetContentDriftError
from marvis.domain import TASK_TYPE_STRATEGY
from marvis.errors import conflict, not_found, unprocessable
from marvis.feature.errors import FeatureError
from marvis.packs.strategy.price_response import Name, PriceResponseTrainingRequest, Ratio
from marvis.packs.strategy.price_response_service import price_registered_grid, train_registered_price_response
from marvis.repositories.task_artifacts import TaskArtifactConflictError
from marvis.repositories.tasks import TaskRepository
from marvis.risk_context.event_contracts import Hash, Id
from marvis.routers.data import _data_runtime


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/tasks/{task_id}/price-response", tags=["strategy-pricing"])
Positive = Annotated[float, Field(gt=0)]


class _Request(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class Source(_Request):
    dataset_id: Id
    content_hash: Hash


class Train(_Request):
    source: Source
    training: PriceResponseTrainingRequest


class RegisteredModel(_Request):
    artifact_id: Id
    artifact_content_hash: Hash
    model_hash: Hash


class PricingColumns(_Request):
    score_col: Name
    pd_col: Name
    segment_col: Name
    observed_at_col: Name
    features_available_at_col: Name


class CashflowAssumptions(_Request):
    lgd: Ratio
    funding_rate: Ratio
    term_months: int = Field(ge=1, le=1200)
    cost_per_loan: float = Field(ge=0)
    el_ead_max: Ratio
    pd_horizon_months: int = Field(ge=1, le=1200)
    monthly_prepayment_rate: Ratio


class PriceGrid(_Request):
    source: Source
    model: RegisteredModel
    columns: PricingColumns
    assumptions: CashflowAssumptions
    band_edges: list[float] = Field(min_length=2, max_length=21)
    limit_grid: list[Positive] = Field(min_length=1, max_length=2000)
    rate_grid: list[Ratio] = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def bounded_grid(self):
        if self.band_edges != sorted(set(self.band_edges)):
            raise ValueError("band edges must increase strictly")
        if len(set(self.limit_grid)) != len(self.limit_grid) or len(set(self.rate_grid)) != len(self.rate_grid):
            raise ValueError("duplicate price or amount")
        if (len(self.band_edges) - 1) * len(self.limit_grid) * len(self.rate_grid) > 2000:
            raise ValueError("pricing grid may contain at most 2000 cells")
        return self


def _run(operation, request, task_id, payload):
    settings = request.app.state.settings
    task = get_task_or_404(TaskRepository(settings.db_path), task_id)
    if task.task_type != TASK_TYPE_STRATEGY:
        raise unprocessable("price response requires a strategy task")
    _, _, registry, _ = _data_runtime(request)
    try:
        return operation(settings, registry, task_id, payload)
    except KeyError as exc:
        raise not_found("price response input not found for this task") from exc
    except (DatasetContentDriftError, AuthenticatedSnapshotError, TaskArtifactConflictError) as exc:
        raise conflict("price response evidence changed") from exc
    except (ValueError, FeatureError) as exc:
        # A stable code for the client; the internal message stays in the log.
        logger.info("price response input rejected type=%s detail=%s", type(exc).__name__, exc)
        raise unprocessable({"code": "price_response_input_invalid",
                             "message": "价格响应输入不完整或不一致，请检查数据、字段和参数。"}) from exc


@router.post("/models")
def train(task_id: str, payload: Train, request: Request):
    return _run(train_registered_price_response, request, task_id, payload)


@router.post("/scenarios")
def price(task_id: str, payload: PriceGrid, request: Request):
    return _run(price_registered_grid, request, task_id, payload)

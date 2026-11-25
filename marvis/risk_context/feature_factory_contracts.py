"""Explicit source-declared contracts for batch detail-to-feature tables.

These contracts do not authenticate historical platform availability. They are
separate from the governed single-entity event replay protocol and its budgets.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator, model_validator


WINDOW_DAYS = (7, 30, 90, 180, 360)
STATISTICS = ("count", "amount_sum", "amount_max", "recency_days", "distinct_count", "count_share", "count_growth")


class DetailColumns(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entity: StrictStr
    event_id: StrictStr
    event_at: StrictStr
    known_at: StrictStr
    amount: StrictStr
    distinct_value: StrictStr

    @field_validator("*")
    @classmethod
    def valid_column(cls, value):
        return _identifier(value)


class ObservationColumns(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    observation_id: StrictStr
    entity: StrictStr
    observation_at: StrictStr

    @field_validator("*")
    @classmethod
    def valid_column(cls, value):
        return _identifier(value)


class DetailFeatureFactoryContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["detail-feature-factory.v1"] = "detail-feature-factory.v1"
    observation: ObservationColumns
    detail: DetailColumns
    entity_namespace: StrictStr = Field(min_length=1, max_length=128)
    # Each source event must occur once. Version chains need a distinct future
    # contract; silently keeping the final physical row is never permitted.
    event_identity_policy: Literal["unique_event_id"] = "unique_event_id"
    windows_days: tuple[StrictInt, ...] = WINDOW_DAYS
    prefix: StrictStr = "event"
    timezone: StrictStr
    amount_unit: StrictStr = Field(min_length=1, max_length=64)
    amount_scale: StrictInt = Field(ge=0, le=18)
    coverage_start: StrictStr
    coverage_end: StrictStr
    coverage_basis: StrictStr = Field(min_length=1, max_length=512)
    known_at_basis: StrictStr = Field(min_length=1, max_length=512)
    availability_mode: Literal["retrospective_declared"] = "retrospective_declared"

    @field_validator("prefix")
    @classmethod
    def valid_prefix(cls, value):
        value = _identifier(value)
        if len(value) > 64:
            raise ValueError("feature prefix is too long")
        return value

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("timezone must name a known IANA zone") from None
        return value

    @field_validator("windows_days")
    @classmethod
    def valid_windows(cls, value):
        if not value or len(value) > len(WINDOW_DAYS) or tuple(sorted(set(value))) != value or not set(value) <= set(WINDOW_DAYS):
            raise ValueError("windows must be unique increasing values from 7/30/90/180/360")
        return value

    @model_validator(mode="after")
    def valid_coverage(self):
        start, end = self.coverage_bounds()
        if start > end:
            raise ValueError("coverage_start must not follow coverage_end")
        return self

    def coverage_bounds(self):
        try:
            return tuple(parse_timestamp(value, self.timezone) for value in (self.coverage_start, self.coverage_end))
        except (TypeError, ValueError):
            raise ValueError("coverage dates must be ISO timestamps") from None

    def output_columns(self):
        return tuple(name for days in self.windows_days for statistic in STATISTICS
                     for name in (f"{self.prefix}__{statistic}_{days}d", f"{self.prefix}__{statistic}_{days}d__status"))

    def statistic_definitions(self):
        return {
            "window": "observation_at - window < event_at <= observation_at; known_at <= observation_at",
            "day_unit": "24 hours",
            "amount": {"unit": self.amount_unit, "scale": self.amount_scale, "missing": "unknown, never zero"},
            "count_share": {"numerator": "current window count", "denominator": f"{max(self.windows_days)} day count", "zero_denominator": "unavailable"},
            "count_growth": {"formula": "current_count / previous_count - 1", "previous_interval": "(observation_at - 2*window, observation_at - window]", "zero_denominator": "unavailable"},
            "no_events": {"count": 0, "amount_sum": 0, "distinct_count": 0, "amount_max": None, "recency_days": None},
            "historical_platform_visibility": "unverified",
            "coverage": "source-declared, unverified",
        }


def _identifier(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 128 or any(char in value for char in "\x00\r\n"):
        raise ValueError("column identifiers must be non-empty and bounded")
    return value


def parse_timestamp(value, timezone):
    """Normalize explicit timestamps; reject ambiguous/nonexistent local time."""
    if isinstance(value, str):
        if ":" not in value:
            raise ValueError("a timestamp needs an explicit time of day")
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        raise TypeError("a timestamp must be an ISO string or datetime")
    if value.tzinfo is None:
        zone = ZoneInfo(timezone)
        first = value.replace(tzinfo=zone, fold=0)
        second = value.replace(tzinfo=zone, fold=1)
        if first.utcoffset() != second.utcoffset() or first.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != value:
            raise ValueError("local timestamp is ambiguous or nonexistent; provide an offset")
        value = first
    return value.astimezone(UTC)


__all__ = ["DetailColumns", "ObservationColumns", "DetailFeatureFactoryContract", "STATISTICS", "WINDOW_DAYS", "parse_timestamp"]

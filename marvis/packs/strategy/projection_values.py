"""Immutable projection snapshots and detached views for JSON-shaped artifact evidence."""
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any


def freeze_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze_json(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze_json(item) for item in value)
    if value is None or isinstance(value, (str, bool, int, float, bytes, Path)):
        return value
    raise TypeError("projection snapshot contains a non-JSON mutable value")


def independent_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: independent_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [independent_json(item) for item in value]
    return value

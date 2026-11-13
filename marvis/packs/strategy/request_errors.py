"""Shared strategy request and evidence errors for deterministic consumers."""

from collections.abc import Sequence


class StrategySetupError(ValueError):
    """Raised when a strategy task cannot infer a scored binary sample."""


class StrategyWorkflowValidationError(ValueError):
    """Typed, user-correctable failure at the strategy workflow boundary."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "invalid_strategy_request",
        fields: Sequence[str] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.fields = tuple(dict.fromkeys(str(field) for field in fields))


class _StrategyV2EvidenceSetupError(StrategySetupError):
    """Typed preflight failure for platform-owned V2 evidence discovery."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

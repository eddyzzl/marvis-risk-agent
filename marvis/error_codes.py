"""Presentation codes attached at the decision that rejects an operation."""


class CodedErrorMixin:
    """Keep exception text and ancestry while carrying an optional stable code."""

    def __init__(self, *args, code: str | None = None) -> None:
        super().__init__(*args)
        self.code = code


def exception_detail(
    exc: Exception, *, message: str | None = None,
) -> str | dict[str, str]:
    """Pass through a source-assigned code; never infer one from error prose."""
    text = str(exc) if message is None else message
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return {"code": code, "message": text}
    return text

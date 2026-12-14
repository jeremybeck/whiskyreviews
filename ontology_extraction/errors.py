"""Errors that preserve completed extraction work for observability."""

from __future__ import annotations

from typing import Any


class ExtractionError(RuntimeError):
    def __init__(self, stage: str, message: str, *, audit: Any = None, metrics: Any = None, cause: Exception | None = None):
        super().__init__(f"{stage}: {message}")
        self.stage = stage
        self.audit = audit
        self.metrics = metrics
        self.__cause__ = cause

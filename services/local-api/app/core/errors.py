from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Domain error that maps onto a structured HTTP error response."""

    status_code = 400
    code = "APPLICATION_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"


class ConflictError(AppError):
    status_code = 409
    code = "CONFLICT"


class ValidationError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"


class UnavailableError(AppError):
    status_code = 503
    code = "UNAVAILABLE"


class PathViolation(AppError):
    status_code = 400
    code = "PATH_OUTSIDE_DATA_ROOT"

    def __init__(self, message: str = "Path is outside the allowed data root") -> None:
        super().__init__(message)


class SecretStoreError(AppError):
    status_code = 500
    code = "SECRET_STORE_ERROR"

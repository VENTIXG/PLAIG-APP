"""Application errors mapped to structured API responses:
``{"error": {"code", "message", "details", "request_id"}}``."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str | None = None, *, code: str | None = None, details: dict[str, Any] | None = None,
                 status_code: int | None = None) -> None:
        self.message = message or self.__class__.__doc__ or self.code
        super().__init__(self.message)
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details or {}


class AuthenticationRequired(AppError):
    """Authentication required."""

    status_code = 401
    code = "AUTHENTICATION_REQUIRED"


class PasswordResetInvalid(AppError):
    """This password-reset link is not valid: it does not exist, was already used, was replaced by a newer
    link or has expired. The same answer is given in every case."""

    status_code = 400
    code = "PASSWORD_RESET_INVALID"


class InvalidCredentials(AppError):
    """Invalid email or password."""

    status_code = 401
    code = "INVALID_CREDENTIALS"


class SessionExpired(AppError):
    """Session expired; please sign in again."""

    status_code = 401
    code = "SESSION_EXPIRED"


class CsrfFailed(AppError):
    """CSRF token missing or invalid."""

    status_code = 403
    code = "CSRF_FAILED"


class Forbidden(AppError):
    """You do not have permission to perform this action."""

    status_code = 403
    code = "FORBIDDEN"


class NotFound(AppError):
    """Resource not found."""

    status_code = 404
    code = "NOT_FOUND"


class Conflict(AppError):
    """Conflict with the current state of the resource."""

    status_code = 409
    code = "CONFLICT"


class RateLimited(AppError):
    """Too many attempts; try again later."""

    status_code = 429
    code = "RATE_LIMITED"


class PayloadTooLarge(AppError):
    """Upload exceeds the maximum allowed size."""

    status_code = 413
    code = "FILE_TOO_LARGE"


class UnsupportedMedia(AppError):
    """Unsupported or invalid document."""

    status_code = 415
    code = "UNSUPPORTED_MEDIA"


class ValidationFailed(AppError):
    """Request validation failed."""

    status_code = 422
    code = "VALIDATION_ERROR"


class ServiceUnavailable(AppError):
    """A required service is unavailable."""

    status_code = 503
    code = "SERVICE_UNAVAILABLE"

"""Domain exceptions and global FastAPI exception handlers."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core.logging import get_logger
from app.schemas.common import ErrorDetail, ErrorResponse

logger = get_logger("paytm_business_pulse.exceptions")


class AppException(Exception):
    """Base structured exception for domain and infrastructure errors."""

    def __init__(
        self,
        message: str,
        error_code: str = "APPLICATION_ERROR",
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or []


class NotFoundError(AppException):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "Requested resource was not found.") -> None:
        super().__init__(
            message=message,
            error_code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class DatabaseUnavailableError(AppException):
    """Raised when Supabase PostgreSQL is unconfigured or unreachable."""

    def __init__(
        self,
        message: str = "Supabase PostgreSQL is unavailable. Check DATABASE_URL configuration.",
    ) -> None:
        super().__init__(
            message=message,
            error_code="DATABASE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class ValidationFailedError(AppException):
    """Raised when deterministic business rules reject an input."""

    def __init__(self, message: str, details: list[ErrorDetail] | None = None) -> None:
        super().__init__(
            message=message,
            error_code="BUSINESS_VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=details,
        )


class ConflictError(AppException):
    """Raised on duplicate pending drafts or disallowed state transitions."""

    def __init__(
        self,
        message: str,
        error_code: str = "CONFLICT",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            error_code=error_code,
            status_code=status.HTTP_409_CONFLICT,
            details=details,
        )


class ApprovalRequiredError(AppException):
    """Raised whenever an execution attempt occurs without explicit recorded merchant approval."""

    def __init__(
        self,
        message: str = "Explicit merchant approval is required before any supplier action can be executed.",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            error_code="APPROVAL_REQUIRED",
            status_code=status.HTTP_403_FORBIDDEN,
            details=details,
        )


class SafetyGateBlockedError(AppException):
    """Raised when one or more deterministic Safety Gate rules return BLOCK."""

    def __init__(
        self,
        message: str = "Action blocked by the deterministic rule-based Safety Gate.",
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            error_code="SAFETY_GATE_BLOCKED",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=details,
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent JSON error handlers to the FastAPI app."""

    @app.exception_handler(AppException)
    async def handle_app_exception(request: Request, exc: AppException) -> JSONResponse:
        logger.warning(
            "Domain exception encountered",
            extra={
                "error_code": exc.error_code,
                "status_code": exc.status_code,
                "path": request.url.path,
            },
        )
        payload = ErrorResponse(
            error_code=exc.error_code,
            message=exc.message,
            details=exc.details,
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            ErrorDetail(
                field=".".join(str(part) for part in err.get("loc", [])),
                reason=str(err.get("msg", "Invalid input")),
            )
            for err in exc.errors()
        ]
        logger.warning(
            "Request validation failed",
            extra={"path": request.url.path, "error_count": len(details)},
        )
        payload = ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="One or more request parameters or body fields failed validation.",
            details=details,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=payload.model_dump(),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "HTTP request error."
        payload = ErrorResponse(
            error_code=f"HTTP_{exc.status_code}",
            message=message,
            details=[],
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(SQLAlchemyError)
    async def handle_sqlalchemy_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error(
            "Database query error",
            extra={"path": request.url.path, "exception_type": exc.__class__.__name__},
        )
        payload = ErrorResponse(
            error_code="DATABASE_ERROR",
            message="A database error occurred while processing the request.",
            details=[],
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception",
            extra={"path": request.url.path, "exception_type": exc.__class__.__name__},
        )
        payload = ErrorResponse(
            error_code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal server error occurred.",
            details=[],
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=payload.model_dump(),
        )

"""Common Pydantic v2 schemas shared across all API endpoints."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Structured detail for field-level validation or domain errors."""

    field: Optional[str] = None
    reason: str


class ErrorResponse(BaseModel):
    """Uniform JSON error envelope returned on all 4xx and 5xx responses."""

    error_code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)

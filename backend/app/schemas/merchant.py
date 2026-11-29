"""Pydantic v2 request and response schemas for merchant profile summaries."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class MerchantResponse(BaseModel):
    """Read-only merchant summary returned from SQLAlchemy ORM models."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_name: str
    owner_name: str
    category: str
    city: str
    preferred_language: Literal["en", "hi"]
    min_cash_buffer_inr: Decimal
    max_single_order_inr: Decimal
    peer_sharing_opt_in: bool
    created_at: datetime


class MerchantLanguageUpdateRequest(BaseModel):
    """Validated payload for updating a merchant's preferred explanation language."""

    preferred_language: Literal["en", "hi"] = Field(
        description="Language code for AI explanations ('en' for English, 'hi' for Hindi)."
    )

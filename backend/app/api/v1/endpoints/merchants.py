"""Merchant profile endpoints demonstrating repository + SQLAlchemy + Pydantic validation."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.repositories.merchant_repository import MerchantRepository
from app.schemas.merchant import MerchantLanguageUpdateRequest, MerchantResponse

router = APIRouter(prefix="/merchants", tags=["Merchants"])


@router.get(
    "/default",
    response_model=MerchantResponse,
    summary="Fetch the active seeded merchant profile",
)
def get_default_merchant(
    merchant_id: uuid.UUID | None = Query(
        default=None,
        description="Optional merchant UUID; defaults to the seeded Kirana demo store.",
    ),
    db: Session = Depends(get_db),
) -> MerchantResponse:
    """Return the requested or default seeded merchant profile from PostgreSQL."""
    settings = get_settings()
    target_id = merchant_id or uuid.UUID(settings.default_merchant_id)
    repo = MerchantRepository(db)
    merchant = repo.get_merchant_or_default(target_id)
    if merchant is None:
        raise NotFoundError(
            "No merchant profile found. Run `python -m app.db.seed` to seed Sharma Kirana & General Store."
        )
    return MerchantResponse.model_validate(merchant)


@router.patch(
    "/{merchant_id}/language",
    response_model=MerchantResponse,
    summary="Update merchant explanation language (English / Hindi)",
)
def update_merchant_language(
    merchant_id: uuid.UUID,
    payload: MerchantLanguageUpdateRequest,
    db: Session = Depends(get_db),
) -> MerchantResponse:
    """Persist the merchant's preferred explanation language and append an audit record."""
    repo = MerchantRepository(db)
    merchant = repo.get_by_id(merchant_id)
    if merchant is None:
        raise NotFoundError(f"Merchant {merchant_id} was not found.")

    previous_language = merchant.preferred_language
    merchant.preferred_language = payload.preferred_language

    repo.append_audit_log(
        merchant_id=merchant.id,
        actor="MERCHANT",
        event_type="LANGUAGE_PREFERENCE_UPDATED",
        entity_type="merchant",
        entity_id=merchant.id,
        before_state={"preferred_language": previous_language},
        after_state={"preferred_language": payload.preferred_language},
        summary=f"Changed preferred explanation language from '{previous_language}' to '{payload.preferred_language}'.",
    )
    db.commit()
    db.refresh(merchant)
    return MerchantResponse.model_validate(merchant)

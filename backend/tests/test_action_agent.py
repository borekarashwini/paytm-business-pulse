"""Comprehensive pytest suite for the Paytm Business Pulse Action Agent & Safety Gate.

Verifies:
1. Draft creation with all 11 mandatory fields and deterministic inventory/demand math.
2. All 10 rule-based Safety Gate checks (spending limit, cash buffer, positive quantity,
   price validation, active/verified supplier, duplicate draft prevention, inventory/demand,
   data reliability confidence penalty, explicit approval, immutable audit logging).
3. Unapproved actions can NEVER be sent (DRAFT, CANCELLED, FAILED, or unrecorded approval).
4. Editing an APPROVED draft is never silent — it revokes approval and requires re-approval.
5. Simulated supplier request transitions APPROVED -> EXECUTION_PENDING -> SENT (or FAILED)
   with explicit hackathon simulation disclaimers.
6. Undo transitions SENT -> UNDO_REQUESTED -> UNDONE via compensating audit & reversal events
   without EVER deleting historical audit records.
7. Full FastAPI /api/v1/actions/* REST API contract tests.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.seed import deterministic_uuid
from app.models.entities import AuditLog, DataGap, Merchant, ReorderProposal, Supplier, Transaction


# ---------------------------------------------------------------------------
# 1. Create & Retrieve Draft with Mandatory Fields
# ---------------------------------------------------------------------------


def test_create_and_retrieve_draft_contains_all_mandatory_fields(client: TestClient) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))
    merchant_id = get_settings().default_merchant_id

    create_resp = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "merchant_notes": "Morning stock check"},
    )
    assert create_resp.status_code == 201
    draft = create_resp.json()

    # Verify all 11 mandatory draft fields
    assert draft["merchant_id"] == merchant_id
    assert draft["supplier_id"] == str(deterministic_uuid("supplier:annapurna"))
    assert draft["product"] == "Aashirvaad Whole Wheat Atta 10kg"
    assert draft["quantity"] > 0
    assert Decimal(draft["unit_price_inr"]) == Decimal("395.00")
    assert Decimal(draft["total_estimated_cost_inr"]) == (
        Decimal(draft["quantity"]) * Decimal("395.00")
    ).quantize(Decimal("0.01"))
    assert draft["reason_for_recommendation"].strip()
    assert draft["data_source"] == "INVENTORY_LEDGER_AND_MONEY_MAP"
    assert draft["confidence"] in ("HIGH", "MEDIUM", "LOW")
    assert draft["created_at"]
    assert draft["status"] == "DRAFT"
    assert draft["is_simulated"] is True
    assert draft["integration_mode"] == "HACKATHON_SIMULATION"
    assert "HACKATHON SIMULATION ONLY" in draft["simulation_disclaimer"]

    # Retrieve single draft
    get_resp = client.get(f"/api/v1/actions/drafts/{draft['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == draft["id"]
    assert len(get_resp.json()["safety_checks"]) >= 8

    # List drafts
    list_resp = client.get("/api/v1/actions/drafts", params={"status": "DRAFT"})
    assert list_resp.status_code == 200
    assert list_resp.json()["total_count"] == 1

    # Audit log created for DRAFT creation
    audit_resp = client.get(f"/api/v1/actions/drafts/{draft['id']}/audit-history")
    assert audit_resp.status_code == 200
    events = audit_resp.json()["events"]
    assert len(events) == 1
    assert events[0]["event_type"] == "ACTION_DRAFT_CREATED"


# ---------------------------------------------------------------------------
# 2. CRITICAL: Unapproved Actions Can NEVER Be Sent
# ---------------------------------------------------------------------------


def test_unapproved_draft_can_never_be_sent(client: TestClient) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))
    draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id}).json()
    assert draft["status"] == "DRAFT"

    # Attempt to simulate sending while still in DRAFT status
    send_resp = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/simulate-send",
        json={"requested_by": "Automated Attempt", "channel": "SIMULATED_WHATSAPP"},
    )
    assert send_resp.status_code == 403
    assert send_resp.json()["error_code"] == "APPROVAL_REQUIRED"

    # Confirm state was NOT mutated and no dispatch reference was created
    refreshed = client.get(f"/api/v1/actions/drafts/{draft['id']}").json()
    assert refreshed["status"] == "DRAFT"
    assert refreshed["simulated_dispatch_ref"] is None
    assert refreshed["sent_at"] is None

    # Confirm the blocked attempt was recorded in the immutable audit log
    events = client.get(f"/api/v1/actions/drafts/{draft['id']}/audit-history").json()["events"]
    assert any(e["event_type"] == "EXECUTION_BLOCKED_UNAPPROVED" for e in events)


def test_cancelled_and_tampered_unrecorded_approval_can_never_be_sent(
    client: TestClient, db_session: Session
) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))
    draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id}).json()

    # Cancel draft, then attempt to send -> MUST be blocked
    cancel_resp = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/cancel",
        json={"cancelled_by": "Rajesh Sharma", "reason": "Checking godown stock first"},
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"

    send_cancelled = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/simulate-send",
        json={"requested_by": "Rajesh Sharma"},
    )
    assert send_cancelled.status_code == 403
    assert send_cancelled.json()["error_code"] == "APPROVAL_REQUIRED"

    # Create a second draft and simulate a tampered status="APPROVED" WITHOUT recorded approval metadata
    milk_id = str(deterministic_uuid("sku:milk_500ml"))
    draft2 = client.post("/api/v1/actions/drafts", json={"inventory_item_id": milk_id}).json()
    proposal = db_session.get(ReorderProposal, uuid.UUID(draft2["id"]))
    assert proposal is not None
    proposal.status = "APPROVED"
    proposal.approved_at = None
    proposal.approved_by = None
    db_session.commit()

    send_tampered = client.post(
        f"/api/v1/actions/drafts/{draft2['id']}/simulate-send",
        json={"requested_by": "Tampered Caller"},
    )
    assert send_tampered.status_code == 403
    assert send_tampered.json()["error_code"] == "APPROVAL_REQUIRED"


def test_approval_requires_explicit_confirmation_flag(client: TestClient) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))
    draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id}).json()

    resp = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": False},
    )
    assert resp.status_code == 422
    assert client.get(f"/api/v1/actions/drafts/{draft['id']}").json()["status"] == "DRAFT"


# ---------------------------------------------------------------------------
# 3. No Silent Modification After Approval (Renewed Approval Required)
# ---------------------------------------------------------------------------


def test_editing_approved_draft_revokes_approval_and_blocks_send_until_reapproved(
    client: TestClient,
) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))
    draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 10},
    ).json()

    # Step 1: Explicitly approve
    approved = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["approved_by"] == "Rajesh Sharma"
    assert approved.json()["approved_at"] is not None

    # Step 2: Edit the APPROVED draft -> MUST revoke approval & reset to DRAFT
    edited = client.patch(
        f"/api/v1/actions/drafts/{draft['id']}",
        json={
            "quantity": 12,
            "edited_by": "Rajesh Sharma",
            "edit_reason": "Need 2 extra bags for weekend rush",
        },
    )
    assert edited.status_code == 200
    edited_body = edited.json()
    assert edited_body["status"] == "DRAFT"
    assert edited_body["quantity"] == 12
    assert edited_body["approved_by"] is None
    assert edited_body["approved_at"] is None
    assert edited_body["approved_quantity"] is None
    assert edited_body["revision_number"] == 2
    assert edited_body["requires_explicit_approval"] is True

    # Step 3: Sending without renewed approval MUST fail with 403
    send_blocked = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/simulate-send",
        json={"requested_by": "Rajesh Sharma"},
    )
    assert send_blocked.status_code == 403
    assert send_blocked.json()["error_code"] == "APPROVAL_REQUIRED"

    # Step 4: Renew approval -> now simulated send succeeds!
    reapproved = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    )
    assert reapproved.status_code == 200
    assert reapproved.json()["status"] == "APPROVED"

    sent = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/simulate-send",
        json={"requested_by": "Rajesh Sharma", "channel": "SIMULATED_WHATSAPP"},
    )
    assert sent.status_code == 200
    assert sent.json()["status"] == "SENT"

    # Verify audit trail explicitly recorded approval revocation
    events = client.get(f"/api/v1/actions/drafts/{draft['id']}/audit-history").json()["events"]
    event_types = [e["event_type"] for e in events]
    assert "ACTION_EDITED_APPROVAL_REVOKED" in event_types
    assert "EXECUTION_BLOCKED_UNAPPROVED" in event_types


# ---------------------------------------------------------------------------
# 4. Safety Gate Rules 1-7 Tests
# ---------------------------------------------------------------------------


def test_safety_rule_1_spending_limit_and_cash_buffer_block_approval(
    client: TestClient, db_session: Session
) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))

    # 80 bags * ₹395 = ₹31,600 > ₹25,000 merchant max_single_order_inr
    draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 80},
    ).json()
    assert draft["safety_status"] == "BLOCK"
    rules = {c["rule_code"]: c["outcome"] for c in draft["safety_checks"]}
    assert rules["SPENDING_LIMIT"] == "BLOCK"

    approve_resp = client.post(
        f"/api/v1/actions/drafts/{draft['id']}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    )
    assert approve_resp.status_code == 422
    assert approve_resp.json()["error_code"] == "SAFETY_GATE_BLOCKED"

    # Now test cash buffer rule by raising merchant min_cash_buffer_inr very high
    merchant = db_session.get(Merchant, uuid.UUID(get_settings().default_merchant_id))
    assert merchant is not None
    merchant.min_cash_buffer_inr = Decimal("500000.00")
    db_session.commit()

    milk_id = str(deterministic_uuid("sku:milk_500ml"))
    milk_draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": milk_id, "quantity": 10},
    ).json()
    milk_rules = {c["rule_code"]: c["outcome"] for c in milk_draft["safety_checks"]}
    assert milk_rules["CASH_BUFFER"] == "BLOCK"

    approve_milk = client.post(
        f"/api/v1/actions/drafts/{milk_draft['id']}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    )
    assert approve_milk.status_code == 422
    assert approve_milk.json()["error_code"] == "SAFETY_GATE_BLOCKED"


def test_safety_rules_2_and_3_positive_quantity_and_price_validation(client: TestClient) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))

    # Rule 2: Zero or negative quantity rejected
    zero_qty = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 0},
    )
    assert zero_qty.status_code == 422

    neg_qty = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": -5},
    )
    assert neg_qty.status_code == 422

    # Rule 3a: Zero/negative unit price rejected
    neg_price = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 5, "unit_price_inr": "-10.00"},
    )
    assert neg_price.status_code == 422

    # Rule 3b: >20% price spike above catalog ₹395 (e.g., ₹550) triggers PRICE_VALIDATION = BLOCK
    spike_draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 5, "unit_price_inr": "550.00"},
    ).json()
    rules = {c["rule_code"]: c["outcome"] for c in spike_draft["safety_checks"]}
    assert rules["PRICE_VALIDATION"] == "BLOCK"

    approve_spike = client.post(
        f"/api/v1/actions/drafts/{spike_draft['id']}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    )
    assert approve_spike.status_code == 422
    assert approve_spike.json()["error_code"] == "SAFETY_GATE_BLOCKED"


def test_safety_rule_4_supplier_must_exist_be_active_and_verified(
    client: TestClient, db_session: Session
) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))

    # Non-existent supplier -> 404
    missing_sup = client.post(
        "/api/v1/actions/drafts",
        json={
            "inventory_item_id": atta_id,
            "supplier_id": str(uuid.uuid4()),
            "quantity": 5,
        },
    )
    assert missing_sup.status_code == 404

    # Unverified supplier (QuickCash Unverified Wholesale) -> SUPPLIER_ACTIVE = BLOCK
    cashew_id = str(deterministic_uuid("sku:bulk_cashew_5kg"))
    unverified_draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": cashew_id, "quantity": 2},
    ).json()
    rules = {c["rule_code"]: c["outcome"] for c in unverified_draft["safety_checks"]}
    assert rules["SUPPLIER_ACTIVE"] == "BLOCK"
    assert (
        client.post(
            f"/api/v1/actions/drafts/{unverified_draft['id']}/approve",
            json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
        ).status_code
        == 422
    )

    # Inactive supplier -> SUPPLIER_ACTIVE = BLOCK (including post-approval deactivation!)
    annapurna = db_session.get(Supplier, deterministic_uuid("supplier:annapurna"))
    assert annapurna is not None
    annapurna.is_active = False
    db_session.commit()

    inactive_draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 5},
    ).json()
    inactive_rules = {c["rule_code"]: c["outcome"] for c in inactive_draft["safety_checks"]}
    assert inactive_rules["SUPPLIER_ACTIVE"] == "BLOCK"


def test_safety_rule_5_duplicate_pending_drafts_prevented(client: TestClient) -> None:
    oil_id = str(deterministic_uuid("sku:fortune_oil_1l"))

    first = client.post("/api/v1/actions/drafts", json={"inventory_item_id": oil_id})
    assert first.status_code == 201
    first_id = first.json()["id"]

    # Second pending draft for same SKU & supplier -> 409 DUPLICATE_PENDING_DRAFT
    dup = client.post("/api/v1/actions/drafts", json={"inventory_item_id": oil_id})
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "DUPLICATE_PENDING_DRAFT"

    # After cancelling the first draft, creating a fresh draft succeeds
    client.post(
        f"/api/v1/actions/drafts/{first_id}/cancel",
        json={"cancelled_by": "Rajesh Sharma", "reason": "Recreating with updated quantity"},
    )
    second = client.post("/api/v1/actions/drafts", json={"inventory_item_id": oil_id, "quantity": 10})
    assert second.status_code == 201


def test_safety_rule_6_inventory_and_historical_demand_blocks_extreme_overorder(
    client: TestClient,
) -> None:
    # Maggi avg_daily_sales = 3.20 -> 30d demand cap = 96 bundles. Requesting 150 must BLOCK.
    maggi_id = str(deterministic_uuid("sku:maggi_12pk"))
    draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": maggi_id, "quantity": 150},
    ).json()
    rules = {c["rule_code"]: c["outcome"] for c in draft["safety_checks"]}
    assert rules["INVENTORY_DEMAND"] == "BLOCK"


def test_safety_rule_7_incomplete_data_lowers_recommendation_confidence(
    client: TestClient, db_session: Session
) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))
    oil_id = str(deterministic_uuid("sku:fortune_oil_1l"))

    # Seeded state has 6 open gaps + 2 missing cash days + estimated cash -> confidence lowered!
    draft_with_gaps = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 10},
    ).json()
    score_with_gaps = Decimal(draft_with_gaps["confidence_score_pct"])
    assert score_with_gaps < Decimal("85.00")
    assert draft_with_gaps["confidence"] in ("MEDIUM", "LOW")

    # Resolve all open gaps and mark all transactions confirmed actual -> confidence improves!
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    for gap in db_session.scalars(
        select(DataGap).where(DataGap.merchant_id == merchant_id)
    ).all():
        gap.status = "RESOLVED"
        gap.resolved_at = datetime.now(timezone.utc)
    for tx in db_session.scalars(
        select(Transaction).where(Transaction.merchant_id == merchant_id)
    ).all():
        if tx.source_classification == "MERCHANT_ESTIMATE":
            tx.source_classification = "MERCHANT_ACTUAL"
            tx.confidence_level = "CONFIRMED"
    db_session.commit()

    draft_cleaner = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": oil_id, "quantity": 10},
    ).json()
    score_cleaner = Decimal(draft_cleaner["confidence_score_pct"])
    assert score_cleaner > score_with_gaps


# ---------------------------------------------------------------------------
# 5. Full Lifecycle: Simulate Send, Failed Recovery, & Compensating Undo
# ---------------------------------------------------------------------------


def test_full_lifecycle_approve_simulate_send_and_compensating_undo_preserves_audit_history(
    client: TestClient, db_session: Session
) -> None:
    atta_id = str(deterministic_uuid("sku:atta_10kg"))

    # 1. Create DRAFT
    draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 15},
    ).json()
    draft_id = draft["id"]
    assert draft["status"] == "DRAFT"

    # 2. Approve DRAFT -> APPROVED
    approved = client.post(
        f"/api/v1/actions/drafts/{draft_id}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    ).json()
    assert approved["status"] == "APPROVED"

    # 3. Simulate Send -> EXECUTION_PENDING -> SENT
    sent = client.post(
        f"/api/v1/actions/drafts/{draft_id}/simulate-send",
        json={"requested_by": "Rajesh Sharma", "channel": "SIMULATED_WHATSAPP"},
    )
    assert sent.status_code == 200
    sent_body = sent.json()
    assert sent_body["status"] == "SENT"
    assert sent_body["is_simulated"] is True
    assert sent_body["simulated_dispatch_ref"].startswith("SIM-REQ-")
    assert sent_body["undo_deadline_at"] is not None

    # Record audit count right after SENT
    audit_before_undo = client.get(f"/api/v1/actions/drafts/{draft_id}/audit-history").json()
    event_ids_before_undo = [e["id"] for e in audit_before_undo["events"]]
    event_types_before_undo = [e["event_type"] for e in audit_before_undo["events"]]
    assert event_types_before_undo == [
        "ACTION_DRAFT_CREATED",
        "ACTION_APPROVED",
        "EXECUTION_PENDING_RECORDED",
        "SIMULATED_REQUEST_SENT",
    ]

    # 4. Undo SENT action -> UNDO_REQUESTED -> UNDONE via compensating event
    undone = client.post(
        f"/api/v1/actions/drafts/{draft_id}/undo",
        json={
            "requested_by": "Rajesh Sharma",
            "reason": "Found 10 extra bags in back storeroom",
        },
    )
    assert undone.status_code == 200
    undone_body = undone.json()
    assert undone_body["status"] == "UNDONE"
    assert undone_body["undone_at"] is not None
    assert undone_body["compensating_event_id"] is not None

    # 5. Verify ALL historical audit logs were preserved (zero deletions) and compensating events appended
    audit_after_undo = client.get(f"/api/v1/actions/drafts/{draft_id}/audit-history").json()
    event_ids_after_undo = [e["id"] for e in audit_after_undo["events"]]
    event_types_after_undo = [e["event_type"] for e in audit_after_undo["events"]]

    for old_id in event_ids_before_undo:
        assert old_id in event_ids_after_undo

    assert event_types_after_undo == [
        "ACTION_DRAFT_CREATED",
        "ACTION_APPROVED",
        "EXECUTION_PENDING_RECORDED",
        "SIMULATED_REQUEST_SENT",
        "UNDO_REQUESTED",
        "COMPENSATING_UNDO_COMPLETED",
    ]

    # Verify compensating ledger REVERSAL transaction exists without deleting original reserve tx
    reserve_txs = list(
        db_session.scalars(
            select(Transaction).where(Transaction.category == "REORDER_RESERVE")
        ).all()
    )
    assert len(reserve_txs) == 2
    assert {tx.entry_type for tx in reserve_txs} == {"EXPENSE", "REVERSAL"}

    # Verify undoing again is rejected
    undo_again = client.post(
        f"/api/v1/actions/drafts/{draft_id}/undo",
        json={"requested_by": "Rajesh Sharma", "reason": "Duplicate undo"},
    )
    assert undo_again.status_code == 409


def test_simulated_failure_transitions_to_failed_and_expired_undo_is_rejected(
    client: TestClient, db_session: Session
) -> None:
    oil_id = str(deterministic_uuid("sku:fortune_oil_1l"))
    draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": oil_id, "quantity": 10},
    ).json()
    draft_id = draft["id"]

    # Approve and simulate transient failure -> FAILED
    client.post(
        f"/api/v1/actions/drafts/{draft_id}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    )
    failed = client.post(
        f"/api/v1/actions/drafts/{draft_id}/simulate-send",
        json={
            "requested_by": "Rajesh Sharma",
            "channel": "SIMULATED_SMS",
            "simulate_failure": True,
        },
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "FAILED"

    # FAILED cannot be sent directly without editing + re-approving
    retry_without_reapproval = client.post(
        f"/api/v1/actions/drafts/{draft_id}/simulate-send",
        json={"requested_by": "Rajesh Sharma"},
    )
    assert retry_without_reapproval.status_code == 403

    # Edit FAILED -> DRAFT, re-approve, and send successfully
    edited = client.patch(
        f"/api/v1/actions/drafts/{draft_id}",
        json={"quantity": 10, "edited_by": "Rajesh Sharma", "edit_reason": "Retry after failure"},
    )
    assert edited.status_code == 200
    assert edited.json()["status"] == "DRAFT"

    client.post(
        f"/api/v1/actions/drafts/{draft_id}/approve",
        json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
    )
    sent = client.post(
        f"/api/v1/actions/drafts/{draft_id}/simulate-send",
        json={"requested_by": "Rajesh Sharma"},
    )
    assert sent.status_code == 200
    assert sent.json()["status"] == "SENT"

    # Expire the undo deadline and verify undo is blocked with 409 UNDO_WINDOW_EXPIRED
    proposal = db_session.get(ReorderProposal, uuid.UUID(draft_id))
    assert proposal is not None
    proposal.undo_deadline_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()

    expired_undo = client.post(
        f"/api/v1/actions/drafts/{draft_id}/undo",
        json={"requested_by": "Rajesh Sharma", "reason": "Too late"},
    )
    assert expired_undo.status_code == 409
    assert expired_undo.json()["error_code"] == "UNDO_WINDOW_EXPIRED"

    # Confirm merchant-wide audit history endpoint returns chronological logs
    merchant_audit = client.get("/api/v1/actions/audit-history")
    assert merchant_audit.status_code == 200
    assert merchant_audit.json()["total_events"] >= 6
    db_audit_count = len(list(db_session.scalars(select(AuditLog)).all()))
    assert db_audit_count >= 6


def test_get_reorder_catalog_returns_live_suppliers_and_spending_limits(
    client: TestClient,
) -> None:
    """GET /api/v1/actions/catalog returns real suppliers, SKUs, backend totals, and limit usage."""
    resp = client.get("/api/v1/actions/catalog")
    assert resp.status_code == 200
    body = resp.json()

    assert len(body["suppliers"]) >= 3
    assert len(body["items"]) >= 4
    assert Decimal(body["max_single_order_inr"]) > Decimal("0.00")

    first_item = body["items"][0]
    expected_total = (
        Decimal(first_item["suggested_quantity"]) * Decimal(first_item["unit_cost_inr"])
    )
    assert Decimal(first_item["suggested_order_total_inr"]) == expected_total
    assert Decimal(first_item["spending_limit_usage_pct"]) >= Decimal("0.00")

    # Creating a draft updates has_active_pending_draft on catalog
    draft_resp = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": first_item["inventory_item_id"]},
    )
    assert draft_resp.status_code == 201
    draft_body = draft_resp.json()
    assert "spending_limit_usage_pct" in draft_body["deterministic_metrics"]

    refreshed = client.get("/api/v1/actions/catalog").json()
    matched = next(
        i for i in refreshed["items"] if i["inventory_item_id"] == first_item["inventory_item_id"]
    )
    assert matched["has_active_pending_draft"] is True
    assert matched["active_draft_id"] == draft_body["id"]
    assert matched["active_draft_status"] == "DRAFT"


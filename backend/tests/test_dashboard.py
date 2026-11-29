"""Pytest suite for the Merchant Dashboard endpoint, Business Health Score, and Transaction Details."""

from __future__ import annotations

from decimal import Decimal
import uuid

from fastapi.testclient import TestClient

from app.db.seed import deterministic_uuid


def test_dashboard_returns_all_verified_kpis_and_demo_indicator(client: TestClient) -> None:
    resp = client.get("/api/v1/dashboard", params={"window_days": 30})
    assert resp.status_code == 200
    body = resp.json()

    # Merchant identity & explicit demo indicator
    assert body["store_name"] == "Sharma Kirana & General Store"
    assert body["owner_name"] == "Rajesh Sharma"
    assert body["is_seeded_demo_data"] is True
    assert body["demo_data_label"] == "Illustrative demo data"

    # Today's collections & core KPIs
    assert Decimal(body["today_collections"]["total_collections_inr"]) > Decimal("0")
    assert Decimal(body["total_collections_inr"]) > Decimal("0")
    assert Decimal(body["supplier_expenditure_inr"]) > Decimal("0")

    # Exact deterministic Total Expenses invariant
    expected_expenses = (
        Decimal(body["supplier_expenditure_inr"])
        + Decimal(body["operating_expenses_inr"])
        + Decimal(body["uncategorized_outflows_inr"])
    ).quantize(Decimal("0.01"))
    assert Decimal(body["total_expenses_inr"]) == expected_expenses

    # Documented 4-pillar Business Health Score invariant
    health = body["business_health"]
    assert 0 <= health["score"] <= 100
    assert health["max_score"] == 100
    assert health["grade"] in ("EXCELLENT", "GOOD", "FAIR", "NEEDS_ATTENTION")
    assert len(health["components"]) == 4
    assert sum(c["score"] for c in health["components"]) == health["score"]
    assert sum(c["max_score"] for c in health["components"]) == 100

    # Charts, trends & recent activity
    assert len(body["weekly_collections"]) >= 4
    assert body["supplier_trend"]["weeks_analyzed"] >= 4
    assert len(body["recent_transactions"]) >= 5


def test_dashboard_surfaces_pending_reorder_and_transaction_details(client: TestClient) -> None:
    # Create a real DRAFT reorder proposal
    atta_id = str(deterministic_uuid("sku:atta_10kg"))
    draft = client.post(
        "/api/v1/actions/drafts",
        json={"inventory_item_id": atta_id, "quantity": 10},
    ).json()

    dash = client.get("/api/v1/dashboard").json()
    assert dash["pending_reorders_count"] == 1
    assert dash["pending_reorder"]["id"] == draft["id"]
    assert dash["pending_reorder"]["status"] == "DRAFT"

    # Fetch detail for the first recent transaction
    first_tx_id = dash["recent_transactions"][0]["id"]
    tx_resp = client.get(f"/api/v1/dashboard/transactions/{first_tx_id}")
    assert tx_resp.status_code == 200
    tx_body = tx_resp.json()
    assert tx_body["id"] == first_tx_id
    assert Decimal(tx_body["amount_inr"]) > Decimal("0")
    assert tx_body["source_classification"]
    assert tx_body["confidence_level"]

    # Missing transaction returns 404
    missing = client.get(f"/api/v1/dashboard/transactions/{uuid.uuid4()}")
    assert missing.status_code == 404

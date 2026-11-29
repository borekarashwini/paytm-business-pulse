"""End-to-end pytest verification for all 16 Expo mobile REST integration endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_all_16_mobile_integration_endpoints_work_end_to_end(client: TestClient) -> None:
    """Verify every endpoint called by the centralized Expo TypeScript API service."""
    # 1. GET /health
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # 2. GET /api/v1/dashboard
    dashboard = client.get("/api/v1/dashboard?window_days=30")
    assert dashboard.status_code == 200
    assert "total_collections_inr" in dashboard.json()

    # 3. GET /api/v1/money-map
    money_map = client.get("/api/v1/money-map?window_days=30")
    assert money_map.status_code == 200
    assert "net_cash_movement_inr" in money_map.json()

    # 4. GET /api/v1/coverage
    coverage = client.get("/api/v1/coverage?status=OPEN&window_days=30")
    assert coverage.status_code == 200
    cov_body = coverage.json()
    assert "data_coverage" in cov_body
    assert "gaps" in cov_body

    # 5. GET /api/v1/insights
    insights = client.get("/api/v1/insights?language=en&focus=OVERALL&window_days=30")
    assert insights.status_code == 200
    assert insights.json()["gemini_performed_arithmetic"] is False

    # 6. POST /api/v1/gap-prompts/{id}/confirm (if an open gap exists)
    if cov_body["gaps"]:
        gap = cov_body["gaps"][0]
        confirm = client.post(
            f"/api/v1/gap-prompts/{gap['id']}/confirm?window_days=30",
            json={
                "action": "CONFIRM_ACTUAL",
                "amount_inr": float(gap["suggested_amount_inr"]) or 1500.0,
                "notes": "Verified by integration test",
            },
        )
        assert confirm.status_code == 200
        assert "data_coverage_after" in confirm.json()

    # 7. GET /api/v1/actions
    actions_list = client.get("/api/v1/actions")
    assert actions_list.status_code == 200
    assert "drafts" in actions_list.json()

    # 8. POST /api/v1/actions/drafts (create a fresh draft from catalog)
    catalog = client.get("/api/v1/actions/catalog")
    assert catalog.status_code == 200
    items = catalog.json()["items"]
    available_item = next((i for i in items if not i["has_active_pending_draft"]), None)
    assert available_item is not None

    created = client.post(
        "/api/v1/actions/drafts",
        json={
            "inventory_item_id": available_item["inventory_item_id"],
            "quantity": 5,
            "merchant_notes": "Mobile integration test draft",
        },
    )
    assert created.status_code == 201
    draft_id = created.json()["id"]

    # 9. GET /api/v1/actions/{id}
    fetched = client.get(f"/api/v1/actions/{draft_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == draft_id

    # 10. PATCH /api/v1/actions/{id}
    edited = client.patch(
        f"/api/v1/actions/{draft_id}",
        json={
            "quantity": 6,
            "edited_by": "Rajesh Sharma",
            "edit_reason": "Adjusted for weekend demand",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["quantity"] == 6

    # 11. POST /api/v1/actions/{id}/approve
    approved = client.post(
        f"/api/v1/actions/{draft_id}/approve",
        json={
            "approved_by": "Rajesh Sharma",
            "explicit_confirmation": True,
            "approval_note": "Approved in integration test",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"

    # 12. POST /api/v1/actions/{id}/execute (simulated dispatch)
    executed = client.post(
        f"/api/v1/actions/{draft_id}/execute",
        json={
            "requested_by": "Rajesh Sharma",
            "channel": "SIMULATED_WHATSAPP",
        },
    )
    assert executed.status_code == 200
    assert executed.json()["status"] == "SENT"

    # 13. POST /api/v1/actions/{id}/undo
    undone = client.post(
        f"/api/v1/actions/{draft_id}/undo",
        json={
            "requested_by": "Rajesh Sharma",
            "reason": "Testing eligible compensating undo",
        },
    )
    assert undone.status_code == 200
    assert undone.json()["status"] == "UNDONE"

    # 14. GET /api/v1/actions/{id}/audit
    audit = client.get(f"/api/v1/actions/{draft_id}/audit")
    assert audit.status_code == 200
    assert audit.json()["total_events"] >= 5

    # 15. POST /api/v1/actions/{id}/cancel (on a second fresh draft)
    second_draft = client.post(
        "/api/v1/actions/drafts",
        json={
            "inventory_item_id": available_item["inventory_item_id"],
            "quantity": 4,
        },
    )
    assert second_draft.status_code == 201
    second_id = second_draft.json()["id"]

    cancelled = client.post(
        f"/api/v1/actions/{second_id}/cancel",
        json={
            "cancelled_by": "Rajesh Sharma",
            "reason": "No longer needed",
        },
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    # 16. GET /api/v1/what-worked
    what_worked = client.get("/api/v1/what-worked?baseline_days=14&post_days=14")
    assert what_worked.status_code == 200
    assert what_worked.json()["calculation_engine"] == "DETERMINISTIC_PYTHON_DID"

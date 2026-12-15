"""
Tests for restocking API endpoints.
"""
from datetime import datetime

import pytest

from main import orders as shared_orders, demand_forecasts


@pytest.fixture
def restore_orders():
    """POST /api/restocking/orders appends to the shared in-memory order list.
    Trim it back after each test so other test files see the original data."""
    original_length = len(shared_orders)
    yield
    del shared_orders[original_length:]


class TestRestockingRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_recommendations_stay_within_budget(self, client):
        """Total cost never exceeds the budget and remaining budget is the difference."""
        response = client.get("/api/restocking/recommendations?budget=100000")
        assert response.status_code == 200

        data = response.json()
        assert data["total_cost"] <= 100000
        assert data["remaining_budget"] == pytest.approx(100000 - data["total_cost"], abs=0.01)

    def test_recommendations_ranked_by_rising_demand(self, client):
        """With a large budget every rising item is included, largest rise first."""
        response = client.get("/api/restocking/recommendations?budget=500000")
        data = response.json()

        # Only items with forecasted_demand > current_demand qualify (MTR-304 is falling).
        skus = [item["item_sku"] for item in data["items"]]
        assert "MTR-304" not in skus

        forecasts_by_sku = {f["item_sku"]: f for f in demand_forecasts}
        gaps = [
            forecasts_by_sku[item["item_sku"]]["forecasted_demand"]
            - forecasts_by_sku[item["item_sku"]]["current_demand"]
            for item in data["items"]
        ]
        assert gaps == sorted(gaps, reverse=True)

    def test_zero_budget_returns_no_items(self, client):
        """A zero budget recommends nothing."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["items"] == []
        assert data["total_cost"] == 0
        assert data["remaining_budget"] == 0

    def test_item_too_expensive_is_skipped_not_blocking(self, client):
        """An item that does not fit is skipped, and a cheaper lower-ranked item can still fit.

        Budget 15000: WDG-001 (19125) does not fit, so it is skipped. FLT-405 (13490) fits.
        """
        response = client.get("/api/restocking/recommendations?budget=15000")
        data = response.json()

        assert [item["item_sku"] for item in data["items"]] == ["FLT-405"]
        assert data["total_cost"] == pytest.approx(13490.0, abs=0.01)

    def test_recommendation_line_total_is_quantity_times_unit_cost(self, client):
        """Each line total is quantity multiplied by unit cost."""
        response = client.get("/api/restocking/recommendations?budget=500000")
        for item in response.json()["items"]:
            assert item["line_total"] == pytest.approx(item["quantity"] * item["unit_cost"], abs=0.01)

    def test_negative_budget_rejected(self, client):
        """A negative budget is a validation error."""
        response = client.get("/api/restocking/recommendations?budget=-5")
        assert response.status_code == 422


class TestRestockingOrders:
    """Test suite for POST /api/restocking/orders."""

    def test_place_order_creates_order(self, client, restore_orders):
        """A valid order is created with 201, the correct total and status Processing."""
        response = client.post(
            "/api/restocking/orders",
            json={"items": [{"item_sku": "FLT-405", "quantity": 10}]},
        )
        assert response.status_code == 201

        order = response.json()
        assert order["customer"] == "Internal Restocking"
        assert order["order_number"].startswith("RST-")
        assert order["status"] == "Processing"
        assert order["total_value"] == pytest.approx(142.0, abs=0.01)
        assert order["warehouse"] is None
        assert order["category"] is None

    def test_expected_delivery_uses_longest_lead_time(self, client, restore_orders):
        """Expected delivery is order date plus the slowest item's lead time, not the sum.

        FLT-405 takes 7 days and MTR-304 takes 21 days, so the order takes 21 days.
        """
        response = client.post(
            "/api/restocking/orders",
            json={"items": [
                {"item_sku": "FLT-405", "quantity": 10},
                {"item_sku": "MTR-304", "quantity": 2},
            ]},
        )
        order = response.json()

        assert order["lead_time_days"] == 21
        order_date = datetime.fromisoformat(order["order_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert (expected - order_date).days == 21
        # 10 * 14.2 + 2 * 385.00
        assert order["total_value"] == pytest.approx(912.0, abs=0.01)

    def test_unknown_sku_rejected(self, client, restore_orders):
        """An SKU that is not in the forecast data is a bad request."""
        response = client.post(
            "/api/restocking/orders",
            json={"items": [{"item_sku": "NOPE-999", "quantity": 1}]},
        )
        assert response.status_code == 400
        assert "NOPE-999" in response.json()["detail"]

    def test_zero_quantity_rejected(self, client, restore_orders):
        """Quantity must be greater than zero."""
        response = client.post(
            "/api/restocking/orders",
            json={"items": [{"item_sku": "FLT-405", "quantity": 0}]},
        )
        assert response.status_code == 422

    def test_empty_order_rejected(self, client, restore_orders):
        """An order needs at least one item."""
        response = client.post("/api/restocking/orders", json={"items": []})
        assert response.status_code == 422

    def test_submitted_order_appears_in_orders_list(self, client, restore_orders):
        """A placed order shows up in GET /api/orders with its lead time."""
        placed = client.post(
            "/api/restocking/orders",
            json={"items": [{"item_sku": "FLT-405", "quantity": 1}]},
        ).json()

        response = client.get("/api/orders")
        matches = [o for o in response.json() if o["id"] == placed["id"]]

        assert len(matches) == 1
        assert matches[0]["customer"] == "Internal Restocking"
        assert matches[0]["lead_time_days"] == 7

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    app = create_app(db_path=tmp_path / "test_api.db")
    with TestClient(app) as test_client:
        yield test_client


def test_root_meta_and_health_endpoints(client: TestClient) -> None:
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "EXPIM" in root_resp.text

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok"}

    meta_resp = client.get("/api/meta")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    assert [p["name"] for p in meta["products"]] == ["Товар А", "Товар Б"]
    assert [m["code"] for m in meta["marketplaces"]] == ["ozon", "wb"]


def test_add_sale_and_reset_api(client: TestClient) -> None:
    """POST /api/sales обновляет KPI и остатки, а POST /api/reset возвращает эталон."""
    meta = client.get("/api/meta").json()
    product_b_id = next(p["id"] for p in meta["products"] if p["name"] == "Товар Б")
    wb_id = next(m["id"] for m in meta["marketplaces"] if m["code"] == "wb")

    create_resp = client.post(
        "/api/sales",
        json={
            "sale_date": "2026-12-08",
            "marketplace_id": wb_id,
            "product_id": product_b_id,
            "qty": 2,
            "unit_price": "1250.00",
            "commission": "200.00",
            "logistics": "100.00",
            "ads": "50.00",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["fifo_cost_minor"] == 120_000
    assert Decimal(created["fifo_cost"]) == Decimal("1200.00")

    dash = client.get("/api/dashboard").json()
    assert dash["kpi"]["sales_count"] == 4
    assert dash["kpi"]["revenue_minor"] == 940_000
    assert dash["kpi"]["fifo_cost_minor"] == 520_000
    assert dash["kpi"]["expenses_minor"] == 164_000
    assert dash["kpi"]["profit_minor"] == 256_000
    assert dash["inventory"]["total_qty"] == 2
    assert dash["inventory"]["total_value_minor"] == 160_000
    assert dash["inventory"]["reconciliation"]["is_balanced"] is True

    # Сброс к исходным тестовым данным
    reset_resp = client.post("/api/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["status"] == "ok"

    dash_after_reset = client.get("/api/dashboard").json()
    assert dash_after_reset["kpi"]["sales_count"] == 3
    assert dash_after_reset["kpi"]["revenue_minor"] == 690_000
    assert dash_after_reset["kpi"]["fifo_cost_minor"] == 400_000
    assert dash_after_reset["kpi"]["expenses_minor"] == 129_000
    assert dash_after_reset["kpi"]["profit_minor"] == 161_000
    assert dash_after_reset["inventory"]["total_qty"] == 4
    assert dash_after_reset["inventory"]["total_value_minor"] == 280_000


def test_oversell_rejected_with_422(client: TestClient) -> None:
    """Попытка продать больше остатка или до поступления возвращает 422 и откатывает БД."""
    before = client.get("/api/dashboard").json()
    meta = client.get("/api/meta").json()
    product_a_id = next(p["id"] for p in meta["products"] if p["name"] == "Товар А")
    product_b_id = next(p["id"] for p in meta["products"] if p["name"] == "Товар Б")
    ozon_id = next(m["id"] for m in meta["marketplaces"] if m["code"] == "ozon")

    # 1. Продажа больше остатка (у Товара А остался 1 шт., пробуем продать 2 шт.)
    resp_oversell = client.post(
        "/api/sales",
        json={
            "sale_date": "2026-12-08",
            "marketplace_id": ozon_id,
            "product_id": product_a_id,
            "qty": 2,
            "unit_price": 1500,
            "commission": 150,
            "logistics": 50,
            "ads": 50,
        },
    )
    assert resp_oversell.status_code == 422
    detail = resp_oversell.json()["detail"]
    assert "Недостаточно остатка" in detail
    assert "Товар А" in detail

    # 2. Продажа до даты первого поступления Товара Б (04.12)
    resp_before_receipt = client.post(
        "/api/sales",
        json={
            "sale_date": "2026-12-02",
            "marketplace_id": ozon_id,
            "product_id": product_b_id,
            "qty": 1,
            "unit_price": 1200,
            "commission": 100,
            "logistics": 50,
            "ads": 50,
        },
    )
    assert resp_before_receipt.status_code == 422
    assert "Товар Б" in resp_before_receipt.json()["detail"]

    # БД не испорчена - состояние полностью совпадает с исходным
    after = client.get("/api/dashboard").json()
    assert after == before


def test_receipt_api_decimal_kopeks_and_validation(client: TestClient) -> None:
    """Проверка точных копеек без float и валидации неверных денежных сумм."""
    meta = client.get("/api/meta").json()
    product_a_id = next(p["id"] for p in meta["products"] if p["name"] == "Товар А")
    wb_id = next(m["id"] for m in meta["marketplaces"] if m["code"] == "wb")

    # Более 2 знаков после запятой отклоняется с 422
    bad_resp = client.post(
        "/api/receipts",
        json={
            "receipt_date": "2026-12-08",
            "product_id": product_a_id,
            "qty": 1,
            "unit_cost": "19.999",
        },
    )
    assert bad_resp.status_code == 422

    # Ровно 2 знака (19.99 руб. = 1999 коп.) сохраняются без ошибок округления
    ok_receipt = client.post(
        "/api/receipts",
        json={
            "receipt_date": "2026-12-08",
            "product_id": product_a_id,
            "qty": 3,
            "unit_cost": 19.99,
        },
    )
    assert ok_receipt.status_code == 201
    assert ok_receipt.json()["unit_cost_minor"] == 1_999
    assert ok_receipt.json()["unit_cost"] == "19.99"

    # Продаем 2 шт (1 шт из остатка 03.12 по 1000 + 1 шт из 08.12 по 19.99 = 1019.99)
    ok_sale = client.post(
        "/api/sales",
        json={
            "sale_date": "2026-12-09",
            "marketplace_id": wb_id,
            "product_id": product_a_id,
            "qty": 2,
            "unit_price": "1500.50",
            "commission": "100.01",
            "logistics": "50.00",
            "ads": "0.00",
        },
    )
    assert ok_sale.status_code == 201
    assert ok_sale.json()["fifo_cost_minor"] == 101_999
    assert ok_sale.json()["fifo_cost"] == "1019.99"


def test_dashboard_period_validation_and_empty_period(client: TestClient) -> None:
    """Некорректный диапазон дат дает 422; пустой период безопасно возвращает нули."""
    invalid = client.get("/api/dashboard?date_from=2026-12-10&date_to=2026-12-05")
    assert invalid.status_code == 422

    empty = client.get("/api/dashboard?date_from=2026-12-01&date_to=2026-12-04")
    assert empty.status_code == 200
    body = empty.json()
    assert body["kpi"]["sales_count"] == 0
    assert body["kpi"]["revenue_minor"] == 0
    assert body["kpi"]["profit_minor"] == 0
    assert Decimal(body["kpi"]["margin_pct"]) == Decimal("0.00")
    assert body["sales"] == []
    assert body["inventory"]["total_qty"] == 9
    assert body["inventory"]["total_value_minor"] == 680_000
    assert body["inventory"]["reconciliation"]["is_balanced"] is True

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.db import get_connection, init_schema
from app.fifo import InsufficientStockError
from app.schemas import ReceiptCreate, SaleCreate
from app.seed import seed_if_empty
from app.services import create_receipt, create_sale, get_dashboard


@pytest.fixture()
def seeded_conn(tmp_path: Path):
    db_path = tmp_path / "test_fifo.db"
    conn = get_connection(db_path)
    init_schema(conn)
    seed_if_empty(conn)
    try:
        yield conn
    finally:
        conn.close()


def test_golden_seed_metrics(seeded_conn) -> None:
    """Эталонный golden-тест всех KPI, разбивок, остатков, FIFO-партий и баланса."""
    dashboard = get_dashboard(seeded_conn)

    # Итоги за весь период
    kpi = dashboard.kpi
    assert kpi.sales_count == 3
    assert kpi.qty_sold == 5
    assert kpi.revenue_minor == 690_000
    assert kpi.revenue == Decimal("6900.00")
    assert kpi.fifo_cost_minor == 400_000
    assert kpi.fifo_cost == Decimal("4000.00")
    assert kpi.commission_minor == 69_000
    assert kpi.logistics_minor == 27_000
    assert kpi.ads_minor == 33_000
    assert kpi.expenses_minor == 129_000
    assert kpi.expenses == Decimal("1290.00")
    assert kpi.profit_minor == 161_000
    assert kpi.profit == Decimal("1610.00")
    assert kpi.margin_pct == Decimal("23.33")
    assert kpi.expenses_share_pct == Decimal("18.70")

    # Порядок структуры расходов (по убыванию: Комиссия -> Реклама -> Логистика)
    assert [item.code for item in dashboard.expenses_breakdown] == [
        "commission",
        "ads",
        "logistics",
    ]
    assert [item.amount_minor for item in dashboard.expenses_breakdown] == [
        69_000,
        33_000,
        27_000,
    ]

    # По товарам
    by_product = {row.product_name: row for row in dashboard.by_product}
    assert set(by_product.keys()) == {"Товар А", "Товар Б"}

    prod_a = by_product["Товар А"]
    assert prod_a.qty_sold == 3
    assert prod_a.revenue_minor == 450_000
    assert prod_a.fifo_cost_minor == 280_000
    assert prod_a.expenses_minor == 85_000
    assert prod_a.profit_minor == 85_000
    assert prod_a.margin_pct == Decimal("18.89")

    prod_b = by_product["Товар Б"]
    assert prod_b.qty_sold == 2
    assert prod_b.revenue_minor == 240_000
    assert prod_b.fifo_cost_minor == 120_000
    assert prod_b.expenses_minor == 44_000
    assert prod_b.profit_minor == 76_000
    assert prod_b.margin_pct == Decimal("31.67")

    # По маркетплейсам
    by_mp = {row.marketplace_code: row for row in dashboard.by_marketplace}
    assert set(by_mp.keys()) == {"ozon", "wb"}

    ozon = by_mp["ozon"]
    assert ozon.qty_sold == 4
    assert ozon.revenue_minor == 540_000
    assert ozon.fifo_cost_minor == 300_000
    assert ozon.expenses_minor == 99_000
    assert ozon.profit_minor == 141_000
    assert ozon.margin_pct == Decimal("26.11")

    wb = by_mp["wb"]
    assert wb.qty_sold == 1
    assert wb.revenue_minor == 150_000
    assert wb.fifo_cost_minor == 100_000
    assert wb.expenses_minor == 30_000
    assert wb.profit_minor == 20_000
    assert wb.margin_pct == Decimal("13.33")

    # Детализация продаж и списание FIFO по продаже 05.12 (1x800 + 1x1000)
    assert len(dashboard.sales) == 3
    sale_05 = dashboard.sales[0]
    assert sale_05.sale_date == "2026-12-05"
    assert sale_05.revenue_minor == 300_000
    assert sale_05.fifo_cost_minor == 180_000
    assert sale_05.expenses_minor == 55_000
    assert sale_05.profit_minor == 65_000
    assert sale_05.margin_pct == Decimal("21.67")
    assert [(b.receipt_date, b.qty, b.unit_cost_minor) for b in sale_05.fifo_batches] == [
        ("2026-12-01", 1, 80_000),
        ("2026-12-03", 1, 100_000),
    ]

    sale_06 = dashboard.sales[1]
    assert sale_06.sale_date == "2026-12-06"
    assert sale_06.fifo_cost_minor == 100_000
    assert sale_06.profit_minor == 20_000
    assert sale_06.margin_pct == Decimal("13.33")
    assert [(b.receipt_date, b.qty, b.unit_cost_minor) for b in sale_06.fifo_batches] == [
        ("2026-12-03", 1, 100_000),
    ]

    sale_07 = dashboard.sales[2]
    assert sale_07.sale_date == "2026-12-07"
    assert sale_07.fifo_cost_minor == 120_000
    assert sale_07.profit_minor == 76_000
    assert sale_07.margin_pct == Decimal("31.67")
    assert [(b.receipt_date, b.qty, b.unit_cost_minor) for b in sale_07.fifo_batches] == [
        ("2026-12-04", 2, 60_000),
    ]

    # Остатки и балансовая сверка: закупки 6800 == FIFO 4000 + остатки 2800
    inv = dashboard.inventory
    assert inv.as_of_date == "2026-12-07"
    assert inv.total_qty == 4
    assert inv.total_value_minor == 280_000
    inv_by_prod = {item.product_name: item for item in inv.by_product}
    assert inv_by_prod["Товар А"].remaining_qty == 1
    assert inv_by_prod["Товар А"].remaining_cost_minor == 100_000
    assert inv_by_prod["Товар Б"].remaining_qty == 3
    assert inv_by_prod["Товар Б"].remaining_cost_minor == 180_000

    rec = inv.reconciliation
    assert rec.purchased_minor == 680_000
    assert rec.allocated_fifo_minor == 400_000
    assert rec.inventory_minor == 280_000
    assert rec.purchased_minor == rec.allocated_fifo_minor + rec.inventory_minor
    assert rec.is_balanced is True


def test_period_filter_preserves_fifo(seeded_conn) -> None:
    """Фильтр периода не пересчитывает FIFO: продажа 06.12 сохраняет партию 03.12 (1000 руб.)."""
    dashboard = get_dashboard(
        seeded_conn,
        date_from=date(2026, 12, 6),
        date_to=date(2026, 12, 7),
    )

    kpi = dashboard.kpi
    assert kpi.sales_count == 2
    assert kpi.qty_sold == 3
    assert kpi.revenue_minor == 390_000
    assert kpi.fifo_cost_minor == 220_000
    assert kpi.expenses_minor == 74_000
    assert kpi.profit_minor == 96_000
    assert kpi.margin_pct == Decimal("24.62")

    sale_06 = dashboard.sales[0]
    assert sale_06.sale_date == "2026-12-06"
    assert sale_06.fifo_cost_minor == 100_000
    assert [(b.receipt_date, b.qty, b.unit_cost_minor) for b in sale_06.fifo_batches] == [
        ("2026-12-03", 1, 100_000),
    ]

    # Балансовая сверка на дату среза 07.12 остается точной
    assert dashboard.inventory.reconciliation.is_balanced is True
    assert dashboard.inventory.total_value_minor == 280_000


def test_retroactive_receipt_recalculates_fifo(seeded_conn) -> None:
    """Поступление задним числом (02.12) корректно пересчитывает FIFO последующих продаж."""
    product_a_id = int(
        seeded_conn.execute("SELECT id FROM products WHERE name = 'Товар А'").fetchone()["id"]
    )
    create_receipt(
        seeded_conn,
        ReceiptCreate(
            receipt_date=date(2026, 12, 2),
            product_id=product_a_id,
            qty=2,
            unit_cost=Decimal("700.00"),
        ),
    )

    dashboard = get_dashboard(seeded_conn)

    # 05.12 (2 шт): 1x800 (01.12) + 1x700 (02.12) = 1500
    sale_05 = dashboard.sales[0]
    assert sale_05.fifo_cost_minor == 150_000
    assert sale_05.profit_minor == 95_000
    assert [(b.receipt_date, b.qty, b.unit_cost_minor) for b in sale_05.fifo_batches] == [
        ("2026-12-01", 1, 80_000),
        ("2026-12-02", 1, 70_000),
    ]

    # 06.12 (1 шт): 1x700 (02.12) = 700
    sale_06 = dashboard.sales[1]
    assert sale_06.fifo_cost_minor == 70_000
    assert sale_06.profit_minor == 50_000
    assert [(b.receipt_date, b.qty, b.unit_cost_minor) for b in sale_06.fifo_batches] == [
        ("2026-12-02", 1, 70_000),
    ]

    # Итоги: FIFO снизился с 4000 до 3400, прибыль выросла с 1610 до 2210
    assert dashboard.kpi.fifo_cost_minor == 340_000
    assert dashboard.kpi.profit_minor == 221_000
    # Партия 03.12 (3 шт по 1000) полностью осталась на складе + 3 шт Товара Б (1800)
    assert dashboard.inventory.total_qty == 6
    assert dashboard.inventory.total_value_minor == 480_000
    assert dashboard.inventory.reconciliation.purchased_minor == 820_000
    assert dashboard.inventory.reconciliation.is_balanced is True


def test_inventory_snapshot_on_past_date(seeded_conn) -> None:
    """Остатки на промежуточную дату среза (05.12) учитывают только списания по 05.12."""
    dashboard = get_dashboard(seeded_conn, date_to=date(2026, 12, 5))
    inv = dashboard.inventory

    assert inv.as_of_date == "2026-12-05"
    assert inv.total_qty == 7
    assert inv.total_value_minor == 500_000
    assert inv.reconciliation.purchased_minor == 680_000
    assert inv.reconciliation.allocated_fifo_minor == 180_000
    assert inv.reconciliation.inventory_minor == 500_000
    assert inv.reconciliation.is_balanced is True


def test_retroactive_sale_cannot_steal_future_stock(seeded_conn) -> None:
    """Ретро-продажа, отбирающая остаток у более поздней продажи, откатывается."""
    product_a_id = int(
        seeded_conn.execute("SELECT id FROM products WHERE name = 'Товар А'").fetchone()["id"]
    )
    ozon_id = int(
        seeded_conn.execute("SELECT id FROM marketplaces WHERE code = 'ozon'").fetchone()["id"]
    )

    with pytest.raises(InsufficientStockError) as exc_info:
        create_sale(
            seeded_conn,
            SaleCreate(
                sale_date=date(2026, 12, 5),
                marketplace_id=ozon_id,
                product_id=product_a_id,
                qty=2,
                unit_price=Decimal("1500.00"),
                commission=Decimal("100.00"),
                logistics=Decimal("50.00"),
                ads=Decimal("50.00"),
            ),
        )

    assert "Товар А" in str(exc_info.value)
    assert "2026-12-06" in str(exc_info.value)

    # Убеждаемся, что транзакция полностью откатилась и эталон не поврежден
    dashboard = get_dashboard(seeded_conn)
    assert dashboard.kpi.sales_count == 3
    assert dashboard.kpi.profit_minor == 161_000
    assert dashboard.inventory.total_qty == 4

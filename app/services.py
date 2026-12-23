from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date

from app.db import load_named_queries, transaction
from app.fifo import recalculate_fifo
from app.schemas import (
    BalanceReconciliation,
    DashboardResponse,
    ExpenseCategoryItem,
    InventoryBatchItem,
    InventoryProductSummary,
    InventorySection,
    KpiSummary,
    MarketplaceItem,
    MarketplaceMetricsItem,
    MetaResponse,
    PeriodFilter,
    ProductItem,
    ProductMetricsItem,
    ReceiptCreate,
    ReceiptCreatedResponse,
    ReceiptWithUsageItem,
    ResetResponse,
    SaleCreate,
    SaleCreatedResponse,
    SaleDetailedItem,
    SaleFifoBatchItem,
    calc_percent,
    minor_to_rubles,
    rubles_to_minor,
)
from app.seed import reset_to_seed


class EntityNotFoundError(Exception):
    """Исключение при обращении к несуществующему товару или маркетплейсу."""


def get_meta(conn: sqlite3.Connection) -> MetaResponse:
    products = [
        ProductItem(id=int(row["id"]), name=str(row["name"]))
        for row in conn.execute("SELECT id, name FROM products ORDER BY id ASC").fetchall()
    ]
    marketplaces = [
        MarketplaceItem(id=int(row["id"]), code=str(row["code"]), name=str(row["name"]))
        for row in conn.execute(
            "SELECT id, code, name FROM marketplaces ORDER BY id ASC"
        ).fetchall()
    ]
    return MetaResponse(products=products, marketplaces=marketplaces)


def _resolve_inventory_as_of(conn: sqlite3.Connection, date_to_iso: str | None) -> str | None:
    if date_to_iso is not None:
        return date_to_iso
    row = conn.execute(
        """
        SELECT MAX(op_date) AS max_date
        FROM (
            SELECT receipt_date AS op_date FROM receipts
            UNION ALL
            SELECT sale_date AS op_date FROM sales
        )
        """
    ).fetchone()
    if row is None or row["max_date"] is None:
        return None
    return str(row["max_date"])


def get_dashboard(
    conn: sqlite3.Connection,
    date_from: date | None = None,
    date_to: date | None = None,
) -> DashboardResponse:
    queries = load_named_queries()
    date_from_iso = date_from.isoformat() if date_from else None
    date_to_iso = date_to.isoformat() if date_to else None
    period_params = {"date_from": date_from_iso, "date_to": date_to_iso}
    as_of_params = {"date_to": date_to_iso}

    kpi_row = conn.execute(queries["kpi_summary"], period_params).fetchone()
    product_rows = conn.execute(queries["by_product"], period_params).fetchall()
    marketplace_rows = conn.execute(queries["by_marketplace"], period_params).fetchall()
    inventory_rows = conn.execute(queries["inventory_batches"], as_of_params).fetchall()
    sales_rows = conn.execute(queries["sales_detailed"], period_params).fetchall()
    fifo_rows = conn.execute(queries["sale_fifo_breakdown"], period_params).fetchall()
    receipt_rows = conn.execute(queries["receipts_with_usage"], as_of_params).fetchall()
    reconcil_row = conn.execute(queries["balance_reconciliation"], as_of_params).fetchone()

    as_of_date = _resolve_inventory_as_of(conn, date_to_iso)

    inventory_batches: list[InventoryBatchItem] = []
    batches_by_product: dict[tuple[int, str], list[InventoryBatchItem]] = defaultdict(list)
    total_inv_qty = 0
    total_inv_minor = 0

    for row in inventory_rows:
        rem_qty = int(row["remaining_qty"])
        rem_cost_minor = int(row["remaining_cost_minor"])
        unit_cost_minor = int(row["unit_cost_minor"])
        batch = InventoryBatchItem(
            receipt_id=int(row["receipt_id"]),
            receipt_date=str(row["receipt_date"]),
            product_id=int(row["product_id"]),
            product_name=str(row["product_name"]),
            initial_qty=int(row["initial_qty"]),
            used_qty=int(row["used_qty"]),
            remaining_qty=rem_qty,
            unit_cost_minor=unit_cost_minor,
            unit_cost=minor_to_rubles(unit_cost_minor),
            remaining_cost_minor=rem_cost_minor,
            remaining_cost=minor_to_rubles(rem_cost_minor),
        )
        inventory_batches.append(batch)
        batches_by_product[(batch.product_id, batch.product_name)].append(batch)
        total_inv_qty += rem_qty
        total_inv_minor += rem_cost_minor

    inventory_by_product = [
        InventoryProductSummary(
            product_id=product_id,
            product_name=product_name,
            remaining_qty=sum(b.remaining_qty for b in items),
            remaining_cost_minor=sum(b.remaining_cost_minor for b in items),
            remaining_cost=minor_to_rubles(sum(b.remaining_cost_minor for b in items)),
            batches=items,
        )
        for (product_id, product_name), items in batches_by_product.items()
    ]

    purchased_qty = int(reconcil_row["purchased_qty"])
    purchased_minor = int(reconcil_row["purchased_minor"])
    allocated_qty = int(reconcil_row["allocated_qty"])
    allocated_fifo_minor = int(reconcil_row["allocated_fifo_minor"])
    difference_minor = purchased_minor - (allocated_fifo_minor + total_inv_minor)

    reconciliation = BalanceReconciliation(
        as_of_date=as_of_date,
        purchased_qty=purchased_qty,
        purchased_minor=purchased_minor,
        purchased=minor_to_rubles(purchased_minor),
        allocated_qty=allocated_qty,
        allocated_fifo_minor=allocated_fifo_minor,
        allocated_fifo=minor_to_rubles(allocated_fifo_minor),
        inventory_qty=total_inv_qty,
        inventory_minor=total_inv_minor,
        inventory=minor_to_rubles(total_inv_minor),
        difference_minor=difference_minor,
        is_balanced=(difference_minor == 0 and purchased_qty == allocated_qty + total_inv_qty),
    )

    revenue_minor = int(kpi_row["revenue_minor"])
    fifo_cost_minor = int(kpi_row["fifo_cost_minor"])
    commission_minor = int(kpi_row["commission_minor"])
    logistics_minor = int(kpi_row["logistics_minor"])
    ads_minor = int(kpi_row["ads_minor"])
    expenses_minor = int(kpi_row["expenses_minor"])
    profit_minor = int(kpi_row["profit_minor"])

    kpi = KpiSummary(
        sales_count=int(kpi_row["sales_count"]),
        qty_sold=int(kpi_row["qty_sold"]),
        revenue_minor=revenue_minor,
        revenue=minor_to_rubles(revenue_minor),
        fifo_cost_minor=fifo_cost_minor,
        fifo_cost=minor_to_rubles(fifo_cost_minor),
        commission_minor=commission_minor,
        commission=minor_to_rubles(commission_minor),
        logistics_minor=logistics_minor,
        logistics=minor_to_rubles(logistics_minor),
        ads_minor=ads_minor,
        ads=minor_to_rubles(ads_minor),
        expenses_minor=expenses_minor,
        expenses=minor_to_rubles(expenses_minor),
        expenses_share_pct=calc_percent(expenses_minor, revenue_minor),
        profit_minor=profit_minor,
        profit=minor_to_rubles(profit_minor),
        margin_pct=calc_percent(profit_minor, revenue_minor),
        inventory_qty=total_inv_qty,
        inventory_value_minor=total_inv_minor,
        inventory_value=minor_to_rubles(total_inv_minor),
    )

    expense_items = [
        ("commission", "Комиссия", commission_minor),
        ("ads", "Реклама", ads_minor),
        ("logistics", "Логистика", logistics_minor),
    ]
    expense_items.sort(key=lambda item: (-item[2], item[1]))
    expenses_breakdown = [
        ExpenseCategoryItem(
            code=code,
            name=name,
            amount_minor=amount_minor,
            amount=minor_to_rubles(amount_minor),
            share_of_expenses_pct=calc_percent(amount_minor, expenses_minor),
            share_of_revenue_pct=calc_percent(amount_minor, revenue_minor),
        )
        for code, name, amount_minor in expense_items
    ]

    by_product = []
    for row in product_rows:
        p_rev = int(row["revenue_minor"])
        p_fifo = int(row["fifo_cost_minor"])
        p_comm = int(row["commission_minor"])
        p_log = int(row["logistics_minor"])
        p_ads = int(row["ads_minor"])
        p_exp = int(row["expenses_minor"])
        p_prof = int(row["profit_minor"])
        by_product.append(
            ProductMetricsItem(
                product_id=int(row["product_id"]),
                product_name=str(row["product_name"]),
                sales_count=int(row["sales_count"]),
                qty_sold=int(row["qty_sold"]),
                revenue_minor=p_rev,
                revenue=minor_to_rubles(p_rev),
                fifo_cost_minor=p_fifo,
                fifo_cost=minor_to_rubles(p_fifo),
                commission_minor=p_comm,
                commission=minor_to_rubles(p_comm),
                logistics_minor=p_log,
                logistics=minor_to_rubles(p_log),
                ads_minor=p_ads,
                ads=minor_to_rubles(p_ads),
                expenses_minor=p_exp,
                expenses=minor_to_rubles(p_exp),
                profit_minor=p_prof,
                profit=minor_to_rubles(p_prof),
                margin_pct=calc_percent(p_prof, p_rev),
            )
        )

    by_marketplace = []
    for row in marketplace_rows:
        m_rev = int(row["revenue_minor"])
        m_fifo = int(row["fifo_cost_minor"])
        m_comm = int(row["commission_minor"])
        m_log = int(row["logistics_minor"])
        m_ads = int(row["ads_minor"])
        m_exp = int(row["expenses_minor"])
        m_prof = int(row["profit_minor"])
        by_marketplace.append(
            MarketplaceMetricsItem(
                marketplace_id=int(row["marketplace_id"]),
                marketplace_code=str(row["marketplace_code"]),
                marketplace_name=str(row["marketplace_name"]),
                sales_count=int(row["sales_count"]),
                qty_sold=int(row["qty_sold"]),
                revenue_minor=m_rev,
                revenue=minor_to_rubles(m_rev),
                fifo_cost_minor=m_fifo,
                fifo_cost=minor_to_rubles(m_fifo),
                commission_minor=m_comm,
                commission=minor_to_rubles(m_comm),
                logistics_minor=m_log,
                logistics=minor_to_rubles(m_log),
                ads_minor=m_ads,
                ads=minor_to_rubles(m_ads),
                expenses_minor=m_exp,
                expenses=minor_to_rubles(m_exp),
                profit_minor=m_prof,
                profit=minor_to_rubles(m_prof),
                margin_pct=calc_percent(m_prof, m_rev),
            )
        )

    fifo_by_sale: dict[int, list[SaleFifoBatchItem]] = defaultdict(list)
    for row in fifo_rows:
        unit_cost_minor = int(row["unit_cost_minor"])
        total_cost_minor = int(row["total_cost_minor"])
        fifo_by_sale[int(row["sale_id"])].append(
            SaleFifoBatchItem(
                receipt_id=int(row["receipt_id"]),
                receipt_date=str(row["receipt_date"]),
                qty=int(row["qty"]),
                unit_cost_minor=unit_cost_minor,
                unit_cost=minor_to_rubles(unit_cost_minor),
                total_cost_minor=total_cost_minor,
                total_cost=minor_to_rubles(total_cost_minor),
            )
        )

    sales: list[SaleDetailedItem] = []
    for row in sales_rows:
        sale_id = int(row["sale_id"])
        unit_price_minor = int(row["unit_price_minor"])
        s_rev = int(row["revenue_minor"])
        s_fifo = int(row["fifo_cost_minor"])
        s_comm = int(row["commission_minor"])
        s_log = int(row["logistics_minor"])
        s_ads = int(row["ads_minor"])
        s_exp = int(row["expenses_minor"])
        s_prof = int(row["profit_minor"])
        sales.append(
            SaleDetailedItem(
                sale_id=sale_id,
                sale_date=str(row["sale_date"]),
                marketplace_id=int(row["marketplace_id"]),
                marketplace_code=str(row["marketplace_code"]),
                marketplace_name=str(row["marketplace_name"]),
                product_id=int(row["product_id"]),
                product_name=str(row["product_name"]),
                qty=int(row["qty"]),
                unit_price_minor=unit_price_minor,
                unit_price=minor_to_rubles(unit_price_minor),
                revenue_minor=s_rev,
                revenue=minor_to_rubles(s_rev),
                fifo_cost_minor=s_fifo,
                fifo_cost=minor_to_rubles(s_fifo),
                commission_minor=s_comm,
                commission=minor_to_rubles(s_comm),
                logistics_minor=s_log,
                logistics=minor_to_rubles(s_log),
                ads_minor=s_ads,
                ads=minor_to_rubles(s_ads),
                expenses_minor=s_exp,
                expenses=minor_to_rubles(s_exp),
                profit_minor=s_prof,
                profit=minor_to_rubles(s_prof),
                margin_pct=calc_percent(s_prof, s_rev),
                fifo_batches=fifo_by_sale.get(sale_id, []),
            )
        )

    receipts: list[ReceiptWithUsageItem] = []
    for row in receipt_rows:
        unit_cost_minor = int(row["unit_cost_minor"])
        total_cost_minor = int(row["total_cost_minor"])
        used_cost_minor = int(row["used_cost_minor"])
        rem_cost_minor = int(row["remaining_cost_minor"])
        receipts.append(
            ReceiptWithUsageItem(
                receipt_id=int(row["receipt_id"]),
                receipt_date=str(row["receipt_date"]),
                product_id=int(row["product_id"]),
                product_name=str(row["product_name"]),
                qty=int(row["qty"]),
                unit_cost_minor=unit_cost_minor,
                unit_cost=minor_to_rubles(unit_cost_minor),
                total_cost_minor=total_cost_minor,
                total_cost=minor_to_rubles(total_cost_minor),
                used_qty=int(row["used_qty"]),
                used_cost_minor=used_cost_minor,
                used_cost=minor_to_rubles(used_cost_minor),
                remaining_qty=int(row["remaining_qty"]),
                remaining_cost_minor=rem_cost_minor,
                remaining_cost=minor_to_rubles(rem_cost_minor),
            )
        )

    return DashboardResponse(
        period=PeriodFilter(
            date_from=date_from_iso,
            date_to=date_to_iso,
            inventory_as_of=as_of_date,
        ),
        kpi=kpi,
        expenses_breakdown=expenses_breakdown,
        by_product=by_product,
        by_marketplace=by_marketplace,
        inventory=InventorySection(
            as_of_date=as_of_date,
            total_qty=total_inv_qty,
            total_value_minor=total_inv_minor,
            total_value=minor_to_rubles(total_inv_minor),
            by_product=inventory_by_product,
            batches=inventory_batches,
            reconciliation=reconciliation,
        ),
        sales=sales,
        receipts=receipts,
    )


def create_receipt(conn: sqlite3.Connection, payload: ReceiptCreate) -> ReceiptCreatedResponse:
    product = conn.execute(
        "SELECT id FROM products WHERE id = ?",
        (payload.product_id,),
    ).fetchone()
    if product is None:
        raise EntityNotFoundError(f"Товар с ID {payload.product_id} не найден.")

    unit_cost_minor = rubles_to_minor(payload.unit_cost)
    receipt_date_iso = payload.receipt_date.isoformat()

    with transaction(conn):
        cur = conn.execute(
            """
            INSERT INTO receipts (receipt_date, product_id, qty, unit_cost_minor)
            VALUES (?, ?, ?, ?)
            """,
            (receipt_date_iso, payload.product_id, payload.qty, unit_cost_minor),
        )
        receipt_id = int(cur.lastrowid)
        recalculate_fifo(conn)

    return ReceiptCreatedResponse(
        id=receipt_id,
        receipt_date=receipt_date_iso,
        product_id=payload.product_id,
        qty=payload.qty,
        unit_cost_minor=unit_cost_minor,
        unit_cost=minor_to_rubles(unit_cost_minor),
    )


def create_sale(conn: sqlite3.Connection, payload: SaleCreate) -> SaleCreatedResponse:
    product = conn.execute(
        "SELECT id FROM products WHERE id = ?",
        (payload.product_id,),
    ).fetchone()
    if product is None:
        raise EntityNotFoundError(f"Товар с ID {payload.product_id} не найден.")

    marketplace = conn.execute(
        "SELECT id FROM marketplaces WHERE id = ?",
        (payload.marketplace_id,),
    ).fetchone()
    if marketplace is None:
        raise EntityNotFoundError(f"Маркетплейс с ID {payload.marketplace_id} не найден.")

    sale_date_iso = payload.sale_date.isoformat()
    unit_price_minor = rubles_to_minor(payload.unit_price)
    commission_minor = rubles_to_minor(payload.commission)
    logistics_minor = rubles_to_minor(payload.logistics)
    ads_minor = rubles_to_minor(payload.ads)

    with transaction(conn):
        cur = conn.execute(
            """
            INSERT INTO sales (sale_date, marketplace_id, product_id, qty, unit_price_minor)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                sale_date_iso,
                payload.marketplace_id,
                payload.product_id,
                payload.qty,
                unit_price_minor,
            ),
        )
        sale_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO sale_expenses (
                sale_id,
                commission_minor,
                logistics_minor,
                ads_minor
            ) VALUES (?, ?, ?, ?)
            """,
            (sale_id, commission_minor, logistics_minor, ads_minor),
        )
        recalculate_fifo(conn)

        fifo_row = conn.execute(
            "SELECT COALESCE(SUM(total_cost_minor), 0) AS fifo_cost_minor "
            "FROM fifo_allocations WHERE sale_id = ?",
            (sale_id,),
        ).fetchone()
        fifo_cost_minor = int(fifo_row["fifo_cost_minor"])

    return SaleCreatedResponse(
        id=sale_id,
        sale_date=sale_date_iso,
        marketplace_id=payload.marketplace_id,
        product_id=payload.product_id,
        qty=payload.qty,
        unit_price_minor=unit_price_minor,
        unit_price=minor_to_rubles(unit_price_minor),
        fifo_cost_minor=fifo_cost_minor,
        fifo_cost=minor_to_rubles(fifo_cost_minor),
    )


def reset_database(conn: sqlite3.Connection) -> ResetResponse:
    reset_to_seed(conn)
    return ResetResponse(
        status="ok",
        message="База данных возвращена к эталонным тестовым данным.",
    )

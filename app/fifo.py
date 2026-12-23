from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass


class InsufficientStockError(Exception):
    """Ошибка нехватки товарного остатка на дату продажи при пересчете FIFO."""

    def __init__(
        self,
        *,
        product_id: int,
        product_name: str,
        sale_date: str,
        requested_qty: int,
        available_qty: int,
    ) -> None:
        self.product_id = product_id
        self.product_name = product_name
        self.sale_date = sale_date
        self.requested_qty = requested_qty
        self.available_qty = available_qty
        message = (
            f"Недостаточно остатка товара «{product_name}» на дату {sale_date}: "
            f"требуется {requested_qty} шт., доступно {available_qty} шт."
        )
        super().__init__(message)


@dataclass
class _BatchState:
    receipt_id: int
    receipt_date: str
    remaining_qty: int
    unit_cost_minor: int


def recalculate_fifo(conn: sqlite3.Connection) -> int:
    """Полный хронологический пересчет таблицы fifo_allocations в текущей транзакции.

    Списывает партии строго в порядке (receipt_date ASC, id ASC) по всей истории операций
    только из поступлений с receipt_date <= sale_date. При нехватке остатка выбрасывает
    InsufficientStockError, после чего вызывающая транзакция откатывается.
    """
    if not conn.in_transaction:
        raise RuntimeError("recalculate_fifo должен вызываться внутри активной транзакции.")

    conn.execute("DELETE FROM fifo_allocations")

    product_names: dict[int, str] = {
        int(row["id"]): str(row["name"])
        for row in conn.execute("SELECT id, name FROM products ORDER BY id ASC").fetchall()
    }

    receipts_by_product: dict[int, list[_BatchState]] = defaultdict(list)
    receipt_rows = conn.execute(
        """
        SELECT id, product_id, receipt_date, qty, unit_cost_minor
        FROM receipts
        ORDER BY product_id ASC, receipt_date ASC, id ASC
        """
    ).fetchall()
    for row in receipt_rows:
        receipts_by_product[int(row["product_id"])].append(
            _BatchState(
                receipt_id=int(row["id"]),
                receipt_date=str(row["receipt_date"]),
                remaining_qty=int(row["qty"]),
                unit_cost_minor=int(row["unit_cost_minor"]),
            )
        )

    sales_by_product: dict[int, list[sqlite3.Row]] = defaultdict(list)
    sale_rows = conn.execute(
        """
        SELECT id, product_id, sale_date, qty
        FROM sales
        ORDER BY product_id ASC, sale_date ASC, id ASC
        """
    ).fetchall()
    for row in sale_rows:
        sales_by_product[int(row["product_id"])].append(row)

    allocations: list[tuple[int, int, int, int, int]] = []

    for product_id, product_sales in sales_by_product.items():
        batches = receipts_by_product.get(product_id, [])
        product_name = product_names.get(product_id, f"ID {product_id}")

        for sale in product_sales:
            sale_id = int(sale["id"])
            sale_date = str(sale["sale_date"])
            requested_qty = int(sale["qty"])
            needed = requested_qty
            taken_total = 0

            for batch in batches:
                if batch.receipt_date > sale_date:
                    break
                if batch.remaining_qty == 0:
                    continue

                take = min(needed, batch.remaining_qty)
                batch.remaining_qty -= take
                needed -= take
                taken_total += take
                allocations.append(
                    (
                        sale_id,
                        batch.receipt_id,
                        take,
                        batch.unit_cost_minor,
                        take * batch.unit_cost_minor,
                    )
                )
                if needed == 0:
                    break

            if needed > 0:
                raise InsufficientStockError(
                    product_id=product_id,
                    product_name=product_name,
                    sale_date=sale_date,
                    requested_qty=requested_qty,
                    available_qty=taken_total,
                )

    if allocations:
        conn.executemany(
            """
            INSERT INTO fifo_allocations (
                sale_id,
                receipt_id,
                qty,
                unit_cost_minor,
                total_cost_minor
            ) VALUES (?, ?, ?, ?, ?)
            """,
            allocations,
        )

    return len(allocations)

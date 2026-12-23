from __future__ import annotations

import sqlite3

from app.db import transaction
from app.fifo import recalculate_fifo

SEED_PRODUCTS: tuple[str, ...] = ("Товар А", "Товар Б")

SEED_MARKETPLACES: tuple[tuple[str, str], ...] = (
    ("ozon", "Ozon"),
    ("wb", "WB"),
)

# (receipt_date, product_name, qty, unit_cost_minor)
SEED_RECEIPTS: tuple[tuple[str, str, int, int], ...] = (
    ("2026-12-01", "Товар А", 1, 80_000),
    ("2026-12-03", "Товар А", 3, 100_000),
    ("2026-12-04", "Товар Б", 5, 60_000),
)

# (sale_date, mp_code, product_name, qty, unit_price_minor,
#  commission_minor, logistics_minor, ads_minor)
SEED_SALES: tuple[tuple[str, str, str, int, int, int, int, int], ...] = (
    ("2026-12-05", "ozon", "Товар А", 2, 150_000, 30_000, 10_000, 15_000),
    ("2026-12-06", "wb", "Товар А", 1, 150_000, 15_000, 5_000, 10_000),
    ("2026-12-07", "ozon", "Товар Б", 2, 120_000, 24_000, 12_000, 8_000),
)


def seed_if_empty(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(*) AS cnt FROM products").fetchone()
    if row is not None and int(row["cnt"]) > 0:
        return False
    reset_to_seed(conn)
    return True


def reset_to_seed(conn: sqlite3.Connection) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM fifo_allocations")
        conn.execute("DELETE FROM sale_expenses")
        conn.execute("DELETE FROM sales")
        conn.execute("DELETE FROM receipts")
        conn.execute("DELETE FROM products")
        conn.execute("DELETE FROM marketplaces")

        seq_table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'"
        ).fetchone()
        if seq_table is not None:
            conn.execute(
                """
                DELETE FROM sqlite_sequence
                WHERE name IN (
                    'products',
                    'marketplaces',
                    'receipts',
                    'sales',
                    'sale_expenses',
                    'fifo_allocations'
                )
                """
            )

        product_ids: dict[str, int] = {}
        for name in SEED_PRODUCTS:
            cur = conn.execute("INSERT INTO products (name) VALUES (?)", (name,))
            product_ids[name] = int(cur.lastrowid)

        marketplace_ids: dict[str, int] = {}
        for code, name in SEED_MARKETPLACES:
            cur = conn.execute(
                "INSERT INTO marketplaces (code, name) VALUES (?, ?)",
                (code, name),
            )
            marketplace_ids[code] = int(cur.lastrowid)

        for receipt_date, product_name, qty, unit_cost_minor in SEED_RECEIPTS:
            conn.execute(
                """
                INSERT INTO receipts (receipt_date, product_id, qty, unit_cost_minor)
                VALUES (?, ?, ?, ?)
                """,
                (receipt_date, product_ids[product_name], qty, unit_cost_minor),
            )

        for (
            sale_date,
            mp_code,
            product_name,
            qty,
            unit_price_minor,
            commission_minor,
            logistics_minor,
            ads_minor,
        ) in SEED_SALES:
            cur = conn.execute(
                """
                INSERT INTO sales (sale_date, marketplace_id, product_id, qty, unit_price_minor)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    sale_date,
                    marketplace_ids[mp_code],
                    product_ids[product_name],
                    qty,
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

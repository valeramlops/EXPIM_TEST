-- Именованные SQL-запросы управленческой отчетности.
-- Загружаются и выполняются модулем app/services.py без использования ORM.
-- Себестоимость FIFO предварительно агрегируется на уровне sale_id, чтобы исключить
-- дублирование выручки и расходов при списании одной продажи из нескольких партий.

-- name: kpi_summary
WITH sale_fifo AS (
    SELECT
        sale_id,
        SUM(total_cost_minor) AS fifo_cost_minor
    FROM fifo_allocations
    GROUP BY sale_id
)
SELECT
    COUNT(s.id) AS sales_count,
    COALESCE(SUM(s.qty), 0) AS qty_sold,
    COALESCE(SUM(s.qty * s.unit_price_minor), 0) AS revenue_minor,
    COALESCE(SUM(COALESCE(sf.fifo_cost_minor, 0)), 0) AS fifo_cost_minor,
    COALESCE(SUM(COALESCE(se.commission_minor, 0)), 0) AS commission_minor,
    COALESCE(SUM(COALESCE(se.logistics_minor, 0)), 0) AS logistics_minor,
    COALESCE(SUM(COALESCE(se.ads_minor, 0)), 0) AS ads_minor,
    COALESCE(
        SUM(
            COALESCE(se.commission_minor, 0)
            + COALESCE(se.logistics_minor, 0)
            + COALESCE(se.ads_minor, 0)
        ),
        0
    ) AS expenses_minor,
    COALESCE(
        SUM(
            (s.qty * s.unit_price_minor)
            - COALESCE(sf.fifo_cost_minor, 0)
            - (
                COALESCE(se.commission_minor, 0)
                + COALESCE(se.logistics_minor, 0)
                + COALESCE(se.ads_minor, 0)
            )
        ),
        0
    ) AS profit_minor
FROM sales s
LEFT JOIN sale_fifo sf ON sf.sale_id = s.id
LEFT JOIN sale_expenses se ON se.sale_id = s.id
WHERE (:date_from IS NULL OR s.sale_date >= :date_from)
  AND (:date_to IS NULL OR s.sale_date <= :date_to);

-- name: by_product
WITH sale_fifo AS (
    SELECT
        sale_id,
        SUM(total_cost_minor) AS fifo_cost_minor
    FROM fifo_allocations
    GROUP BY sale_id
)
SELECT
    p.id AS product_id,
    p.name AS product_name,
    COUNT(s.id) AS sales_count,
    COALESCE(SUM(s.qty), 0) AS qty_sold,
    COALESCE(SUM(s.qty * s.unit_price_minor), 0) AS revenue_minor,
    COALESCE(SUM(COALESCE(sf.fifo_cost_minor, 0)), 0) AS fifo_cost_minor,
    COALESCE(SUM(COALESCE(se.commission_minor, 0)), 0) AS commission_minor,
    COALESCE(SUM(COALESCE(se.logistics_minor, 0)), 0) AS logistics_minor,
    COALESCE(SUM(COALESCE(se.ads_minor, 0)), 0) AS ads_minor,
    COALESCE(
        SUM(
            COALESCE(se.commission_minor, 0)
            + COALESCE(se.logistics_minor, 0)
            + COALESCE(se.ads_minor, 0)
        ),
        0
    ) AS expenses_minor,
    COALESCE(
        SUM(
            (s.qty * s.unit_price_minor)
            - COALESCE(sf.fifo_cost_minor, 0)
            - (
                COALESCE(se.commission_minor, 0)
                + COALESCE(se.logistics_minor, 0)
                + COALESCE(se.ads_minor, 0)
            )
        ),
        0
    ) AS profit_minor
FROM sales s
JOIN products p ON p.id = s.product_id
LEFT JOIN sale_fifo sf ON sf.sale_id = s.id
LEFT JOIN sale_expenses se ON se.sale_id = s.id
WHERE (:date_from IS NULL OR s.sale_date >= :date_from)
  AND (:date_to IS NULL OR s.sale_date <= :date_to)
GROUP BY p.id, p.name
ORDER BY profit_minor DESC, p.name ASC;

-- name: by_marketplace
WITH sale_fifo AS (
    SELECT
        sale_id,
        SUM(total_cost_minor) AS fifo_cost_minor
    FROM fifo_allocations
    GROUP BY sale_id
)
SELECT
    m.id AS marketplace_id,
    m.code AS marketplace_code,
    m.name AS marketplace_name,
    COUNT(s.id) AS sales_count,
    COALESCE(SUM(s.qty), 0) AS qty_sold,
    COALESCE(SUM(s.qty * s.unit_price_minor), 0) AS revenue_minor,
    COALESCE(SUM(COALESCE(sf.fifo_cost_minor, 0)), 0) AS fifo_cost_minor,
    COALESCE(SUM(COALESCE(se.commission_minor, 0)), 0) AS commission_minor,
    COALESCE(SUM(COALESCE(se.logistics_minor, 0)), 0) AS logistics_minor,
    COALESCE(SUM(COALESCE(se.ads_minor, 0)), 0) AS ads_minor,
    COALESCE(
        SUM(
            COALESCE(se.commission_minor, 0)
            + COALESCE(se.logistics_minor, 0)
            + COALESCE(se.ads_minor, 0)
        ),
        0
    ) AS expenses_minor,
    COALESCE(
        SUM(
            (s.qty * s.unit_price_minor)
            - COALESCE(sf.fifo_cost_minor, 0)
            - (
                COALESCE(se.commission_minor, 0)
                + COALESCE(se.logistics_minor, 0)
                + COALESCE(se.ads_minor, 0)
            )
        ),
        0
    ) AS profit_minor
FROM sales s
JOIN marketplaces m ON m.id = s.marketplace_id
LEFT JOIN sale_fifo sf ON sf.sale_id = s.id
LEFT JOIN sale_expenses se ON se.sale_id = s.id
WHERE (:date_from IS NULL OR s.sale_date >= :date_from)
  AND (:date_to IS NULL OR s.sale_date <= :date_to)
GROUP BY m.id, m.code, m.name
ORDER BY profit_minor DESC, m.name ASC;

-- name: inventory_batches
WITH used_by_receipt AS (
    SELECT
        fa.receipt_id,
        SUM(fa.qty) AS used_qty
    FROM fifo_allocations fa
    JOIN sales s ON s.id = fa.sale_id
    WHERE (:date_to IS NULL OR s.sale_date <= :date_to)
    GROUP BY fa.receipt_id
)
SELECT
    r.id AS receipt_id,
    r.receipt_date,
    r.product_id,
    p.name AS product_name,
    r.qty AS initial_qty,
    COALESCE(u.used_qty, 0) AS used_qty,
    r.qty - COALESCE(u.used_qty, 0) AS remaining_qty,
    r.unit_cost_minor,
    (r.qty - COALESCE(u.used_qty, 0)) * r.unit_cost_minor AS remaining_cost_minor
FROM receipts r
JOIN products p ON p.id = r.product_id
LEFT JOIN used_by_receipt u ON u.receipt_id = r.id
WHERE (:date_to IS NULL OR r.receipt_date <= :date_to)
  AND (r.qty - COALESCE(u.used_qty, 0)) > 0
ORDER BY p.name ASC, r.receipt_date ASC, r.id ASC;

-- name: sales_detailed
WITH sale_fifo AS (
    SELECT
        sale_id,
        SUM(total_cost_minor) AS fifo_cost_minor
    FROM fifo_allocations
    GROUP BY sale_id
)
SELECT
    s.id AS sale_id,
    s.sale_date,
    m.id AS marketplace_id,
    m.code AS marketplace_code,
    m.name AS marketplace_name,
    p.id AS product_id,
    p.name AS product_name,
    s.qty,
    s.unit_price_minor,
    s.qty * s.unit_price_minor AS revenue_minor,
    COALESCE(sf.fifo_cost_minor, 0) AS fifo_cost_minor,
    COALESCE(se.commission_minor, 0) AS commission_minor,
    COALESCE(se.logistics_minor, 0) AS logistics_minor,
    COALESCE(se.ads_minor, 0) AS ads_minor,
    (
        COALESCE(se.commission_minor, 0)
        + COALESCE(se.logistics_minor, 0)
        + COALESCE(se.ads_minor, 0)
    ) AS expenses_minor,
    (
        (s.qty * s.unit_price_minor)
        - COALESCE(sf.fifo_cost_minor, 0)
        - (
            COALESCE(se.commission_minor, 0)
            + COALESCE(se.logistics_minor, 0)
            + COALESCE(se.ads_minor, 0)
        )
    ) AS profit_minor
FROM sales s
JOIN marketplaces m ON m.id = s.marketplace_id
JOIN products p ON p.id = s.product_id
LEFT JOIN sale_fifo sf ON sf.sale_id = s.id
LEFT JOIN sale_expenses se ON se.sale_id = s.id
WHERE (:date_from IS NULL OR s.sale_date >= :date_from)
  AND (:date_to IS NULL OR s.sale_date <= :date_to)
ORDER BY s.sale_date ASC, s.id ASC;

-- name: sale_fifo_breakdown
SELECT
    fa.sale_id,
    fa.receipt_id,
    r.receipt_date,
    fa.qty,
    fa.unit_cost_minor,
    fa.total_cost_minor
FROM fifo_allocations fa
JOIN sales s ON s.id = fa.sale_id
JOIN receipts r ON r.id = fa.receipt_id
WHERE (:date_from IS NULL OR s.sale_date >= :date_from)
  AND (:date_to IS NULL OR s.sale_date <= :date_to)
ORDER BY s.sale_date ASC, s.id ASC, r.receipt_date ASC, r.id ASC;

-- name: receipts_with_usage
WITH used_by_receipt AS (
    SELECT
        fa.receipt_id,
        SUM(fa.qty) AS used_qty
    FROM fifo_allocations fa
    JOIN sales s ON s.id = fa.sale_id
    WHERE (:date_to IS NULL OR s.sale_date <= :date_to)
    GROUP BY fa.receipt_id
)
SELECT
    r.id AS receipt_id,
    r.receipt_date,
    r.product_id,
    p.name AS product_name,
    r.qty,
    r.unit_cost_minor,
    r.qty * r.unit_cost_minor AS total_cost_minor,
    COALESCE(u.used_qty, 0) AS used_qty,
    COALESCE(u.used_qty, 0) * r.unit_cost_minor AS used_cost_minor,
    r.qty - COALESCE(u.used_qty, 0) AS remaining_qty,
    (r.qty - COALESCE(u.used_qty, 0)) * r.unit_cost_minor AS remaining_cost_minor
FROM receipts r
JOIN products p ON p.id = r.product_id
LEFT JOIN used_by_receipt u ON u.receipt_id = r.id
WHERE (:date_to IS NULL OR r.receipt_date <= :date_to)
ORDER BY r.receipt_date ASC, r.id ASC;

-- name: balance_reconciliation
SELECT
    COALESCE((
        SELECT SUM(r.qty)
        FROM receipts r
        WHERE (:date_to IS NULL OR r.receipt_date <= :date_to)
    ), 0) AS purchased_qty,
    COALESCE((
        SELECT SUM(r.qty * r.unit_cost_minor)
        FROM receipts r
        WHERE (:date_to IS NULL OR r.receipt_date <= :date_to)
    ), 0) AS purchased_minor,
    COALESCE((
        SELECT SUM(fa.qty)
        FROM fifo_allocations fa
        JOIN sales s ON s.id = fa.sale_id
        WHERE (:date_to IS NULL OR s.sale_date <= :date_to)
    ), 0) AS allocated_qty,
    COALESCE((
        SELECT SUM(fa.total_cost_minor)
        FROM fifo_allocations fa
        JOIN sales s ON s.id = fa.sale_id
        WHERE (:date_to IS NULL OR s.sale_date <= :date_to)
    ), 0) AS allocated_fifo_minor;

-- Схема локальной базы данных SQLite для прототипа управленческой аналитики EXPIM.
-- Все денежные значения хранятся в целых копейках (INTEGER, суффикс _minor).

CREATE TABLE IF NOT EXISTS products (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS marketplaces (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS receipts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_date    TEXT NOT NULL,
    product_id      INTEGER NOT NULL REFERENCES products(id),
    qty             INTEGER NOT NULL CHECK (qty > 0),
    unit_cost_minor INTEGER NOT NULL CHECK (unit_cost_minor >= 0),
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sales (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_date        TEXT NOT NULL,
    marketplace_id   INTEGER NOT NULL REFERENCES marketplaces(id),
    product_id       INTEGER NOT NULL REFERENCES products(id),
    qty              INTEGER NOT NULL CHECK (qty > 0),
    unit_price_minor INTEGER NOT NULL CHECK (unit_price_minor >= 0),
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sale_expenses (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id          INTEGER NOT NULL UNIQUE REFERENCES sales(id) ON DELETE CASCADE,
    commission_minor INTEGER NOT NULL DEFAULT 0 CHECK (commission_minor >= 0),
    logistics_minor  INTEGER NOT NULL DEFAULT 0 CHECK (logistics_minor >= 0),
    ads_minor        INTEGER NOT NULL DEFAULT 0 CHECK (ads_minor >= 0)
);

CREATE TABLE IF NOT EXISTS fifo_allocations (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id          INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    receipt_id       INTEGER NOT NULL REFERENCES receipts(id) ON DELETE CASCADE,
    qty              INTEGER NOT NULL CHECK (qty > 0),
    unit_cost_minor  INTEGER NOT NULL CHECK (unit_cost_minor >= 0),
    total_cost_minor INTEGER NOT NULL CHECK (total_cost_minor >= 0)
);

CREATE INDEX IF NOT EXISTS idx_receipts_fifo ON receipts (product_id, receipt_date, id);
CREATE INDEX IF NOT EXISTS idx_sales_fifo ON sales (product_id, sale_date, id);
CREATE INDEX IF NOT EXISTS idx_sales_date_mp ON sales (sale_date, marketplace_id);
CREATE INDEX IF NOT EXISTS idx_fifo_sale ON fifo_allocations (sale_id);
CREATE INDEX IF NOT EXISTS idx_fifo_receipt ON fifo_allocations (receipt_id);

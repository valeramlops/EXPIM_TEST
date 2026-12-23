# Задание №1. Архитектура и структура данных

## 1. Основные сущности системы и их взаимосвязи

Для внутренней системы управленческой аналитики оптимален **модульный монолит** на единой базе данных PostgreSQL. Такой подход позволяет одному разработчику быстро запускать и развивать модули без накладных расходов микросервисов и гарантирует строгую транзакционную согласованность финансовых цифр.

```mermaid
flowchart LR
    subgraph EXT["Внешние источники"]
        OZ["Ozon Seller API"]
        WB["Wildberries API"]
        MAN["Ручной ввод / 1С / Excel"]
    end

    subgraph ING["Слой интеграций"]
        CON["Коннекторы Ozon / WB<br/>(rate-limit, retry, cursor)"]
        RAW[("raw_mp_events<br/>Сырые ответы JSONB")]
        NORM["Нормализатор<br/>(идемпотентный upsert)"]
    end

    subgraph CORE["Единое ядро данных (PostgreSQL)"]
        MDM["Справочники<br/>products, marketplaces,<br/>product_mp_mappings"]
        OPS["Операционный контур<br/>receipt_batches, sales,<br/>returns, financial_events"]
        FIFO["Расчет себестоимости<br/>fifo_allocations"]
        MART["Витрины отчетов<br/>daily_sku_metrics"]
    end

    subgraph MOD["Прикладные модули поверх ядра"]
        UI["FastAPI + Web UI<br/>Управленческая аналитика"]
        WH["Склад и закупки<br/>(будущий модуль)"]
        AUTO["Автоматизация и алерты<br/>(будущий модуль)"]
        AI["ИИ-ассистенты и агенты<br/>(Read-only витрины / Tool API)"]
    end

    OZ --> CON
    WB --> CON
    CON --> RAW --> NORM --> OPS
    MAN --> OPS
    MDM --> OPS
    OPS --> FIFO --> MART
    MART --> UI
    MART --> WH
    MART --> AUTO
    MART --> AI
    OPS --> UI
```

### Основные сущности
- **Товар (`products`)** - единая внутренняя карточка товара (мастер-справочник), независимая от площадок.
- **Площадка (`marketplaces`)** - справочник каналов продаж (`ozon`, `wb` и будущие каналы).
- **Связь товара с площадкой (`product_mp_mappings`)** - маппинг одного внутреннего товара на разные идентификаторы маркетплейсов (`product_id`/`sku` в Ozon, `nmId`/`vendorCode`/баркод в WB).
- **Партия поступления (`receipt_batches`)** - конкретная закупка товара по конкретной дате и закупочной цене.
- **Продажа (`sales`)** - факт реализации товара на площадке (дата, количество, цена реализации, статус).
- **Возврат (`returns`)** - возврат или отмена продажи с фиксацией даты, количества и судьбы товара (возврат в ликвидный остаток или списание в брак).
- **Распределение FIFO (`fifo_allocations`)** - расчетная связь конкретной продажи с конкретными партиями закупок (`receipt_batches`).
- **Финансовая операция (`financial_events`)** - начисления и удержания площадок (комиссия, логистика, обратная логистика, реклама, хранение, штрафы, корректировки задним числом).
- **Сырые данные и журнал загрузок (`raw_mp_events`, `sync_runs`)** - хранение оригинальных ответов API с хешем и аудит всех синхронизаций.

```mermaid
erDiagram
    products ||--o{ product_mp_mappings : "разные ID на МП"
    marketplaces ||--o{ product_mp_mappings : "площадка"
    products ||--o{ receipt_batches : "закупки по разным ценам"
    products ||--o{ sales : "продажи"
    marketplaces ||--o{ sales : "канал"
    sales ||--o{ fifo_allocations : "списание по FIFO"
    receipt_batches ||--o{ fifo_allocations : "источник партии"
    sales ||--o{ returns : "возвраты"
    sales ||--o{ financial_events : "прямые расходы на продажу"
    products ||--o{ financial_events : "расходы на SKU (опц.)"
    marketplaces ||--o{ financial_events : "удержания МП"
    marketplaces ||--o{ raw_mp_events : "сырые выгрузки"
    marketplaces ||--o{ sync_runs : "история синков"
```

---

## 2. Предлагаемая структура базы данных (PostgreSQL)

Все денежные значения хранятся в целых копейках (`BIGINT`, суффикс `_minor`) для исключения ошибок округления `float`.

```sql
-- 1. Единый мастер-справочник товаров
CREATE TABLE products (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    internal_sku    TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    category        TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2. Справочник площадок
CREATE TABLE marketplaces (
    id              SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE, -- 'ozon', 'wb'
    name            TEXT NOT NULL
);

-- 3. Маппинг одного товара на разные идентификаторы Ozon и Wildberries
CREATE TABLE product_mp_mappings (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id          BIGINT NOT NULL REFERENCES products(id),
    marketplace_id      SMALLINT NOT NULL REFERENCES marketplaces(id),
    external_product_id TEXT NOT NULL, -- Ozon product_id / WB nmId
    external_sku        TEXT,          -- Ozon sku / WB vendorCode
    barcode             TEXT,
    UNIQUE (marketplace_id, external_product_id)
);

-- 4. Закупки и поступления (партии с разными ценами)
CREATE TABLE receipt_batches (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id      BIGINT NOT NULL REFERENCES products(id),
    receipt_date    DATE NOT NULL,
    qty             INTEGER NOT NULL CHECK (qty > 0),
    unit_cost_minor BIGINT NOT NULL CHECK (unit_cost_minor >= 0),
    supplier_doc_no TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_receipt_batches_fifo ON receipt_batches (product_id, receipt_date, id);

-- 5. Продажи
CREATE TABLE sales (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    marketplace_id      SMALLINT NOT NULL REFERENCES marketplaces(id),
    product_id          BIGINT NOT NULL REFERENCES products(id),
    external_order_id   TEXT NOT NULL,
    sale_date           DATE NOT NULL,
    qty                 INTEGER NOT NULL CHECK (qty > 0),
    unit_price_minor    BIGINT NOT NULL CHECK (unit_price_minor >= 0),
    status              TEXT NOT NULL DEFAULT 'completed', -- completed, partial_return, returned, cancelled
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (marketplace_id, external_order_id, product_id)
);
CREATE INDEX idx_sales_date_mp ON sales (sale_date, marketplace_id, product_id);

-- 6. Возвраты
CREATE TABLE returns (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sale_id             BIGINT NOT NULL REFERENCES sales(id),
    external_return_id  TEXT NOT NULL,
    return_date         DATE NOT NULL,
    qty                 INTEGER NOT NULL CHECK (qty > 0),
    disposition         TEXT NOT NULL, -- restocked (возврат в остаток), defective (брак/списание)
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (sale_id, external_return_id)
);

-- 7. Расчет себестоимости методом FIFO (трассировка списанных партий)
CREATE TABLE fifo_allocations (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sale_id             BIGINT NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    receipt_batch_id    BIGINT NOT NULL REFERENCES receipt_batches(id),
    qty                 INTEGER NOT NULL CHECK (qty > 0),
    unit_cost_minor     BIGINT NOT NULL CHECK (unit_cost_minor >= 0),
    total_cost_minor    BIGINT GENERATED ALWAYS AS (qty * unit_cost_minor) STORED
);
CREATE INDEX idx_fifo_sale ON fifo_allocations (sale_id);
CREATE INDEX idx_fifo_receipt ON fifo_allocations (receipt_batch_id);

-- 8. Единая книга финансовых операций (комиссии, логистика, реклама, хранение, штрафы, корректировки)
CREATE TABLE financial_events (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    marketplace_id      SMALLINT NOT NULL REFERENCES marketplaces(id),
    sale_id             BIGINT REFERENCES sales(id),       -- NULL для общих расходов (хранение, бренд-реклама)
    product_id          BIGINT REFERENCES products(id),    -- NULL для общекабинетных удержаний
    external_event_id   TEXT NOT NULL,
    event_date          DATE NOT NULL,
    accrual_period      DATE NOT NULL,                     -- экономический период, к которому относится операция
    event_type          TEXT NOT NULL,                     -- commission, logistics, return_logistics, ads, storage, penalty, adjustment
    amount_minor        BIGINT NOT NULL,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,     -- версионирование при ретро-обновлениях
    payload_hash        TEXT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (marketplace_id, external_event_id, payload_hash)
);
CREATE INDEX idx_fin_events_period ON financial_events (accrual_period, marketplace_id, event_type) WHERE is_active;

-- 9. Сырые ответы API маркетплейсов
CREATE TABLE raw_mp_events (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    marketplace_id  SMALLINT NOT NULL REFERENCES marketplaces(id),
    endpoint        TEXT NOT NULL,
    external_id     TEXT NOT NULL,
    payload_hash    TEXT NOT NULL,
    payload         JSONB NOT NULL,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (marketplace_id, endpoint, external_id, payload_hash)
);

-- 10. Журнал запусков синхронизации
CREATE TABLE sync_runs (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    marketplace_id  SMALLINT NOT NULL REFERENCES marketplaces(id),
    entity_type     TEXT NOT NULL,
    period_from     DATE NOT NULL,
    period_to       DATE NOT NULL,
    records_fetched INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL, -- running, success, failed
    error_message   TEXT,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ
);
```

---

## 3. Как связаны поступления, товары, продажи и финансовые операции
- **Один товар на Ozon и WB:** все операции внутри ядра ссылаются на единый `products.id`. Разные внешние коды площадок (`product_id`/`sku` Ozon и `nmId`/`vendorCode` WB) приводятся к `products.id` на этапе нормализации через `product_mp_mappings`.
- **Поступления -> Продажи (FIFO):** партии в `receipt_batches` никогда не перезаписываются при продаже. Вместо этого алгоритм FIFO записывает списания в `fifo_allocations` (ссылки на `sale_id` и `receipt_batch_id`). Это позволяет в любой момент показать руководителю, из каких партий сложилась себестоимость конкретной продажи, и точно посчитать стоимость остатков.
- **Продажи, возвраты и расходы:** прямые удержания (комиссия, доставка, обратная логистика по возврату) привязываются к `sale_id` в `financial_events`. Косвенные расходы (хранение, бренд-реклама, штрафы кабинета) хранятся там же с `sale_id = NULL` и распределяются на уровне аналитических витрин по утвержденному правилу (например, пропорционально выручке).
- **Обновления задним числом:** при изменении данных МП за прошлый период новая версия сохраняется в `raw_mp_events` с новым `payload_hash`, предыдущая строка в `financial_events` помечается `is_active = FALSE` (либо вносится корректирующая проводка `adjustment`), а для затронутых товаров и дат запускается инкрементальный пересчет FIFO и витрин.

---

## 4. Организация интеграции с API Ozon и Wildberries
- **Изолированные коннекторы (Adapter Pattern):** `OzonConnector` и `WbConnector` реализуют единый интерфейс (`fetch_orders`, `fetch_finance_events`, `fetch_stocks`). Специфика площадок (еженедельные финансовые отчеты реализации WB vs транзакционный Finance API Ozon, разные лимиты запросов и пагинация) изолирована от ядра.
- **Буфер сырых данных (`raw_mp_events`):** сырые JSON-ответы сначала сохраняются как есть. Это позволяет пересобирать нормализованные таблицы при изменении бизнес-правил без повторной выгрузки из API.
- **Скользящее окно дозагрузки (14-35 дней):** кроме оперативного сбора свежих заказов, планировщик ежедневно пересинхронизирует прошлые 2-5 недель, чтобы автоматически подхватывать возвраты, закрытые выкупы и ретро-перерасчеты логистики.
- **Идемпотентность:** повторный запуск синхронизации безопасен за счет уникальных ключей и `UPSERT`.

---

## 5. Подключение дополнительных модулей без переработки основы
Новые модули опираются на уже существующие таблицы ядра, предагрегированные витрины (`daily_sku_metrics`) и событийную таблицу (`outbox_events`):
- **Складской учет и закупки:** добавляются таблицы `warehouses`, `purchase_orders`, `stock_movements`; приемка поставки автоматически создает новую партию в `receipt_batches`.
- **Автоматизация бизнес-процессов:** фоновые правила подписываются на витрины и отправляют уведомления (например, алерт в Telegram при падении маржи SKU ниже порога или риске out-of-stock).
- **ИИ-ассистенты и агенты:** подключаются поверх read-only витрин и типизированного Tool API / MCP, а не напрямую к сырым учетным таблицам. Агент всегда опирается на те же проверенные цифры FIFO, что и дашборд, и не может повредить финансовые данные.

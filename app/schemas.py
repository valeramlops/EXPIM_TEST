from __future__ import annotations

import math
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field

MINOR_FACTOR = Decimal("100")
QUANT_2 = Decimal("0.01")


def parse_money_rubles(value: Any) -> Decimal:
    """Преобразует входную сумму в рублях в точный Decimal без потери точности."""
    if isinstance(value, bool):
        raise ValueError("Сумма должна быть числом, а не булевым значением.")

    try:
        if isinstance(value, Decimal):
            dec = value
        elif isinstance(value, int):
            dec = Decimal(value)
        elif isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("Сумма должна быть конечным числом.")
            dec = Decimal(str(value))
        elif isinstance(value, str):
            normalized = value.strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
            if not normalized:
                raise ValueError("Укажите числовое значение суммы.")
            dec = Decimal(normalized)
        else:
            raise ValueError("Некорректный формат денежной суммы.")
    except InvalidOperation as exc:
        raise ValueError("Некорректный формат денежной суммы.") from exc

    if not dec.is_finite():
        raise ValueError("Сумма должна быть конечным числом.")
    if dec < 0:
        raise ValueError("Сумма не может быть отрицательной.")

    scaled = dec * MINOR_FACTOR
    if scaled != int(scaled):
        raise ValueError("Сумма должна содержать не более 2 знаков после запятой (копеек).")

    return dec.quantize(QUANT_2)


def rubles_to_minor(amount: Decimal) -> int:
    return int((amount * MINOR_FACTOR).to_integral_exact())


def minor_to_rubles(minor: int) -> Decimal:
    return (Decimal(minor) / MINOR_FACTOR).quantize(QUANT_2)


def calc_percent(part_minor: int, total_minor: int) -> Decimal:
    if total_minor == 0:
        return Decimal("0.00")
    return (Decimal(part_minor) * MINOR_FACTOR / Decimal(total_minor)).quantize(
        QUANT_2, rounding=ROUND_HALF_UP
    )


MoneyRubles = Annotated[Decimal, BeforeValidator(parse_money_rubles)]


class ProductItem(BaseModel):
    id: int
    name: str


class MarketplaceItem(BaseModel):
    id: int
    code: str
    name: str


class MetaResponse(BaseModel):
    products: list[ProductItem]
    marketplaces: list[MarketplaceItem]


class ReceiptCreate(BaseModel):
    receipt_date: date
    product_id: int = Field(gt=0)
    qty: int = Field(gt=0)
    unit_cost: MoneyRubles


class SaleCreate(BaseModel):
    sale_date: date
    marketplace_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    qty: int = Field(gt=0)
    unit_price: MoneyRubles
    commission: MoneyRubles = Decimal("0.00")
    logistics: MoneyRubles = Decimal("0.00")
    ads: MoneyRubles = Decimal("0.00")


class ReceiptCreatedResponse(BaseModel):
    id: int
    receipt_date: str
    product_id: int
    qty: int
    unit_cost_minor: int
    unit_cost: Decimal


class SaleCreatedResponse(BaseModel):
    id: int
    sale_date: str
    marketplace_id: int
    product_id: int
    qty: int
    unit_price_minor: int
    unit_price: Decimal
    fifo_cost_minor: int
    fifo_cost: Decimal


class ResetResponse(BaseModel):
    status: str
    message: str


class PeriodFilter(BaseModel):
    date_from: str | None
    date_to: str | None
    inventory_as_of: str | None


class KpiSummary(BaseModel):
    sales_count: int
    qty_sold: int
    revenue_minor: int
    revenue: Decimal
    fifo_cost_minor: int
    fifo_cost: Decimal
    commission_minor: int
    commission: Decimal
    logistics_minor: int
    logistics: Decimal
    ads_minor: int
    ads: Decimal
    expenses_minor: int
    expenses: Decimal
    expenses_share_pct: Decimal
    profit_minor: int
    profit: Decimal
    margin_pct: Decimal
    inventory_qty: int
    inventory_value_minor: int
    inventory_value: Decimal


class ExpenseCategoryItem(BaseModel):
    code: str
    name: str
    amount_minor: int
    amount: Decimal
    share_of_expenses_pct: Decimal
    share_of_revenue_pct: Decimal


class ProductMetricsItem(BaseModel):
    product_id: int
    product_name: str
    sales_count: int
    qty_sold: int
    revenue_minor: int
    revenue: Decimal
    fifo_cost_minor: int
    fifo_cost: Decimal
    commission_minor: int
    commission: Decimal
    logistics_minor: int
    logistics: Decimal
    ads_minor: int
    ads: Decimal
    expenses_minor: int
    expenses: Decimal
    profit_minor: int
    profit: Decimal
    margin_pct: Decimal


class MarketplaceMetricsItem(BaseModel):
    marketplace_id: int
    marketplace_code: str
    marketplace_name: str
    sales_count: int
    qty_sold: int
    revenue_minor: int
    revenue: Decimal
    fifo_cost_minor: int
    fifo_cost: Decimal
    commission_minor: int
    commission: Decimal
    logistics_minor: int
    logistics: Decimal
    ads_minor: int
    ads: Decimal
    expenses_minor: int
    expenses: Decimal
    profit_minor: int
    profit: Decimal
    margin_pct: Decimal


class InventoryBatchItem(BaseModel):
    receipt_id: int
    receipt_date: str
    product_id: int
    product_name: str
    initial_qty: int
    used_qty: int
    remaining_qty: int
    unit_cost_minor: int
    unit_cost: Decimal
    remaining_cost_minor: int
    remaining_cost: Decimal


class InventoryProductSummary(BaseModel):
    product_id: int
    product_name: str
    remaining_qty: int
    remaining_cost_minor: int
    remaining_cost: Decimal
    batches: list[InventoryBatchItem]


class BalanceReconciliation(BaseModel):
    as_of_date: str | None
    purchased_qty: int
    purchased_minor: int
    purchased: Decimal
    allocated_qty: int
    allocated_fifo_minor: int
    allocated_fifo: Decimal
    inventory_qty: int
    inventory_minor: int
    inventory: Decimal
    difference_minor: int
    is_balanced: bool


class InventorySection(BaseModel):
    as_of_date: str | None
    total_qty: int
    total_value_minor: int
    total_value: Decimal
    by_product: list[InventoryProductSummary]
    batches: list[InventoryBatchItem]
    reconciliation: BalanceReconciliation


class SaleFifoBatchItem(BaseModel):
    receipt_id: int
    receipt_date: str
    qty: int
    unit_cost_minor: int
    unit_cost: Decimal
    total_cost_minor: int
    total_cost: Decimal


class SaleDetailedItem(BaseModel):
    sale_id: int
    sale_date: str
    marketplace_id: int
    marketplace_code: str
    marketplace_name: str
    product_id: int
    product_name: str
    qty: int
    unit_price_minor: int
    unit_price: Decimal
    revenue_minor: int
    revenue: Decimal
    fifo_cost_minor: int
    fifo_cost: Decimal
    commission_minor: int
    commission: Decimal
    logistics_minor: int
    logistics: Decimal
    ads_minor: int
    ads: Decimal
    expenses_minor: int
    expenses: Decimal
    profit_minor: int
    profit: Decimal
    margin_pct: Decimal
    fifo_batches: list[SaleFifoBatchItem]


class ReceiptWithUsageItem(BaseModel):
    receipt_id: int
    receipt_date: str
    product_id: int
    product_name: str
    qty: int
    unit_cost_minor: int
    unit_cost: Decimal
    total_cost_minor: int
    total_cost: Decimal
    used_qty: int
    used_cost_minor: int
    used_cost: Decimal
    remaining_qty: int
    remaining_cost_minor: int
    remaining_cost: Decimal


class DashboardResponse(BaseModel):
    period: PeriodFilter
    kpi: KpiSummary
    expenses_breakdown: list[ExpenseCategoryItem]
    by_product: list[ProductMetricsItem]
    by_marketplace: list[MarketplaceMetricsItem]
    inventory: InventorySection
    sales: list[SaleDetailedItem]
    receipts: list[ReceiptWithUsageItem]

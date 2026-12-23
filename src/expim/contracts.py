"""Единые контракты данных (pydantic v2).

Любой новый модуль системы (закупки, склад, продажи, финансы, ИИ-ассистент)
работает с этими же сущностями, поэтому «единые данные» — не лозунг,
а проверяемый кодом контракт.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from .sources import Source


class PurchaseEvent(BaseModel):
    """Поступление товара от поставщика (закупка)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: str = Field(default="Без категории")
    supplier: str = Field(default="Не указан")
    date: date
    qty: int = Field(gt=0)
    unit_cost: float = Field(ge=0)


class SaleEvent(BaseModel):
    """Продажа на маркетплейсе за день (агрегат по SKU и каналу).

    Для отчёта Ozon «Начисления» `revenue` — валовая выручка до возвратов,
    `qty` — нетто-количество за вычетом возвратов, а `returns` — возвращённая
    сумма денег, которая входит в `fees`.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    source: Source
    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    date: date
    qty: int = Field(ge=0)
    revenue: float = Field(ge=0)
    commission: float = Field(default=0.0, ge=0)
    logistics: float = Field(default=0.0, ge=0)
    acquiring: float = Field(default=0.0, ge=0)
    storage: float = Field(default=0.0, ge=0)
    returns: float = Field(default=0.0, ge=0)

    @property
    def fees(self) -> float:
        """Все удержания маркетплейса."""
        return self.commission + self.logistics + self.acquiring + self.storage + self.returns

    @property
    def payout(self) -> float:
        """Сумма к перечислению после удержаний."""
        return self.revenue - self.fees


class StockSnapshot(BaseModel):
    """Остаток товара на складе на дату."""

    model_config = ConfigDict(str_strip_whitespace=True)

    sku: str = Field(min_length=1)
    warehouse: str = Field(min_length=1)
    date: date
    qty: int = Field(ge=0)
    reserved: int = Field(default=0, ge=0, le=10_000_000)

    @field_validator("reserved")
    @classmethod
    def reserved_not_more_than_qty(cls, v: int, info: ValidationInfo) -> int:
        """Проверяет, что резерв не превышает остаток.

        Args:
            v: Проверяемое значение резерва.
            info: Контекст валидации с уже проверенными полями модели.

        Returns:
            Проверенное значение резерва.
        """
        qty = info.data.get("qty")
        if qty is not None and v > qty:
            raise ValueError("резерв не может превышать остаток")
        return v

    @property
    def available(self) -> int:
        """Доступный остаток (за вычетом резерва)."""
        return self.qty - self.reserved


class SkuEconomics(BaseModel):
    """Строка управленческой витрины: юнит-экономика одного SKU.

    `revenue` — валовая выручка до возвратов; `units` — количество (для Ozon
    «Начисления» нетто за вычетом возвратов); `fees` — все удержания, включая
    возвращённую сумму денег.
    """

    sku: str
    name: str
    category: str
    revenue: float
    revenue_ozon: float
    revenue_wb: float
    units: int
    avg_unit_cost: float
    cogs: float
    fees: float
    gross_profit: float
    margin_pct: float
    profit_per_unit: float
    stock_qty: int
    stock_value: float
    turnover_days: float | None
    status: str
    abc: str


class RunSummary(BaseModel):
    """Метрики одного прогона конвейера (пишутся в PLogger).

    `revenue` — валовая выручка до возвратов.
    """

    run_id: str
    period_days: int
    rows_sales: int
    rows_purchases: int
    rows_stock: int
    rejected_rows: int
    sku_count: int
    revenue: float
    gross_profit: float
    margin_pct: float
    elapsed_ms: float
    audit_hash: str
    status: str = "ok"

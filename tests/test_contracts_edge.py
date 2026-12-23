"""Граничные значения pydantic-контрактов."""

import pytest
from pydantic import ValidationError

from expim.contracts import PurchaseEvent, RunSummary, SaleEvent, StockSnapshot


def test_purchase_defaults_and_whitespace_strip():
    item = PurchaseEvent(
        sku="  A-1 ",
        name=" Товар ",
        date="2026-06-01",
        qty=1,
        unit_cost=0,
    )
    assert item.sku == "A-1"
    assert item.name == "Товар"
    assert item.category == "Без категории"
    assert item.supplier == "Не указан"


@pytest.mark.parametrize("field,value", [("qty", 0), ("qty", -1), ("unit_cost", -0.01), ("sku", ""), ("name", "")])
def test_purchase_rejects_invalid_fields(field, value):
    payload = dict(sku="A", name="T", date="2026-06-01", qty=1, unit_cost=1)
    payload[field] = value
    with pytest.raises(ValidationError):
        PurchaseEvent(**payload)


def test_sale_fees_payout_and_default_zeros():
    sale = SaleEvent(
        sku="A",
        name="T",
        source="ozon",
        date="2026-06-01",
        qty=2,
        revenue=200,
        commission=10,
        logistics=5,
        acquiring=2,
    )
    assert sale.fees == 17
    assert sale.payout == 183
    assert sale.storage == 0
    minimal = SaleEvent(sku="A", name="T", source="wb", date="2026-06-01", qty=0, revenue=0)
    assert minimal.fees == 0
    assert minimal.payout == 0
    assert minimal.qty == 0


@pytest.mark.parametrize("field,value", [("qty", -1), ("revenue", -1), ("commission", -0.1), ("storage", -1), ("source", "other")])
def test_sale_rejects_invalid_fields(field, value):
    payload = dict(sku="A", name="T", source="wb", date="2026-06-01", qty=1, revenue=1)
    payload[field] = value
    with pytest.raises(ValidationError):
        SaleEvent(**payload)


def test_stock_available_and_reserved_validation():
    stock = StockSnapshot(sku="A", warehouse="W", date="2026-06-01", qty=10, reserved=4)
    assert stock.available == 6
    with pytest.raises(ValidationError):
        StockSnapshot(sku="A", warehouse="W", date="2026-06-01", qty=3, reserved=4)
    with pytest.raises(ValidationError):
        StockSnapshot(sku="A", warehouse="W", date="2026-06-01", qty=-1)


def test_run_summary_default_status_and_required_fields():
    summary = RunSummary(
        run_id="r1",
        period_days=30,
        rows_sales=1,
        rows_purchases=2,
        rows_stock=3,
        rejected_rows=0,
        sku_count=1,
        revenue=10.0,
        gross_profit=-2.0,
        margin_pct=-20.0,
        elapsed_ms=1.5,
        audit_hash="abc",
    )
    assert summary.status == "ok"
    with pytest.raises(ValidationError):
        RunSummary(run_id="r1")

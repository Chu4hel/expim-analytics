"""Тесты расчёта юнит-экономики: статусы, ABC, метрики, audit_hash."""

from __future__ import annotations

import pytest

from expim import analytics, store
from expim.contracts import SkuEconomics


def _item(sku: str, revenue: float) -> SkuEconomics:
    return SkuEconomics(
        sku=sku, name=sku, category="Тест", revenue=revenue, revenue_ozon=revenue,
        revenue_wb=0.0, units=1, avg_unit_cost=10.0, cogs=10.0, fees=0.0,
        gross_profit=revenue - 10.0, margin_pct=0.0, profit_per_unit=0.0,
        stock_qty=0, stock_value=0.0, turnover_days=None, status="норма", abc="",
    )


def test_classify_priority():
    assert analytics._classify(-0.1, 10.0) == "убыточный"
    assert analytics._classify(-5.0, None) == "убыточный"
    assert analytics._classify(20.0, 3.0) == "дефицит"
    assert analytics._classify(20.0, 60.1) == "неликвид"
    assert analytics._classify(20.0, None) == "неликвид"
    assert analytics._classify(10.0, 30.0) == "низкая маржа"
    assert analytics._classify(20.0, 30.0) == "норма"


def test_attach_abc_shares():
    items = [_item("C", 5.0), _item("A", 75.0), _item("B", 20.0)]
    analytics._attach_abc(items)
    assert {item.sku: item.abc for item in items} == {"A": "A", "B": "B", "C": "C"}


def test_attach_abc_zero_revenue_all_c():
    items = [_item("X", 0.0), _item("Y", 0.0)]
    analytics._attach_abc(items)
    assert [item.abc for item in items] == ["C", "C"]


def test_audit_hash_deterministic_and_order_independent():
    items = [_item("A", 100.0), _item("B", 50.0)]
    first = analytics.audit_hash(items)
    assert first == analytics.audit_hash(list(reversed(items)))
    assert len(first) == 16
    changed = [_item("A", 101.0), _item("B", 50.0)]
    assert analytics.audit_hash(changed) != first


def test_compute_sku_economics_on_sample(computed):
    conn = store.connect()
    rows = {row["sku"]: row for row in store.fetch_economics(conn)}
    assert set(rows) == {"A-1", "B-2", "C-3"}

    a1 = rows["A-1"]
    assert a1["name"] == "Худи тест"
    assert a1["category"] == "Одежда"
    assert a1["revenue"] == 3000.0
    assert a1["revenue_ozon"] == 3000.0
    assert a1["revenue_wb"] == 0.0
    assert a1["units"] == 10
    assert a1["avg_unit_cost"] == 110.0  # (100*100 + 50*130) / 150
    assert a1["cogs"] == 1100.0
    assert a1["fees"] == 430.0
    assert a1["gross_profit"] == 1470.0
    assert a1["margin_pct"] == pytest.approx(49.0)
    assert a1["profit_per_unit"] == pytest.approx(147.0)
    assert a1["stock_qty"] == 20  # последний снимок 07.06: 25 - 5 резерв
    assert a1["stock_value"] == 2200.0
    assert a1["turnover_days"] == pytest.approx(20.0)  # 20 / (10 / 10)
    assert a1["status"] == "норма"
    assert a1["abc"] == "A"

    b2 = rows["B-2"]
    assert b2["revenue"] == 200.0
    assert b2["revenue_wb"] == 200.0
    assert b2["revenue_ozon"] == 0.0
    assert b2["fees"] == 70.0
    assert b2["cogs"] == 400.0
    assert b2["gross_profit"] == -270.0
    assert b2["margin_pct"] == pytest.approx(-135.0)
    assert b2["profit_per_unit"] == pytest.approx(-135.0)
    assert b2["turnover_days"] == pytest.approx(50.0)
    assert b2["status"] == "убыточный"
    assert b2["abc"] == "C"
    assert b2["category"] == "Аксессуары"

    c3 = rows["C-3"]
    assert c3["revenue"] == 600.0
    assert c3["units"] == 3
    assert c3["cogs"] == 120.0
    assert c3["fees"] == 160.0
    assert c3["gross_profit"] == 320.0
    assert c3["margin_pct"] == pytest.approx(53.33)  # округление до 2 знаков
    assert c3["profit_per_unit"] == pytest.approx(106.67)
    assert c3["stock_qty"] == 40
    assert c3["stock_value"] == 1600.0
    assert c3["turnover_days"] == pytest.approx(133.3)
    assert c3["status"] == "неликвид"
    assert c3["abc"] == "B"


def test_compute_handles_sku_without_sales_or_stock(sample_raw):
    from expim import adapters, pipeline

    assert pipeline.load_data() == 0
    conn = store.connect()
    # Только закупка: продаж нет, остатка нет -> turnover_days = None
    conn.execute(
        "INSERT INTO purchases(sku, name, category, supplier, date, qty, unit_cost) "
        "VALUES ('Z-9', 'Новый товар', 'Тест', 'Поставщик', '2026-06-01', 5, 50)"
    )
    conn.commit()
    items = {item.sku: item for item in analytics.compute_sku_economics(conn)}
    z9 = items["Z-9"]
    assert z9.revenue == 0.0
    assert z9.units == 0
    assert z9.turnover_days is None
    assert z9.stock_qty == 0
    assert z9.abc == "C"
    assert z9.status == "неликвид"

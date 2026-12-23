"""Аналитика: границы ABC, ничьи, нестандартные SKU и настройки порогов."""

from datetime import date

import pytest

from expim import analytics, settings, store
from expim.contracts import PurchaseEvent, SaleEvent, SkuEconomics, StockSnapshot


def _item(sku: str, revenue: float) -> SkuEconomics:
    return SkuEconomics(
        sku=sku, name=sku, category="Тест", revenue=revenue, revenue_ozon=revenue,
        revenue_wb=0.0, units=1, avg_unit_cost=10.0, cogs=10.0, fees=0.0,
        gross_profit=revenue - 10.0, margin_pct=0.0, profit_per_unit=0.0,
        stock_qty=0, stock_value=0.0, turnover_days=None, status="норма", abc="",
    )


def _db(tmp_path, purchases=(), sales=(), stocks=()):
    conn = store.connect(tmp_path / "analytics.db")
    store.replace_purchases(conn, list(purchases))
    store.replace_sales(conn, list(sales))
    store.replace_stock(conn, list(stocks))
    return conn


def test_abc_single_leader_and_boundaries():
    cases = [
        (["100"], {"X": "A"}),
        (["90", "10"], {"X": "A", "Y": "C"}),
        (["80", "20"], {"X": "A", "Y": "C"}),
        (["40", "40", "20"], {"X": "A", "Y": "A", "Z": "C"}),
    ]
    for revenues, expected in cases:
        items = [_item(chr(ord("X") + i), float(value)) for i, value in enumerate(revenues)]
        analytics._attach_abc(items)
        assert {i.sku: i.abc for i in items} == expected


def test_abc_equal_revenue_is_order_independent():
    forward = [_item("A", 50.0), _item("B", 50.0)]
    backward = [_item("B", 50.0), _item("A", 50.0)]
    analytics._attach_abc(forward)
    analytics._attach_abc(backward)
    assert {i.sku: i.abc for i in forward} == {"A": "A", "B": "C"}
    assert {i.sku: i.abc for i in forward} == {i.sku: i.abc for i in backward}


def test_abc_zero_and_negative_revenue_do_not_get_a():
    items = [_item("Z", 0.0), _item("N", -10.0), _item("P", 100.0)]
    analytics._attach_abc(items)
    assert {i.sku: i.abc for i in items} == {"P": "A", "N": "C", "Z": "C"}


def test_abc_zero_total_marks_all_c():
    items = [_item("A", 0.0), _item("B", 0.0)]
    analytics._attach_abc(items)
    assert all(i.abc == "C" for i in items)


def test_abc_custom_thresholds(monkeypatch):
    monkeypatch.setattr(settings, "abc_a_share", lambda: 60.0)
    monkeypatch.setattr(settings, "abc_b_share", lambda: 85.0)
    items = [_item("A", 60.0), _item("B", 25.0), _item("C", 15.0)]
    analytics._attach_abc(items)
    assert {i.sku: i.abc for i in items} == {"A": "A", "B": "B", "C": "C"}


def test_classify_respects_custom_thresholds(monkeypatch):
    monkeypatch.setattr(settings, "target_margin_pct", lambda: 25.0)
    monkeypatch.setattr(settings, "deficit_turnover_days", lambda: 5.0)
    monkeypatch.setattr(settings, "illiquid_turnover_days", lambda: 45.0)
    assert analytics._classify(20.0, 10.0) == "низкая маржа"
    assert analytics._classify(20.0, 50.0) == "неликвид"
    assert analytics._classify(20.0, 4.9) == "дефицит"
    # Ровно на границе оборота дефицит не срабатывает, решает маржа.
    assert analytics._classify(20.0, 5.0) == "низкая маржа"
    assert analytics._classify(25.0, 45.0) == "норма"


def test_latest_stock_sums_warehouses_of_latest_date_only(tmp_path):
    conn = _db(
        tmp_path,
        stocks=[
            StockSnapshot(sku="A", warehouse="W1", date=date(2026, 6, 1), qty=100, reserved=0),
            StockSnapshot(sku="A", warehouse="W1", date=date(2026, 6, 2), qty=10, reserved=2),
            StockSnapshot(sku="A", warehouse="W2", date=date(2026, 6, 2), qty=5, reserved=1),
            StockSnapshot(sku="B", warehouse="W1", date=date(2026, 6, 2), qty=7, reserved=7),
        ],
    )
    latest = analytics._latest_stock(conn)
    assert latest["A"] == (12, "2026-06-02")
    assert latest["B"] == (0, "2026-06-02")


def test_purchase_only_sku_is_not_lost_and_has_no_turnover(tmp_path):
    conn = _db(
        tmp_path,
        purchases=[PurchaseEvent(sku="P", name="Только закупка", date="2026-06-01", qty=5, unit_cost=10)],
    )
    [item] = analytics.compute_sku_economics(conn)
    assert item.sku == "P"
    assert item.units == 0
    assert item.revenue == 0
    assert item.cogs == 0
    assert item.gross_profit == 0
    assert item.margin_pct == 0
    assert item.turnover_days is None
    assert item.status == "неликвид"
    assert item.abc == "C"


def test_sales_only_sku_has_zero_cost_and_zero_turnover(tmp_path):
    conn = _db(
        tmp_path,
        sales=[SaleEvent(sku="S", name="Только продажа", source="ozon", date="2026-06-01", qty=2, revenue=200, commission=10)],
    )
    [item] = analytics.compute_sku_economics(conn)
    assert item.name == "Только продажа"
    assert item.category == "Без категории"
    assert item.avg_unit_cost == 0
    assert item.cogs == 0
    assert item.gross_profit == 190
    assert item.margin_pct == 95
    assert item.turnover_days == 0.0
    assert item.status == "дефицит"
    assert item.abc == "A"


def test_zero_qty_sale_has_no_division_by_zero(tmp_path):
    conn = _db(
        tmp_path,
        sales=[SaleEvent(sku="Z", name="Нулевая продажа", source="ozon", date="2026-06-01", qty=0, revenue=0)],
        stocks=[StockSnapshot(sku="Z", warehouse="W", date="2026-06-02", qty=5, reserved=0)],
    )
    [item] = analytics.compute_sku_economics(conn)
    assert item.units == 0
    assert item.revenue == 0
    assert item.margin_pct == 0
    assert item.profit_per_unit == 0
    assert item.turnover_days is None
    assert item.status == "неликвид"


def test_period_days_zero_is_clamped_to_one(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "period_days", lambda: 0)
    conn = _db(
        tmp_path,
        purchases=[PurchaseEvent(sku="A", name="Товар", date="2026-06-01", qty=10, unit_cost=10)],
        sales=[SaleEvent(sku="A", name="Товар", source="ozon", date="2026-06-01", qty=2, revenue=200)],
        stocks=[StockSnapshot(sku="A", warehouse="W", date="2026-06-02", qty=3, reserved=0)],
    )
    [item] = analytics.compute_sku_economics(conn)
    assert item.turnover_days == 1.5
    assert item.status == "дефицит"


def test_audit_hash_independent_of_input_order():
    a, b = _item("A", 10.0), _item("B", 20.0)
    assert analytics.audit_hash([a, b]) == analytics.audit_hash([b, a])
    assert len(analytics.audit_hash([])) == 16

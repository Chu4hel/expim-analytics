"""Тесты SQLite-хранилища: идемпотентность перезаписи, витрина, meta."""

from __future__ import annotations

from datetime import date

import pytest

from expim import store
from expim.contracts import PurchaseEvent, SaleEvent, SkuEconomics, Source, StockSnapshot


def _economics(sku: str = "A-1", turnover: float | None = 10.0) -> SkuEconomics:
    return SkuEconomics(
        sku=sku,
        name="Худи тест",
        category="Одежда",
        revenue=3000.0,
        revenue_ozon=3000.0,
        revenue_wb=0.0,
        units=10,
        avg_unit_cost=110.0,
        cogs=1100.0,
        fees=430.0,
        gross_profit=1470.0,
        margin_pct=49.0,
        profit_per_unit=147.0,
        stock_qty=20,
        stock_value=2200.0,
        turnover_days=turnover,
        status="норма",
        abc="A",
    )


def _purchase() -> PurchaseEvent:
    return PurchaseEvent(
        sku="A-1", name="Худи тест", category="Одежда", supplier="Поставщик 1",
        date=date(2026, 6, 1), qty=100, unit_cost=100.0,
    )


def _sale() -> SaleEvent:
    return SaleEvent(
        source=Source.ozon, sku="A-1", name="Худи тест", date=date(2026, 6, 5),
        qty=2, revenue=600.0, commission=60.0, logistics=20.0, acquiring=5.0,
    )


def _stock() -> StockSnapshot:
    return StockSnapshot(sku="A-1", warehouse="Основной", date=date(2026, 6, 7), qty=25, reserved=5)


def test_replace_is_idempotent(tmp_path):
    conn = store.connect(tmp_path / "db.sqlite")
    assert store.replace_purchases(conn, [_purchase(), _purchase()]) == 2
    assert store.replace_purchases(conn, [_purchase()]) == 1
    assert len(store.fetch_all(conn, "purchases")) == 1

    assert store.replace_sales(conn, [_sale(), _sale()]) == 2
    assert store.replace_sales(conn, [_sale()]) == 1
    rows = store.fetch_all(conn, "sales")
    assert len(rows) == 1
    assert rows[0]["source"] == "ozon"
    assert rows[0]["revenue"] == 600.0

    assert store.replace_stock(conn, [_stock(), _stock()]) == 2
    assert store.replace_stock(conn, [_stock()]) == 1
    assert len(store.fetch_all(conn, "stock")) == 1


def test_economics_roundtrip_and_null_turnover(tmp_path):
    conn = store.connect(tmp_path / "db.sqlite")
    assert store.replace_economics(conn, [_economics()]) == 1
    assert store.replace_economics(conn, [_economics("A-1", 10.0), _economics("B-2", None)]) == 2
    rows = store.fetch_economics(conn)
    assert len(rows) == 2
    by_sku = {row["sku"]: row for row in rows}
    assert by_sku["A-1"]["gross_profit"] == 1470.0
    assert by_sku["A-1"]["turnover_days"] == 10.0
    assert by_sku["B-2"]["turnover_days"] is None
    assert by_sku["A-1"]["stock_qty"] == 20


def test_fetch_all_rejects_unknown_table(tmp_path):
    conn = store.connect(tmp_path / "db.sqlite")
    with pytest.raises(ValueError):
        store.fetch_all(conn, "users; DROP TABLE sales")


def test_meta_upsert(tmp_path):
    conn = store.connect(tmp_path / "db.sqlite")
    assert store.get_meta(conn) == {}
    store.save_meta(conn, "rejected_rows", "1")
    store.save_meta(conn, "rejected_rows", "2")
    store.save_meta(conn, "loaded_at", "2026-06-30T10:00:00")
    assert store.get_meta(conn) == {"rejected_rows": "2", "loaded_at": "2026-06-30T10:00:00"}


def test_connect_creates_missing_parent_dir(tmp_path):
    db = tmp_path / "nested" / "data" / "expim.db"
    conn = store.connect(db)
    assert db.exists()
    conn.close()

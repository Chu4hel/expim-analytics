"""Хранилище: откат транзакции, пустые таблицы, границы fetch_all, meta."""

import sqlite3

import pytest

from expim import store
from expim.contracts import PurchaseEvent, SaleEvent, SkuEconomics, StockSnapshot


def _purchase(sku="A-1"):
    return PurchaseEvent(sku=sku, name="Товар", date="2026-06-01", qty=2, unit_cost=10)


def _economics(sku="A-1"):
    return SkuEconomics(
        sku=sku, name="Товар", category="Категория", revenue=100.0, revenue_ozon=100.0,
        revenue_wb=0.0, units=2, avg_unit_cost=10.0, cogs=20.0, fees=5.0,
        gross_profit=75.0, margin_pct=75.0, profit_per_unit=37.5, stock_qty=3,
        stock_value=30.0, turnover_days=15.0, status="норма", abc="A",
    )


def test_replace_rolls_back_on_insert_error(tmp_path):
    conn = store.connect(tmp_path / "s.db")
    old = _purchase("OLD")
    store.replace_purchases(conn, [old])
    conn.execute(
        "CREATE TRIGGER fail_bad BEFORE INSERT ON purchases WHEN NEW.sku='BAD' "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        store.replace_purchases(conn, [_purchase("GOOD"), _purchase("BAD")])
    rows = store.fetch_all(conn, "purchases")
    assert [row["sku"] for row in rows] == ["OLD"]


@pytest.mark.parametrize("table", ["purchases", "sales", "stock", "sku_economics"])
def test_replace_empty_clears_table(tmp_path, table):
    conn = store.connect(tmp_path / "s.db")
    if table == "purchases":
        store.replace_purchases(conn, [_purchase()])
        store.replace_purchases(conn, [])
    elif table == "sales":
        store.replace_sales(conn, [SaleEvent(sku="A", name="T", source="wb", date="2026-06-01", qty=1, revenue=10)])
        store.replace_sales(conn, [])
    elif table == "stock":
        store.replace_stock(conn, [StockSnapshot(sku="A", warehouse="W", date="2026-06-01", qty=1, reserved=0)])
        store.replace_stock(conn, [])
    else:
        store.replace_economics(conn, [_economics()])
        store.replace_economics(conn, [])
    assert store.fetch_all(conn, table) == []


def test_fetch_all_supports_each_public_table(tmp_path):
    conn = store.connect(tmp_path / "s.db")
    store.replace_purchases(conn, [_purchase()])
    store.replace_sales(conn, [SaleEvent(sku="A", name="T", source="wb", date="2026-06-01", qty=1, revenue=10)])
    store.replace_stock(conn, [StockSnapshot(sku="A", warehouse="W", date="2026-06-01", qty=1, reserved=0)])
    store.replace_economics(conn, [_economics()])
    assert len(store.fetch_all(conn, "purchases")) == 1
    assert len(store.fetch_all(conn, "sales")) == 1
    assert len(store.fetch_all(conn, "stock")) == 1
    assert len(store.fetch_all(conn, "sku_economics")) == 1


def test_meta_preserves_special_characters_and_newlines(tmp_path):
    conn = store.connect(tmp_path / "s.db")
    value = 'ООО "Ромашка"; путь C:\\tmp\nстрока 2'
    store.save_meta(conn, "note", value)
    assert store.get_meta(conn)["note"] == value
    assert "missing" not in store.get_meta(conn)


def test_data_survives_reconnect(tmp_path):
    db = tmp_path / "persist.db"
    first = store.connect(db)
    store.replace_purchases(first, [_purchase("P")])
    store.replace_economics(first, [_economics("P")])
    store.save_meta(first, "loaded_at", "2026-06-30T10:00:00")
    first.close()
    second = store.connect(db)
    assert [r["sku"] for r in store.fetch_all(second, "purchases")] == ["P"]
    assert [r["sku"] for r in store.fetch_economics(second)] == ["P"]
    assert store.get_meta(second)["loaded_at"] == "2026-06-30T10:00:00"
    second.close()

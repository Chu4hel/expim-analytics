"""Хранилище прототипа: SQLite как единая витрина данных для всех модулей.

Загрузка идемпотентна: каждый запуск `load` заменяет срез данных целиком
внутри одной транзакции. Схема повторяет контракты из contracts.py, поэтому
следующие модули (закупки, склад, финансы) читают те же таблицы.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable

from . import settings
from .contracts import PurchaseEvent, SaleEvent, StockSnapshot

SCHEMA = """
CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    supplier TEXT NOT NULL,
    date TEXT NOT NULL,
    qty INTEGER NOT NULL,
    unit_cost REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    sku TEXT NOT NULL,
    name TEXT NOT NULL,
    date TEXT NOT NULL,
    qty INTEGER NOT NULL,
    revenue REAL NOT NULL,
    commission REAL NOT NULL,
    logistics REAL NOT NULL,
    acquiring REAL NOT NULL,
    storage REAL NOT NULL,
    returns REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS stock (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL,
    warehouse TEXT NOT NULL,
    date TEXT NOT NULL,
    qty INTEGER NOT NULL,
    reserved INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sku_economics (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    revenue REAL NOT NULL,
    revenue_ozon REAL NOT NULL,
    revenue_wb REAL NOT NULL,
    units INTEGER NOT NULL,
    avg_unit_cost REAL NOT NULL,
    cogs REAL NOT NULL,
    fees REAL NOT NULL,
    gross_profit REAL NOT NULL,
    margin_pct REAL NOT NULL,
    profit_per_unit REAL NOT NULL,
    stock_qty INTEGER NOT NULL,
    stock_value REAL NOT NULL,
    turnover_days REAL,
    status TEXT NOT NULL,
    abc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sales_sku ON sales(sku);
CREATE INDEX IF NOT EXISTS idx_purchases_sku ON purchases(sku);
"""


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or settings.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def replace_purchases(conn: sqlite3.Connection, events: Iterable[PurchaseEvent]) -> int:
    rows = [
        (e.sku, e.name, e.category, e.supplier, e.date.isoformat(), e.qty, e.unit_cost)
        for e in events
    ]
    with conn:
        conn.execute("DELETE FROM purchases")
        conn.executemany(
            "INSERT INTO purchases (sku, name, category, supplier, date, qty, unit_cost)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def replace_sales(conn: sqlite3.Connection, events: Iterable[SaleEvent]) -> int:
    rows = [
        (
            e.source.value, e.sku, e.name, e.date.isoformat(), e.qty, e.revenue,
            e.commission, e.logistics, e.acquiring, e.storage, e.returns,
        )
        for e in events
    ]
    with conn:
        conn.execute("DELETE FROM sales")
        conn.executemany(
            "INSERT INTO sales (source, sku, name, date, qty, revenue, commission,"
            " logistics, acquiring, storage, returns) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def replace_stock(conn: sqlite3.Connection, events: Iterable[StockSnapshot]) -> int:
    rows = [(e.sku, e.warehouse, e.date.isoformat(), e.qty, e.reserved) for e in events]
    with conn:
        conn.execute("DELETE FROM stock")
        conn.executemany(
            "INSERT INTO stock (sku, warehouse, date, qty, reserved) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def replace_economics(conn: sqlite3.Connection, items: Iterable) -> int:
    rows = [tuple(item.model_dump().values()) for item in items]
    with conn:
        conn.execute("DELETE FROM sku_economics")
        conn.executemany(
            "INSERT INTO sku_economics (sku, name, category, revenue, revenue_ozon,"
            " revenue_wb, units, avg_unit_cost, cogs, fees, gross_profit, margin_pct,"
            " profit_per_unit, stock_qty, stock_value, turnover_days, status, abc)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def fetch_economics(conn: sqlite3.Connection) -> list[dict]:
    return [dict(row) for row in conn.execute("SELECT * FROM sku_economics")]


def fetch_all(conn: sqlite3.Connection, table: str) -> list[dict]:
    if table not in {"purchases", "sales", "stock", "sku_economics"}:
        raise ValueError(f"неизвестная таблица: {table}")
    return [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]


def save_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    with conn:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_meta(conn: sqlite3.Connection) -> dict[str, str]:
    return {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM meta")}

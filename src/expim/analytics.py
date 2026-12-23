"""Расчёт юнит-экономики по SKU поверх единых таблиц SQLite.

Модуль не знает, откуда пришли данные (Ozon, WB, закупки, склад): он читает
общие таблицы хранилища и возвращает pydantic-контракт `SkuEconomics`.
Именно поэтому следующие модули (закупки, финансы, ИИ-ассистент) смогут
переиспользовать эти же функции без переписывания.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import defaultdict

from . import settings
from .contracts import SkuEconomics, Source


def _latest_stock(conn: sqlite3.Connection) -> dict[str, tuple[int, str]]:
    """Доступный остаток по последнему снимку: sku -> (available, date)."""
    rows = conn.execute("SELECT sku, date, qty, reserved FROM stock").fetchall()
    latest: dict[str, str] = {}
    for row in rows:
        if row["sku"] not in latest or row["date"] > latest[row["sku"]]:
            latest[row["sku"]] = row["date"]
    result: dict[str, tuple[int, str]] = {}
    for row in rows:
        if row["date"] == latest[row["sku"]]:
            prev = result.get(row["sku"], (0, row["date"]))[0]
            result[row["sku"]] = (prev + row["qty"] - row["reserved"], row["date"])
    return result


def _classify(margin_pct: float, turnover_days: float | None) -> str:
    if margin_pct < 0:
        return "убыточный"
    if turnover_days is not None and turnover_days < settings.deficit_turnover_days():
        return "дефицит"
    if turnover_days is None or turnover_days > settings.illiquid_turnover_days():
        return "неликвид"
    if margin_pct < settings.target_margin_pct():
        return "низкая маржа"
    return "норма"


def _attach_abc(items: list[SkuEconomics]) -> None:
    total = sum(i.revenue for i in items)
    a_share, b_share = settings.abc_a_share(), settings.abc_b_share()
    cumulative = 0.0
    ordered = sorted(items, key=lambda i: (-i.revenue, i.sku))
    for index, item in enumerate(ordered):
        if total <= 0 or item.revenue <= 0:
            item.abc = "C"
            continue
        cumulative += item.revenue / total * 100
        # Лидер всегда относится к A: один товар не может быть «прочим» из-за 100% > 95%.
        item.abc = (
            "A" if index == 0 or cumulative <= a_share
            else ("B" if cumulative <= b_share else "C")
        )


def compute_sku_economics(conn: sqlite3.Connection) -> list[SkuEconomics]:
    """Считает юнит-экономику каждого SKU из таблиц sales, purchases, stock.

    Args:
        conn: Соединение с SQLite-хранилищем.

    Returns:
        Список рассчитанных строк витрины по SKU.
    """
    sales = conn.execute("SELECT * FROM sales").fetchall()
    purchases = conn.execute("SELECT * FROM purchases").fetchall()
    period_days = max(settings.period_days(), 1)

    stats: dict[str, dict[str, float]] = defaultdict(
        lambda: {
            "revenue": 0.0,
            "revenue_ozon": 0.0,
            "revenue_wb": 0.0,
            "units": 0,
            "fees": 0.0,
        }
    )
    names: dict[str, tuple[str, str]] = {}
    for row in sales:
        bucket = stats[row["sku"]]
        bucket["revenue"] += row["revenue"]
        bucket["units"] += row["qty"]
        bucket["fees"] += (
            row["commission"] + row["logistics"] + row["acquiring"]
            + row["storage"] + row["returns"]
        )
        if row["source"] == Source.ozon.value:
            bucket["revenue_ozon"] += row["revenue"]
        else:
            bucket["revenue_wb"] += row["revenue"]
        names.setdefault(row["sku"], (row["name"], ""))

    cost_stats: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for row in purchases:
        cost_stats[row["sku"]][0] += row["qty"] * row["unit_cost"]
        cost_stats[row["sku"]][1] += row["qty"]
        if row["sku"] not in names:
            names[row["sku"]] = (row["name"], row["category"])
            stats[row["sku"]]
        if not names[row["sku"]][1]:
            names[row["sku"]] = (names[row["sku"]][0], row["category"])

    stock = _latest_stock(conn)

    items: list[SkuEconomics] = []
    for sku in sorted(set(stats) | set(names)):
        bucket = stats[sku]
        total_cost, total_qty = cost_stats.get(sku, [0.0, 0.0])
        avg_unit_cost = round(total_cost / total_qty, 2) if total_qty else 0.0
        revenue = round(bucket["revenue"], 2)
        cogs = round(bucket["units"] * avg_unit_cost, 2)
        fees = round(bucket["fees"], 2)
        gross_profit = round(revenue - fees - cogs, 2)
        margin_pct = round(gross_profit / revenue * 100, 2) if revenue > 0 else 0.0
        profit_per_unit = round(gross_profit / bucket["units"], 2) if bucket["units"] else 0.0
        stock_qty = stock.get(sku, (0, ""))[0]
        stock_value = round(stock_qty * avg_unit_cost, 2)
        if bucket["units"] > 0:
            turnover_days = round(stock_qty / (bucket["units"] / period_days), 1)
        else:
            turnover_days = None
        name, category = names.get(sku, (sku, "Без категории"))
        items.append(
            SkuEconomics(
                sku=sku,
                name=name,
                category=category or "Без категории",
                revenue=revenue,
                revenue_ozon=round(bucket["revenue_ozon"], 2),
                revenue_wb=round(bucket["revenue_wb"], 2),
                units=int(bucket["units"]),
                avg_unit_cost=avg_unit_cost,
                cogs=cogs,
                fees=fees,
                gross_profit=gross_profit,
                margin_pct=margin_pct,
                profit_per_unit=profit_per_unit,
                stock_qty=int(stock_qty),
                stock_value=stock_value,
                turnover_days=turnover_days,
                status=_classify(margin_pct, turnover_days),
                abc="C",
            )
        )
    _attach_abc(items)
    return items


def audit_hash(items: list[SkuEconomics]) -> str:
    """Отпечаток результата расчёта: позволяет сверять прогоны между собой.

    Args:
        items: Строки витрины юнит-экономики.

    Returns:
        Первые 16 символов SHA-256 от канонического JSON.
    """
    payload = [
        item.model_dump() for item in sorted(items, key=lambda i: i.sku)
    ]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]

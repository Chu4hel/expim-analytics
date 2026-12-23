"""Адаптеры выгрузок Ozon / Wildberries / закупок / остатков в единые контракты.

Реальные выгрузки приходят разными форматами, поэтому вся «грязь» (BOM, `;`,
запятая в десятичных, даты dd.mm.yyyy, разные названия колонок) нормализуется
здесь, а дальше по конвейеру идут только pydantic-сущности из contracts.py.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from .contracts import PurchaseEvent, SaleEvent, Source, StockSnapshot

_DATE_FORMATS = ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%y")


@dataclass
class LoadOutcome:
    """Результат разбора файла: принятые события и число отбракованных строк."""

    events: list[Any]
    rejected: int

    @property
    def total(self) -> int:
        return len(self.events) + self.rejected


class RowRejected(ValueError):
    """Строка не прошла нормализацию или контракт."""


def parse_date(value: str) -> date:
    text = (value or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise RowRejected(f"не распознана дата: {value!r}")


def parse_number(value: str | None, *, default: float | None = None) -> float:
    text = (value or "").strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if not text:
        if default is not None:
            return default
        raise RowRejected("пустое числовое значение")
    try:
        return float(text)
    except ValueError as exc:
        raise RowRejected(f"не число: {value!r}") from exc


def parse_int(value: str | None) -> int:
    number = parse_number(value)
    if abs(number - round(number)) > 1e-6:
        raise RowRejected(f"ожидалось целое: {value!r}")
    return int(round(number))


def _read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    reader = csv.DictReader(text.splitlines(), delimiter=";")
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def _build(
    rows: list[dict[str, str]], mapper: Callable[[dict[str, str]], Any]
) -> LoadOutcome:
    events: list[Any] = []
    rejected = 0
    for row in rows:
        try:
            events.append(mapper(row))
        except (RowRejected, ValidationError):
            rejected += 1
    return LoadOutcome(events=events, rejected=rejected)


def load_purchases(path: Path) -> LoadOutcome:
    def mapper(row: dict[str, str]) -> PurchaseEvent:
        return PurchaseEvent(
            sku=row.get("Артикул", ""),
            name=row.get("Наименование", ""),
            category=row.get("Категория", "") or "Без категории",
            supplier=row.get("Поставщик", "") or "Не указан",
            date=parse_date(row.get("Дата поступления", "")),
            qty=parse_int(row.get("Количество")),
            unit_cost=parse_number(row.get("Цена закупки")),
        )

    return _build(_read_rows(path), mapper)


def _sales_mapper(source: Source) -> Callable[[dict[str, str]], SaleEvent]:
    if source is Source.ozon:
        cols = {
            "name": "Название товара",
            "qty": "Количество",
            "price": "Цена продажи",
            "commission": "Комиссия",
            "logistics": "Логистика",
            "acquiring": "Эквайринг",
            "storage": None,
            "returns": "Возвраты",
        }
    else:
        cols = {
            "name": "Наименование",
            "qty": "Продано",
            "price": "Цена",
            "commission": "Комиссия ВБ",
            "logistics": "Логистика",
            "acquiring": None,
            "storage": "Хранение",
            "returns": "Возвраты",
        }

    def mapper(row: dict[str, str]) -> SaleEvent:
        qty = parse_int(row.get(cols["qty"]))
        price = parse_number(row.get(cols["price"]))
        def optional(column: str | None) -> float:
            return 0.0 if column is None else parse_number(row.get(column), default=0.0)

        return SaleEvent(
            source=source,
            sku=row.get("Артикул", ""),
            name=row.get(cols["name"], ""),
            date=parse_date(row.get("Дата", "")),
            qty=qty,
            revenue=round(qty * price, 2),
            commission=optional(cols["commission"]),
            logistics=optional(cols["logistics"]),
            acquiring=optional(cols["acquiring"]),
            storage=optional(cols["storage"]),
            returns=optional(cols["returns"]),
        )

    return mapper


def load_sales(source: Source, path: Path) -> LoadOutcome:
    return _build(_read_rows(path), _sales_mapper(source))


def load_stock(path: Path) -> LoadOutcome:
    def mapper(row: dict[str, str]) -> StockSnapshot:
        return StockSnapshot(
            sku=row.get("Артикул", ""),
            warehouse=row.get("Склад", "") or "Основной склад",
            date=parse_date(row.get("Дата", "")),
            qty=parse_int(row.get("Остаток")),
            reserved=parse_int(row.get("Резерв")) if row.get("Резерв") else 0,
        )

    return _build(_read_rows(path), mapper)

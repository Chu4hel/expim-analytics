"""Адаптеры выгрузок Ozon / Wildberries / закупок / остатков в единые контракты.

Реальные выгрузки приходят разными форматами, поэтому вся «грязь» (BOM, `;`,
запятая в десятичных, даты dd.mm.yyyy, разные названия колонок) нормализуется
здесь, а дальше по конвейеру идут только pydantic-сущности из contracts.py.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from .contracts import PurchaseEvent, SaleEvent, Source, StockSnapshot

_DATE_FORMATS = (
    "%d.%m.%Y",
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d.%m.%y",
    "%d.%m.%Y %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
)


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
    """Разбирает дату из распространённых форматов выгрузок.

    Args:
        value: Строка с датой.

    Returns:
        Распознанная дата.

    Raises:
        RowRejected: Если дата не распознана.
    """
    text = (value or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise RowRejected(f"не распознана дата: {value!r}")


def parse_number(value: str | None, *, default: float | None = None) -> float:
    """Преобразует число из выгрузки с запятой, пробелами и валютой.

    Args:
        value: Исходное строковое значение.
        default: Значение, если ячейка пустая.

    Returns:
        Конечное число.

    Raises:
        RowRejected: Если значение пустое или не является корректным числом.
    """
    text = (
        (value or "")
        .strip()
        .replace("\u00a0", "")
        .replace("\u2009", "")
        .replace("\u202f", "")
        .replace(" ", "")
        .replace("₽", "")
        .replace("руб.", "")
        .replace(",", ".")
    )
    if not text:
        if default is not None:
            return default
        raise RowRejected("пустое числовое значение")
    try:
        number = float(text)
    except ValueError as exc:
        raise RowRejected(f"не число: {value!r}") from exc
    if not math.isfinite(number):
        raise RowRejected(f"недопустимое число: {value!r}")
    return number


def parse_int(value: str | None) -> int:
    """Преобразует целочисленное значение из выгрузки.

    Args:
        value: Исходное строковое значение.

    Returns:
        Целое число.

    Raises:
        RowRejected: Если значение не является целым числом.
    """
    number = parse_number(value)
    if not number.is_integer():
        raise RowRejected(f"ожидалось целое: {value!r}")
    return int(round(number))


def _read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        from .xlsx import read_xlsx_table

        return read_xlsx_table(path)
    if path.suffix.lower() == ".xls":
        from .xlsx import read_xls_table

        return read_xls_table(path)
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    header = lines[0] if lines else ""
    delimiter = _detect_delimiter(header)
    reader = csv.DictReader(lines, delimiter=delimiter)
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def _detect_delimiter(header: str) -> str:
    """Определяет разделитель CSV по строке заголовка (Ozon выгружает и `;`, и `,`)."""
    counts = {delimiter: header.count(delimiter) for delimiter in (";", ",", "\t")}
    delimiter = max(counts, key=counts.get)
    return delimiter if counts[delimiter] else ";"


def _normalise_column(value: str) -> str:
    return " ".join((value or "").strip().lower().replace("ё", "е").split())


def _pick(row: dict[str, str], *names: str, default: str = "") -> str:
    """Ищет колонку по точному названию, затем по вхождению подстроки."""
    normalized = {_normalise_column(key): value for key, value in row.items() if key}
    for name in names:
        value = normalized.get(_normalise_column(name))
        if value is not None and value.strip():
            return value
    for name in names:
        needle = _normalise_column(name)
        for key, value in normalized.items():
            if needle in key and value.strip():
                return value
    return default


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
    """Загружает поступления товаров из CSV/XLSX/XLS.

    Args:
        path: Путь к файлу выгрузки закупок.

    Returns:
        Принятые события закупок и число отбракованных строк.
    """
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
    """Загружает упрощённую выгрузку продаж канала Ozon или WB.

    Args:
        source: Канал продаж (`ozon` или `wb`).
        path: Путь к файлу выгрузки.

    Returns:
        Принятые события продаж и число отбракованных строк.
    """
    # Приводим строковое значение ("ozon"/"wb") к Source, иначе сравнение `is`
    # в _sales_mapper молча выбирает чужой маппер и отбрасывает все строки.
    return _build(_read_rows(path), _sales_mapper(Source(source)))


def _accrual_kind(group: str, type_name: str) -> str | None:
    """Относит строку отчёта Ozon «Начисления» к статье юнит-экономики."""
    g = _normalise_column(group)
    t = _normalise_column(type_name)
    if "продаж" in g:
        return "revenue"
    if "вознагражден" in g or "вознагражден" in t or "комисси" in t:
        return "commission"
    if "доставк" in g or "логистик" in t or "доставк" in t:
        return "logistics"
    if "хранен" in g or "хранен" in t or "размещен" in t:
        return "storage"
    if "эквайринг" in t or "эквайринг" in g:
        return "acquiring"
    if "возврат" in g or "возврат" in t or "невыкуп" in t or "отмен" in t:
        return "returns"
    return None


def load_ozon_accruals(path: Path) -> LoadOutcome:
    """Читает длинный отчёт Ozon «Начисления» и агрегирует строки заказа в SaleEvent.

    Поддерживает актуальные названия колонок отчёта, десятичную запятую,
    разделители `;`, `,`, табуляцию и кодировки utf-8/utf-8-sig/cp1251.
    Строки без артикула (реклама, страхование и т. п.) в юнит-экономику не
    раскладываются и не считаются отбракованными.

    Args:
        path: Путь к файлу отчёта «Начисления».

    Returns:
        Принятые события продаж и число отбракованных строк.
    """
    rows = _read_rows(path)
    buckets: dict[tuple[str, date, str], dict[str, Any]] = {}
    rejected = 0
    for row in rows:
        sku = _pick(row, "Артикул", "SKU").strip()
        if not sku:
            continue
        group = _pick(row, "Группа услуг", "Группа начисления")
        type_name = _pick(row, "Тип начисления", "Тип услуги")
        try:
            amount = parse_number(_pick(row, "Сумма итого", "Сумма, руб.", "Сумма"))
            event_date = parse_date(
                _pick(
                    row,
                    "Дата начисления",
                    "Дата принятия заказа в обработку или оказания услуги",
                    "Дата",
                )
            )
            raw_qty = _pick(row, "Количество", "Кол-во")
            qty = max(0, parse_int(raw_qty)) if raw_qty else 0
        except RowRejected:
            rejected += 1
            continue
        kind = _accrual_kind(group, type_name)
        if kind is None:
            continue

        order_id = _pick(
            row, "ID начисления", "Идентификатор начисления", "Номер отправления"
        ) or f"{event_date.isoformat()}|{sku}"
        key = (order_id, event_date, sku)
        bucket = buckets.get(key)
        if bucket is None:
            name = _pick(row, "Название товара", "Наименование", default=sku) or sku
            bucket = {
                "sku": sku,
                "name": name,
                "date": event_date,
                "sale_revenue": 0.0,
                "return_revenue": 0.0,
                "qty_sale": 0,
                "qty_return": 0,
                "fees_raw": {
                    "commission": 0.0,
                    "logistics": 0.0,
                    "acquiring": 0.0,
                    "storage": 0.0,
                    "returns": 0.0,
                },
            }
            buckets[key] = bucket
        elif not bucket["name"]:
            bucket["name"] = _pick(row, "Название товара", "Наименование", default=sku) or sku

        if kind == "revenue":
            if amount < 0 or "возврат" in _normalise_column(type_name):
                bucket["return_revenue"] += abs(amount)
                bucket["qty_return"] = max(bucket["qty_return"], qty)
            else:
                bucket["sale_revenue"] += amount
                bucket["qty_sale"] = max(bucket["qty_sale"], qty)
        else:
            bucket["fees_raw"][kind] += amount

    events: list[SaleEvent] = []
    for (order_id, event_date, sku), bucket in sorted(
        buckets.items(), key=lambda item: (item[0][1], item[0][2], item[0][0])
    ):
        fees_raw = bucket["fees_raw"]
        commission = round(max(0.0, -fees_raw["commission"]), 2)
        logistics = round(max(0.0, -fees_raw["logistics"]), 2)
        acquiring = round(max(0.0, -fees_raw["acquiring"]), 2)
        storage = round(max(0.0, -fees_raw["storage"]), 2)
        returns = round(bucket["return_revenue"] + max(0.0, -fees_raw["returns"]), 2)
        revenue = round(bucket["sale_revenue"], 2)
        qty = max(0, bucket["qty_sale"] - bucket["qty_return"])
        if revenue == 0 and qty == 0 and not any(
            (commission, logistics, acquiring, storage, returns)
        ):
            continue
        try:
            events.append(
                SaleEvent(
                    source=Source.ozon,
                    sku=sku,
                    name=bucket["name"],
                    date=event_date,
                    qty=qty,
                    revenue=revenue,
                    commission=commission,
                    logistics=logistics,
                    acquiring=acquiring,
                    storage=storage,
                    returns=returns,
                )
            )
        except ValidationError:
            rejected += 1
    return LoadOutcome(events=events, rejected=rejected)


def load_stock(path: Path) -> LoadOutcome:
    """Загружает снимки остатков товаров из CSV/XLSX/XLS.

    Args:
        path: Путь к файлу выгрузки остатков.

    Returns:
        Принятые снимки остатков и число отбракованных строк.
    """
    def mapper(row: dict[str, str]) -> StockSnapshot:
        return StockSnapshot(
            sku=row.get("Артикул", ""),
            warehouse=row.get("Склад", "") or "Основной склад",
            date=parse_date(row.get("Дата", "")),
            qty=parse_int(row.get("Остаток")),
            reserved=parse_int(row.get("Резерв")) if row.get("Резерв") else 0,
        )

    return _build(_read_rows(path), mapper)

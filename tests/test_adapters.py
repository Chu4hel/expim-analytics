"""Тесты адаптеров выгрузок: разбор чисел/дат, отбраковка битых строк."""

from __future__ import annotations

from datetime import date

import pytest

from expim import adapters
from expim.contracts import Source


def test_parse_date_accepts_supported_formats():
    assert adapters.parse_date("05.06.2026") == date(2026, 6, 5)
    assert adapters.parse_date("2026-06-05") == date(2026, 6, 5)
    assert adapters.parse_date("05/06/2026") == date(2026, 6, 5)
    assert adapters.parse_date(" 05.06.26 ") == date(2026, 6, 5)


def test_parse_date_rejects_garbage():
    with pytest.raises(adapters.RowRejected):
        adapters.parse_date("не дата")


def test_parse_number_handles_spaces_comma_and_nbsp():
    assert adapters.parse_number("1 234,50") == 1234.5
    assert adapters.parse_number("1\u00a0234,50") == 1234.5
    assert adapters.parse_number(" 300 ") == 300.0
    assert adapters.parse_number("", default=0.0) == 0.0
    assert adapters.parse_number(None, default=0.0) == 0.0
    with pytest.raises(adapters.RowRejected):
        adapters.parse_number("abc")


def test_parse_int_rejects_fraction():
    assert adapters.parse_int("10") == 10
    with pytest.raises(adapters.RowRejected):
        adapters.parse_int("1.5")


def test_load_purchases_maps_fields_and_counts(sample_raw):
    outcome = adapters.load_purchases(sample_raw / "raw" / "purchases.csv")
    assert outcome.rejected == 0
    assert outcome.total == 4
    first = outcome.events[0]
    assert first.sku == "A-1"
    assert first.qty == 100
    assert first.unit_cost == 100.0
    assert first.date == date(2026, 6, 1)


def test_load_sales_ozon_skips_broken_row(sample_raw):
    outcome = adapters.load_sales(Source.ozon, sample_raw / "raw" / "ozon_sales.csv")
    assert outcome.rejected == 1
    assert len(outcome.events) == 2
    assert outcome.total == 3  # 2 принятые + 1 отбракованная
    assert all(event.source is Source.ozon for event in outcome.events)
    a1 = outcome.events[0]
    assert a1.revenue == 3000.0
    assert a1.fees == 430.0


def test_load_sales_wb_maps_storage_and_no_acquiring(sample_raw):
    outcome = adapters.load_sales(Source.wb, sample_raw / "raw" / "wb_sales.csv")
    assert outcome.rejected == 0
    assert outcome.total == 1
    event = outcome.events[0]
    assert event.source is Source.wb
    assert event.qty == 2
    assert event.revenue == 200.0
    assert event.acquiring == 0.0
    assert event.storage == 0.0
    assert event.fees == 70.0


def test_load_stock_rejects_negative_qty(sample_raw):
    outcome = adapters.load_stock(sample_raw / "raw" / "stock.csv")
    assert outcome.rejected == 1
    assert len(outcome.events) == 4
    assert outcome.total == 5  # 4 снимка + 1 отбракованная строка
    assert all(snapshot.qty >= 0 for snapshot in outcome.events)


def test_load_stock_rejects_reserved_over_qty(tmp_path):
    path = tmp_path / "stock.csv"
    path.write_text(
        "Дата;Артикул;Склад;Остаток;Резерв\n"
        "07.06.2026;A-1;Основной;5;7\n"
        "07.06.2026;A-1;Основной;5;5\n",
        encoding="utf-8",
    )
    outcome = adapters.load_stock(path)
    assert outcome.rejected == 1
    assert len(outcome.events) == 1
    assert outcome.total == 2
    assert outcome.events[0].available == 0


def test_missing_file_is_empty_not_error(tmp_path):
    outcome = adapters.load_sales(Source.ozon, tmp_path / "нет.csv")
    assert outcome.events == []
    assert outcome.rejected == 0
    assert outcome.total == 0


def test_reads_cp1251_and_semicolon(tmp_path):
    path = tmp_path / "purchases.csv"
    text = (
        "Дата поступления;Артикул;Наименование;Категория;Поставщик;Количество;Цена закупки\n"
        "01.06.2026;Я-1;Плед шерстяной;Дом;Иванов;5;1 200,50\n"
    )
    path.write_bytes(text.encode("cp1251"))
    outcome = adapters.load_purchases(path)
    assert outcome.rejected == 0
    assert outcome.events[0].sku == "Я-1"
    assert outcome.events[0].unit_cost == 1200.5

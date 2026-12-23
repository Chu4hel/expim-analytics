"""Адаптеры: грязные и математически некорректные входные данные."""

from datetime import date

import pytest

from expim import adapters


@pytest.mark.parametrize("text", ["nan", "NaN", "inf", "-inf", "Infinity"])
def test_parse_number_rejects_non_finite(text):
    with pytest.raises(adapters.RowRejected):
        adapters.parse_number(text)


@pytest.mark.parametrize("text", ["nan", "inf", "-inf"])
def test_parse_int_rejects_non_finite(text):
    with pytest.raises(adapters.RowRejected):
        adapters.parse_int(text)


def test_parse_number_edge_cases():
    assert adapters.parse_number("1e2") == 100.0
    assert adapters.parse_number("12 34") == 1234.0
    assert adapters.parse_number("", default=5) == 5
    assert str(adapters.parse_number("-0,0")) == "-0.0"
    with pytest.raises(adapters.RowRejected):
        adapters.parse_number("")
    with pytest.raises(adapters.RowRejected):
        adapters.parse_number("1,2,3")


def test_bom_crlf_and_padded_headers_are_normalized(tmp_path):
    raw = tmp_path / "p.csv"
    raw.write_bytes(
        (
            "\ufeff Дата поступления ; Артикул ; Наименование ; Категория ; Поставщик ; Количество ; Цена закупки \r\n"
            " 01.06.2026 ; A-1 ; Товар ; ; ; 2 ; 1 234,50 \r\n"
        ).encode("utf-8")
    )
    outcome = adapters.load_purchases(raw)
    assert outcome.rejected == 0
    assert outcome.total == 1
    event = outcome.events[0]
    assert event.sku == "A-1"
    assert event.date == date(2026, 6, 1)
    assert event.category == "Без категории"
    assert event.supplier == "Не указан"
    assert event.qty == 2
    assert event.unit_cost == 1234.5


@pytest.mark.parametrize("content", ["", "Дата поступления;Артикул;Наименование;Категория;Поставщик;Количество;Цена закупки\n"])
def test_empty_or_header_only_file_is_empty_not_error(tmp_path, content):
    raw = tmp_path / "empty.csv"
    raw.write_text(content, encoding="utf-8")
    outcome = adapters.load_purchases(raw)
    assert outcome.events == []
    assert outcome.rejected == 0
    assert outcome.total == 0


def test_valid_row_survives_rejected_rows_with_missing_columns(tmp_path):
    raw = tmp_path / "mixed.csv"
    raw.write_text(
        "Дата поступления;Артикул;Наименование;Количество;Цена закупки\n"
        "01.06.2026;A-1;Товар;1;10\n"
        "01.06.2026;B;Товар;0;10\n"
        "01.06.2026;C;Товар;1;-1\n"
        "01.06.2026;;Товар;1;10\n"
        "01.06.2099;D;Товар;1;10\n"
        "bad;E;Товар;1;10\n"
        "01.06.2026;F;Товар;1;nan\n"
        "01.06.2026;G;Товар;1,5;10\n",
        encoding="utf-8",
    )
    outcome = adapters.load_purchases(raw)
    # Будущая дата контрактом не запрещена, поэтому D проходит; остальные 6 строк битые.
    assert [e.sku for e in outcome.events] == ["A-1", "D"]
    assert outcome.rejected == 6


@pytest.mark.parametrize(
    "bad_line",
    [
        "05.06.2026;A;T;1;inf;0;0;0;0",
        "05.06.2026;A;T;1;nan;0;0;0;0",
        "05.06.2026;A;T;1;300;nan;0;0;0",
        "05.06.2026;A;T;1;300;0;0;0;-1",
    ],
)
def test_bad_sale_values_rejected_not_crash(tmp_path, bad_line):
    raw = tmp_path / "ozon.csv"
    raw.write_text(
        "Дата;Артикул;Название товара;Количество;Цена продажи;Комиссия;Логистика;Эквайринг;Возвраты\n" + bad_line + "\n",
        encoding="utf-8",
    )
    outcome = adapters.load_sales("ozon", raw)
    assert outcome.events == []
    assert outcome.rejected == 1


def test_ozon_missing_optional_fee_columns_default_to_zero(tmp_path):
    raw = tmp_path / "ozon.csv"
    raw.write_text(
        "Дата;Артикул;Название товара;Количество;Цена продажи\n05.06.2026;A;T;2;100\n",
        encoding="utf-8",
    )
    outcome = adapters.load_sales("ozon", raw)
    assert outcome.rejected == 0
    sale = outcome.events[0]
    assert sale.revenue == 200
    assert sale.commission == 0
    assert sale.storage == 0


def test_stock_defaults_blank_warehouse_and_reserve(tmp_path):
    raw = tmp_path / "stock.csv"
    raw.write_text(
        "Дата;Артикул;Склад;Остаток;Резерв\n07.06.2026;A;;0;\n",
        encoding="utf-8",
    )
    outcome = adapters.load_stock(raw)
    assert outcome.rejected == 0
    stock = outcome.events[0]
    assert stock.warehouse == "Основной склад"
    assert stock.qty == 0
    assert stock.reserved == 0
    assert stock.available == 0


@pytest.mark.parametrize("line", ["07.06.2026;A;S;5;-1", "07.06.2026;A;S;5;6", "07.06.2026;A;S;1.5;0"])
def test_invalid_stock_rejected(tmp_path, line):
    raw = tmp_path / "stock.csv"
    raw.write_text("Дата;Артикул;Склад;Остаток;Резерв\n" + line + "\n", encoding="utf-8")
    outcome = adapters.load_stock(raw)
    assert outcome.events == []
    assert outcome.rejected == 1


def test_missing_file_returns_empty_outcome(tmp_path):
    for loader in (adapters.load_purchases, adapters.load_stock):
        outcome = loader(tmp_path / "nope.csv")
        assert outcome.events == []
        assert outcome.rejected == 0


def test_ozon_accruals_current_report_is_aggregated_per_order(tmp_path):
    import csv

    raw = tmp_path / "ozon_accruals.csv"
    header = [
        "ID начисления",
        "Дата начисления",
        "Группа услуг",
        "Тип начисления",
        "Артикул",
        "SKU",
        "Название товара",
        "Количество",
        "Цена продавца",
        "Дата принятия заказа в обработку или оказания услуги",
        "Платформа продажи",
        "Схема работы",
        "Вознаграждение Ozon, %",
        "Сумма итого, руб.",
    ]

    def row(order, date, group, kind, sku, name, qty, amount, price="0,00"):
        return [
            order, date, group, kind, sku, "900000001", name, str(qty), price,
            date, "Ozon", "FBO", "0", amount,
        ]

    rows = [
        row("900001", "30.11.2026", "Продажи", "Выручка", "A-1", "Худи", 2, "346,67", "350,00"),
        row("900001", "30.11.2026", "Продажи", "Баллы за скидки", "A-1", "Худи", 2, "349,86", "350,00"),
        row("900001", "30.11.2026", "Продажи", "Программы партнёров", "A-1", "Худи", 2, "3,47", "350,00"),
        row("900001", "30.11.2026", "Вознаграждение Ozon", "Вознаграждение за продажу", "A-1", "Худи", 0, "-336,00"),
        row("900001", "30.11.2026", "Услуги доставки", "Логистика", "A-1", "Худи", 0, "-80,00"),
        row("900001", "30.11.2026", "Услуги партнёров", "Эквайринг", "A-1", "Худи", 0, "-6,59"),
        row("900001", "30.11.2026", "Услуги размещения", "Услуга размещения товаров на складе", "A-1", "Худи", 0, "-20,00"),
        row("900002", "15.12.2026", "Продажи", "Сумма реализации", "A-2", "Куртка", 1, "500,00", "500,00"),
        row("900002", "15.12.2026", "Продажи", "Возврат суммы реализации", "A-2", "Куртка", 1, "-500,00", "500,00"),
        row("900002", "15.12.2026", "Вознаграждение Ozon", "Вознаграждение за продажу", "A-2", "Куртка", 0, "-240,00"),
        row("900002", "15.12.2026", "Вознаграждение Ozon", "Возврат вознаграждения", "A-2", "Куртка", 0, "240,00"),
        row("900002", "15.12.2026", "Услуги доставки", "Логистика", "A-2", "Куртка", 0, "-60,00"),
        row("900002", "15.12.2026", "Услуги партнёров", "Обработка возвратов, отмен и невыкупов", "A-2", "Куртка", 0, "-50,00"),
        row("900003", "15.12.2026", "Продвижение и реклама", "Продвижение с оплатой за заказ", "", "", 0, "-100,00"),
        row("900004", "15.12.2026", "Продажи", "Сумма реализации", "BROKEN", "Битый", 1, "не число"),
    ]
    with raw.open("w", encoding="cp1251", newline="") as handle:
        writer = csv.writer(handle, delimiter=",")
        writer.writerow(header)
        writer.writerows(rows)

    outcome = adapters.load_ozon_accruals(raw)

    assert outcome.rejected == 1
    assert len(outcome.events) == 2
    first, second = outcome.events
    assert first.sku == "A-1"
    assert str(first.date) == "2026-11-30"
    assert first.qty == 2
    assert first.revenue == 700.0
    assert first.commission == 336.0
    assert first.logistics == 80.0
    assert first.acquiring == 6.59
    assert first.storage == 20.0
    assert first.returns == 0.0

    assert second.sku == "A-2"
    assert str(second.date) == "2026-12-15"
    assert second.qty == 0
    assert second.revenue == 500.0
    assert second.commission == 0.0
    assert second.logistics == 60.0
    assert second.returns == 550.0

"""Чтение .xlsx: отчёт Ozon «Начисления», общие строки, даты Excel, конвейер."""

from __future__ import annotations

from datetime import date

import pytest

from expim import adapters, pipeline, store

ACCRUAL_HEADER = [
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


def _accrual_row(
    order_id: str,
    event_date: date,
    group: str,
    kind: str,
    sku: str,
    name: str,
    qty: int,
    amount: object,
    rate: object = 0,
) -> list[object]:
    return [
        order_id,
        event_date,
        group,
        kind,
        sku,
        900000001,
        name,
        qty,
        125,
        event_date,
        "Ozon",
        "FBO",
        rate,
        amount,
    ]


def test_xlsx_ozon_accruals_reads_dates_header_and_broken_row(make_xlsx, tmp_path):
    path = make_xlsx(
        tmp_path / "ozon_accruals.xlsx",
        [
            ["Отчёт по начислениям Ozon", None, None],
            ACCRUAL_HEADER,
            _accrual_row("910001", date(2026, 12, 15), "Продажи", "Сумма реализации", "XLSX-1", "Товар из Excel", 2, 250),
            _accrual_row("910001", date(2026, 12, 15), "Вознаграждение Ozon", "Вознаграждение за продажу", "XLSX-1", "Товар из Excel", 0, -30, 0.12),
            _accrual_row("910002", date(2026, 12, 16), "Продажи", "Сумма реализации", "XLSX-2", "Битая строка", 1, "не число"),
        ],
    )

    outcome = adapters.load_ozon_accruals(path)

    assert outcome.rejected == 1
    assert len(outcome.events) == 1
    event = outcome.events[0]
    assert event.sku == "XLSX-1"
    assert str(event.date) == "2026-12-15"
    assert event.qty == 2
    assert event.revenue == 250.0
    assert event.commission == 30.0


def test_xlsx_generic_loaders_support_other_uploads(make_xlsx, tmp_path):
    purchases = make_xlsx(
        tmp_path / "purchases.xlsx",
        [
            ["Дата поступления", "Артикул", "Наименование", "Категория", "Поставщик", "Количество", "Цена закупки"],
            [date(2026, 12, 1), "P-1", "Товар", "Категория", "Поставщик", 5, 100.5],
        ],
    )
    stock = make_xlsx(
        tmp_path / "stock.xlsx",
        [
            ["Дата", "Артикул", "Склад", "Остаток", "Резерв"],
            [date(2026, 12, 2), "P-1", "Основной", 7, 2],
        ],
    )

    purchase_outcome = adapters.load_purchases(purchases)
    stock_outcome = adapters.load_stock(stock)

    assert purchase_outcome.rejected == 0
    assert purchase_outcome.events[0].qty == 5
    assert purchase_outcome.events[0].unit_cost == 100.5
    assert stock_outcome.rejected == 0
    assert stock_outcome.events[0].available == 5


def test_load_data_prefers_ozon_accruals_xlsx(sample_raw, make_xlsx, capsys):
    raw = sample_raw / "raw"
    make_xlsx(
        raw / "ozon_accruals.xlsx",
        [
            ACCRUAL_HEADER,
            _accrual_row("920001", date(2026, 6, 5), "Продажи", "Сумма реализации", "XLSX-ACC", "Товар из Excel", 2, 250),
            _accrual_row("920001", date(2026, 6, 5), "Вознаграждение Ozon", "Вознаграждение за продажу", "XLSX-ACC", "Товар из Excel", 0, -30, 0.12),
        ],
    )

    assert pipeline.load_data() == 0
    capsys.readouterr()

    conn = store.connect()
    try:
        rows = conn.execute(
            "SELECT sku, revenue, qty, commission FROM sales WHERE source = 'ozon'"
        ).fetchall()
    finally:
        conn.close()
    assert [(row["sku"], row["revenue"], row["qty"], row["commission"]) for row in rows] == [
        ("XLSX-ACC", 250.0, 2, 30.0)
    ]


def test_xlsx_ozon_accruals_skips_metadata_block(make_xlsx, tmp_path):
    path = make_xlsx(
        tmp_path / "ozon_accruals.xlsx",
        [
            ["Продавец: ООО Ромашка", "Дата формирования: 20.12.2026", "Сумма по отчету: 250,00"],
            [],
            ACCRUAL_HEADER,
            _accrual_row("930001", date(2026, 12, 20), "Продажи", "Сумма реализации", "META-1", "Товар с шапкой", 2, 250),
            _accrual_row("930001", date(2026, 12, 20), "Вознаграждение Ozon", "Вознаграждение за продажу", "META-1", "Товар с шапкой", 0, -30, 0.12),
        ],
    )

    outcome = adapters.load_ozon_accruals(path)

    assert outcome.rejected == 0
    assert len(outcome.events) == 1
    event = outcome.events[0]
    assert event.sku == "META-1"
    assert event.qty == 2
    assert event.revenue == 250.0
    assert event.commission == 30.0


def test_xlsx_metadata_only_raises_instead_of_empty_table(make_xlsx, tmp_path):
    path = make_xlsx(
        tmp_path / "bad.xlsx",
        [
            ["Продавец: ООО Ромашка", "Дата формирования: 20.12.2026", "Сумма по отчету: 250,00"],
            [],
        ],
    )

    with pytest.raises(ValueError, match="не найдена строка заголовков"):
        adapters.load_ozon_accruals(path)


def test_load_data_aborts_on_empty_ozon_accruals_xlsx(computed, make_xlsx):
    raw = computed / "raw"
    conn = store.connect()
    try:
        before = conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
    finally:
        conn.close()
    assert before > 0

    make_xlsx(raw / "ozon_accruals.xlsx", [ACCRUAL_HEADER])

    with pytest.raises(ValueError, match="не содержит распознанных продаж"):
        pipeline.load_data()

    conn = store.connect()
    try:
        after = conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        ozon_rows = conn.execute(
            "SELECT COUNT(*) FROM sales WHERE source = 'ozon'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert after == before
    assert ozon_rows > 0


def test_load_data_selects_xlsx_over_csv_for_purchases_wb_and_stock(
    sample_raw, make_xlsx, capsys
):
    raw = sample_raw / "raw"
    make_xlsx(
        raw / "purchases.xlsx",
        [
            ["Дата поступления", "Артикул", "Наименование", "Категория", "Поставщик", "Количество", "Цена закупки"],
            [date(2026, 6, 1), "PUR-XLSX", "Товар XLSX", "Категория", "Поставщик", 11, 55.5],
        ],
    )
    make_xlsx(
        raw / "wb_sales.xlsx",
        [
            ["Дата", "Артикул", "Наименование", "Продано", "Цена", "Комиссия ВБ", "Логистика", "Хранение", "Возвраты"],
            [date(2026, 6, 6), "WB-XLSX", "Товар WB", 3, 200, 30, 10, 2, 1],
        ],
    )
    make_xlsx(
        raw / "stock.xlsx",
        [
            ["Дата", "Артикул", "Склад", "Остаток", "Резерв"],
            [date(2026, 6, 7), "PUR-XLSX", "Основной", 7, 2],
        ],
    )

    assert pipeline.load_data() == 0
    capsys.readouterr()

    conn = store.connect()
    try:
        purchases = store.fetch_all(conn, "purchases")
        sales = conn.execute(
            "SELECT sku, revenue, qty FROM sales WHERE source = 'wb'"
        ).fetchall()
        stock = store.fetch_all(conn, "stock")
    finally:
        conn.close()

    assert [(p["sku"], p["qty"], p["unit_cost"]) for p in purchases] == [
        ("PUR-XLSX", 11, 55.5)
    ]
    assert [(r["sku"], r["revenue"], r["qty"]) for r in sales] == [
        ("WB-XLSX", 600.0, 3)
    ]
    assert [(s["sku"], s["qty"], s["reserved"]) for s in stock] == [
        ("PUR-XLSX", 7, 2)
    ]

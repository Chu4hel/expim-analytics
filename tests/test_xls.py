"""Чтение старого бинарного `.xls`: отчёт Ozon «Начисления» и конвейер."""

from __future__ import annotations

from datetime import date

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


def test_xls_ozon_accruals_reads_dates_header_and_broken_row(make_xls, tmp_path):
    path = make_xls(
        tmp_path / "ozon_accruals.xls",
        [
            ["Отчёт по начислениям Ozon", None, None],
            ACCRUAL_HEADER,
            _accrual_row("930001", date(2026, 12, 15), "Продажи", "Сумма реализации", "XLS-1", "Товар из XLS", 2, 250),
            _accrual_row("930001", date(2026, 12, 15), "Вознаграждение Ozon", "Вознаграждение за продажу", "XLS-1", "Товар из XLS", 0, -30, 0.12),
            _accrual_row("930002", date(2026, 12, 16), "Продажи", "Сумма реализации", "XLS-2", "Битая строка", 1, "не число"),
        ],
    )

    outcome = adapters.load_ozon_accruals(path)

    assert outcome.rejected == 1
    assert len(outcome.events) == 1
    event = outcome.events[0]
    assert event.sku == "XLS-1"
    assert str(event.date) == "2026-12-15"
    assert event.qty == 2
    assert event.revenue == 250.0
    assert event.commission == 30.0


def test_xls_generic_loaders_support_other_uploads(make_xls, tmp_path):
    purchases = make_xls(
        tmp_path / "purchases.xls",
        [
            ["Дата поступления", "Артикул", "Наименование", "Категория", "Поставщик", "Количество", "Цена закупки"],
            [date(2026, 12, 1), "P-1", "Товар", "Категория", "Поставщик", 5, 100.5],
        ],
    )
    stock = make_xls(
        tmp_path / "stock.xls",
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


def test_load_data_prefers_ozon_accruals_xls(sample_raw, make_xls, capsys):
    raw = sample_raw / "raw"
    make_xls(
        raw / "ozon_accruals.xls",
        [
            ACCRUAL_HEADER,
            _accrual_row("940001", date(2026, 6, 5), "Продажи", "Сумма реализации", "XLS-ACC", "Товар из XLS", 2, 250),
            _accrual_row("940001", date(2026, 6, 5), "Вознаграждение Ozon", "Вознаграждение за продажу", "XLS-ACC", "Товар из XLS", 0, -30, 0.12),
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
        ("XLS-ACC", 250.0, 2, 30.0)
    ]


def test_load_data_selects_xls_over_csv_for_purchases_wb_and_stock(
    sample_raw, make_xls, capsys
):
    raw = sample_raw / "raw"
    make_xls(
        raw / "purchases.xls",
        [
            ["Дата поступления", "Артикул", "Наименование", "Категория", "Поставщик", "Количество", "Цена закупки"],
            [date(2026, 6, 1), "PUR-XLS", "Товар XLS", "Категория", "Поставщик", 5, 10.5],
        ],
    )
    make_xls(
        raw / "wb_sales.xls",
        [
            ["Дата", "Артикул", "Наименование", "Продано", "Цена", "Комиссия ВБ", "Логистика", "Хранение", "Возвраты"],
            [date(2026, 6, 6), "WB-XLS", "Товар WB", 2, 100, 20, 5, 1, 0],
        ],
    )
    make_xls(
        raw / "stock.xls",
        [
            ["Дата", "Артикул", "Склад", "Остаток", "Резерв"],
            [date(2026, 6, 7), "PUR-XLS", "Основной", 3, 1],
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
        ("PUR-XLS", 5, 10.5)
    ]
    assert [(r["sku"], r["revenue"], r["qty"]) for r in sales] == [
        ("WB-XLS", 200.0, 2)
    ]
    assert [(s["sku"], s["qty"], s["reserved"]) for s in stock] == [
        ("PUR-XLS", 3, 1)
    ]

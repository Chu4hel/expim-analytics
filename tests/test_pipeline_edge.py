"""Граничные и ошибочные сценарии конвейера, CLI и HTML-отчёта."""

from __future__ import annotations

import csv
import json

import pytest

from expim import entry, pipeline, report, settings, store

XSS_SKU = "X<script>alert(1)</script>"
XSS_PURCHASES = f"""\
Дата поступления;Артикул;Наименование;Категория;Поставщик;Количество;Цена закупки
01.06.2026;{XSS_SKU};<b>Товар</b>;<i>Кат</i>;Поставщик;5;10
"""
EMPTY_OZON = "Дата;Артикул;Название товара;Количество;Цена продажи;Комиссия;Логистика;Эквайринг;Возвраты\n"
EMPTY_WB = "Дата;Артикул;Наименование;Продано;Цена;Комиссия ВБ;Логистика;Хранение;Возвраты\n"
XSS_STOCK = f"""\
Дата;Артикул;Склад;Остаток;Резерв
01.06.2026;{XSS_SKU};Основной;5;0
"""


def _runs_rows() -> list[dict[str, str]]:
    with settings.runs_log_path().open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _audit_records() -> list[dict]:
    text = settings.audit_log_path().read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _fetch_counts() -> tuple[int, int, int]:
    conn = store.connect()
    try:
        return (
            len(store.fetch_all(conn, "purchases")),
            len(store.fetch_all(conn, "sales")),
            len(store.fetch_all(conn, "stock")),
        )
    finally:
        conn.close()


def test_load_data_is_idempotent_and_replaces_rows(sample_raw):
    assert pipeline.load_data() == 0
    assert pipeline.load_data() == 0

    assert _fetch_counts() == (4, 3, 4)
    conn = store.connect()
    try:
        meta = store.get_meta(conn)
    finally:
        conn.close()
    assert meta["rejected_rows"] == "2"
    assert meta["loaded_at"]
    assert [record["action"] for record in _audit_records()] == [
        "data.load",
        "data.load",
    ]


def test_load_data_with_missing_raw_files_creates_empty_tables(isolated, capsys):
    assert pipeline.load_data() == 0
    printed = capsys.readouterr().out
    assert "закупки 0, продажи 0, остатки 0, отбраковано 0" in printed
    assert _fetch_counts() == (0, 0, 0)

    conn = store.connect()
    try:
        meta = store.get_meta(conn)
    finally:
        conn.close()
    assert meta["rejected_rows"] == "0"
    assert meta["loaded_at"]


def test_recalc_on_empty_storage_writes_zero_run_and_report_fails(isolated, capsys):
    assert pipeline.recalc() == 0
    printed = capsys.readouterr().out
    assert "SKU 0, выручка 0.00, валовая прибыль 0.00, маржа 0.00%" in printed

    rows = _runs_rows()
    assert len(rows) == 1
    assert int(rows[0]["sku_count"]) == 0
    assert float(rows[0]["revenue"]) == 0.0
    assert float(rows[0]["gross_profit"]) == 0.0
    assert float(rows[0]["margin_pct"]) == 0.0
    assert rows[0]["status"] == "ok"
    assert len(rows[0]["audit_hash"]) == 16

    with pytest.raises(RuntimeError, match="Витрина sku_economics пуста"):
        report.build_html_report()
    assert not (settings.reports_dir() / "unit-economics.html").exists()


def test_report_escapes_user_data_and_handles_zero_sales(isolated, capsys):
    raw = isolated / "raw"
    (raw / "purchases.csv").write_text(XSS_PURCHASES, encoding="utf-8")
    (raw / "ozon_sales.csv").write_text(EMPTY_OZON, encoding="utf-8")
    (raw / "wb_sales.csv").write_text(EMPTY_WB, encoding="utf-8")
    (raw / "stock.csv").write_text(XSS_STOCK, encoding="utf-8")

    assert pipeline.load_data() == 0
    assert pipeline.recalc() == 0
    capsys.readouterr()

    output = isolated / "nested" / "deep" / "custom-report.html"
    result = report.build_html_report(output)
    assert result == output
    html = output.read_text(encoding="utf-8")

    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;b&gt;Товар&lt;/b&gt;" in html
    assert "&lt;i&gt;Кат&lt;/i&gt;" in html
    assert "Нет продаж" in html
    assert "0 ₽" in html
    assert "<td>—</td>" in html
    assert "неликвид" in html


def test_report_keeps_only_last_five_runs(computed):
    for _ in range(5):
        assert pipeline.recalc() == 0

    rows = _runs_rows()
    assert len(rows) == 6
    output = report.build_html_report()
    html = output.read_text(encoding="utf-8")

    assert rows[0]["run_id"] not in html
    for row in rows[-5:]:
        assert row["run_id"] in html


def test_report_without_runs_log_shows_empty_history(computed):
    settings.runs_log_path().unlink()
    output = report.build_html_report()
    html = output.read_text(encoding="utf-8")

    assert output == settings.reports_dir() / "unit-economics.html"
    assert "Журнал прогонов пока пуст" in html
    assert "expim recalc" in html


def test_load_data_prefers_ozon_accruals_file(sample_raw, capsys):
    raw = sample_raw / "raw"
    (raw / "ozon_accruals.csv").write_text(
        "ID начисления;Дата начисления;Группа услуг;Тип начисления;Артикул;SKU;"
        "Название товара;Количество;Цена продавца;Дата принятия заказа в обработку "
        "или оказания услуги;Платформа продажи;Схема работы;Вознаграждение Ozon, %;"
        "Сумма итого, руб.\n"
        "910001;05.06.2026;Продажи;Сумма реализации;ACC-1;900000001;Товар из начислений;"
        "2;125,00;05.06.2026;Ozon;FBO;0;250,00\n"
        "910001;05.06.2026;Вознаграждение Ozon;Вознаграждение за продажу;ACC-1;900000001;"
        "Товар из начислений;0;125,00;05.06.2026;Ozon;FBO;0,10;-30,00\n",
        encoding="utf-8",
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
        ("ACC-1", 250.0, 2, 30.0)
    ]


def test_entry_rejects_unknown_command(capsys):
    with pytest.raises(SystemExit) as exc:
        entry.main(["unknown"])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err

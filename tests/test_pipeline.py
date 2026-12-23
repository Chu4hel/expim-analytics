"""Сквозные тесты конвейера: load -> recalc -> report и аудит-цепочка."""

from __future__ import annotations

import csv
import json

import pytest

from expim import entry, pipeline, report, settings, store


def _audit_records() -> list[dict]:
    text = settings.audit_log_path().read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_load_data_writes_tables_meta_and_audit(sample_raw, capsys):
    assert pipeline.load_data() == 0
    printed = capsys.readouterr().out
    assert "закупки 4" in printed
    assert "продажи 3" in printed
    assert "остатки 4" in printed
    assert "отбраковано 2" in printed

    conn = store.connect()
    assert len(store.fetch_all(conn, "purchases")) == 4
    assert len(store.fetch_all(conn, "sales")) == 3
    assert len(store.fetch_all(conn, "stock")) == 4
    meta = store.get_meta(conn)
    assert meta["rejected_rows"] == "2"
    assert meta["loaded_at"]

    records = _audit_records()
    assert [record["action"] for record in records] == ["data.load"]
    assert records[0]["status"] == "success"


def test_recalc_writes_runs_log_and_audit_chain(computed, capsys):
    assert pipeline.recalc() == 0
    printed = capsys.readouterr().out
    assert "маржа 40.00%" in printed

    with settings.runs_log_path().open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    for row in rows:
        assert int(row["period_days"]) == 10
        assert int(row["rows_sales"]) == 3
        assert int(row["rows_purchases"]) == 4
        assert int(row["rows_stock"]) == 4
        assert int(row["rejected_rows"]) == 2
        assert int(row["sku_count"]) == 3
        assert float(row["revenue"]) == 3800.0
        assert float(row["gross_profit"]) == 1520.0
        assert float(row["margin_pct"]) == 40.0
        assert len(row["audit_hash"]) == 16
        assert row["status"] == "ok"
        assert float(row["elapsed_ms"]) >= 0.0
        assert int(row["rows_sales"]) > 0  # PLogger пишет timestamp первым столбцом
        assert row.get("timestamp") or ""  # timestamp добавляет PLogger

    assert rows[0]["audit_hash"] == rows[1]["audit_hash"]
    assert rows[0]["run_id"] != rows[1]["run_id"]

    records = _audit_records()
    assert [record["action"] for record in records] == [
        "data.load",
        "analytics.recalc",
        "analytics.recalc",
    ]
    for previous, current in zip(records, records[1:]):
        assert current["prev_hash"] == previous["hash"]
        assert current["hash"]


def test_report_contains_kpi_table_and_statuses(computed, tmp_path):
    out = report.build_html_report(tmp_path / "unit-economics.html")
    assert out.exists()
    html = out.read_text(encoding="utf-8")
    for fragment in (
        "EXPIM Analytics",
        "Выручка до возвратов",
        "Штук (нетто)",
        "Удержания и возвраты",
        "возвращённую сумму денег",
        "3 800 ₽",
        "1 520 ₽",
        "40.0%",
        "5 800 ₽",
        "A-1",
        "B-2",
        "C-3",
        "убыточный",
        "неликвид",
        "норма",
        "<svg",
        "Отбраковано",
    ):
        assert fragment in html, fragment
    assert "Комиссии и логистика" not in html


def test_report_requires_computed_data(isolated, tmp_path):
    with pytest.raises(RuntimeError, match="sku_economics"):
        report.build_html_report(tmp_path / "empty.html")


def test_entry_dispatch(sample_raw, capsys):
    assert entry.main(["load"]) == 0
    assert entry.main(["recalc"]) == 0
    capsys.readouterr()

    assert entry.main(["report"]) == 0
    printed = capsys.readouterr().out
    assert "HTML-отчёт сохранён" in printed
    assert (settings.reports_dir() / "unit-economics.html").exists()


def test_entry_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        entry.main(["--help"])
    assert exc.value.code == 0
    assert "load" in capsys.readouterr().out

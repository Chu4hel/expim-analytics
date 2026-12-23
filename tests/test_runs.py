"""Тесты журнала прогонов PLogger: заголовок, валидация, ротация."""

from __future__ import annotations

import csv

import pytest

from expim import runs, settings
from expim.contracts import RunSummary


def _summary(gross: float = 100.0, run_id: str = "r1") -> RunSummary:
    return RunSummary(
        run_id=run_id,
        period_days=10,
        rows_sales=1,
        rows_purchases=1,
        rows_stock=1,
        rejected_rows=0,
        sku_count=1,
        revenue=200.0,
        gross_profit=gross,
        margin_pct=50.0,
        elapsed_ms=1.5,
        audit_hash="0123456789abcdef",
    )


def _read_rows():
    with settings.runs_log_path().open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def test_log_run_writes_header_and_row(isolated):
    runs.log_run(_summary())
    rows = _read_rows()
    assert rows[0] == ["timestamp", *runs.HEADER]
    record = dict(zip(rows[0], rows[1]))
    assert record["run_id"] == "r1"
    assert float(record["gross_profit"]) == 100.0
    assert float(record["margin_pct"]) == 50.0
    assert record["status"] == "ok"
    assert record["timestamp"]


def test_strict_validation_rejects_broken_row(isolated):
    logger = runs.get_run_logger()
    with pytest.raises(ValueError):
        logger.log({"run_id": "r1", "gross_profit": 100.0})


def test_rotation_by_metric_limits_entries(isolated, monkeypatch):
    monkeypatch.setattr(settings, "runs_max_entries", lambda: 2)
    for index, gross in enumerate((100.0, 200.0, 300.0), start=1):
        runs.log_run(_summary(gross=gross, run_id=f"r{index}"))
    rows = _read_rows()
    assert rows[0] == ["timestamp", *runs.HEADER]
    assert len(rows) == 3  # заголовок + 2 записи

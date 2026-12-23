"""Граничные сценарии журнала прогонов PLogger."""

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


def _records() -> list[dict[str, str]]:
    with settings.runs_log_path().open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_rotation_by_metric_discards_older_of_closest_pair(isolated, monkeypatch):
    monkeypatch.setattr(settings, "runs_max_entries", lambda: 2)
    for index, gross in enumerate((100.0, 150.0, 300.0), start=1):
        runs.log_run(_summary(gross=gross, run_id=f"r{index}"))

    rows = _records()
    assert [row["run_id"] for row in rows] == ["r2", "r3"]
    assert not settings.runs_log_path().read_text(encoding="utf-8").endswith("\n\n")


def test_zero_max_entries_disables_rotation(isolated, monkeypatch):
    monkeypatch.setattr(settings, "runs_max_entries", lambda: 0)
    for index in range(1, 5):
        runs.log_run(_summary(run_id=f"r{index}"))

    assert [row["run_id"] for row in _records()] == ["r1", "r2", "r3", "r4"]


def test_invalid_row_does_not_change_existing_log(isolated):
    runs.log_run(_summary(run_id="r1"))
    before = settings.runs_log_path().read_bytes()
    logger = runs.get_run_logger()

    with pytest.raises(ValueError):
        logger.log({"run_id": "broken", "gross_profit": "not-a-number"})

    assert settings.runs_log_path().read_bytes() == before
    assert [row["run_id"] for row in _records()] == ["r1"]


def test_negative_profit_and_custom_status_are_preserved(isolated):
    summary = _summary(gross=-250.5, run_id="neg").model_copy(
        update={"status": "warning"}
    )
    runs.log_run(summary)

    record = _records()[0]
    assert record["run_id"] == "neg"
    assert float(record["gross_profit"]) == -250.5
    assert record["status"] == "warning"
    assert record["timestamp"]

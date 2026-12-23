"""Журнал прогонов конвейера через PLogger.

Каждый запуск `recalc` добавляет строку с метриками `RunSummary`; ротация
`by_metric` по оборачиваемости/масштабу сохраняет значимые прогоны, а
pydantic-валидатор не даёт записать битую строку.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from plogger import PLogger

from . import settings
from .contracts import RunSummary

# PLogger сам добавляет столбец `timestamp` первым (plogger.py: self.header = ["timestamp"] + header)
HEADER = list(RunSummary.model_fields)


def _validator(data: dict[str, Any]) -> dict[str, Any]:
    return RunSummary.model_validate(data).model_dump(mode="json")


def get_run_logger(path: Path | None = None) -> PLogger:
    return PLogger(
        log_path=path or settings.runs_log_path(),
        header=HEADER,
        max_entries=settings.runs_max_entries(),
        rotation_strategy="by_metric",
        metric_column="gross_profit",
        validator=_validator,
        strict_validation=True,
    )


def log_run(summary: RunSummary) -> None:
    get_run_logger().log(summary.model_dump(mode="json"))

"""Настройки прототипа. Читаются через chutils из config.yml в корне проекта."""

from pathlib import Path

from chutils import get_config_boolean, get_config_float, get_config_int, get_config_value

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def raw_dir() -> Path:
    return _path(get_config_value("Paths", "raw_dir", fallback="data/raw"))


def db_path() -> Path:
    return _path(get_config_value("Paths", "db_path", fallback="data/expim.db"))


def reports_dir() -> Path:
    return _path(get_config_value("Paths", "reports_dir", fallback="reports"))


def runs_log_path() -> Path:
    return _path(get_config_value("Paths", "runs_log", fallback="logs/runs.csv"))


def audit_log_path() -> Path:
    return _path(get_config_value("Paths", "audit_log", fallback="logs/audit.jsonl"))


def period_days() -> int:
    return get_config_int("App", "period_days", fallback=90)


def log_level() -> str:
    return str(get_config_value("Logging", "level", fallback="INFO"))


def file_logging() -> bool:
    return get_config_boolean("Logging", "file_logging", fallback=True)


def target_margin_pct() -> float:
    return get_config_float("Analytics", "target_margin_pct", fallback=15.0)


def illiquid_turnover_days() -> float:
    return get_config_float("Analytics", "illiquid_turnover_days", fallback=60.0)


def deficit_turnover_days() -> float:
    return get_config_float("Analytics", "deficit_turnover_days", fallback=7.0)


def abc_a_share() -> float:
    return get_config_float("Analytics", "abc_a_share", fallback=80.0)


def abc_b_share() -> float:
    return get_config_float("Analytics", "abc_b_share", fallback=95.0)


def runs_max_entries() -> int:
    return get_config_int("Analytics", "runs_max_entries", fallback=200)

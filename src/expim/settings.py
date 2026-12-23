"""Настройки прототипа. Читаются через chutils из config.yml в корне проекта."""

from pathlib import Path

from chutils import get_config_boolean, get_config_float, get_config_int, get_config_value

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def raw_dir() -> Path:
    """Возвращает каталог исходных выгрузок.

    Returns:
        Путь к каталогу с CSV/XLSX/XLS-выгрузками.
    """
    return _path(get_config_value("Paths", "raw_dir", fallback="data/raw"))


def db_path() -> Path:
    """Возвращает путь к файлу SQLite-хранилища.

    Returns:
        Путь к базе данных `expim.db`.
    """
    return _path(get_config_value("Paths", "db_path", fallback="data/expim.db"))


def reports_dir() -> Path:
    """Возвращает каталог для HTML-отчётов.

    Returns:
        Путь к каталогу отчётов.
    """
    return _path(get_config_value("Paths", "reports_dir", fallback="reports"))


def runs_log_path() -> Path:
    """Возвращает путь к журналу прогонов PLogger.

    Returns:
        Путь к файлу `runs.csv`.
    """
    return _path(get_config_value("Paths", "runs_log", fallback="logs/runs.csv"))


def audit_log_path() -> Path:
    """Возвращает путь к файлу аудит-цепочки.

    Returns:
        Путь к `audit.jsonl`.
    """
    return _path(get_config_value("Paths", "audit_log", fallback="logs/audit.jsonl"))


def period_days() -> int:
    """Возвращает длину аналитического периода.

    Returns:
        Количество дней периода.
    """
    return get_config_int("App", "period_days", fallback=90)


def log_level() -> str:
    """Возвращает уровень логирования.

    Returns:
        Уровень логирования из секции `Logging`.
    """
    return str(get_config_value("Logging", "level", fallback="INFO"))


def file_logging() -> bool:
    """Возвращает признак включения записи логов в файл.

    Returns:
        `True`, если файловое логирование включено.
    """
    return get_config_boolean("Logging", "file_logging", fallback=True)


def target_margin_pct() -> float:
    """Возвращает целевую валовую маржу.

    Returns:
        Целевая маржа в процентах.
    """
    return get_config_float("Analytics", "target_margin_pct", fallback=15.0)


def illiquid_turnover_days() -> float:
    """Возвращает порог неликвида по оборачиваемости.

    Returns:
        Максимально допустимое число дней оборота.
    """
    return get_config_float("Analytics", "illiquid_turnover_days", fallback=60.0)


def deficit_turnover_days() -> float:
    """Возвращает порог дефицита по оборачиваемости.

    Returns:
        Число дней оборота для статуса «дефицит».
    """
    return get_config_float("Analytics", "deficit_turnover_days", fallback=7.0)


def abc_a_share() -> float:
    """Возвращает верхнюю границу доли выручки для класса A.

    Returns:
        Доля выручки класса A в процентах.
    """
    return get_config_float("Analytics", "abc_a_share", fallback=80.0)


def abc_b_share() -> float:
    """Возвращает верхнюю границу доли выручки для класса B.

    Returns:
        Доля выручки класса B в процентах.
    """
    return get_config_float("Analytics", "abc_b_share", fallback=95.0)


def runs_max_entries() -> int:
    """Возвращает лимит записей в журнале прогонов.

    Returns:
        Максимальное число строк `runs.csv`.
    """
    return get_config_int("Analytics", "runs_max_entries", fallback=200)

"""Логирование конвейера через chutils.setup_logger (консоль + ротация файлов).

Секция [Logging] из config.yml подхватывается chutils автоматически
(log_level также передаём явно, чтобы не было рассинхронизации с конфигом).
"""

from typing import Any

from chutils import setup_logger

from . import settings

_LOGGER_NAME = "expim"


def get_logger() -> Any:
    """Возвращает логгер приложения, настроенный через chutils.

    Returns:
        Экземпляр логгера chutils с консолью и файловой ротацией.
    """
    return setup_logger(
        name=_LOGGER_NAME,
        config_section_name="Logging",
        log_level=settings.log_level(),
        log_file_name="expim.log",
    )

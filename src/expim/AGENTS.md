# Пакет `expim` — инструкции для ИИ-агента

Пакет реализует прототип EXPIM Analytics: загрузку выгрузок, SQLite-хранилище,
расчёт юнит-экономики, журнал прогонов PLogger, HTML-отчёт и Streamlit-витрину.

- Используйте общие контракты из `contracts.py`, не дублируйте сущности.
- Конфигурацию берите из `settings.py` (читает `config.yml` через `chutils`).
- Логирование — через `logging_setup.get_logger()`.
- Публичные функции снабжайте docstring в Google Style и аннотациями типов.
- Запуск проверок: `python -m pytest -q` и `chutils dev ai-lint`.

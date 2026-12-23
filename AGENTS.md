# EXPIM Analytics — инструкции для ИИ-агента

Проект — прототип модуля управленческой аналитики EXPIM: юнит-экономика товаров
Ozon и Wildberries поверх единого SQLite-хранилища.

## Структура

- `src/expim/contracts.py` — pydantic-контракты единых данных (`PurchaseEvent`,
  `SaleEvent`, `StockSnapshot`, `SkuEconomics`, `RunSummary`);
- `src/expim/adapters.py` — чтение CSV/XLSX/XLS и нормализация выгрузок;
- `src/expim/store.py` — идемпотентная замена таблиц SQLite;
- `src/expim/analytics.py` — расчёт юнит-экономики, ABC и статусов;
- `src/expim/pipeline.py` — команды `load → recalc → report` на `chutils`;
- `src/expim/report.py`, `dashboard.py` — HTML-отчёт и Streamlit-витрина;
- `scripts/generate_sample_data.py` — генератор синтетических выгрузок.

## Соглашения

- Конфигурация и логирование — через `chutils` (`settings.py`, `logging_setup.py`).
- Новые публичные функции и классы документируйте в Google Style с `Args:`/`Returns:`.
- Для файловых операций используйте `chutils.fs.ensure_dir` и `atomic_write`.
- Перед коммитом запускайте `python -m pytest -q` и `chutils dev ai-lint`.
- Не меняйте синтетические данные вручную без обновления генератора.

## Ограничения

Реальные API Ozon Seller и Wildberries не подключены; данные синтетические.

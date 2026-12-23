# Проверка проекта для принимающего

Короткая инструкция: как за 5–10 минут поднять проект с чистой машины, прогнать тесты, выполнить сквозной расчёт и открыть витрину.

## Требования

- Python **3.11+**
- Git
- Терминал (Windows PowerShell, Linux/macOS shell)

## 1. Получить проект и установить зависимости

```bash
git clone https://github.com/Chu4hel/expim-analytics.git
cd expim-analytics
```

Создайте виртуальное окружение и установите проект вместе с тестовыми зависимостями:

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

**Linux / macOS:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

`pip install -e ".[dev]"` устанавливает:
- runtime-зависимости из `pyproject.toml`: `pydantic`, `pandas`, `streamlit`, `chutils`, `chu4hel-plogger`, `xlrd`;
- dev-зависимости: `pytest`, `xlwt`.

Проверка окружения:

```bash
python --version
python -m pytest --version
```

## 2. Быстрая проверка тестами

Из корня репозитория:

```bash
python -m pytest -q
```

Ожидаемый результат:

```text
142 passed
```

Тесты изолируют временные БД, логи и отчёты и не меняют рабочие данные в `data/`.

## 3. Сквозной прогон на встроенных данных

В репозитории уже лежит большой синтетический набор в `data/raw/`:
60 SKU, 180 дней, ~54 тыс. строк Ozon «Начисления», WB, закупки и остатки.
Пересоздавать его не нужно.

Выполните три команды:

```bash
python -m expim load
python -m expim recalc
python -m expim report
```

Ожидаемые признаки успешного прогона на встроенных данных:

1. `load`:

```text
Загружено: закупки 180, продажи 17456, остатки 195, отбраковано 3
```

2. `recalc`:

```text
SKU 60, выручка 64680022.24, валовая прибыль 25825292.75, маржа 39.93%
```

Хеш прогона: `bc595ef5a9958198`.

3. `report` — команда создаёт файл:

```text
reports/unit-economics.html
```

После прогона должны появиться/обновиться:

- `data/expim.db` — SQLite-хранилище;
- `logs/runs.csv` — журнал прогонов PLogger;
- `logs/audit.jsonl` — аудит-цепочка;
- `reports/unit-economics.html` — автономный HTML-отчёт.

Откройте `reports/unit-economics.html` в браузере: в отчёте должны быть KPI, таблица SKU, ABC-классы и статусы.

> Если вы меняли `config.yml` или содержимое `data/raw/`, числовые итоги и хеш будут другими. Для проверки используйте исходные файлы из репозитория.

## 4. Проверка Streamlit-витрины

Запустите:

```bash
python -m streamlit run src/expim/dashboard.py
```

Откройте в браузере адрес:

```text
http://localhost:8501
```

Что проверить:

- KPI: выручка `64 680 022 ₽`, валовая прибыль `25 825 293 ₽`, маржа `39.9%`, 60 SKU;
- таблица SKU и графики;
- фильтры «Статус», «Категория», «ABC-класс»;
- поиск по артикулу или названию (например, введите `худи`);
- кнопки в сайдбаре «Загрузить выгрузки», «Пересчитать юнит-экономику», «Собрать HTML-отчёт»;
- журнал прогонов внизу страницы.

Остановить сервер: `Ctrl+C` в терминале.

Скриншоты интерфейса и отчёта лежат в [docs/screenshots](screenshots/):
[витрина](screenshots/01-dashboard-main.png), [фильтр](screenshots/02-dashboard-filter.png), [HTML-отчёт](screenshots/03-html-report.png).

## 5. Опционально: пересоздать выгрузки

Если нужно проверить генератор:

```bash
python scripts/generate_sample_data.py
python -m expim load
python -m expim recalc
python -m expim report
```

Генератор детерминирован (`RANDOM_SEED=42`), поэтому создаёт тот же набор.

## 6. Проверка форматов Ozon XLSX/XLS

Основной формат Ozon — отчёт «Начисления». Поддерживаются файлы:

- `data/raw/ozon_accruals.xlsx`;
- `data/raw/ozon_accruals.xls`;
- `data/raw/ozon_accruals.csv`.

Приоритет выбора: `.xlsx` → `.xls` → `.csv`. Файл из кабинета Ozon можно положить в `data/raw` под одним из этих имён и выполнить:

```bash
python -m expim load
```

Поддерживается первый лист книги; старый `.xls` читается через `xlrd`, `.xlsx` — без `openpyxl`. Формат `.xlsb` не поддерживается.

## 7. Если что-то не запускается

- `ModuleNotFoundError: No module named 'expim'` — установите проект из корня репозитория: `python -m pip install -e ".[dev]"`.
- `streamlit: command not found` — используйте `python -m streamlit run src/expim/dashboard.py`.
- PowerShell не даёт активировать `.venv\Scripts\Activate.ps1` — выполните один раз в текущем окне:
  `Set-ExecutionPolicy -Scope Process Bypass`.
- Порт `8501` занят — укажите другой: `python -m streamlit run src/expim/dashboard.py --server.port 8502`.
- Для повторной чистой проверки удалите `data/expim.db`, `logs/` и `reports/` и снова выполните `load → recalc → report`.

## Что проверять не нужно

- Реальные API Ozon Seller и Wildberries не подключаются — проект работает на синтетических данных.
- Для Wildberries поддерживается только упрощённый `wb_sales.*` (`wb_sales.csv`, `.xlsx`, `.xls`);
  реальный «Отчёт о реализации» WB не разбирается.
- Набор не является выгрузкой конкретного продавца; формат Ozon соответствует опубликованной структуре отчёта «Начисления».

Подробное описание архитектуры, ограничений и источников — в [README.md](../README.md).

"""Общие фикстуры тестов EXPIM Analytics.

Все пути прототипа (БД, журнал прогонов, аудит, отчёты, сырьё) изолируются
во временной папке pytest, поэтому тесты не трогают рабочие данные.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from expim import logging_setup, settings  # noqa: E402

# --- Мини-набор выгрузок: 3 SKU, период 10 дней, 2 битые строки -----------
# A-1: две партии (100 шт. по 100 и 50 шт. по 130) -> средневзвешенная 110.
#      Продажи Ozon 10 шт. по 300; остаток 25 - 5 резерв = 20 шт.
# B-2: продажи WB 2 шт. по 100 при закупке 200 -> убыточный.
# C-3: продажи Ozon 3 шт. по 200, остаток 40 шт. -> неликвид (133 дн.).
PURCHASES = """\
Дата поступления;Артикул;Наименование;Категория;Поставщик;Количество;Цена закупки
01.06.2026;A-1;Худи тест;Одежда;Поставщик 1;100;100,00
01.06.2026;B-2;Бракованный тест;Аксессуары;Поставщик 2;10;200
01.06.2026;C-3;Сезонный тест;Электроника;Поставщик 3;50;40
15.06.2026;A-1;Худи тест;Одежда;Поставщик 1;50;130
"""

OZON_SALES = """\
Дата;Артикул;Название товара;Количество;Цена продажи;Комиссия;Логистика;Эквайринг;Возвраты
05.06.2026;A-1;Худи тест;10;300;300;100;30;0
05.06.2026;C-3;Сезонный тест;3;200;100;50;10;0
не дата;A-1;Худи тест;1;300;0;0;0;0
"""

WB_SALES = """\
Дата;Артикул;Наименование;Продано;Цена;Комиссия ВБ;Логистика;Хранение;Возвраты
06.06.2026;B-2;Бракованный тест;2;100;50;20;0;0
"""

STOCK = """\
Дата;Артикул;Склад;Остаток;Резерв
07.06.2026;A-1;Основной;25;5
07.06.2026;B-2;Основной;10;0
07.06.2026;C-3;Основной;40;0
03.06.2026;A-1;Основной;999;0
08.06.2026;C-3;Основной;-5;0
"""

RAW_FILES = {
    "purchases.csv": PURCHASES,
    "ozon_sales.csv": OZON_SALES,
    "wb_sales.csv": WB_SALES,
    "stock.csv": STOCK,
}


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Перенаправляет все пути settings во временную папку."""
    raw = tmp_path / "raw"
    raw.mkdir()
    monkeypatch.setattr(settings, "raw_dir", lambda: raw)
    monkeypatch.setattr(settings, "db_path", lambda: tmp_path / "expim.db")
    monkeypatch.setattr(settings, "runs_log_path", lambda: tmp_path / "logs" / "runs.csv")
    monkeypatch.setattr(settings, "audit_log_path", lambda: tmp_path / "logs" / "audit.jsonl")
    monkeypatch.setattr(settings, "reports_dir", lambda: tmp_path / "reports")
    monkeypatch.setattr(settings, "period_days", lambda: 10)
    monkeypatch.setattr(settings, "runs_max_entries", lambda: 200)
    monkeypatch.setattr(logging_setup, "get_logger", lambda: logging.getLogger("expim.test"))
    return tmp_path


@pytest.fixture
def sample_raw(isolated):
    """Временная папка с мини-набором сырых выгрузок."""
    raw = isolated / "raw"
    for name, text in RAW_FILES.items():
        (raw / name).write_text(text, encoding="utf-8")
    return isolated


@pytest.fixture
def computed(sample_raw, capsys):
    """Прогон конвейера load + recalc на мини-наборе."""
    from expim import pipeline

    assert pipeline.load_data() == 0
    assert pipeline.recalc() == 0
    capsys.readouterr()
    return sample_raw

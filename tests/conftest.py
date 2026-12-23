"""Общие фикстуры тестов EXPIM Analytics.

Все пути прототипа (БД, журнал прогонов, аудит, отчёты, сырьё) изолируются
во временной папке pytest, поэтому тесты не трогают рабочие данные.
"""

from __future__ import annotations

import logging
import sys
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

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


def _col_letter(index: int) -> str:
    result = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result


@pytest.fixture
def make_xlsx():
    """Создаёт минимальный валидный .xlsx: общие строки, числа, даты со стилем."""

    def _make(path: Path, rows: list[list[object]]) -> Path:
        strings: list[str] = []
        indexes: dict[str, int] = {}
        sheet_rows: list[str] = []
        for row_index, row in enumerate(rows, start=1):
            cells: list[str] = []
            for column_index, value in enumerate(row):
                if value is None or value == "":
                    continue
                ref = f"{_col_letter(column_index)}{row_index}"
                if isinstance(value, date):
                    serial = (value - date(1899, 12, 30)).days
                    cells.append(f'<c r="{ref}" s="1"><v>{serial}</v></c>')
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    cells.append(f'<c r="{ref}"><v>{value}</v></c>')
                else:
                    text = str(value)
                    if text not in indexes:
                        indexes[text] = len(strings)
                        strings.append(text)
                    cells.append(f'<c r="{ref}" t="s"><v>{indexes[text]}</v></c>')
            sheet_rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')

        shared = "".join(
            f'<si><t xml:space="preserve">{escape(text)}</t></si>' for text in strings
        )
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"
        )
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", content_types)
            archive.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Лист1" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            archive.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
                '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                "</Relationships>",
            )
            archive.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" uniqueCount="{len(strings)}">'
                f"{shared}</sst>",
            )
            archive.writestr(
                "xl/styles.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
            )
            archive.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>',
            )
        return path

    return _make


@pytest.fixture
def make_xls():
    """Создаёт настоящий BIFF-файл `.xls` через xlwt."""

    def _make(path: Path, rows: list[list[object]]) -> Path:
        import xlwt

        workbook = xlwt.Workbook()
        sheet = workbook.add_sheet("Лист1")
        date_style = xlwt.XFStyle()
        date_style.num_format_str = "DD.MM.YYYY"
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                if value is None:
                    continue
                if isinstance(value, date):
                    serial = (value - date(1899, 12, 30)).days
                    sheet.write(row_index, column_index, serial, date_style)
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    sheet.write(row_index, column_index, value)
                else:
                    sheet.write(row_index, column_index, str(value))
        workbook.save(str(path))
        return path

    return _make


@pytest.fixture
def computed(sample_raw, capsys):
    """Прогон конвейера load + recalc на мини-наборе."""
    from expim import pipeline

    assert pipeline.load_data() == 0
    assert pipeline.recalc() == 0
    capsys.readouterr()
    return sample_raw

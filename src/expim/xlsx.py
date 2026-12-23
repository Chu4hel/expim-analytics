"""Чтение таблиц Excel: `.xlsx`/`.xlsm` и старого бинарного `.xls`.

`.xlsx` читается без внешних зависимостей (ZIP + XML). Для `.xls` используется
`xlrd>=2.0`. Оба формата отдают строки первого листа, после чего общий код
находит строку заголовка и преобразует таблицу в список словарей.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"

_BUILTIN_DATE_FORMATS = {
    14, 15, 16, 17, 18, 19, 20, 21, 22,
    27, 28, 29, 30, 31, 32, 33, 34, 35, 36,
    45, 46, 47, 50, 51, 52, 53, 54, 55, 56, 57, 58,
}
_KNOWN_HEADERS = frozenset(
    {
        "id начисления",
        "дата начисления",
        "группа услуг",
        "тип начисления",
        "артикул",
        "sku",
        "название товара",
        "количество",
        "цена продавца",
        "дата принятия заказа в обработку или оказания услуги",
        "платформа продажи",
        "схема работы",
        "вознаграждение ozon",
        "сумма итого руб",
        "дата",
        "дата поступления",
        "наименование",
        "категория",
        "поставщик",
        "цена",
        "цена продажи",
        "цена закупки",
        "комиссия",
        "комиссия вб",
        "логистика",
        "эквайринг",
        "хранение",
        "возвраты",
        "продано",
        "склад",
        "остаток",
        "резерв",
    }
)


def _normalise(value: str) -> str:
    text = (value or "").strip().lower().replace("ё", "е")
    text = re.sub(r"[^\w\s-]", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _column_index(ref: str) -> int:
    letters = re.match(r"([A-Za-z]+)", ref or "")
    if not letters:
        return 0
    result = 0
    for char in letters.group(1).upper():
        result = result * 26 + (ord(char) - ord("A") + 1)
    return result - 1


def _excel_date(raw: str, date1904: bool) -> str:
    try:
        serial = float(raw)
    except ValueError:
        return raw
    base = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
    value = base + timedelta(days=serial)
    if value.hour or value.minute or value.second:
        return value.strftime("%d.%m.%Y %H:%M:%S")
    return value.strftime("%d.%m.%Y")


def _looks_like_date_format(code: str) -> bool:
    cleaned = re.sub(r'"[^"]*"', "", code or "")
    cleaned = re.sub(r"\[[^\]]*\]", "", cleaned)
    cleaned = re.sub(r"\\.", "", cleaned)
    return any(char in cleaned.lower() for char in "ymdhs")


def _read_shared_strings(archive: zipfile.ZipFile, names: set[str]) -> list[str]:
    if "xl/sharedStrings.xml" not in names:
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    values: list[str] = []
    for item in root.findall(f"{NS}si"):
        values.append("".join(node.text or "" for node in item.iter(f"{NS}t")))
    return values


def _read_date_styles(archive: zipfile.ZipFile, names: set[str]) -> set[int]:
    if "xl/styles.xml" not in names:
        return set()
    root = ET.fromstring(archive.read("xl/styles.xml"))
    custom_formats: dict[int, str] = {}
    num_fmts = root.find(f"{NS}numFmts")
    if num_fmts is not None:
        for fmt in num_fmts.findall(f"{NS}numFmt"):
            try:
                custom_formats[int(fmt.get("numFmtId", "0"))] = fmt.get("formatCode", "")
            except ValueError:
                continue
    date_styles: set[int] = set()
    cell_xfs = root.find(f"{NS}cellXfs")
    if cell_xfs is None:
        return date_styles
    for index, xf in enumerate(cell_xfs.findall(f"{NS}xf")):
        try:
            num_fmt_id = int(xf.get("numFmtId", "0"))
        except ValueError:
            continue
        if num_fmt_id in _BUILTIN_DATE_FORMATS or _looks_like_date_format(
            custom_formats.get(num_fmt_id, "")
        ):
            date_styles.add(index)
    return date_styles


def _first_sheet_path(archive: zipfile.ZipFile, names: set[str]) -> str:
    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels_root = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {
            rel.get("Id"): rel.get("Target", "")
            for rel in rels_root.findall(f"{PKG_REL_NS}Relationship")
        }
        sheets = workbook.find(f"{NS}sheets")
        if sheets is not None:
            for sheet in sheets.findall(f"{NS}sheet"):
                target = targets.get(sheet.get(f"{REL_NS}id"), "")
                if not target:
                    continue
                if target.startswith("/"):
                    target = target[1:]
                elif not target.startswith("xl/"):
                    target = posixpath.normpath(posixpath.join("xl", target))
                if target in names:
                    return target
    candidates = sorted(
        name for name in names
        if name.startswith("xl/worksheets/") and name.endswith(".xml")
    )
    if candidates:
        return candidates[0]
    raise ValueError("в файле .xlsx не найден лист")


def read_xlsx_rows(path: Path) -> list[list[str]]:
    """Возвращает строки первого листа как список списков строковых значений.

    Args:
        path: Путь к файлу `.xlsx` или `.xlsm`.

    Returns:
        Список строк первого листа, каждая строка — список значений-строк.
    """
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        shared_strings = _read_shared_strings(archive, names)
        date_styles = _read_date_styles(archive, names)
        date1904 = False
        if "xl/workbook.xml" in names:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            workbook_pr = workbook.find(f"{NS}workbookPr")
            if workbook_pr is not None:
                date1904 = workbook_pr.get("date1904") in {"1", "true", "True"}
        sheet_name = _first_sheet_path(archive, names)
        root = ET.fromstring(archive.read(sheet_name))

    rows: list[list[str]] = []
    for row_el in root.iter(f"{NS}row"):
        values: dict[int, str] = {}
        next_column = 0
        for cell in row_el.findall(f"{NS}c"):
            ref = cell.get("r")
            column = _column_index(ref) if ref else next_column
            next_column = column + 1
            cell_type = cell.get("t", "n")
            style = cell.get("s")
            value_node = cell.find(f"{NS}v")
            inline_node = cell.find(f"{NS}is")
            value = ""
            if cell_type == "inlineStr" and inline_node is not None:
                value = "".join(node.text or "" for node in inline_node.iter(f"{NS}t"))
            elif cell_type == "s" and value_node is not None:
                try:
                    value = shared_strings[int(value_node.text or "0")]
                except (ValueError, IndexError):
                    value = ""
            elif cell_type == "b" and value_node is not None:
                value = "TRUE" if (value_node.text or "").strip() == "1" else "FALSE"
            elif value_node is not None:
                raw = value_node.text or ""
                if cell_type in {"str", "e"}:
                    value = raw
                elif style is not None and int(style) in date_styles and raw:
                    value = _excel_date(raw, date1904)
                else:
                    value = raw
            values[column] = value
        if values:
            last = max(values)
            rows.append([values.get(index, "") for index in range(last + 1)])
        else:
            rows.append([])
    return rows


def read_xls_rows(path: Path) -> list[list[str]]:
    """Возвращает строки первого листа бинарного `.xls` (BIFF) через xlrd.

    Args:
        path: Путь к файлу `.xls`.

    Returns:
        Список строк первого листа, каждая строка — список значений-строк.
    """
    try:
        import xlrd
    except ImportError as exc:  # pragma: no cover - зависимость заявлена в pyproject
        raise RuntimeError("Для чтения .xls установите пакет xlrd>=2.0") from exc

    book = xlrd.open_workbook(filename=str(path), on_demand=True)
    try:
        sheet = book.sheet_by_index(0)
        rows: list[list[str]] = []
        for row_index in range(sheet.nrows):
            row: list[str] = []
            for column_index in range(sheet.ncols):
                cell = sheet.cell(row_index, column_index)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    value = xlrd.xldate_as_datetime(cell.value, book.datemode)
                    if value.hour or value.minute or value.second:
                        row.append(value.strftime("%d.%m.%Y %H:%M:%S"))
                    else:
                        row.append(value.strftime("%d.%m.%Y"))
                elif cell.ctype == xlrd.XL_CELL_NUMBER:
                    number = float(cell.value)
                    if number.is_integer():
                        row.append(str(int(number)))
                    else:
                        row.append(f"{number:.15g}")
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    row.append("TRUE" if cell.value else "FALSE")
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    row.append("")
                elif cell.ctype == xlrd.XL_CELL_ERROR:
                    row.append("#ERROR")
                else:
                    row.append(str(cell.value).strip())
            rows.append(row)
        return rows
    finally:
        book.release_resources()


def _rows_to_table(rows: list[list[str]]) -> list[dict[str, str]]:
    """Находит строку заголовка и возвращает данные листа как словари.

    Служебные строки над таблицей (продавец, дата формирования, сумма по
    отчёту и т. п.) игнорируются: выбирается строка с максимальным числом
    точных совпадений с известными названиями колонок.

    Args:
        rows: Строки листа, полученные из XLSX/XLS.

    Returns:
        Список словарей строк таблицы по найденному заголовку.

    Raises:
        ValueError: Если в непустом листе не найдена строка заголовков.
    """
    header_index: int | None = None
    best_score = (0, 0)
    for index, row in enumerate(rows):
        normalised = [_normalise(cell) for cell in row if cell.strip()]
        if len(normalised) < 2:
            continue
        exact = sum(1 for cell in normalised if cell in _KNOWN_HEADERS)
        score = (exact, len(normalised))
        if exact >= 2 and score > best_score:
            header_index = index
            best_score = score

    if header_index is None:
        if any(any(cell.strip() for cell in row) for row in rows):
            raise ValueError(
                "В файле Excel не найдена строка заголовков с ожидаемыми колонками; "
                "проверьте выбранный лист и формат выгрузки."
            )
        return []

    headers = [cell.strip() for cell in rows[header_index]]
    result: list[dict[str, str]] = []
    for row in rows[header_index + 1 :]:
        if not any(cell.strip() for cell in row):
            continue
        record: dict[str, str] = {}
        for index, header in enumerate(headers):
            if not header:
                continue
            record[header] = row[index].strip() if index < len(row) else ""
        result.append(record)
    return result


def read_xlsx_table(path: Path) -> list[dict[str, str]]:
    """Читает `.xlsx` и возвращает таблицу первого листа.

    Args:
        path: Путь к файлу `.xlsx` или `.xlsm`.

    Returns:
        Список словарей строк по найденному заголовку.
    """
    return _rows_to_table(read_xlsx_rows(path))


def read_xls_table(path: Path) -> list[dict[str, str]]:
    """Читает `.xls` и возвращает таблицу первого листа.

    Args:
        path: Путь к файлу `.xls`.

    Returns:
        Список словарей строк по найденному заголовку.
    """
    return _rows_to_table(read_xls_rows(path))

"""Генератор синтетических выгрузок в формате Ozon / Wildberries / закупок / остатков.

Формат намеренно «грязный», как у реальных выгрузок:
- разделитель `;`, кодировка utf-8-sig;
- даты dd.mm.yyyy, десятичные числа через запятую;
- пара заведомо битых строк для демонстрации валидации контрактов.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"

PERIOD_DAYS = 90
END_DATE = date(2026, 6, 30)
RANDOM_SEED = 42

# артикул, название, категория, закупка, поставщик, цена Ozon, цена WB,
# поведение: профиль продаж и остаток
SKUS = [
    ("HD-001", "Худи оверсайз графит", "Одежда", 1180, "Текстиль-Опт", 2990, 2890, "hit"),
    ("HD-002", "Худи оверсайз молочный", "Одежда", 1180, "Текстиль-Опт", 2990, 2890, "hit"),
    ("TS-101", "Футболка базовая хлопок", "Одежда", 420, "Текстиль-Опт", 1290, 1190, "hit"),
    ("TS-102", "Футболка оверсайз чёрная", "Одежда", 460, "Текстиль-Опт", 1390, 1290, "steady"),
    ("SH-201", "Шорты спортивные", "Одежда", 650, "Текстиль-Опт", 1690, 1590, "steady"),
    ("BT-301", "Термокружка 450 мл", "Посуда", 310, "ДомТовары", 990, 950, "hit"),
    ("BT-302", "Бутылка спортивная 700 мл", "Посуда", 340, "ДомТовары", 1090, 1050, "steady"),
    ("HM-401", "Органайзер для белья", "Дом", 290, "ДомТовары", 790, 750, "illiquid"),
    ("HM-402", "Плед флисовый 150x200", "Дом", 590, "ДомТовары", 1490, 1450, "illiquid"),
    ("EL-501", "Кабель USB-C 2 м", "Электроника", 120, "ТехноТрейд", 490, 450, "loss"),
    ("EL-502", "Держатель для телефона", "Электроника", 180, "ТехноТрейд", 690, 650, "loss"),
    ("AC-601", "Носки набор 5 пар", "Аксессуары", 210, "Текстиль-Опт", 690, 650, "deficit"),
]

# Профиль: среднее число продаж в день на канал и стартовый остаток
PROFILES = {
    "hit": {"daily": 6.0, "stock_days": 22},
    "steady": {"daily": 2.2, "stock_days": 35},
    "illiquid": {"daily": 0.15, "stock_days": 400},
    "loss": {"daily": 3.0, "stock_days": 18},
    "deficit": {"daily": 8.0, "stock_days": 4},
}


def _ru_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def _ru_money(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _qty_series(rng: random.Random, daily: float, days: int) -> list[int]:
    result = []
    for _ in range(days):
        expected = daily * rng.uniform(0.6, 1.4)
        result.append(int(round(rng.gauss(expected, max(0.7, expected * 0.35)))))
    return [max(0, q) for q in result]


def generate(raw_dir: Path = RAW_DIR, seed: int = RANDOM_SEED) -> dict[str, Path]:
    rng = random.Random(seed)
    raw_dir.mkdir(parents=True, exist_ok=True)
    start = END_DATE - timedelta(days=PERIOD_DAYS - 1)

    purchases_rows: list[list[str]] = []
    ozon_rows: list[list[str]] = []
    wb_rows: list[list[str]] = []
    stock_rows: list[list[str]] = []

    for sku, name, category, cost, supplier, price_ozon, price_wb, profile in SKUS:
        cfg = PROFILES[profile]

        # Две поставки: в начале периода и в середине
        total_needed = int(cfg["daily"] * PERIOD_DAYS) + 40
        first_batch = max(20, total_needed // 2)
        second_batch = max(20, total_needed - first_batch)
        # Немного случайного разброса закупочной цены по поставкам
        cost1 = round(cost * rng.uniform(0.96, 1.04), 2)
        cost2 = round(cost * rng.uniform(0.96, 1.08), 2)
        purchases_rows.append(
            [_ru_date(start), sku, name, category, supplier, str(first_batch), _ru_money(cost1)]
        )
        purchases_rows.append(
            [
                _ru_date(start + timedelta(days=PERIOD_DAYS // 2)),
                sku,
                name,
                category,
                supplier,
                str(second_batch),
                _ru_money(cost2),
            ]
        )

        ozon_qty = _qty_series(rng, cfg["daily"] * 0.6, PERIOD_DAYS)
        wb_qty = _qty_series(rng, cfg["daily"] * 0.4, PERIOD_DAYS)

        for offset in range(PERIOD_DAYS):
            d = start + timedelta(days=offset)

            q = ozon_qty[offset]
            if q > 0:
                price = round(price_ozon * rng.uniform(0.92, 1.08), 0)
                revenue = q * price
                if profile == "loss":
                    commission = revenue * 0.28
                    logistics = revenue * 0.16
                    acquiring = revenue * 0.015
                    returns = revenue * 0.08
                else:
                    commission = revenue * 0.15
                    logistics = revenue * 0.05
                    acquiring = revenue * 0.015
                    returns = revenue * 0.02
                ozon_rows.append(
                    [
                        _ru_date(d), sku, name, str(q), _ru_money(price),
                        _ru_money(commission), _ru_money(logistics),
                        _ru_money(acquiring), _ru_money(returns),
                    ]
                )

            q = wb_qty[offset]
            if q > 0:
                price = round(price_wb * rng.uniform(0.92, 1.08), 0)
                revenue = q * price
                if profile == "loss":
                    commission = revenue * 0.25
                    logistics = revenue * 0.17
                    storage = revenue * 0.03
                    returns = revenue * 0.07
                else:
                    commission = revenue * 0.13
                    logistics = revenue * 0.06
                    storage = revenue * 0.01
                    returns = revenue * 0.02
                wb_rows.append(
                    [
                        _ru_date(d), sku, name, str(q), _ru_money(price),
                        _ru_money(commission), _ru_money(logistics),
                        _ru_money(storage), _ru_money(returns),
                    ]
                )

        # Остаток на конец периода
        sold_total = sum(ozon_qty) + sum(wb_qty)
        stock_left = max(0, total_needed - sold_total)
        if profile == "illiquid":
            stock_left = max(stock_left, int(cfg["daily"] * cfg["stock_days"]))
        elif profile == "deficit":
            stock_left = max(0, min(stock_left, 12))
        reserved = int(stock_left * 0.1)
        stock_rows.append(
            [_ru_date(END_DATE), sku, "Основной склад", str(stock_left), str(reserved)]
        )

    # Заведомо битые строки — показывают, что валидация контрактов работает
    stock_rows.append([_ru_date(END_DATE), "EL-501", "Основной склад", "-5", "0"])
    ozon_rows.append([_ru_date(END_DATE), "TS-101", "Футболка базовая хлопок", "2", "1290"])

    paths = {
        "purchases": raw_dir / "purchases.csv",
        "ozon_sales": raw_dir / "ozon_sales.csv",
        "wb_sales": raw_dir / "wb_sales.csv",
        "stock": raw_dir / "stock.csv",
    }
    _write_csv(paths["purchases"], ["Дата поступления", "Артикул", "Наименование", "Категория", "Поставщик", "Количество", "Цена закупки"], purchases_rows)
    _write_csv(paths["ozon_sales"], ["Дата", "Артикул", "Название товара", "Количество", "Цена продажи", "Комиссия", "Логистика", "Эквайринг", "Возвраты"], ozon_rows)
    _write_csv(paths["wb_sales"], ["Дата", "Артикул", "Наименование", "Продано", "Цена", "Комиссия ВБ", "Логистика", "Хранение", "Возвраты"], wb_rows)
    _write_csv(paths["stock"], ["Дата", "Артикул", "Склад", "Остаток", "Резерв"], stock_rows)
    return paths


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(header)
        writer.writerows(rows)


if __name__ == "__main__":
    created = generate()
    for key, path in created.items():
        print(f"{key}: {path}")

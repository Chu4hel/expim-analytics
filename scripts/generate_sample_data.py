"""Генератор большой синтетической выгрузки в форматах Ozon / Wildberries / закупок / остатков.

Формат намеренно «грязный», как у реальных выгрузок:
- разделитель `;`, кодировка utf-8-sig;
- даты dd.mm.yyyy, десятичные числа через запятую;
- несколько снимков остатков и складов;
- отдельный Ozon `ozon_accruals.csv` в длинном формате актуального отчёта
  «Начисления» (одна строка — одна услуга, строки заказа собираются по ID начисления);
- несколько заведомо битых строк для демонстрации валидации контрактов.

Набор синтетический: это не выгрузка конкретного продавца. Он нужен, чтобы
проверять большие объёмы, разные профили продаж, возвраты и оба формата Ozon.
"""

from __future__ import annotations

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

from chutils.fs import ensure_dir

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"

PERIOD_DAYS = 180
END_DATE = date(2026, 12, 20)
RANDOM_SEED = 42
SKU_VARIANTS = 5  # 12 базовых товаров * 5 вариантов = 60 SKU

# артикул, название, категория, закупка, поставщик, цена Ozon, цена WB,
# поведение: профиль продаж и остаток
BASE_SKUS = [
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
"""Базовый каталог: артикул, название, категория, закупка, поставщик, цены и профиль."""

# Профиль: среднее число продаж в день на канал и стартовый остаток
PROFILES = {
    "hit": {"daily": 6.0, "stock_days": 22},
    "steady": {"daily": 2.2, "stock_days": 35},
    "illiquid": {"daily": 0.15, "stock_days": 400},
    "loss": {"daily": 3.0, "stock_days": 18},
    "deficit": {"daily": 8.0, "stock_days": 4},
}
"""Профили продаж: средняя интенсивность и запас остатка в днях."""

ACCRUAL_HEADER = [
    "ID начисления",
    "Дата начисления",
    "Группа услуг",
    "Тип начисления",
    "Артикул",
    "SKU",
    "Название товара",
    "Количество",
    "Цена продавца",
    "Дата принятия заказа в обработку или оказания услуги",
    "Платформа продажи",
    "Схема работы",
    "Вознаграждение Ozon, %",
    "Сумма итого, руб.",
]


def _ru_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def _ru_money(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _qty_series(rng: random.Random, daily: float, days: int) -> list[int]:
    result = []
    for _ in range(days):
        expected = daily * rng.uniform(0.6, 1.4)
        spread = max(0.3, expected * 0.35)
        result.append(max(0, int(round(rng.gauss(expected, spread)))))
    return result


def _build_skus() -> list[tuple[str, str, str, float, str, float, float, str]]:
    result = []
    for cycle in range(SKU_VARIANTS):
        for code, name, category, cost, supplier, price_ozon, price_wb, profile in BASE_SKUS:
            if cycle == 0:
                sku, label = code, name
            else:
                sku = f"{code}-{cycle + 1}"
                label = f"{name} {cycle + 1}"
            # Разные варианты одного товара имеют немного разные цены и себестоимость.
            factor = 1.0 + 0.04 * cycle
            result.append(
                (
                    sku,
                    label,
                    category,
                    round(cost * factor, 2),
                    supplier,
                    round(price_ozon * factor, 2),
                    round(price_wb * factor, 2),
                    profile,
                )
            )
    return result


def _accrual_row(
    order_id: str,
    d: date,
    group: str,
    kind: str,
    sku: str,
    sku_id: str,
    name: str,
    qty: int,
    price: float,
    amount: float,
    rate: str = "0",
) -> list[str]:
    return [
        order_id,
        _ru_date(d),
        group,
        kind,
        sku,
        sku_id,
        name,
        str(qty),
        _ru_money(price),
        _ru_date(d),
        "Ozon",
        "FBO",
        rate,
        _ru_money(amount),
    ]


def generate(raw_dir: Path = RAW_DIR, seed: int = RANDOM_SEED) -> dict[str, Path]:
    """Генерирует синтетические выгрузки Ozon, WB, закупок и остатков.

    Args:
        raw_dir: Каталог для сохранения CSV-файлов.
        seed: Зерно генератора случайных чисел для воспроизводимости.

    Returns:
        Словарь с путями к созданным файлам выгрузок.
    """
    rng = random.Random(seed)
    ensure_dir(raw_dir)
    start = END_DATE - timedelta(days=PERIOD_DAYS - 1)
    switch_date = date(2026, 12, 1)

    purchases_rows: list[list[str]] = []
    ozon_sales_rows: list[list[str]] = []
    ozon_accrual_rows: list[list[str]] = []
    wb_rows: list[list[str]] = []
    stock_rows: list[list[str]] = []
    order_seq = 0

    for sku_index, (sku, name, category, cost, supplier, price_ozon, price_wb, profile) in enumerate(_build_skus()):
        cfg = PROFILES[profile]
        sku_id = str(900_000_000 + sku_index + 1)

        total_needed = int(cfg["daily"] * PERIOD_DAYS) + 40
        first_batch = max(20, total_needed // 3)
        second_batch = max(20, total_needed // 3)
        third_batch = max(20, total_needed - first_batch - second_batch)
        cost1 = round(cost * rng.uniform(0.96, 1.04), 2)
        cost2 = round(cost * rng.uniform(0.96, 1.06), 2)
        cost3 = round(cost * rng.uniform(0.96, 1.08), 2)
        purchases_rows.extend(
            [
                [_ru_date(start), sku, name, category, supplier, str(first_batch), _ru_money(cost1)],
                [_ru_date(start + timedelta(days=PERIOD_DAYS // 3)), sku, name, category, supplier, str(second_batch), _ru_money(cost2)],
                [_ru_date(start + timedelta(days=2 * PERIOD_DAYS // 3)), sku, name, category, supplier, str(third_batch), _ru_money(cost3)],
            ]
        )

        ozon_qty = _qty_series(rng, cfg["daily"] * 0.6, PERIOD_DAYS)
        wb_qty = _qty_series(rng, cfg["daily"] * 0.4, PERIOD_DAYS)

        for offset in range(PERIOD_DAYS):
            d = start + timedelta(days=offset)
            season = 1.0 + 0.04 * math.sin(offset / 21.0)

            q = ozon_qty[offset]
            if q > 0:
                price = round(price_ozon * season * rng.uniform(0.94, 1.06), 2)
                revenue = round(q * price, 2)
                is_loss = profile == "loss"
                commission_rate = 0.28 if is_loss else 0.15
                logistics_rate = 0.16 if is_loss else 0.05
                acquiring_rate = 0.015
                return_chance = 0.15 if is_loss else 0.04
                returned = rng.random() < return_chance
                returned_qty = 1 if returned and q >= 1 else 0
                returned_revenue = round(returned_qty * price, 2)
                return_fee = round(min(50.0, returned_revenue * 0.15), 2) if returned else 0.0
                commission = round((revenue - returned_revenue) * commission_rate, 2)
                logistics = round(revenue * logistics_rate + (return_fee * 0.8 if returned else 0.0), 2)
                acquiring = round(revenue * acquiring_rate, 2)
                returns_fee = round(returned_revenue + return_fee, 2)

                ozon_sales_rows.append(
                    [
                        _ru_date(d), sku, name, str(q), _ru_money(price),
                        _ru_money(commission), _ru_money(logistics),
                        _ru_money(acquiring), _ru_money(returns_fee),
                    ]
                )

                order_seq += 1
                order_id = str(910_000_000 + order_seq)
                if d < switch_date:
                    part1 = round(revenue * 0.92, 2)
                    part2 = round(revenue * 0.06, 2)
                    part3 = round(revenue - part1 - part2, 2)
                    components = [
                        ("Выручка", part1),
                        ("Баллы за скидки", part2),
                        ("Программы партнёров", part3),
                    ]
                else:
                    part1 = round(revenue * 0.99, 2)
                    components = [("Сумма реализации", part1), ("Программы партнёров", round(revenue - part1, 2))]
                for kind, amount in components:
                    ozon_accrual_rows.append(
                        _accrual_row(order_id, d, "Продажи", kind, sku, sku_id, name, q, price, amount)
                    )
                ozon_accrual_rows.append(
                    _accrual_row(
                        order_id, d, "Вознаграждение Ozon", "Вознаграждение за продажу",
                        sku, sku_id, name, 0, price, -commission, f"{commission_rate:.2f}",
                    )
                )
                ozon_accrual_rows.append(
                    _accrual_row(order_id, d, "Услуги доставки", "Логистика", sku, sku_id, name, 0, price, -logistics)
                )
                ozon_accrual_rows.append(
                    _accrual_row(order_id, d, "Услуги партнёров", "Эквайринг", sku, sku_id, name, 0, price, -acquiring)
                )
                if returned:
                    ozon_accrual_rows.append(
                        _accrual_row(
                            order_id, d, "Продажи", "Возврат суммы реализации",
                            sku, sku_id, name, returned_qty, price, -returned_revenue,
                        )
                    )
                    ozon_accrual_rows.append(
                        _accrual_row(
                            order_id, d, "Вознаграждение Ozon", "Возврат вознаграждения",
                            sku, sku_id, name, 0, price, round(returned_revenue * commission_rate, 2),
                        )
                    )
                    ozon_accrual_rows.append(
                        _accrual_row(
                            order_id, d, "Услуги партнёров", "Обработка возвратов, отмен и невыкупов",
                            sku, sku_id, name, 0, price, -return_fee,
                        )
                    )

            q = wb_qty[offset]
            if q > 0:
                price = round(price_wb * season * rng.uniform(0.94, 1.06), 2)
                revenue = round(q * price, 2)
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

        # Три снимка остатков и для части SKU — второй склад на последнюю дату.
        sold_total = sum(ozon_qty) + sum(wb_qty)
        mid = PERIOD_DAYS // 2
        sold_mid = sum(ozon_qty[:mid]) + sum(wb_qty[:mid])
        stock_start = total_needed
        stock_mid = max(0, total_needed - sold_mid)
        stock_left = max(0, total_needed - sold_total)
        if profile == "illiquid":
            stock_left = max(stock_left, int(cfg["daily"] * cfg["stock_days"]))
        elif profile == "deficit":
            stock_left = max(0, min(stock_left, 12))
        reserved_start = int(stock_start * 0.1)
        reserved_mid = int(stock_mid * 0.1)
        stock_rows.extend(
            [
                [_ru_date(start), sku, "Основной склад", str(stock_start), str(reserved_start)],
                [_ru_date(start + timedelta(days=mid)), sku, "Основной склад", str(stock_mid), str(reserved_mid)],
            ]
        )
        if sku_index % 4 == 0 and stock_left > 1:
            part1 = stock_left // 2
            part2 = stock_left - part1
            stock_rows.extend(
                [
                    [_ru_date(END_DATE), sku, "Основной склад", str(part1), str(int(part1 * 0.1))],
                    [_ru_date(END_DATE), sku, "Склад партнёра", str(part2), str(int(part2 * 0.1))],
                ]
            )
        else:
            stock_rows.append(
                [_ru_date(END_DATE), sku, "Основной склад", str(stock_left), str(int(stock_left * 0.1))]
            )

    # Заведомо битые строки — показывают, что валидация контрактов работает.
    stock_rows.append([_ru_date(END_DATE), "EL-501", "Основной склад", "-5", "0"])
    ozon_sales_rows.append([_ru_date(END_DATE), "TS-101", "Футболка базовая хлопок", "2", "1290"])
    ozon_accrual_rows.append(
        [
            "999999999", _ru_date(END_DATE), "Продажи", "Сумма реализации",
            "BAD-ACC", "0", "Битая строка начисления", "1", "100,00",
            _ru_date(END_DATE), "Ozon", "FBO", "0", "не число",
        ]
    )
    wb_rows.append([_ru_date(END_DATE), "TS-102", "Футболка оверсайз чёрная", "1", "не число", "0", "0", "0", "0"])

    paths = {
        "purchases": raw_dir / "purchases.csv",
        "ozon_accruals": raw_dir / "ozon_accruals.csv",
        "ozon_sales": raw_dir / "ozon_sales.csv",
        "wb_sales": raw_dir / "wb_sales.csv",
        "stock": raw_dir / "stock.csv",
    }
    _write_csv(
        paths["purchases"],
        ["Дата поступления", "Артикул", "Наименование", "Категория", "Поставщик", "Количество", "Цена закупки"],
        purchases_rows,
    )
    _write_csv(paths["ozon_accruals"], ACCRUAL_HEADER, ozon_accrual_rows)
    _write_csv(
        paths["ozon_sales"],
        ["Дата", "Артикул", "Название товара", "Количество", "Цена продажи", "Комиссия", "Логистика", "Эквайринг", "Возвраты"],
        ozon_sales_rows,
    )
    _write_csv(
        paths["wb_sales"],
        ["Дата", "Артикул", "Наименование", "Продано", "Цена", "Комиссия ВБ", "Логистика", "Хранение", "Возвраты"],
        wb_rows,
    )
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

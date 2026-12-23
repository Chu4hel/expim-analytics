"""Команды конвейера EXPIM Analytics: load → recalc → report.

Каждая команда обёрнута в `chutils.cli_command`, поэтому её можно запускать
как самостоятельный скрипт (`python -m expim.pipeline`) или вызывать из
общего CLI `expim.cli`.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from pathlib import Path

from chutils import cli_command
from chutils.audit import FileBackend, audit_context

from . import adapters, analytics, runs, settings, store
from .contracts import RunSummary, Source


def _audit_backend() -> FileBackend:
    return FileBackend(str(settings.audit_log_path()))


_RAW_EXTENSIONS = (".xlsx", ".xls", ".csv")


def _first_existing(raw: Path, stem: str) -> Path | None:
    """Возвращает первый существующий файл выгрузки в порядке XLSX → XLS → CSV.

    Args:
        raw: Каталог с исходными выгрузками.
        stem: Имя файла без расширения.

    Returns:
        Путь к найденному файлу или None, если файлов нет.
    """
    for suffix in _RAW_EXTENSIONS:
        candidate = raw / f"{stem}{suffix}"
        if candidate.exists():
            return candidate
    return None


@cli_command
def load_data() -> int:
    """Загружает выгрузки из raw_dir в единое SQLite-хранилище.

    Полностью заменяет таблицы purchases, sales и stock; загрузка не атомарна
    между таблицами, так как каждая таблица коммитится отдельной транзакцией.

    Returns:
        Код завершения команды (0 при успехе).
    """
    from .logging_setup import get_logger

    log = get_logger()
    raw = settings.raw_dir()
    purchases = adapters.load_purchases(
        _first_existing(raw, "purchases") or raw / "purchases.csv"
    )
    ozon_accruals = _first_existing(raw, "ozon_accruals")
    ozon_file = ozon_accruals
    if ozon_accruals is not None:
        ozon = adapters.load_ozon_accruals(ozon_accruals)
    else:
        ozon_sales = _first_existing(raw, "ozon_sales")
        if ozon_sales is not None:
            ozon_file = ozon_sales
            ozon = adapters.load_sales(Source.ozon, ozon_sales)
        else:
            ozon = adapters.load_sales(Source.ozon, raw / "ozon_sales.csv")
    wb = adapters.load_sales(
        Source.wb, _first_existing(raw, "wb_sales") or raw / "wb_sales.csv"
    )
    stock = adapters.load_stock(
        _first_existing(raw, "stock") or raw / "stock.csv"
    )
    rejected = purchases.rejected + ozon.rejected + wb.rejected + stock.rejected
    if not ozon.events and (ozon_accruals is not None or ozon.rejected > 0):
        raise ValueError(
            f"Файл Ozon {ozon_file.name if ozon_file is not None else 'ozon'} не содержит распознанных продаж "
            f"(отбраковано строк: {ozon.rejected}); загрузка отменена, "
            "существующие данные в БД не изменены. Проверьте лист и строку "
            "заголовков отчёта «Начисления»."
        )

    conn = store.connect()
    with audit_context(
        action="data.load", actor="cli", target=str(raw), backend=_audit_backend()
    ) as ctx:
        n_p = store.replace_purchases(conn, purchases.events)
        n_s = store.replace_sales(conn, ozon.events + wb.events)
        n_st = store.replace_stock(conn, stock.events)
        store.save_meta(conn, "loaded_at", datetime.now().isoformat(timespec="seconds"))
        store.save_meta(conn, "rejected_rows", str(rejected))
        ctx.details.update(purchases=n_p, sales=n_s, stock=n_st, rejected=rejected)
    conn.close()
    log.info(
        "Загружено: закупки %s, продажи %s, остатки %s, отбраковано %s"
        % (n_p, n_s, n_st, rejected)
    )
    print(
        f"Загружено: закупки {n_p}, продажи {n_s}, остатки {n_st}, отбраковано {rejected}"
    )
    return 0


@cli_command
def recalc() -> int:
    """Пересчитывает юнит-экономику по SKU и пишет метрики прогона в PLogger.

    Returns:
        Код завершения команды (0 при успехе).
    """
    from .logging_setup import get_logger

    log = get_logger()
    started = time.perf_counter()
    conn = store.connect()
    items = analytics.compute_sku_economics(conn)
    store.replace_economics(conn, items)
    meta = store.get_meta(conn)
    rows_sales = conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
    rows_purchases = conn.execute("SELECT COUNT(*) FROM purchases").fetchone()[0]
    rows_stock = conn.execute("SELECT COUNT(*) FROM stock").fetchone()[0]
    conn.close()

    revenue = round(sum(i.revenue for i in items), 2)
    gross_profit = round(sum(i.gross_profit for i in items), 2)
    summary = RunSummary(
        run_id=datetime.now().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6],
        period_days=settings.period_days(),
        rows_sales=rows_sales,
        rows_purchases=rows_purchases,
        rows_stock=rows_stock,
        rejected_rows=int(meta.get("rejected_rows", "0")),
        sku_count=len(items),
        revenue=revenue,
        gross_profit=gross_profit,
        margin_pct=round(gross_profit / revenue * 100, 2) if revenue else 0.0,
        elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
        audit_hash=analytics.audit_hash(items),
        status="ok",
    )
    with audit_context(
        action="analytics.recalc",
        actor="cli",
        target=summary.run_id,
        backend=_audit_backend(),
    ) as ctx:
        runs.log_run(summary)
        ctx.details.update(
            sku_count=summary.sku_count,
            revenue=summary.revenue,
            margin_pct=summary.margin_pct,
            audit_hash=summary.audit_hash,
        )
    log.info(
        "Пересчитано SKU: %s, выручка %.2f, валовая прибыль %.2f, маржа %.2f%%"
        % (summary.sku_count, summary.revenue, summary.gross_profit, summary.margin_pct)
    )
    print(
        f"Прогон {summary.run_id}: SKU {summary.sku_count}, "
        f"выручка {summary.revenue:.2f}, валовая прибыль {summary.gross_profit:.2f}, "
        f"маржа {summary.margin_pct:.2f}%, hash {summary.audit_hash}, "
        f"{summary.elapsed_ms} мс"
    )
    for item in sorted(items, key=lambda i: i.gross_profit, reverse=True):
        print(
            f"  {item.sku:<7} {item.name[:28]:<28} выручка {item.revenue:>10.2f} "
            f"прибыль {item.gross_profit:>9.2f} маржа {item.margin_pct:>6.2f}% "
            f"обор. {item.turnover_days} дн. ABC {item.abc} [{item.status}]"
        )
    return 0

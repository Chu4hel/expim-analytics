"""Генерация автономного HTML-отчёта по юнит-экономике SKU.

Отчёт не требует сети и внешних библиотек: стили и SVG-диаграммы инлайн.
Источник данных — материализованная витрина `sku_economics` в SQLite и
журнал прогонов `logs/runs.csv` (PLogger).
"""

from __future__ import annotations

import csv
import html
from datetime import datetime
from pathlib import Path

from chutils.fs import atomic_write, ensure_dir

from . import settings, store

STATUS_CLASS = {
    "убыточный": "bad",
    "дефицит": "warn",
    "неликвид": "warn",
    "низкая маржа": "warn",
    "норма": "ok",
}

CSS = """
:root { --bg:#f4f6fa; --card:#fff; --ink:#1c2430; --muted:#5b6b7d; --line:#dde3ec;
        --brand:#2f5bff; --ok:#1e9e63; --warn:#c77700; --bad:#c0392b; }
* { box-sizing: border-box; }
body { margin:0; padding:32px; background:var(--bg); color:var(--ink);
       font:14px/1.5 "Segoe UI", Arial, sans-serif; }
h1 { margin:0 0 4px; font-size:24px; }
h2 { margin:32px 0 12px; font-size:17px; }
.sub { color:var(--muted); margin-bottom:24px; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; }
.kpi { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; }
.kpi .v { font-size:22px; font-weight:600; margin-top:4px; }
.kpi .l { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:18px; }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }
th, td { padding:8px 10px; border-bottom:1px solid var(--line); text-align:right; white-space:nowrap; }
th { background:#eef2f8; font-weight:600; font-size:12px; color:var(--muted); text-transform:uppercase; }
th:first-child, td:first-child, td.l, th.l { text-align:left; white-space:normal; }
tr:hover td { background:#f7f9fd; }
.badge { display:inline-block; padding:1px 8px; border-radius:10px; font-size:12px; font-weight:600; }
.badge.ok { background:#e3f5ec; color:var(--ok); }
.badge.warn { background:#fdf1dd; color:var(--warn); }
.badge.bad { background:#fbe6e3; color:var(--bad); }
.bar { height:10px; border-radius:5px; background:var(--brand); display:inline-block; vertical-align:middle; }
.bar.neg { background:var(--bad); }
.cols { display:grid; grid-template-columns:1fr 1fr; gap:18px; }
@media (max-width: 980px) { .cols { grid-template-columns:1fr; } }
.legend { color:var(--muted); font-size:12px; margin-top:8px; }
.note { margin-top:24px; color:var(--muted); font-size:12px; }
"""


def _money(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ") + " ₽"


def _pct(value: float) -> str:
    return f"{value:.1f}%"


def _bar_chart(items: list[dict], label_key: str, value_key: str) -> str:
    """Горизонтальная столбчатая диаграмма на инлайн-SVG."""
    rows = sorted(items, key=lambda r: r[value_key], reverse=True)
    if not rows:
        return "<p>Нет данных</p>"
    max_value = max(abs(r[value_key]) for r in rows) or 1.0
    width = 640
    label_w = 190
    bar_w = width - label_w - 90
    row_h = 26
    height = row_h * len(rows) + 8
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img">']
    for i, row in enumerate(rows):
        y = i * row_h + 6
        value = row[value_key]
        length = abs(value) / max_value * bar_w
        color = "#2f5bff" if value >= 0 else "#c0392b"
        label = html.escape(str(row[label_key]))
        if len(label) > 26:
            label = label[:25] + "…"
        parts.append(
            f'<text x="0" y="{y + 14}" font-size="12" fill="#1c2430">{label}</text>'
            f'<rect x="{label_w}" y="{y + 3}" width="{length:.1f}" height="14" rx="4" fill="{color}"/>'
            f'<text x="{label_w + length + 6:.1f}" y="{y + 14}" font-size="12" fill="#5b6b7d">'
            f"{value:,.0f}</text>".replace(",", " ")
        )
    parts.append("</svg>")
    return "".join(parts)


def _read_runs(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _load_data() -> tuple[list[dict], list[dict], dict[str, str]]:
    conn = store.connect()
    try:
        items = store.fetch_economics(conn)
        meta = store.get_meta(conn)
    finally:
        conn.close()
    return items, _read_runs(settings.runs_log_path()), meta


def _render(items: list[dict], runs: list[dict], meta: dict[str, str]) -> str:
    revenue = sum(i["revenue"] for i in items)
    gross_profit = sum(i["gross_profit"] for i in items)
    margin = gross_profit / revenue * 100 if revenue else 0.0
    stock_value = sum(i["stock_value"] or 0.0 for i in items)
    problem = [i for i in items if i["status"] != "норма"]
    generated = datetime.now().strftime("%d.%m.%Y %H:%M")

    cards = [
        ("Выручка до возвратов (Ozon + WB)", _money(revenue)),
        ("Валовая прибыль", _money(gross_profit)),
        ("Валовая маржа", _pct(margin)),
        ("SKU в расчёте", str(len(items))),
        ("Стоимость остатков", _money(stock_value)),
        ("Требуют внимания", str(len(problem))),
    ]
    kpis = "".join(
        f'<div class="kpi"><div class="l">{html.escape(l)}</div><div class="v">{html.escape(v)}</div></div>'
        for l, v in cards
    )

    # Таблица SKU
    ordered = sorted(items, key=lambda i: i["gross_profit"], reverse=True)
    body = []
    for i in ordered:
        cls = STATUS_CLASS.get(i["status"], "warn")
        turnover = "—" if i["turnover_days"] is None else f"{i['turnover_days']:.1f}"
        body.append(
            "<tr>"
            f'<td class="l"><b>{html.escape(i["sku"])}</b><br><span style="color:#5b6b7d">{html.escape(i["name"])}</span></td>'
            f'<td class="l">{html.escape(i["category"])}</td>'
            f'<td>{i["units"]}</td>'
            f'<td>{_money(i["revenue"])}</td>'
            f'<td>{_money(i["cogs"])}</td>'
            f'<td>{_money(i["fees"])}</td>'
            f'<td>{_money(i["gross_profit"])}</td>'
            f'<td>{_pct(i["margin_pct"])}</td>'
            f'<td>{i["stock_qty"]}</td>'
            f'<td>{turnover}</td>'
            f'<td>{i["abc"]}</td>'
            f'<td class="l"><span class="badge {cls}">{html.escape(i["status"])}</span></td>'
            "</tr>"
        )

    # Проблемные зоны
    problem_rows = "".join(
        "<li><b>{}</b> — {} (маржа {}, оборачиваемость {} дн.)</li>".format(
            html.escape(i["sku"]),
            html.escape(i["status"]),
            _pct(i["margin_pct"]),
            "—" if i["turnover_days"] is None else f"{i['turnover_days']:.0f}",
        )
        for i in sorted(problem, key=lambda i: i["gross_profit"])
    ) or "<li>Проблемных SKU нет</li>"

    # Каналы
    ozon = sum(i["revenue_ozon"] for i in items)
    wb = sum(i["revenue_wb"] for i in items)
    channels = (
        f"<p>Ozon: <b>{_money(ozon)}</b> ({_pct(ozon / revenue * 100 if revenue else 0)})<br>"
        f"Wildberries: <b>{_money(wb)}</b> ({_pct(wb / revenue * 100 if revenue else 0)})</p>"
        if revenue
        else "<p>Нет продаж</p>"
    )

    # История прогонов
    if runs:
        run_rows = "".join(
            "<tr><td class=\"l\">{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td class=\"l\"><code>{}</code></td></tr>".format(
                html.escape(r.get("timestamp", "")[:19].replace("T", " ")),
                html.escape(r.get("run_id", "")),
                html.escape(r.get("sku_count", "")),
                _money(float(r.get("revenue", 0) or 0)),
                html.escape(r.get("margin_pct", "")),
                html.escape(r.get("elapsed_ms", "")),
                html.escape(r.get("audit_hash", "")),
            )
            for r in runs[-5:]
        )
        runs_block = (
            "<table><thead><tr><th class=\"l\">Когда</th><th class=\"l\">run_id</th><th>SKU</th>"
            "<th>Выручка до возвратов</th><th>Маржа, %</th><th>Время, мс</th><th class=\"l\">audit_hash</th></tr></thead>"
            f"<tbody>{run_rows}</tbody></table>"
        )
    else:
        runs_block = "<p>Журнал прогонов пока пуст — выполните <code>expim recalc</code>.</p>"

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EXPIM Analytics — юнит-экономика SKU</title>
<style>{CSS}</style>
</head>
<body>
<h1>EXPIM Analytics — эффективность товаров</h1>
<div class="sub">Юнит-экономика SKU по продажам Ozon и Wildberries, закупкам и остаткам.
Период: {settings.period_days()} дней. Сформировано {generated}.</div>

<div class="kpis">{kpis}</div>

<h2>Экономика по SKU</h2>
<div class="card" style="overflow-x:auto">
<table>
<thead><tr>
<th class="l">Товар</th><th class="l">Категория</th><th>Штук (нетто)</th><th>Выручка до возвратов</th>
<th>Себест.</th><th>Удержания и возвраты</th><th>Валовая прибыль</th>
<th>Маржа</th><th>Остаток</th><th>Оборот, дн.</th><th>ABC</th><th class="l">Статус</th>
</tr></thead>
<tbody>{''.join(body)}</tbody>
</table>
<div class="legend">Выручка — валовая, до возвратов; штук — нетто за вычетом возвратов.
Колонка «Удержания и возвраты» включает комиссии, логистику, эквайринг, хранение и возвращённую сумму денег.
Валовая прибыль = выручка до возвратов − себестоимость (средневзвешенная по закупкам) − удержания и возвраты.
Оборачиваемость = остаток / среднесуточные продажи за период.</div>
</div>

<div class="cols" style="margin-top:18px">
<div class="card"><h3 style="margin-top:0">Валовая прибыль по SKU, ₽</h3>{_bar_chart(items, "sku", "gross_profit")}</div>
<div class="card"><h3 style="margin-top:0">Структура выручки до возвратов по каналам</h3>{channels}
<h3>Требуют внимания</h3><ul>{problem_rows}</ul></div>
</div>

<h2>История прогонов (PLogger)</h2>
<div class="card" style="overflow-x:auto">{runs_block}</div>

<div class="note">Источник: SQLite-хранилище <code>{html.escape(str(settings.db_path()))}</code>,
витрина <code>sku_economics</code>. Отбраковано строк при загрузке: {html.escape(meta.get("rejected_rows", "0"))}.
Отчёт автономный: открывается в браузере без сети и сервера.</div>
</body>
</html>
"""


def build_html_report(output_path: Path | None = None) -> Path:
    """Строит HTML-отчёт из витрины `sku_economics` и возвращает путь к файлу.

    Args:
        output_path: Путь к файлу отчёта; по умолчанию reports/unit-economics.html.

    Returns:
        Путь к сохранённому HTML-файлу.

    Raises:
        RuntimeError: Если витрина `sku_economics` пуста.
    """
    items, runs, meta = _load_data()
    if not items:
        raise RuntimeError("Витрина sku_economics пуста — сначала выполните expim load и expim recalc")
    if output_path is None:
        output_path = settings.reports_dir() / "unit-economics.html"
    ensure_dir(output_path.parent)
    atomic_write(output_path, _render(items, runs, meta), encoding="utf-8")
    return output_path

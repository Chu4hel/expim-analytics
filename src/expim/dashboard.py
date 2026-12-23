"""Streamlit-витрина EXPIM Analytics: юнит-экономика товаров.

Запуск: `python -m streamlit run src/expim/dashboard.py`
Читает материализованную витрину `sku_economics` из SQLite (её наполняет
`expim recalc`); кнопки в сайдбаре запускают загрузку и пересчёт.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# Позволяет запускать `streamlit run src/expim/dashboard.py` без установки пакета

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

from expim import report, runs, settings, store  # noqa: E402
from expim.pipeline import load_data, recalc  # noqa: E402

st.set_page_config(page_title="EXPIM Analytics — юнит-экономика", layout="wide")

STATUS_ICON = {"норма": "🟢", "дефицит": "🟠", "неликвид": "🟠", "низкая маржа": "🟡", "убыточный": "🔴"}


def _load_economics() -> pd.DataFrame:
    conn = store.connect()
    try:
        rows = store.fetch_economics(conn)
    finally:
        conn.close()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    return df.sort_values("gross_profit", ascending=False).reset_index(drop=True)


def _money(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ") + " ₽"


st.title("EXPIM Analytics — эффективность товаров")
st.caption(
    f"Юнит-экономика по каналам Ozon и Wildberries · период {settings.period_days()} дней · "
    f"единое хранилище `{settings.db_path().name}`"
)

with st.sidebar:
    st.header("Управление данными")
    if st.button("1. Загрузить выгрузки", width="stretch"):
        with st.spinner("Загружаю purchases / ozon / wb / stock…"):
            load_data()
        st.success("Данные загружены")
        st.rerun()
    if st.button("2. Пересчитать юнит-экономику", width="stretch"):
        with st.spinner("Считаю маржу, оборачиваемость, ABC…"):
            recalc()
        st.success("Пересчёт выполнен, прогон записан в PLogger")
        st.rerun()
    if st.button("3. Собрать HTML-отчёт", width="stretch"):
        st.success(f"Отчёт: {report.build_html_report()}")
    st.divider()
    st.caption("Та же логика, что в CLI: `python -m expim load | recalc | report`")

df = _load_economics()
if df.empty:
    st.info("Витрина пуста. Нажмите «Загрузить выгрузки», затем «Пересчитать юнит-экономику».")
    st.stop()

# ── Сводные показатели ────────────────────────────────────────────────────────

revenue = float(df["revenue"].sum())
gross_profit = float(df["gross_profit"].sum())
stock_value = float(df["stock_value"].sum())
problem_count = int((df["status"] != "норма").sum())

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Выручка до возвратов", _money(revenue))
c2.metric("Валовая прибыль", _money(gross_profit))
c3.metric("Валовая маржа", f"{gross_profit / revenue * 100:.1f}%" if revenue else "—")
c4.metric("Стоимость остатков", _money(stock_value))
c5.metric("Требуют внимания", f"{problem_count} из {len(df)}")

# ── Фильтры ───────────────────────────────────────────────────────────────────
st.subheader("SKU")
f1, f2, f3 = st.columns([2, 2, 2])
statuses = f1.multiselect("Статус", sorted(df["status"].unique()), default=[])
categories = f2.multiselect("Категория", sorted(df["category"].unique()), default=[])
abc = f3.multiselect("ABC-класс", sorted(df["abc"].unique()), default=[])
search = st.text_input("Поиск по артикулу или названию", placeholder="например, HD-001 или худи")

view = df.copy()
if statuses:
    view = view[view["status"].isin(statuses)]
if categories:
    view = view[view["category"].isin(categories)]
if abc:
    view = view[view["abc"].isin(abc)]
if search:
    mask = view["sku"].str.contains(search, case=False, regex=False, na=False) | view["name"].str.contains(
        search, case=False, regex=False, na=False
    )
    view = view[mask]

money_cols = ["revenue", "revenue_ozon", "revenue_wb", "avg_unit_cost", "cogs", "fees", "gross_profit", "profit_per_unit", "stock_value"]
table = view[
    [
        "sku", "name", "category", "abc", "status", "units", "revenue", "revenue_ozon", "revenue_wb",
        "avg_unit_cost", "cogs", "fees", "gross_profit", "margin_pct", "profit_per_unit",
        "stock_qty", "stock_value", "turnover_days",
    ]
].copy()
table["status"] = table["status"].map(lambda s: f"{STATUS_ICON.get(s, '')} {s}")
st.dataframe(
    table,
    width="stretch",
    hide_index=True,
    column_config={
        "sku": "Артикул",
        "name": "Товар",
        "category": "Категория",
        "abc": "ABC",
        "status": "Статус",
        "units": st.column_config.NumberColumn("Штук (нетто)", format="%d"),
        "revenue": st.column_config.NumberColumn("Выручка до возвратов, ₽", format="%.0f"),
        "revenue_ozon": st.column_config.NumberColumn("Ozon до возвратов, ₽", format="%.0f"),
        "revenue_wb": st.column_config.NumberColumn("WB до возвратов, ₽", format="%.0f"),
        "avg_unit_cost": st.column_config.NumberColumn("Себест. / шт, ₽", format="%.2f"),
        "cogs": st.column_config.NumberColumn("Себестоимость, ₽", format="%.0f"),
        "fees": st.column_config.NumberColumn("Удержания и возвраты, ₽", format="%.0f"),
        "gross_profit": st.column_config.NumberColumn("Валовая прибыль, ₽", format="%.0f"),
        "margin_pct": st.column_config.NumberColumn("Маржа, %", format="%.1f"),
        "profit_per_unit": st.column_config.NumberColumn("Прибыль / шт, ₽", format="%.1f"),
        "stock_qty": st.column_config.NumberColumn("Остаток, шт", format="%d"),
        "stock_value": st.column_config.NumberColumn("Остатки, ₽", format="%.0f"),
        "turnover_days": st.column_config.NumberColumn("Оборот, дн.", format="%.1f"),
    },
)
st.caption(
    "Выручка — до возвратов; штук для Ozon «Начисления» — нетто за вычетом возвратов. "
    "«Удержания и возвраты» включают комиссии, логистику, эквайринг, хранение и возвращённую сумму денег."
)

st.subheader("Динамика и структура")
left, right = st.columns(2)
with left:
    st.caption("Валовая прибыль по SKU, ₽")
    st.bar_chart(view.set_index("sku")["gross_profit"])
with right:
    st.caption("Выручка до возвратов по каналам: Ozon и Wildberries")
    channels = pd.DataFrame(
        {"Ozon": [view["revenue_ozon"].sum()], "Wildberries": [view["revenue_wb"].sum()]},
        index=["Выручка до возвратов"],
    )
    st.bar_chart(channels.T)

st.subheader("Проблемные SKU")
problems = view[view["status"] != "норма"][["sku", "name", "status", "margin_pct", "turnover_days", "stock_qty", "gross_profit"]]
if problems.empty:
    st.success("Все SKU в пределах целевых показателей")
else:
    st.warning(f"Отклонения по {len(problems)} SKU — обратите внимание на остатки и маржу")
    st.dataframe(problems, width="stretch", hide_index=True)

# ── История прогонов из PLogger ──────────────────────────────────────────────
st.subheader("История прогонов (PLogger)")
runs_log = settings.runs_log_path()
if not runs_log.exists():
    st.caption("Прогонов ещё не было — нажмите «Пересчитать юнит-экономику».")
else:
    history = pd.read_csv(runs_log)
    if history.empty:
        st.caption("Журнал прогонов пуст — нажмите «Пересчитать юнит-экономику».")
    else:
        st.dataframe(history.tail(10).iloc[::-1], width="stretch", hide_index=True)

"""Проверка Streamlit-витрины без браузера через AppTest."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

DASHBOARD = Path(__file__).resolve().parents[1] / "src" / "expim" / "dashboard.py"


def test_dashboard_renders_economics(computed):
    at = AppTest.from_file(str(DASHBOARD), default_timeout=90).run()
    assert not at.exception
    assert not at.error
    assert at.title[0].value == "EXPIM Analytics — эффективность товаров"

    metrics = {metric.label: metric.value for metric in at.metric}
    assert metrics["Выручка до возвратов"] == "3 800 ₽"
    assert metrics["Валовая прибыль"] == "1 520 ₽"
    assert metrics["Валовая маржа"] == "40.0%"
    assert metrics["Стоимость остатков"] == "5 800 ₽"
    assert metrics["Требуют внимания"] == "2 из 3"
    assert len(at.dataframe) == 3

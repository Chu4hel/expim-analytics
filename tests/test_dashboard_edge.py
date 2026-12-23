"""Граничные сценарии Streamlit-витрины: пустое хранилище, фильтры, кнопки."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from expim import settings

DASHBOARD = Path(__file__).resolve().parents[1] / "src" / "expim" / "dashboard.py"


def _app() -> AppTest:
    at = AppTest.from_file(str(DASHBOARD), default_timeout=90).run()
    assert not at.exception
    return at


def test_dashboard_empty_storage_shows_info_and_stops(isolated):
    at = _app()

    assert at.info[0].value.startswith("Витрина пуста")
    assert len(at.metric) == 0
    assert len(at.dataframe) == 0


def test_dashboard_filters_by_status_and_keeps_history(computed):
    at = _app()
    at.multiselect[0].set_value(["убыточный"]).run()
    assert not at.exception

    assert at.multiselect[0].value == ["убыточный"]
    assert at.dataframe[0].value["sku"].tolist() == ["B-2"]
    assert at.dataframe[1].value["sku"].tolist() == ["B-2"]
    assert at.warning[0].value == (
        "Отклонения по 1 SKU — обратите внимание на остатки и маржу"
    )
    assert len(at.dataframe) == 3  # витрина, проблемные SKU и история прогонов


def test_dashboard_filters_by_category_and_abc(computed):
    at = _app()
    at.multiselect[1].set_value(["Аксессуары"]).run()
    assert not at.exception
    assert at.dataframe[0].value["sku"].tolist() == ["B-2"]

    at.multiselect[1].set_value(["Одежда"]).run()
    at.multiselect[2].set_value(["A"]).run()
    assert not at.exception
    assert at.multiselect[2].value == ["A"]
    assert at.dataframe[0].value["sku"].tolist() == ["A-1"]


def test_dashboard_search_is_case_insensitive_and_reports_all_normal(computed):
    at = _app()
    at.text_input[0].set_value("худи").run()
    assert not at.exception

    assert at.dataframe[0].value["sku"].tolist() == ["A-1"]
    assert len(at.dataframe) == 2  # витрина и история, проблемных SKU нет
    assert at.success[0].value == "Все SKU в пределах целевых показателей"


@pytest.mark.parametrize("query", ["(", "[", "+", "*", "?", "."])
def test_dashboard_search_handles_regex_special_chars(computed, query):
    at = _app()
    at.text_input[0].set_value(query).run()

    assert not at.exception
    assert at.text_input[0].value == query
    assert at.dataframe[0].value.empty


def test_dashboard_report_button_builds_html(computed):
    at = _app()
    at.button[2].click().run()
    assert not at.exception

    assert any(msg.value.startswith("Отчёт: ") for msg in at.success)
    report_path = settings.reports_dir() / "unit-economics.html"
    assert report_path.exists()
    assert "EXPIM Analytics — эффективность товаров" in report_path.read_text(
        encoding="utf-8"
    )


def test_dashboard_without_runs_log_shows_caption(computed):
    settings.runs_log_path().unlink()
    at = _app()

    assert any(caption.value.startswith("Прогонов ещё не было") for caption in at.caption)
    assert len(at.dataframe) == 2

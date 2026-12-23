"""Настройки: fallback-значения, переопределение из config.yml и пути."""

from pathlib import Path

import pytest

from expim import settings


@pytest.mark.parametrize(
    ("func", "fallback", "relative"),
    [
        (settings.raw_dir, "data/raw", "data/raw"),
        (settings.db_path, "data/expim.db", "data/expim.db"),
        (settings.reports_dir, "reports", "reports"),
        (settings.runs_log_path, "logs/runs.csv", "logs/runs.csv"),
        (settings.audit_log_path, "logs/audit.jsonl", "logs/audit.jsonl"),
    ],
)
def test_path_fallback_is_relative_to_project_root(func, fallback, relative, monkeypatch):
    calls = []

    def fake(section, key, fallback=None):
        calls.append((section, key))
        return fallback

    monkeypatch.setattr(settings, "get_config_value", fake)
    assert func() == settings.PROJECT_ROOT / relative
    assert calls and all(section == "Paths" for section, _ in calls)


def test_absolute_path_is_not_prefixed(tmp_path, monkeypatch):
    target = tmp_path / "custom.db"
    monkeypatch.setattr(settings, "get_config_value", lambda *a, **k: str(target))
    assert settings.db_path() == target


@pytest.mark.parametrize(
    ("func", "helper", "default", "section", "key"),
    [
        (settings.period_days, "get_config_int", 90, "App", "period_days"),
        (settings.runs_max_entries, "get_config_int", 200, "Analytics", "runs_max_entries"),
        (settings.target_margin_pct, "get_config_float", 15.0, "Analytics", "target_margin_pct"),
        (settings.illiquid_turnover_days, "get_config_float", 60.0, "Analytics", "illiquid_turnover_days"),
        (settings.deficit_turnover_days, "get_config_float", 7.0, "Analytics", "deficit_turnover_days"),
        (settings.abc_a_share, "get_config_float", 80.0, "Analytics", "abc_a_share"),
        (settings.abc_b_share, "get_config_float", 95.0, "Analytics", "abc_b_share"),
        (settings.file_logging, "get_config_boolean", True, "Logging", "file_logging"),
    ],
)
def test_numeric_and_boolean_fallbacks(func, helper, default, section, key, monkeypatch):
    calls = []

    def fake(sec, name, fallback=None):
        calls.append((sec, name, fallback))
        return fallback

    monkeypatch.setattr(settings, helper, fake)
    assert func() == default
    assert calls == [(section, key, default)]


def test_configured_values_override_defaults(monkeypatch):
    values = {
        ("App", "period_days"): 30,
        ("Logging", "level"): "DEBUG",
        ("Logging", "file_logging"): False,
        ("Analytics", "target_margin_pct"): 22.5,
        ("Analytics", "illiquid_turnover_days"): 45.0,
        ("Analytics", "deficit_turnover_days"): 5.0,
        ("Analytics", "abc_a_share"): 70.0,
        ("Analytics", "abc_b_share"): 90.0,
        ("Analytics", "runs_max_entries"): 12,
    }
    monkeypatch.setattr(settings, "get_config_value", lambda s, k, fallback=None: values.get((s, k), fallback))
    monkeypatch.setattr(settings, "get_config_int", lambda s, k, fallback=None: values.get((s, k), fallback))
    monkeypatch.setattr(settings, "get_config_float", lambda s, k, fallback=None: values.get((s, k), fallback))
    monkeypatch.setattr(settings, "get_config_boolean", lambda s, k, fallback=None: values.get((s, k), fallback))

    assert settings.period_days() == 30
    assert settings.log_level() == "DEBUG"
    assert settings.file_logging() is False
    assert settings.target_margin_pct() == 22.5
    assert settings.illiquid_turnover_days() == 45.0
    assert settings.deficit_turnover_days() == 5.0
    assert settings.abc_a_share() == 70.0
    assert settings.abc_b_share() == 90.0
    assert settings.runs_max_entries() == 12


def test_log_level_fallback_is_string(monkeypatch):
    monkeypatch.setattr(settings, "get_config_value", lambda s, k, fallback=None: fallback)
    assert settings.log_level() == "INFO"
    assert isinstance(settings.log_level(), str)


def test_sample_generator_period_matches_config():
    import importlib.util

    script = settings.PROJECT_ROOT / "scripts" / "generate_sample_data.py"
    spec = importlib.util.spec_from_file_location("generate_sample_data", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.PERIOD_DAYS == settings.period_days()

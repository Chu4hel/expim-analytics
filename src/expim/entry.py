"""Диспетчер CLI `expim <команда>`.

Живёт в отдельном модуле (а не в `cli.py`/`__main__`), потому что
`chutils.cli_command` проверяет имя модуля вызывающего кадра: вызов из
`__main__` запускает собственный парсер команды, и позиционный аргумент
команды был бы разобран дважды.
"""

from __future__ import annotations

import argparse

from . import pipeline

COMMANDS = ("load", "recalc", "report")


def build_parser() -> argparse.ArgumentParser:
    """Создаёт парсер команд CLI.

    Returns:
        Настроенный ArgumentParser с командами load/recalc/report.
    """
    parser = argparse.ArgumentParser(
        prog="expim", description="EXPIM Analytics — прототип модуля юнит-экономики"
    )
    parser.add_argument("command", choices=COMMANDS, help="load | recalc | report")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Выполняет выбранную CLI-команду.

    Args:
        argv: Аргументы командной строки без имени программы.

    Returns:
        Код завершения команды.
    """
    args = build_parser().parse_args(argv)
    if args.command == "load":
        return pipeline.load_data()
    if args.command == "recalc":
        return pipeline.recalc()
    from .report import build_html_report

    print(f"HTML-отчёт сохранён: {build_html_report()}")
    return 0

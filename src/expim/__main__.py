"""Запуск CLI как пакета: `python -m expim <команда>`."""

from __future__ import annotations

import sys

from .entry import main

if __name__ == "__main__":
    sys.exit(main())

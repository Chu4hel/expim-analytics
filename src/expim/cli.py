"""Запуск CLI: `python -m expim.cli <команда>` или entry point `expim`."""

from __future__ import annotations

import sys

from .entry import main

if __name__ == "__main__":
    sys.exit(main())

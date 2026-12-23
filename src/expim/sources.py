"""Перечисление каналов продаж."""

from __future__ import annotations

from enum import Enum


class Source(str, Enum):
    """Канал продаж."""

    ozon = "ozon"
    wb = "wb"

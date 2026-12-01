"""Запись замеров в CSV."""

from __future__ import annotations

# Python modules
import csv
import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

# Local modules
from taxi_price_tracker.client import Quote

#: Колонки ``prices.csv``. Трекер на claude.ai читает файл по этим именам.
FIELDS = ("ts", "date", "dow", "hour", "route", "class", "tariff", "price", "currency")


def quote_to_row(quote: Quote, measured_at: datetime) -> dict[str, Any]:
    """Превращает цену в строку CSV.

    Args:
        quote: Цена тарифа.
        measured_at: Время замера (локальное).

    Returns:
        Словарь с ключами из :data:`FIELDS`.
    """
    return {
        "ts": int(measured_at.timestamp() * 1000),
        "date": measured_at.strftime("%Y-%m-%d %H:%M"),
        "dow": measured_at.weekday(),
        "hour": measured_at.hour,
        "route": quote.route,
        "class": quote.tariff_class,
        "tariff": quote.tariff,
        "price": quote.price,
        "currency": quote.currency,
    }


def append_quotes(path: Path, quotes: Iterable[Quote], measured_at: datetime) -> int:
    """Дописывает цены в CSV, создавая файл с заголовком при первом запуске.

    Args:
        path: Путь к ``prices.csv``.
        quotes: Цены для записи.
        measured_at: Время замера.

    Returns:
        Сколько строк записано.
    """
    rows = [quote_to_row(q, measured_at) for q in quotes]
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def save_json(path: Path, data: dict[str, Any]) -> None:
    """Сохраняет словарь в JSON (для отладки последнего ответа сайта).

    Args:
        path: Куда сохранить.
        data: Что сохранить.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

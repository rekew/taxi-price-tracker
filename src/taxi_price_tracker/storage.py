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

#: Колонки файлов замеров. Трекер на claude.ai читает файл по этим именам.
FIELDS = ("ts", "date", "dow", "hour", "route", "class", "tariff", "price", "currency")

#: Имя файла за один день: ``prices_2026-12-02.csv``.
DAILY_FILE_TEMPLATE = "prices_{date:%Y-%m-%d}.csv"


def daily_path(data_dir: Path, measured_at: datetime) -> Path:
    """Возвращает файл замеров за день, к которому относится ``measured_at``.

    Каждый календарный день пишется в свой файл: первый замер нового дня
    создаёт новый файл, остальные замеры того же дня дописываются в него.

    Args:
        data_dir: Папка с файлами замеров.
        measured_at: Время замера (локальное).

    Returns:
        Путь вида ``data_dir/prices_2026-12-02.csv``.
    """
    return data_dir / DAILY_FILE_TEMPLATE.format(date=measured_at)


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


def append_quotes(data_dir: Path, quotes: Iterable[Quote], measured_at: datetime) -> Path | None:
    """Дописывает цены в файл за день замера.

    Если файла за этот день ещё нет, он создаётся с заголовком; если есть,
    строки добавляются в конец.

    Args:
        data_dir: Папка с файлами замеров.
        quotes: Цены для записи.
        measured_at: Время замера; по нему выбирается файл.

    Returns:
        Путь к файлу, куда записаны цены, или ``None``, если писать было нечего.
    """
    rows = [quote_to_row(q, measured_at) for q in quotes]
    if not rows:
        return None
    path = daily_path(data_dir, measured_at)
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)
    return path


def save_json(path: Path, data: dict[str, Any]) -> None:
    """Сохраняет словарь в JSON (для отладки последнего ответа сайта).

    Args:
        path: Куда сохранить.
        data: Что сохранить.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

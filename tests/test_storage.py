"""Тесты записи замеров в CSV."""

# Python modules
import csv
from datetime import datetime
from pathlib import Path

# Local modules
from taxi_price_tracker.client import Quote
from taxi_price_tracker.storage import FIELDS, append_quotes

QUOTE = Quote(
    route="A → B",
    tariff_class="econom",
    tariff="Эконом",
    price=920.0,
    currency="KZT",
    is_minimum=False,
)


def test_header_written_once(tmp_path: Path) -> None:
    """Заголовок пишется только при создании файла, строки дописываются."""
    path = tmp_path / "data" / "prices.csv"
    moment = datetime(2026, 12, 2, 8, 30)  # среда

    assert append_quotes(path, [QUOTE], moment) == 1
    assert append_quotes(path, [QUOTE], moment) == 1

    with path.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert tuple(rows[0]) == FIELDS
    assert len(rows) == 2
    assert rows[0]["dow"] == "2"
    assert rows[0]["hour"] == "8"
    assert rows[0]["tariff"] == "Эконом"


def test_nothing_to_write(tmp_path: Path) -> None:
    """Пустой список не создаёт файл."""
    path = tmp_path / "prices.csv"

    assert append_quotes(path, [], datetime(2026, 12, 2)) == 0
    assert not path.exists()

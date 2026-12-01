"""Тесты записи замеров в файлы по дням."""

# Python modules
import csv
from datetime import datetime
from pathlib import Path

# Local modules
from taxi_price_tracker.client import Quote
from taxi_price_tracker.storage import FIELDS, append_quotes, daily_path

QUOTE = Quote(
    route="A → B",
    tariff_class="econom",
    tariff="Эконом",
    price=920.0,
    currency="KZT",
    is_minimum=False,
)


def _read(path: Path) -> list[dict[str, str]]:
    """Читает CSV в список строк-словарей."""
    with path.open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


def test_daily_path_uses_date() -> None:
    """Имя файла строится из даты замера."""
    path = daily_path(Path("data"), datetime(2026, 12, 2, 23, 59))

    assert path == Path("data/prices_2026-12-02.csv")


def test_same_day_appends_to_one_file(tmp_path: Path) -> None:
    """Замеры одного дня идут в один файл, заголовок пишется один раз."""
    first = append_quotes(tmp_path, [QUOTE], datetime(2026, 12, 2, 8, 30))
    second = append_quotes(tmp_path, [QUOTE], datetime(2026, 12, 2, 9, 0))

    assert first is not None
    assert first == second == tmp_path / "prices_2026-12-02.csv"
    rows = _read(first)
    assert tuple(rows[0]) == FIELDS
    assert [r["hour"] for r in rows] == ["8", "9"]
    assert rows[0]["dow"] == "2"  # среда
    assert rows[0]["tariff"] == "Эконом"


def test_new_day_opens_new_file(tmp_path: Path) -> None:
    """Первый замер после полуночи создаёт новый файл, старый не трогается."""
    evening = append_quotes(tmp_path, [QUOTE], datetime(2026, 12, 2, 23, 45))
    night = append_quotes(tmp_path, [QUOTE], datetime(2026, 12, 3, 0, 15))

    assert evening is not None
    assert night is not None
    assert evening == tmp_path / "prices_2026-12-02.csv"
    assert night == tmp_path / "prices_2026-12-03.csv"
    assert len(_read(evening)) == 1
    assert len(_read(night)) == 1
    assert tuple(_read(night)[0]) == FIELDS


def test_nothing_to_write(tmp_path: Path) -> None:
    """Пустой список не создаёт файл."""
    assert append_quotes(tmp_path, [], datetime(2026, 12, 2)) is None
    assert list(tmp_path.iterdir()) == []

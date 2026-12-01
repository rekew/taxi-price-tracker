"""Тесты чтения и проверки ``config.json``."""

# Python modules
import json
from pathlib import Path
from typing import Any

# Third-party modules
import pytest

# Local modules
from taxi_price_tracker.config import DEFAULT_CLASSES, ConfigError, load_config


def _write(tmp_path: Path, data: dict[str, Any]) -> Path:
    """Сохраняет настройки во временный файл и возвращает путь."""
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_load_valid_config(tmp_path: Path) -> None:
    """Корректный файл читается, классы по умолчанию подставляются."""
    path = _write(
        tmp_path,
        {"routes": [{"name": " Дом → Работа ", "from": [76.9, 43.2], "to": [76.8, 43.3]}]},
    )

    config = load_config(path)

    assert config.classes == DEFAULT_CLASSES
    assert config.routes[0].name == "Дом → Работа"
    assert config.routes[0].origin == (76.9, 43.2)


def test_missing_file(tmp_path: Path) -> None:
    """Нет файла — понятная ошибка с подсказкой."""
    with pytest.raises(ConfigError, match=r"config\.example\.json"):
        load_config(tmp_path / "config.json")


@pytest.mark.parametrize(
    "route",
    [
        {"name": "x", "from": [76.9], "to": [76.8, 43.3]},
        {"name": "x", "from": [200, 43.2], "to": [76.8, 43.3]},
        {"name": "x", "from": ["76.9", "43.2"], "to": [76.8, 43.3]},
        {"name": "", "from": [76.9, 43.2], "to": [76.8, 43.3]},
    ],
)
def test_invalid_route(tmp_path: Path, route: dict[str, Any]) -> None:
    """Неверные координаты или пустое название отклоняются."""
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, {"routes": [route]}))


def test_no_routes(tmp_path: Path) -> None:
    """Без маршрутов работать не с чем."""
    with pytest.raises(ConfigError, match="routes"):
        load_config(_write(tmp_path, {"routes": []}))

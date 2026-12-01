"""Загрузка и проверка настроек из ``config.json``."""

from __future__ import annotations

# Python modules
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_SITE = "https://taxi.yandex.kz/ru_kz/"
DEFAULT_API = "https://ya-authproxy.taxi.yandex.kz"
DEFAULT_CLASSES = ("econom", "business", "comfortplus")

type Coordinates = tuple[float, float]


class ConfigError(Exception):
    """В файле настроек ошибка: нет поля, неверный тип или координаты."""


@dataclass(frozen=True, slots=True)
class Route:
    """Маршрут, цену которого нужно отслеживать.

    Attributes:
        name: Название маршрута, попадает в CSV и в отчёты.
        origin: Точка посадки, ``(долгота, широта)``.
        destination: Точка назначения, ``(долгота, широта)``.
    """

    name: str
    origin: Coordinates
    destination: Coordinates


@dataclass(frozen=True, slots=True)
class Config:
    """Настройки сборщика.

    Attributes:
        site: Страница заказа Яндекс Go, на которой открывается сессия.
        api: Адрес внутреннего API сайта.
        classes: Коды тарифов, которые нужно записывать.
        routes: Маршруты для замеров.
    """

    site: str
    api: str
    classes: tuple[str, ...]
    routes: tuple[Route, ...]


def _parse_coordinates(value: Any, where: str) -> Coordinates:
    """Проверяет и возвращает пару ``[долгота, широта]``.

    Args:
        value: Значение из JSON.
        where: Описание поля для текста ошибки.

    Returns:
        Координаты в виде кортежа ``(долгота, широта)``.

    Raises:
        ConfigError: Если это не пара чисел в допустимых пределах.
    """
    if (
        not isinstance(value, list)
        or len(value) != 2  # noqa: PLR2004 - пара координат
        or not all(isinstance(v, int | float) for v in value)
    ):
        msg = f"{where}: ожидается [долгота, широта], получено {value!r}"
        raise ConfigError(msg)
    lon, lat = float(value[0]), float(value[1])
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):  # noqa: PLR2004 - границы координат
        msg = f"{where}: координаты вне допустимых пределов: {value!r}"
        raise ConfigError(msg)
    return lon, lat


def _parse_route(raw: Any, index: int) -> Route:
    """Собирает :class:`Route` из одного элемента списка ``routes``.

    Args:
        raw: Элемент списка из JSON.
        index: Порядковый номер маршрута, для текста ошибки.

    Returns:
        Проверенный маршрут.

    Raises:
        ConfigError: Если не хватает полей или они неверного вида.
    """
    where = f"routes[{index}]"
    if not isinstance(raw, dict):
        msg = f"{where}: ожидается объект с полями name, from, to"
        raise ConfigError(msg)
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        msg = f"{where}.name: нужно непустое название маршрута"
        raise ConfigError(msg)
    return Route(
        name=name.strip(),
        origin=_parse_coordinates(raw.get("from"), f"{where}.from"),
        destination=_parse_coordinates(raw.get("to"), f"{where}.to"),
    )


def load_config(path: Path) -> Config:
    """Читает и проверяет файл настроек.

    Args:
        path: Путь к ``config.json``.

    Returns:
        Проверенные настройки.

    Raises:
        ConfigError: Если файла нет, он не JSON или в нём ошибки.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        msg = f"Нет файла настроек {path}. Скопируйте config.example.json в config.json."
        raise ConfigError(msg) from exc
    except json.JSONDecodeError as exc:
        msg = f"{path}: это не корректный JSON ({exc})"
        raise ConfigError(msg) from exc

    routes = raw.get("routes")
    if not isinstance(routes, list) or not routes:
        msg = "routes: нужен хотя бы один маршрут"
        raise ConfigError(msg)
    classes = raw.get("classes", list(DEFAULT_CLASSES))
    if not isinstance(classes, list) or not all(isinstance(c, str) for c in classes):
        msg = 'classes: ожидается список кодов тарифов, например ["econom"]'
        raise ConfigError(msg)

    return Config(
        site=str(raw.get("site", DEFAULT_SITE)),
        api=str(raw.get("api", DEFAULT_API)).rstrip("/"),
        classes=tuple(classes),
        routes=tuple(_parse_route(r, i) for i, r in enumerate(routes)),
    )

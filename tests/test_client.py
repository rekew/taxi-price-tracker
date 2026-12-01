"""Тесты разбора ответа сайта и сборки запроса цены."""

# Python modules
from typing import Any

# Third-party modules
import pytest

# Local modules
from taxi_price_tracker.client import build_routestats_body, parse_price, parse_quotes
from taxi_price_tracker.config import Route

ROUTE = Route(name="A → B", origin=(76.96, 43.19), destination=(76.95, 43.21))


def _level(code: str, price: str, description: str) -> dict[str, Any]:
    """Один тариф в формате ответа ``/3.0/routestats``."""
    return {
        "class": code,
        "name": code,
        "price": price,
        "description_parts": {"value": description},
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("920 $SIGN$$CURRENCY$", 920.0),
        ("1 230 $SIGN$$CURRENCY$", 1230.0),
        ("1 230,50 ₸", 1230.5),
        ("", None),
        (None, None),
        ("бесплатно", None),
    ],
)
def test_parse_price(text: str | None, expected: float | None) -> None:
    """Цена читается с пробелами-разделителями и без чисел даёт None."""
    assert parse_price(text) == expected


def test_parse_quotes_marks_minimum_prices() -> None:
    """Цены «от …» помечаются как минимальные, точные — нет."""
    payload = {
        "currency_rules": {"code": "KZT"},
        "service_levels": [
            _level("econom", "920 $SIGN$$CURRENCY$", "920 $SIGN$$CURRENCY$"),
            _level("business", "490 $SIGN$$CURRENCY$", "от 490 $SIGN$$CURRENCY$"),
        ],
    }

    quotes = parse_quotes("A → B", payload)

    assert [(q.tariff, q.price, q.is_minimum) for q in quotes] == [
        ("Эконом", 920.0, False),
        ("Комфорт", 490.0, True),
    ]
    assert {q.currency for q in quotes} == {"KZT"}


def test_parse_quotes_skips_levels_without_price() -> None:
    """Тариф без числа в цене пропускается."""
    payload = {"service_levels": [_level("econom", "", "")]}

    assert parse_quotes("A → B", payload) == []


def test_build_body_without_login() -> None:
    """Без входа в теле нет id сессии и способа оплаты."""
    body = build_routestats_body(ROUTE, launch_id=None)

    assert body["route"] == [[76.96, 43.19], [76.95, 43.21]]
    assert "id" not in body
    assert "payment" not in body


def test_build_body_with_login() -> None:
    """После входа в тело добавляются id сессии и оплата наличными."""
    body = build_routestats_body(ROUTE, launch_id="abc")

    assert body["id"] == "abc"
    assert body["payment"] == {"type": "cash"}

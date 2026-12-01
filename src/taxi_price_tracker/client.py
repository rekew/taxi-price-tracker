"""Получение цен поездок с сайта Яндекс Go.

Сайт отдаёт точную цену только вошедшему пользователю, поэтому клиент
открывает настоящий браузер (Playwright) с сохранённым профилем, ждёт,
пока страница сама поднимет сессию, и затем запрашивает цену маршрута тем
же внутренним методом ``/3.0/routestats``, что и сайт.
"""

from __future__ import annotations

# Python modules
import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

# Third-party modules
from playwright.sync_api import BrowserContext, Page, Playwright, Request, Response, sync_playwright

# Local modules
from taxi_price_tracker.config import Config, Route

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)
PAGE_TIMEOUT_MS = 60_000
SESSION_WAIT_MS = 15_000
POLL_MS = 500

#: Коды тарифов сайта и их названия в приложении.
TARIFF_NAMES: dict[str, str] = {
    "econom": "Эконом",
    "business": "Комфорт",
    "comfortplus": "Комфорт+",
    "vip": "Business",
    "ultimate": "Premier",
    "minivan": "Минивэн",
}

_PRICE_RE = re.compile(r"\d[\d\s  ]*(?:[.,]\d+)?")
_SPACES_RE = re.compile(r"[\s  ]")

# Запрос выполняется внутри страницы, чтобы ушли её cookie и заголовки.
_ROUTESTATS_JS = """async ([api, body, token]) => {
  if (!token) {
    const t = await fetch(api + '/csrf_token', {method: 'POST', credentials: 'include',
      headers: {'content-type': 'application/json'}, body: '{}'}).then(r => r.json());
    token = t.sk;
  }
  const r = await fetch(api + '/3.0/routestats', {method: 'POST', credentials: 'include',
    headers: {'content-type': 'application/json', 'x-csrf-token': token,
              'x-requested-with': 'XMLHttpRequest',
              'x-taxi': navigator.userAgent + ' turboapp_taxi'},
    body: JSON.stringify(body)});
  return {status: r.status, text: await r.text()};
}"""


class TrackerError(Exception):
    """Базовая ошибка получения цены."""


class CaptchaError(TrackerError):
    """Сайт показал капчу вместо страницы заказа."""


class ApiError(TrackerError):
    """Сайт ответил ошибкой на запрос цены."""


@dataclass(frozen=True, slots=True)
class Quote:
    """Цена одного тарифа на одном маршруте.

    Attributes:
        route: Название маршрута.
        tariff_class: Код тарифа на сайте, например ``econom``.
        tariff: Название тарифа, например ``Эконом``.
        price: Цена.
        currency: Код валюты, например ``KZT``.
        is_minimum: ``True``, если сайт дал только нижнюю границу («от 400 ₸»).
            Так бывает без входа в аккаунт; такие цены не записываются.
    """

    route: str
    tariff_class: str
    tariff: str
    price: float
    currency: str
    is_minimum: bool


def parse_price(text: str | None) -> float | None:
    """Достаёт число из строки цены вида ``"1 230 $SIGN$$CURRENCY$"``.

    Args:
        text: Строка цены от сайта.

    Returns:
        Цена или ``None``, если чисел в строке нет.
    """
    match = _PRICE_RE.search(text or "")
    if match is None:
        return None
    return float(_SPACES_RE.sub("", match.group(0)).replace(",", "."))


def build_routestats_body(route: Route, launch_id: str | None) -> dict[str, Any]:
    """Собирает тело запроса цены для маршрута.

    Args:
        route: Маршрут A→B.
        launch_id: Идентификатор сессии из ``/3.0/launch``; ``None`` без входа.

    Returns:
        Тело запроса ``/3.0/routestats``.
    """
    body: dict[str, Any] = {
        "route": [list(route.origin), list(route.destination)],
        "selected_class": "",
        "format_currency": True,
        "requirements": {"coupon": ""},
        "summary_version": 2,
        "is_lightweight": False,
        "supports_paid_options": True,
        "tariff_requirements": [
            {"class": code, "requirements": {"coupon": ""}} for code in TARIFF_NAMES
        ],
        "use_toll_roads": False,
        "supported_markup": "tml-0.1",
        "extended_description": True,
    }
    if launch_id:
        body["id"] = launch_id
        body["payment"] = {"type": "cash"}
    return body


def parse_quotes(route_name: str, payload: dict[str, Any]) -> list[Quote]:
    """Разбирает ответ ``/3.0/routestats`` в список цен.

    Args:
        route_name: Название маршрута, которое попадёт в каждую цену.
        payload: Ответ сайта в виде словаря.

    Returns:
        Цены всех тарифов из ответа, для которых удалось прочитать число.
    """
    currency = str(payload.get("currency_rules", {}).get("code", ""))
    quotes: list[Quote] = []
    for level in payload.get("service_levels", []):
        code = str(level.get("class", ""))
        price = parse_price(level.get("price"))
        if not code or price is None:
            continue
        description = (level.get("description_parts") or {}).get("value") or level.get(
            "description", ""
        )
        quotes.append(
            Quote(
                route=route_name,
                tariff_class=code,
                tariff=TARIFF_NAMES.get(code, str(level.get("name", code))),
                price=price,
                currency=currency,
                is_minimum=str(description).strip().lower().startswith("от"),
            )
        )
    return quotes


def _open_context(playwright: Playwright, profile_dir: Path, *, headless: bool) -> BrowserContext:
    """Открывает Chromium с постоянным профилем, где хранится вход.

    Args:
        playwright: Запущенный Playwright.
        profile_dir: Папка профиля браузера.
        headless: Без окна (для фона) или с окном (для входа).

    Returns:
        Контекст браузера.
    """
    return playwright.chromium.launch_persistent_context(
        str(profile_dir),
        headless=headless,
        locale="ru-RU",
        user_agent=USER_AGENT,
        viewport={"width": 1280, "height": 900},
    )


def interactive_login(config: Config, profile_dir: Path) -> None:
    """Открывает окно браузера, чтобы человек сам вошёл в Яндекс.

    Функция ждёт, пока окно закроют. Вход остаётся в ``profile_dir``.

    Args:
        config: Настройки, из них берётся адрес сайта.
        profile_dir: Папка профиля браузера.
    """
    with sync_playwright() as playwright:
        context = _open_context(playwright, profile_dir, headless=False)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(config.site)
        page.wait_for_event("close", timeout=0)
        context.close()


class YandexGoClient:
    """Сессия на сайте Яндекс Go для запроса цен.

    Используется как контекстный менеджер::

        with YandexGoClient(config, profile_dir) as client:
            quotes = client.fetch_quotes(route)
    """

    def __init__(self, config: Config, profile_dir: Path, *, headless: bool = True) -> None:
        """Запоминает настройки; браузер открывается в ``__enter__``.

        Args:
            config: Настройки сборщика.
            profile_dir: Папка профиля браузера с сохранённым входом.
            headless: Открывать браузер без окна.
        """
        self._config = config
        self._profile_dir = profile_dir
        self._headless = headless
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._csrf_token: str | None = None
        self._launch: dict[str, Any] = {}
        self.last_payload: dict[str, Any] | None = None

    def __enter__(self) -> Self:
        """Открывает браузер, загружает сайт и ждёт сессию.

        Returns:
            Готовый к запросам клиент.

        Raises:
            CaptchaError: Если сайт показал капчу.
        """
        self._playwright = sync_playwright().start()
        try:
            self._context = _open_context(
                self._playwright, self._profile_dir, headless=self._headless
            )
            page = self._context.pages[0] if self._context.pages else self._context.new_page()
            page.on("request", self._remember_token)
            page.on("response", self._remember_session)
            page.goto(self._config.site, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
            if "captcha" in page.url:
                raise CaptchaError(page.url)
            self._wait_for_session(page)
            self._page = page
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Закрывает браузер."""
        self.close()

    def close(self) -> None:
        """Закрывает браузер и останавливает Playwright, если они открыты."""
        if self._context is not None:
            self._context.close()
            self._context = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None

    @property
    def authorized(self) -> bool:
        """Вошёл ли пользователь в аккаунт, по ответу ``/3.0/launch``."""
        return self._launch.get("authorized") is True or "phone_id" in self._launch

    def fetch_quotes(self, route: Route) -> list[Quote]:
        """Запрашивает цены всех тарифов на маршруте.

        Args:
            route: Маршрут A→B.

        Returns:
            Цены тарифов. Без входа у всех будет ``is_minimum=True``.

        Raises:
            ApiError: Если сайт ответил не 200.
            RuntimeError: Если клиент используется вне ``with``.
        """
        if self._page is None:
            msg = "YandexGoClient нужно открыть через with"
            raise RuntimeError(msg)
        launch_id = self._launch.get("id") if self.authorized else None
        body = build_routestats_body(route, launch_id)
        result = self._page.evaluate(_ROUTESTATS_JS, [self._config.api, body, self._csrf_token])
        status, text = int(result["status"]), str(result["text"])
        if status != 200:  # noqa: PLR2004 - HTTP OK
            msg = f"{route.name}: HTTP {status} {text[:200]}"
            raise ApiError(msg)
        payload: dict[str, Any] = json.loads(text)
        self.last_payload = payload
        return parse_quotes(route.name, payload)

    def _remember_token(self, request: Request) -> None:
        """Сохраняет CSRF-токен из запросов самой страницы."""
        token = request.headers.get("x-csrf-token")
        if token and "authproxy" in request.url:
            self._csrf_token = token

    def _remember_session(self, response: Response) -> None:
        """Сохраняет ответ ``/3.0/launch``: в нём id сессии и признак входа."""
        if "/3.0/launch" not in response.url or response.status != 200:  # noqa: PLR2004
            return
        try:
            data = response.json()
        except Exception:  # noqa: BLE001 - ответ мог оборваться, это не критично
            return
        if isinstance(data, dict):
            self._launch = data

    def _wait_for_session(self, page: Page) -> None:
        """Ждёт, пока страница получит токен и сессию, но не дольше таймаута."""
        waited = 0
        while waited < SESSION_WAIT_MS and not (self._launch and self._csrf_token):
            page.wait_for_timeout(POLL_MS)
            waited += POLL_MS

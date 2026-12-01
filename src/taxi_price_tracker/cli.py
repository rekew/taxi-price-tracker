"""Командная строка: ``login``, ``test`` и ``collect``.

Коды выхода:
    0 — цены записаны;
    1 — ошибка в настройках;
    2 — сайт показал капчу;
    3 — нет входа в аккаунт;
    4 — сайт не дал ни одной цены;
    5 — сбой браузера или сети.
"""

from __future__ import annotations

# Python modules
import argparse
import logging
import sys
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from pathlib import Path

# Third-party modules
from playwright.sync_api import Error as PlaywrightError

# Local modules
from taxi_price_tracker import __version__
from taxi_price_tracker.client import (
    ApiError,
    CaptchaError,
    Quote,
    YandexGoClient,
    interactive_login,
)
from taxi_price_tracker.config import Config, ConfigError, load_config
from taxi_price_tracker.notify import notify
from taxi_price_tracker.storage import append_quotes, save_json

log = logging.getLogger("taxi_price_tracker")


class ExitCode(IntEnum):
    """Коды выхода команды (их видно в журнале launchd)."""

    OK = 0
    CONFIG = 1
    CAPTCHA = 2
    NOT_AUTHORIZED = 3
    NO_PRICES = 4
    BROWSER = 5


@dataclass(frozen=True, slots=True)
class Paths:
    """Пути к файлам проекта относительно его корня."""

    root: Path

    @property
    def config(self) -> Path:
        """Файл настроек."""
        return self.root / "config.json"

    @property
    def profile(self) -> Path:
        """Профиль браузера с сохранённым входом."""
        return self.root / ".profile"

    @property
    def data_dir(self) -> Path:
        """Папка с файлами замеров, по одному на день."""
        return self.root / "data"

    @property
    def log_file(self) -> Path:
        """Журнал замеров."""
        return self.root / "logs" / "collector.log"

    @property
    def last_response(self) -> Path:
        """Последний ответ сайта, для отладки."""
        return self.root / "logs" / "last_response.json"


def setup_logging(log_file: Path) -> None:
    """Пишет журнал в файл и дублирует его в stderr.

    Args:
        log_file: Путь к файлу журнала.
    """
    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    stream_handler = logging.StreamHandler(sys.stderr)
    for handler in (file_handler, stream_handler):
        handler.setFormatter(formatter)
        log.addHandler(handler)
    log.setLevel(logging.INFO)


def _format_quote(quote: Quote) -> str:
    """Строка для подробного вывода ``test``."""
    prefix = "от " if quote.is_minimum else ""
    return f"  {quote.route} | {quote.tariff}: {prefix}{quote.price:g} {quote.currency}"


def collect(config: Config, paths: Paths, *, verbose: bool = False) -> ExitCode:
    """Делает один замер по всем маршрутам и дописывает цены в CSV.

    Args:
        config: Настройки.
        paths: Пути к файлам проекта.
        verbose: Печатать все тарифы и состояние входа.

    Returns:
        Код выхода.
    """
    measured_at = datetime.now().astimezone()
    quotes: list[Quote] = []
    try:
        with YandexGoClient(config, paths.profile) as client:
            if verbose:
                print("Вход в аккаунт:", "есть" if client.authorized else "нет")
            for route in config.routes:
                try:
                    quotes.extend(client.fetch_quotes(route))
                except ApiError as exc:
                    log.error("Ошибка запроса цены: %s", exc)
            if client.last_payload is not None:
                save_json(paths.last_response, client.last_payload)
    except CaptchaError:
        log.error("Яндекс показал капчу. Запустите ./run.sh login и пройдите её.")
        notify("Яндекс просит капчу: запустите ./run.sh login")
        return ExitCode.CAPTCHA

    if verbose:
        for quote in quotes:
            print(_format_quote(quote))

    wanted = [q for q in quotes if q.tariff_class in config.classes]
    exact = [q for q in wanted if not q.is_minimum]
    if wanted and not exact:
        log.error("Нет входа в аккаунт: сайт показывает только «от …». Запустите ./run.sh login")
        notify("Нужен вход в Яндекс: запустите ./run.sh login")
        return ExitCode.NOT_AUTHORIZED
    if not exact:
        log.error("Сайт не дал ни одной цены")
        return ExitCode.NO_PRICES

    path = append_quotes(paths.data_dir, exact, measured_at)
    log.info(
        "Записано в %s: %s",
        path.name if path else "?",
        "; ".join(f"{q.route} {q.tariff} {q.price:g}" for q in exact),
    )
    return ExitCode.OK


def login(config: Config, paths: Paths) -> ExitCode:
    """Открывает окно браузера для входа в Яндекс.

    Args:
        config: Настройки.
        paths: Пути к файлам проекта.

    Returns:
        Код выхода.
    """
    print("Войдите в Яндекс в открывшемся окне (кнопка «Войти»), затем закройте окно.")
    interactive_login(config, paths.profile)
    print("Вход сохранён. Проверка: ./run.sh test")
    return ExitCode.OK


def build_parser() -> argparse.ArgumentParser:
    """Описывает аргументы командной строки."""
    parser = argparse.ArgumentParser(
        prog="taxi_price_tracker",
        description="Сбор цен Яндекс Go по маршрутам из config.json.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="папка проекта с config.json (по умолчанию текущая)",
    )
    parser.add_argument(
        "command",
        choices=("login", "test", "collect"),
        help="login — войти в Яндекс; test — замер с выводом; collect — тихий замер",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Запускает команду.

    Args:
        argv: Аргументы командной строки; по умолчанию ``sys.argv[1:]``.

    Returns:
        Код выхода.
    """
    args = build_parser().parse_args(argv)
    paths = Paths(args.root.resolve())
    setup_logging(paths.log_file)
    try:
        config = load_config(paths.config)
    except ConfigError as exc:
        log.error("Ошибка настроек: %s", exc)
        return ExitCode.CONFIG

    try:
        if args.command == "login":
            return login(config, paths)
        return collect(config, paths, verbose=args.command == "test")
    except PlaywrightError as exc:
        log.error("Сбой браузера: %s", str(exc).splitlines()[0])
        return ExitCode.BROWSER

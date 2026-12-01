"""Уведомления macOS, чтобы фоновый сбор мог попросить о помощи."""

from __future__ import annotations

# Python modules
import logging
import shutil
import subprocess

log = logging.getLogger(__name__)

TITLE = "Цены такси"


def _applescript_string(text: str) -> str:
    """Экранирует текст для строкового литерала AppleScript.

    Args:
        text: Исходный текст.

    Returns:
        Текст в кавычках, безопасный для ``osascript -e``.
    """
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(message: str) -> None:
    """Показывает системное уведомление; молча пропускает, если нет ``osascript``.

    Args:
        message: Текст уведомления.
    """
    osascript = shutil.which("osascript")
    if osascript is None:
        return
    script = (
        f"display notification {_applescript_string(message)} "
        f"with title {_applescript_string(TITLE)}"
    )
    result = subprocess.run(  # noqa: S603 - аргументы собраны нами, без shell
        [osascript, "-e", script], check=False, capture_output=True
    )
    if result.returncode != 0:
        log.warning("Не удалось показать уведомление: %s", result.stderr.decode(errors="replace"))

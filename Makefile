.PHONY: install lint format typecheck test check hooks

VENV := .venv
PY := $(VENV)/bin/python

install:  ## Создать окружение и поставить зависимости с браузером
	uv venv --python 3.12 $(VENV)
	uv pip install --python $(PY) -r pyproject.toml --extra dev
	PLAYWRIGHT_BROWSERS_PATH=.browsers $(PY) -m playwright install chromium

lint:  ## Проверить стиль Python и shell
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(VENV)/bin/shellcheck run.sh

format:  ## Отформатировать код и исправить то, что можно автоматически
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

typecheck:  ## Проверить типы
	$(PY) -m mypy

test:  ## Запустить тесты
	$(PY) -m pytest

check: lint typecheck test  ## Всё сразу, как в pre-commit

hooks:  ## Включить проверки перед каждым коммитом
	$(VENV)/bin/pre-commit install

# `RUN` runs a command in the project environment. With a plain pip environment use `make check RUN=`.
RUN ?= uv run --extra dev

.PHONY: check test lint format-check types

check: test lint format-check types

test:
	$(RUN) pytest

lint:
	$(RUN) ruff check .

format-check:
	$(RUN) ruff format --check .

types:
	$(RUN) mypy --strict

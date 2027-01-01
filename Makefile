.PHONY: install lint format test fetch catalog

PYTHON ?= python3
VENV ?= .venv
BIN := $(VENV)/bin

install:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install -U pip
	$(BIN)/pip install -e ".[dev]"

lint:
	$(BIN)/ruff check src tests
	$(BIN)/black --check src tests

format:
	$(BIN)/ruff check --fix src tests
	$(BIN)/black src tests

test:
	$(BIN)/pytest

catalog:
	$(BIN)/nowcast catalog

fetch:
	$(BIN)/nowcast fetch

panel:
	$(BIN)/nowcast panel --freq quarterly --used-for gdp

gdp:
	$(BIN)/nowcast gdp

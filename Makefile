POETRY ?= poetry
PYTHON_VERSION := $(shell cat .python-version)
PYTHON ?= $(shell PYENV_VERSION=$(PYTHON_VERSION) pyenv which python 2>/dev/null || command -v python3)
EXTRAS ?=
BASELINE ?= fixed
CANDIDATE ?= learned
SUITE ?= print
ROUNDS ?= 2
COMPARE_OUTPUT ?= runs/comparison
EXPERIMENT_ROOT ?= runs/experiments
REPORT ?=
CONTAINER_RUN = HARNESS_UID=$$(id -u) HARNESS_GID=$$(id -g) docker compose run --build --rm harness

.DEFAULT_GOAL := test
.PHONY: setup venv lock lint typecheck pre-commit install-hooks test_unit test build dist eval-retrieval experiment experiment-report compare docker-test docker-eval docker-simulate

setup: venv

venv:
	"$(PYTHON)" -c 'from platform import python_version; expected = "$(PYTHON_VERSION)"; actual = python_version(); raise SystemExit(0 if actual == expected else f"Use Python {expected}. Found Python {actual}.")'
	$(POETRY) env use "$(PYTHON)"
	$(POETRY) sync --with dev $(if $(EXTRAS),--extras "$(EXTRAS)")

lock:
	$(POETRY) lock

lint:
	$(POETRY) run ruff check src benchmarks checks tests

pre-commit:
	$(POETRY) run pre-commit run --all-files

install-hooks:
	$(POETRY) run pre-commit install --install-hooks

test_unit:
	$(POETRY) run python -m unittest discover -s tests -v

typecheck:
	$(POETRY) run mypy

test: lint typecheck test_unit

build: dist

dist:
	$(POETRY) build

runs:
	mkdir -p $@

eval-retrieval: | runs
	MEMORY_CLASSIFIER=rules $(POETRY) run python benchmarks/retrieval.py runs/retrieval-local.json

experiment: | runs
	@set -e; tmp=$$(mktemp -d); trap 'rm -f "$$tmp/ranking.json"; rmdir "$$tmp"' EXIT; \
	$(POETRY) run python benchmarks/rank_eval.py "$$tmp/ranking.json"; \
	$(POETRY) run python benchmarks/experiment_report.py "$$tmp/ranking.json" --root "$(EXPERIMENT_ROOT)"

experiment-report:
	$(POETRY) run python benchmarks/experiment_report.py "$(REPORT)" --root "$(EXPERIMENT_ROOT)"

compare:
	$(POETRY) run python benchmarks/fixed_rounds.py "$(COMPARE_OUTPUT)" --suite "$(SUITE)" --baseline "$(BASELINE)" --candidate "$(CANDIDATE)" --rounds "$(ROUNDS)"
	$(POETRY) run python benchmarks/experiment_report.py "$(COMPARE_OUTPUT)/comparison.json" --root "$(EXPERIMENT_ROOT)"

docker-test: | runs
	$(CONTAINER_RUN)

docker-eval: | runs
	$(CONTAINER_RUN) env MEMORY_CLASSIFIER=rules python benchmarks/retrieval.py runs/retrieval.json

docker-simulate: | runs
	$(CONTAINER_RUN) python benchmarks/longrun.py runs/simulation.json --tasks 80 --seeds 2 --window 20

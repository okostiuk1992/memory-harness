POETRY ?= poetry
PYTHON_VERSION := $(shell cat .python-version)
PYTHON_MINOR := $(basename $(PYTHON_VERSION))
# Prefer Homebrew Python. Its build loads SQLite extensions, which the sqlite-vec index needs.
BREW_PYTHON = $(shell brew --prefix python@$(PYTHON_MINOR) 2>/dev/null)/bin/python$(PYTHON_MINOR)
PYTHON ?= $(if $(wildcard $(BREW_PYTHON)),$(BREW_PYTHON),$(shell PYENV_VERSION=$(PYTHON_VERSION) pyenv which python 2>/dev/null || command -v python3))
EXTRAS ?=
SCREEN_OUTPUT ?= runs/screen
CONTAINER_RUN = HARNESS_UID=$$(id -u) HARNESS_GID=$$(id -g) docker compose run --build --rm harness

.DEFAULT_GOAL := test
.PHONY: catalog setup venv lock lint typecheck pre-commit install-hooks test_unit test eval-retrieval leaderboard final-report docker-test docker-eval

setup: venv

venv:
	"$(PYTHON)" -c 'from platform import python_version; expected = "$(PYTHON_VERSION)"; actual = python_version(); raise SystemExit(0 if actual == expected else f"Use Python {expected}. Found Python {actual}.")'
	"$(PYTHON)" -c 'import sqlite3; raise SystemExit(0 if hasattr(sqlite3.Connection, "enable_load_extension") else "This Python cannot load SQLite extensions. Use Homebrew python@$(PYTHON_MINOR).")'
	$(POETRY) env use "$(PYTHON)"
	$(POETRY) sync --with dev $(if $(EXTRAS),--extras "$(EXTRAS)")

lock:
	$(POETRY) lock

lint:
	$(POETRY) run ruff check benchmarks checks src tests

pre-commit:
	$(POETRY) run pre-commit run --all-files

install-hooks:
	$(POETRY) run pre-commit install --install-hooks

test_unit:
	$(POETRY) run python -m unittest discover -s tests -v

typecheck:
	$(POETRY) run mypy

test: lint typecheck test_unit

runs:
	mkdir -p $@

# Check the frozen configuration on the museum fixture. It runs without the worker.
eval-retrieval: | runs
	$(POETRY) run python benchmarks/retrieval.py runs/retrieval-local.json

# The summaries and the report read recorded runs. They run no retired arm.
# Pool the paired live comparisons by preset pair for the report.
.PHONY: live-summary
live-summary:
	$(POETRY) run python benchmarks/live_summary.py results/live-summary.json

# Pool the Stage A VibeMemBench runs by case and arm for the report.
.PHONY: stage-a-summary
stage-a-summary:
	$(POETRY) run python benchmarks/stage_a_summary.py results/stage-a-summary.json

# Pool every attempt of the Phase 7 arms: notes, frozen, and the two together.
.PHONY: phase7-summary
phase7-summary:
	$(POETRY) run python benchmarks/stage_a_summary.py results/phase7-summary.json --all-attempts \
	  --arms notes frozen frozen-notes --pair notes:frozen-notes --pair notes:frozen --pair frozen:frozen-notes

# Pool the Phase 9 attempts: notes from the harness, notes from a skill, the default, and off.
.PHONY: phase9-summary
phase9-summary:
	$(POETRY) run python benchmarks/stage_a_summary.py results/phase9-summary.json --all-attempts \
	  --glob 'vibemembench-phase9-*' --arms harness-notes skill-notes learned-keywords off \
	  --pair learned-keywords:harness-notes --pair off:harness-notes --pair harness-notes:skill-notes \
	  --pair off:learned-keywords

# Pool the Phase 10 package arms with the Phase 9 attempts, which used the same budget and solver home.
.PHONY: phase10-summary
phase10-summary:
	$(POETRY) run python benchmarks/stage_a_summary.py results/phase10-summary.json --all-attempts \
	  --glob 'vibemembench-phase*-*' \
	  --arms package-notes-8 package-skill harness-notes skill-notes learned-keywords off \
	  --pair harness-notes:package-notes-8 --pair skill-notes:package-skill \
	  --pair off:package-notes-8 --pair off:package-skill --pair learned-keywords:package-notes-8

# Bound what a judge of applicability can add to the guarded arm. Runs no model.
.PHONY: selector-bounds
selector-bounds:
	$(POETRY) run python benchmarks/selector_bounds.py results/selector-bounds.json

# Replay the live suites without Codex and record the first deliveries of the frozen configuration.
.PHONY: live-deliveries
live-deliveries: | runs
	$(POETRY) run python benchmarks/live_deliveries.py runs/live-deliveries-$$(date +%Y%m%d-%H%M%S)

# Screen the frozen configuration on the labeled fixture. Start the worker first.
.PHONY: screen-built
screen-built: | runs
	$(POETRY) run python benchmarks/screen_retrieval.py "$(SCREEN_OUTPUT)/built.json"

# One sde-bench session each, on all 61 tasks. The pooled summaries repeat these runs.
SDEBENCH_SUMMARIES := $(foreach s,t2 e1 e2 c1 c2 b2,results/$(s)-summary.json)

leaderboard:
	$(POETRY) run python benchmarks/leaderboard.py add --retrieval results/screen-retrieval.json --qualifier results/screen-qualifier.json \
	  --index results/screen-indexes.json --policy results/policy-simulation.json \
	  $(foreach f,$(wildcard $(SCREEN_OUTPUT)/models/retrieval-screen.json),--retrieval $(f)) \
	  $(foreach f,$(wildcard $(SCREEN_OUTPUT)/models/qualifier-screen.json),--qualifier $(f)) \
	  $(foreach f,$(wildcard runs/*/comparison.json),$(if $(findstring vibemembench,$(f)),,--live $(f))) \
	  $(foreach f,$(SDEBENCH_SUMMARIES),--sdebench $(f))
	$(POETRY) run python benchmarks/leaderboard.py show retrieval

# Replay the gate on the sde-bench task stores with 1, 5, 15, and 46 wrong notes. Start the worker first.
# CORPUS is a file from benchmarks/sdebench_corpus.py.
GATE_NOTES ?= results/gate-notes-2026-11-27.json
GATE_FIRST_TEST ?= results/gate-replay-2026-11-27.json
.PHONY: gate-doses
gate-doses: | runs
	@test -n "$(CORPUS)" || (echo "Set CORPUS=/path/to/corpus.json." && exit 2)
	$(POETRY) run python benchmarks/sdebench_gate_doses.py "$(CORPUS)" "$(GATE_NOTES)" runs/gate-doses-$$(date +%Y%m%d-%H%M%S).json \
	  --first-test "$(GATE_FIRST_TEST)"

# Propose a domain catalog for a repository. The script only reads REPO.
catalog:
	@test -n "$(REPO)" || (echo "Set REPO=/path/to/repository." && exit 2)
	$(POETRY) run python benchmarks/build_catalog.py "$(REPO)" --out "runs/catalog/$$(basename "$(REPO)")"

final-report: leaderboard live-summary stage-a-summary phase7-summary phase9-summary phase10-summary | runs
	$(POETRY) run python benchmarks/final_report.py runs/report/index.html

docker-test: | runs
	$(CONTAINER_RUN)

docker-eval: | runs
	$(CONTAINER_RUN) python benchmarks/retrieval.py runs/retrieval.json

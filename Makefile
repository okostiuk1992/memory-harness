POETRY ?= poetry
PYTHON_VERSION := $(shell cat .python-version)
PYTHON_MINOR := $(basename $(PYTHON_VERSION))
# Prefer Homebrew Python. Its build loads SQLite extensions, which the sqlite-vec index needs.
BREW_PYTHON = $(shell brew --prefix python@$(PYTHON_MINOR) 2>/dev/null)/bin/python$(PYTHON_MINOR)
PYTHON ?= $(if $(wildcard $(BREW_PYTHON)),$(BREW_PYTHON),$(shell PYENV_VERSION=$(PYTHON_VERSION) pyenv which python 2>/dev/null || command -v python3))
EXTRAS ?=
BASELINE ?= fixed
CANDIDATE ?= learned
SUITE ?= print
ROUNDS ?= 2
COMPARE_OUTPUT ?= runs/comparison
EXPERIMENT_ROOT ?= runs/experiments
REPORT ?=
SCREEN_PYTHON ?= $(PYTHON)
SCREEN_VENV ?= .venv-screen
SCREEN_OUTPUT ?= runs/screen
SCREEN_ARGS ?=
# The pebbletrail checkout that pyproject.toml installs. The screen environment imports it from here.
PEBBLETRAIL ?= ../pebbletrail
CONTAINER_RUN = HARNESS_UID=$$(id -u) HARNESS_GID=$$(id -g) docker compose run --build --rm harness

.DEFAULT_GOAL := test
.PHONY: learned-wording catalog setup venv lock lint typecheck pre-commit install-hooks test_unit test eval-retrieval experiment experiment-report compare screen screen-env screen-indexes screen-models leaderboard final-report docker-test docker-eval docker-simulate

setup: venv

venv:
	"$(PYTHON)" -c 'from platform import python_version; expected = "$(PYTHON_VERSION)"; actual = python_version(); raise SystemExit(0 if actual == expected else f"Use Python {expected}. Found Python {actual}.")'
	"$(PYTHON)" -c 'import sqlite3; raise SystemExit(0 if hasattr(sqlite3.Connection, "enable_load_extension") else "This Python cannot load SQLite extensions. Use Homebrew python@$(PYTHON_MINOR).")'
	$(POETRY) env use "$(PYTHON)"
	$(POETRY) sync --with dev $(if $(EXTRAS),--extras "$(EXTRAS)")

lock:
	$(POETRY) lock

lint:
	$(POETRY) run ruff check benchmarks checks tests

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

# The screens also refresh the tracked copies in results/, which feed the leaderboard and the report.
screen: | runs
	$(POETRY) run python benchmarks/screen_retrieval.py "$(SCREEN_OUTPUT)/retrieval-builtin.json" --export "$(SCREEN_OUTPUT)/retrieval-export.json" --track results/screen-retrieval.json
	$(POETRY) run python benchmarks/screen_qualifier.py "$(SCREEN_OUTPUT)/qualifier-builtin.json" --export "$(SCREEN_OUTPUT)/qualifier-export.json"
	cp "$(SCREEN_OUTPUT)/qualifier-builtin.json" results/screen-qualifier.json

screen-env: $(SCREEN_VENV)/bin/python

$(SCREEN_VENV)/bin/python: benchmarks/requirements-screen.txt
	"$(SCREEN_PYTHON)" -m venv "$(SCREEN_VENV)"
	"$(SCREEN_VENV)/bin/python" -m pip install -r benchmarks/requirements-screen.txt
	touch "$@"

screen-indexes: screen-env | runs
	PYTHONPATH="$(PEBBLETRAIL)/src" "$(SCREEN_VENV)/bin/python" benchmarks/vector_indexes.py "$(SCREEN_OUTPUT)/indexes.json" --records 133 10000 50000

screen-models: screen-env | runs
	PYTHONPATH="$(PEBBLETRAIL)/src" "$(SCREEN_VENV)/bin/python" benchmarks/screen_models.py "$(SCREEN_OUTPUT)/models" $(SCREEN_ARGS)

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

# Compare the harness notes with the git-notes-memory script offline. Check out the package tag first.
PACKAGE ?= ../git-notes-memory
.PHONY: package-notes
package-notes:
	$(POETRY) run python benchmarks/package_notes.py results/phase10-offline.json --package $(PACKAGE)

# Bound what a judge of applicability can add to the guarded arm. Runs no model.
.PHONY: selector-bounds
selector-bounds:
	$(POETRY) run python benchmarks/selector_bounds.py results/selector-bounds.json

# Judge the records that the guarded arm delivers. Start the local model server first.
JUDGE_LLM_URL ?= http://127.0.0.1:18889/v1
JUDGE_LAYA_MODEL ?= .model
.PHONY: screen-judges
screen-judges: | runs
	$(POETRY) run python benchmarks/screen_judges.py "$(SCREEN_OUTPUT)/judges" \
	  --llm-url "$(JUDGE_LLM_URL)" --laya-model "$(JUDGE_LAYA_MODEL)"

# Replay the live suites without Codex and compare the first deliveries of each preset.
.PHONY: live-deliveries
live-deliveries: | runs
	$(POETRY) run python benchmarks/live_deliveries.py runs/live-deliveries-$$(date +%Y%m%d-%H%M%S)

# Check the built settings against the screened arm. Start the worker first.
.PHONY: screen-built
# Run the learned wording rule in task order on the screen fixture. The guarded arm needs the worker.
learned-wording: | runs
	$(POETRY) run python benchmarks/learned_wording.py runs/learned-wording.json $(if $(ARM),--arm $(ARM))

screen-built: | runs
	$(POETRY) run python benchmarks/screen_retrieval.py "$(SCREEN_OUTPUT)/built.json" --built \
	  $(foreach f,$(wildcard $(SCREEN_OUTPUT)/models/retrieval-harness-filenames+minilm-l6-fallback.json),--predictions "screened-harness-filenames+minilm-l6-fallback=$(f)") \
	  $(foreach f,$(wildcard $(SCREEN_OUTPUT)/models/retrieval-harness-filenames+minilm-l6-guarded.json),--predictions "screened-harness-filenames+minilm-l6-guarded=$(f)")

leaderboard:
	$(POETRY) run python benchmarks/leaderboard.py add --retrieval results/screen-retrieval.json --qualifier results/screen-qualifier.json \
	  --index results/screen-indexes.json --policy results/policy-simulation.json \
	  $(foreach f,$(wildcard $(SCREEN_OUTPUT)/models/retrieval-screen.json),--retrieval $(f)) \
	  $(foreach f,$(wildcard $(SCREEN_OUTPUT)/models/qualifier-screen.json),--qualifier $(f)) \
	  $(foreach f,$(wildcard runs/*/comparison.json),$(if $(findstring vibemembench,$(f)),,--live $(f)))
	$(POETRY) run python benchmarks/leaderboard.py show retrieval

# Propose a domain catalog for a repository. The script only reads REPO.
catalog:
	@test -n "$(REPO)" || (echo "Set REPO=/path/to/repository." && exit 2)
	python3 benchmarks/build_catalog.py "$(REPO)" --out "runs/catalog/$$(basename "$(REPO)")"

final-report: leaderboard live-summary stage-a-summary phase7-summary phase9-summary phase10-summary | runs
	$(POETRY) run python benchmarks/final_report.py runs/report/index.html

docker-test: | runs
	$(CONTAINER_RUN)

docker-eval: | runs
	$(CONTAINER_RUN) env MEMORY_CLASSIFIER=rules python benchmarks/retrieval.py runs/retrieval.json

docker-simulate: | runs
	$(CONTAINER_RUN) python benchmarks/longrun.py runs/simulation.json --tasks 80 --seeds 2 --window 20

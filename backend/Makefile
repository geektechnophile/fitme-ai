# fitme studio · build & run
#
#   make install     venv + the studio's own dependencies
#   make run         serve the console and the API on :8000
#   make dev         same, reloading on every edit
#   make test        the test suite (mock engine: no GPU, no weights)
#   make uitest      drive the console in jsdom (needs node; optional)
#   make garments    rebuild data/garments.json from the catalog (checked in)
#   make teardown    remove the model + its conda env (dry run; YES=1 to delete)
#   make uninstall   remove all of it, this checkout included (dry run; YES=1)
#   make check       is the real engine usable here? (exit 0 = yes)
#   make engine      what the real engine needs (reads it, installs nothing)
#   make clean       drop the venv, the job directories and the caches
#
# The SwiftTailor checkout is NOT installed here — `make engine` explains how to
# prepare it next door. See README.md.

PYTHON ?= python3
VENV   ?= .venv
HOST   ?= 0.0.0.0
PORT   ?= 8000
PIP    := $(VENV)/bin/pip
PY     := $(VENV)/bin/python

.PHONY: all venv install run dev test uitest check engine garments teardown uninstall clean help

all: install

help:
	@sed -n '3,15p' Makefile | sed 's/^# \{0,1\}//'

venv:
	@test -d $(VENV) || $(PYTHON) -m venv $(VENV)
	@$(PIP) install -q --upgrade pip

install: venv
	$(PIP) install -q -e '.[dev]'
	@echo "installed · run 'make run' and open http://localhost:$(PORT)/"

run: install
	$(PY) -m uvicorn app.main:app --host $(HOST) --port $(PORT)

dev: install
	$(PY) -m uvicorn app.main:app --host $(HOST) --port $(PORT) --reload

test: install
	$(PY) -m pytest

# optional: needs node. With BASE=… it tests a running studio instead of
# starting one, which is how the live-state checks run against a slow engine.
uitest:
	@../scripts/uitest.sh

# the garment list the app loads at start-up: every catalog name expanded over
# the rules in app/garments.py. `--check` (what the test suite runs) does not write.
garments: install
	$(PY) -m app.garments --check || $(PY) -m app.garments --write

# the model and the environment built for it. Dry run unless YES=1; the script
# is standalone, so it also works with no venv at all.
teardown:
	@bash ../scripts/teardown-model.sh $(if $(YES),--yes,)

# everything: the model, the env, and this checkout (which is why it is a separate
# target). Dry run unless YES=1; FORCE=1 skips the typed confirmation.
uninstall:
	@bash ../scripts/uninstall.sh $(if $(YES),--yes,) $(if $(FORCE),--force,)

check: install
	$(PY) -m app.cli check

engine:
	@echo "SwiftTailor (Qualcomm garment-gen) drives the real model. It is a separate"
	@echo "checkout with its own conda env — this repo only shells out to it."
	@echo
	@echo "  git clone https://github.com/Qualcomm-AI-research/garment-gen ../garment-gen"
	@echo "  cd ../garment-gen && bash scripts/download_weights.sh      # release v1.0.0"
	@echo "  # follow its INSTALL.md for torch 2.6+cu124, transformers 4.54,"
	@echo "  # hydra-core, the NVIDIA Warp fork and GarmentCode, then smoke-test:"
	@echo "  PYTHONPATH=src:\$$PWD/GarmentCode python scripts/run_e2e.py"
	@echo
	@echo "then start the studio against it:"
	@echo "  SWIFTTAILOR_ROOT=\$$PWD/../garment-gen SWIFTTAILOR_DEVICE=cuda:0 \\\\"
	@echo "    FITME_ENGINE=swifttailor make run"
	@echo
	@echo "without it, FITME_ENGINE=auto runs the deterministic mock and says so."
	@echo
	@echo "The full walk-through, WSL2 and troubleshooting included, is in"
	@echo "docs/GPU-DEPLOY.md — then 'make check' tells you whether it worked."

clean:
	rm -rf $(VENV) var .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	@echo "clean"

# fitme studio · build & run
#
#   make install     venv + the studio's own dependencies
#   make run         serve the console and the API on :8000
#   make dev         same, reloading on every edit
#   make test        the 21 tests (mock engine: no GPU, no weights)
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

.PHONY: all venv install run dev test engine clean help

all: install

help:
	@sed -n '3,11p' Makefile | sed 's/^# \{0,1\}//'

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

clean:
	rm -rf $(VENV) var .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	@echo "clean"

"""Suite-wide defaults.

The Edna stage-validation gate stays OFF in unit tests by default: production
resolves the live in-process Edna service per run, while existing tests fake
stages/outcomes and must stay deterministic (and fast) on a machine where Edna
is actually reachable. Tests for the gate itself inject a fake validator (see
test_stage_validation.py), which bypasses this switch entirely.
"""

import pytest


@pytest.fixture(autouse=True)
def _stage_validation_off(monkeypatch):
    monkeypatch.setenv("FITME_STAGE_VALIDATION", "0")

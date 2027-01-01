"""Edna connector wiring: advisor bounds, pick() preference, fashion-gate
advisory — exercised against a stub connector. Edna itself runs
in-process (fitme.agent.edna.EdnaConnector -> fitme.edna.EdnaService);
its end-to-end behaviour is covered in test_edna_inprocess.py. There is
no MCP transport (server or client) anywhere in this codebase.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from fitme.agent import edna


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # Unit tests must not inherit the developer shell's Edna config.
    for var in ("FITME_EDNA_ENABLED", "FITME_EDNA_ADVISORY", "FITME_PATTERN_EDNA_APPROVAL"):
        monkeypatch.delenv(var, raising=False)


def test_module_imports_without_mcp_installed():
    server_root = str(Path(edna.__file__).resolve().parent.parent.parent)
    code = ("import sys\nimport fitme.agent.edna\n"
            "assert 'mcp' not in sys.modules\nprint('LIGHT-OK')\n")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "PYTHONPATH": server_root})
    assert proc.returncode == 0, proc.stderr
    assert "LIGHT-OK" in proc.stdout


class StubConnector:
    """Minimal stand-in with the sync surface EdnaAdvisor/fashion advice use."""

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.questions = answer, error, []

    def available(self):
        return self.error is None

    def wait_healthy(self, timeout=3.0):
        return self.error is None

    def chat_sync(self, question, history, timeout=120):
        self.questions.append(question)
        if self.error:
            raise self.error
        return self.answer


def test_edna_advisor_bounds_decisions(monkeypatch):
    from fitme.agent.edna import EdnaAdvisor

    good = EdnaAdvisor(StubConnector('{"decision": "repair", "fix": {"collision_margin": 0.05, "bogus": 1}}'))
    out = good.diagnose(["cloth tore at the hem"], {"stage": "fit_outfit"})
    assert out["decision"] == "repair" and out["by"] == "edna"
    assert out["fix"] == {"collision_margin": 0.02}  # clamped, unknown keys dropped

    reckless = EdnaAdvisor(StubConnector('{"decision": "pass"}'))
    out = reckless.diagnose(["cloth tore at the hem"], {})
    assert out["decision"] == "escalate"  # a model may never pass a failing stage

    down = EdnaAdvisor(StubConnector(error=edna.EdnaUnavailable("down")))
    assert down.diagnose(["fault"], {})["by"] == "rules"  # graceful fallback


def test_pick_prefers_edna_only_when_enabled(monkeypatch):
    from fitme.agent import llm

    # Hermetic: on a machine where Ollama is actually running, pick() would
    # otherwise (correctly) fall through to the LLM instead of Rules.
    monkeypatch.setattr(llm.LLM, "available", lambda self: False)
    stub = StubConnector('{"decision": "escalate"}')
    monkeypatch.setattr(edna, "get_connector", lambda: stub)
    assert llm.pick().name == "rules"  # disabled by default: existing chain
    monkeypatch.setenv("FITME_EDNA_ENABLED", "1")
    advisor = llm.pick()
    assert advisor.name == "edna" and advisor.connector is stub
    monkeypatch.setattr(edna, "get_connector", lambda: StubConnector(error=edna.EdnaUnavailable("down")))
    assert llm.pick().name == "rules"  # Edna down → fall through, never block


def test_fashion_gate_advisory_never_changes_verdict(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parent))
    from test_fashion_designer import valid_doc

    from fitme.agent import fashion_designer as fd

    folder = tmp_path / "job"
    folder.mkdir()
    monkeypatch.setenv("FITME_EDNA_ADVISORY", "1")
    # isolate the advisory layer: the (separate) Edna approval requirement
    # would otherwise hold the pattern on the stub's free-text answer.
    monkeypatch.setenv("FITME_PATTERN_EDNA_APPROVAL", "0")
    monkeypatch.setattr(edna, "get_connector",
                        lambda: StubConnector("Add 12 mm at the side seam; notch the armhole."))
    allowed, report = fd.publish_gate(valid_doc(), folder)
    assert allowed is True  # deterministic verdict untouched
    assert "side seam" in report["edna_advice"]

    monkeypatch.setattr(edna, "get_connector",
                        lambda: StubConnector(error=edna.EdnaUnavailable("down")))
    allowed, report = fd.publish_gate(valid_doc(), tmp_path / "job2")
    assert allowed is True and report["edna_advice"].startswith("unavailable")

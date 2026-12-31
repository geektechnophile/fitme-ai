"""The local orchestrator LLM: quantized, bounded, and never resident during GPU work.

The plan calls for `Qwen 2.5 3B/7B Q4_K_M` behind Ollama (or llama.cpp) with a strict
`keep_alive=0`, so the model is loaded only while it answers and is off the card before any
GPU worker stage starts (Slot 0 hands off to Slots 1–7). This module is the client:

- every generate call carries `keep_alive=0` — the model is evicted the moment it answers;
- `unload()` is the explicit hand-off the slot gate fires before any GPU stage;
- `diagnose()` asks for one decision from a fixed allowlist — the LLM advises, it never
  commands. The repair it suggests is clamped to the same allowlist the deterministic
  `Rules` backend uses, so a hallucination can widen a collision margin by a bounded step,
  but it can never invent an action.

No Ollama? `Rules` is the deterministic fallback and the machine runs exactly the same
state machine on it — the agent is autonomous with or without the model.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

MODEL = os.environ.get("FITME_LLM_MODEL") or os.environ.get("OLLAMA_MODEL") or "qwen2.5:3b-instruct-q4_K_M"
_raw_endpoint = os.environ.get("FITME_LLM_URL") or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434"
ENDPOINT = _raw_endpoint if "://" in _raw_endpoint else f"http://{_raw_endpoint}"

DECISIONS = ("pass", "retry", "repair", "escalate")
# what a diagnosis may ever ask for; values are clamped in `clamp_fix`
FIX_KEYS = ("cloth_substeps", "collision_margin", "distance_scale", "exposure_ev",
            "frame_span", "samples")

SIM_FLOOR = {"cloth_substeps": 4, "collision_margin": 0.001}
SIM_CEIL = {"cloth_substeps": 40, "collision_margin": 0.02}


def clamp_fix(fix: dict) -> dict:
    """Bound every repair value to what the job schema and physics allow."""
    out = {}
    for key, value in (fix or {}).items():
        if key not in FIX_KEYS:
            continue
        if key in SIM_FLOOR:
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            out[key] = round(min(SIM_CEIL[key], max(SIM_FLOOR[key], value)),
                             5 if key == "collision_margin" else 0)
        elif key == "distance_scale":
            try:
                out[key] = min(1.5, max(0.6, float(value)))
            except (TypeError, ValueError):
                continue
        elif key == "exposure_ev":
            try:
                out[key] = min(2.0, max(-2.0, float(value)))
            except (TypeError, ValueError):
                continue
        elif key == "samples":
            try:
                out[key] = int(min(64, max(1, int(value))))
            except (TypeError, ValueError):
                continue
        elif key == "frame_span" and isinstance(value, (list, tuple)) and len(value) == 2:
            try:
                a, b = int(value[0]), int(value[1])
            except (TypeError, ValueError):
                continue
            if 0 <= a < b:
                out[key] = [a, b]
    return out


def decide(text: str, faults: list[str], fallback: dict) -> dict:
    """Turn a model answer (or anything at all) into a bounded decision.

    `fallback` is the deterministic verdict to trust when the answer is unusable. A model
    may never turn a failing QC into a pass — a `pass` on failure escalates instead.
    """
    verdict = fallback.get("decision") or ("escalate" if faults else "pass")
    try:
        data = json.loads(text) if isinstance(text, str) else dict(text)
    except Exception:
        return {"decision": verdict, "fix": fallback.get("fix", {}), "by": "fallback"}
    decision = str(data.get("decision", "")).lower()
    if decision not in DECISIONS:
        return {"decision": verdict, "fix": fallback.get("fix", {}), "by": "fallback"}
    if faults and decision == "pass":
        return {"decision": "escalate", "fix": {}, "by": "model-ignored"}
    fix = clamp_fix(data.get("fix") or fallback.get("fix") or {})
    return {"decision": decision, "fix": fix, "by": "model" if decision else "fallback"}


class Rules:
    """The deterministic diagnosis: same outcome every time, no model needed."""

    name = "rules"

    def diagnose(self, faults: list[str], context: dict | None = None) -> dict:
        context = context or {}
        if not faults:
            return {"decision": "pass", "fix": {}, "by": "rules"}
        if context.get("repairable"):
            return {"decision": "repair", "fix": context.get("fix") or {}, "by": "rules"}
        return {"decision": "escalate", "fix": {}, "by": "rules"}

    def unload(self) -> None:  # nothing to unload
        pass


class LLM:
    """Ollama's HTTP API. `transport(method, url, payload)` is injectable for tests."""

    name = "ollama"

    def __init__(self, model: str = MODEL, endpoint: str = ENDPOINT, transport=None):
        self.model = model
        self.endpoint = endpoint.rstrip("/")
        self._transport = transport or self._http

    def _http(self, method: str, url: str, payload: dict | None) -> dict:
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode() or "{}")

    def _generate(self, payload: dict) -> dict:
        payload = {"model": self.model, "keep_alive": 0, "stream": False} | payload
        return self._transport("POST", f"{self.endpoint}/api/generate", payload)

    def available(self) -> bool:
        try:
            tags = self._transport("GET", f"{self.endpoint}/api/tags", None)
            names = [m.get("name", "") for m in tags.get("models", [])]
            return any(self.model.split(":")[0] in n for n in names) or bool(names)
        except Exception:
            return False

    def unload(self) -> None:
        """Keep-alive 0 everywhere: ask for nothing so the server evicts the model."""
        try:
            self._generate({"prompt": ""})
        except Exception:
            pass  # the gate must never fail because the model was already gone

    def generate(self, prompt: str) -> str:
        answer = self._generate({"prompt": prompt, "format": "json"})
        return str(answer.get("response", ""))

    def diagnose(self, faults: list[str], context: dict | None = None) -> dict:
        """Ask the model for one bounded decision; fall back to Rules when it misbehaves."""
        fallback = Rules().diagnose(faults, context)
        if not self.available():
            return fallback | {"by": "rules"}
        prompt = (
            "You are the repair advisor inside a garment-fitting pipeline. A stage reported "
            f"faults: {list(faults)}. Context: {json.dumps(context or {}, default=str)[:800]}. "
            "Answer as JSON with exactly two fields: "
            '"decision": one of pass, retry, repair, escalate; '
            '"fix": optional bounded adjustments with keys among '
            "cloth_substeps (4-40), collision_margin (0.001-0.02), distance_scale (0.6-1.5), "
            "exposure_ev (-2..2), frame_span [first,last), samples (1-64). "
            "Only suggest fix values that address the faults.")
        try:
            return decide(self.generate(prompt), faults, fallback)
        except Exception:
            return fallback | {"by": "rules"}


def pick() -> "LLM | Rules | object":
    """The orchestrator's advisor, in precedence order: Edna (MCP garment
    service, when FITME_EDNA_ENABLED=1 and reachable) → local Ollama model →
    deterministic rules. Edna is started once per process (persistent session
    + heartbeat); if it is down we fall through exactly as before, and the
    next run's pick() retries it — a restarted Edna is picked up without
    restarting fitme."""
    try:
        from fitme.agent.edna import EdnaAdvisor, edna_enabled, get_connector

        if edna_enabled():
            connector = get_connector()
            if connector.wait_healthy(timeout=3.0):
                return EdnaAdvisor(connector)
    except Exception:
        pass
    llm = LLM()
    return llm if llm.available() else Rules()

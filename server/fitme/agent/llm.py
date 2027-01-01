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

from fitme.agent.contracts import AdvisorDecision, extract_json_obj
from fitme.agent.llm_client import SharedLLMClient, resolve_endpoint, resolve_model

# Endpoint/model resolution lives in the shared gateway now (one
# resolver for the advisor and the Edna persona); these constants keep
# the historical names/defaults for existing importers.
MODEL = resolve_model("qwen2.5:3b-instruct-q4_K_M")
ENDPOINT = resolve_endpoint()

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
    data = extract_json_obj(text)
    if data is None:
        return {"decision": verdict, "fix": fallback.get("fix", {}), "by": "fallback"}
    try:
        parsed = AdvisorDecision.model_validate(data)
    except Exception:
        return {"decision": verdict, "fix": fallback.get("fix", {}), "by": "fallback"}
    return _bounded(parsed.decision, parsed.fix, faults, fallback, verdict)


def _bounded(decision: str, fix_raw, faults: list[str], fallback: dict,
             verdict: str) -> dict:
    """The shared clamp layer: a validated decision becomes a bounded
    repair dict. A model may never turn failing QC into a pass — that
    escalates instead. Used by decide() (text path, Edna) and by the
    LLM advisor (structured-output path) so both clamp identically."""
    if faults and decision == "pass":
        return {"decision": "escalate", "fix": {}, "by": "model-ignored"}
    fix = clamp_fix(fix_raw or fallback.get("fix") or {})
    return {"decision": decision, "fix": fix, "by": "model"}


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
    """Ollama advisor over the shared gateway (`fitme.agent.llm_client`).

    `transport(method, url, payload)` stays injectable for tests and is
    forwarded to the client. The model is never resident: keep_alive=0
    on every call, `unload()` is the slot gate's hand-off, and the
    shared circuit breaker fails fast to Rules when Ollama is down.
    """

    name = "ollama"

    def __init__(self, model: str = MODEL, endpoint: str = ENDPOINT,
                 transport=None, breaker=None):
        self.model = model
        self.endpoint = endpoint.rstrip("/")
        self._client = SharedLLMClient(model=model, endpoint=endpoint,
                                       transport=transport, breaker=breaker)

    def _generate(self, payload: dict) -> dict:
        # compat shim: merged defaults, one gateway call
        merged = {"model": self.model, "keep_alive": 0, "stream": False} | payload
        return self._client.request("POST", "/api/generate", merged)

    def available(self) -> bool:
        return self._client.available()

    def unload(self) -> None:
        self._client.unload(self.model)

    def generate(self, prompt: str) -> str:
        return self._client.generate(prompt, model=self.model, format_json=True)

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
            parsed = self._client.generate_json(prompt, AdvisorDecision,
                                              model=self.model, timeout=30.0)
            verdict = fallback.get("decision") or ("escalate" if faults else "pass")
            return _bounded(parsed.decision, parsed.fix, faults, fallback, verdict)
        except Exception:
            return fallback | {"by": "rules"}


def pick() -> "LLM | Rules | object":
    """The orchestrator's advisor, in precedence order: Edna (in-process
    garment service, when FITME_EDNA_ENABLED=1 and reachable) → local Ollama model →
    deterministic rules. Edna is started once per process (persistent session
    + heartbeat); if it is down we fall through exactly as before, and the
    next run's pick() retries it — a restarted Edna is picked up without
    restarting fitme."""
    try:
        from fitme.agent.edna import EdnaAdvisor, edna_enabled, get_connector

        if edna_enabled():
            from fitme.agent.llm_client import get_llm_client

            # Circuit-breaker fast path: if Ollama is known-down, don't
            # spend the Edna probe — the run goes straight to Rules.
            if not get_llm_client().breaker.is_open():
                connector = get_connector()
                if connector.wait_healthy(timeout=3.0):
                    return EdnaAdvisor(connector)
    except Exception:
        pass
    llm = LLM()
    return llm if llm.available() else Rules()

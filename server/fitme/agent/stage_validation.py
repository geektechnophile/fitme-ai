"""Edna fashion-designer validation of every autonomous stage outcome (stages 1–12).

Business rule (owner, 2026-12-31): from pipeline stage 1 to 12, every outcome the
autonomous agent produces is validated by the Edna fashion designer, so enterprise
standards are met before the outcome is accepted, and every Edna service call is
appended to the stage's logs while the stage processes.

Two layers, exactly like the rest of the QC chain:

* **Deterministic enterprise checks** (`deterministic_checks`): outcome/fault
  coherence and the artifacts the outcome claims (fitted GLB present, bake cache
  present, walk video present, avatar body present). Cheap, local, always run.
* **Edna fashion-designer review**: the in-process Edna service is asked to judge
  the outcome summary against enterprise garment-construction standards
  (`validated` / `concerns` / `rejected`). It may *block* a pass — concerns or
  rejected downgrade a deterministic pass to needs-review — but it may never
  create one: a deterministic QC failure stays failed however Edna answers, and
  an unreachable or unparseable Edna leaves the deterministic verdict standing
  (recorded honestly as `unavailable`, never silently skipped).

Every validation appends one JSON record to `edna_validation_log.jsonl` in the
job folder (append-only), is mirrored onto the stage's attempt record in
`agent_log.json`, and — when Edna is actually called — onto the job's live event
log (`EDNA_VALIDATION` lines). The enterprise pipeline projection
(`fitme.pipeline_docs.pipeline.build_pipeline`) surfaces the latest record per
pipeline stage 1–12 as `edna_validation`.

Machine-stage → pipeline-stage attribution (the stages whose processing the
outcome evidences): video_to_avatar → 1; photo_to_asset → 2,3,4,5 (drafting,
arrangement, sewing, fabric assignment — the build covers all four);
fit_outfit → 6,9,10,11 (simulation/draping, fit inspection, rendering of the
fit thumbnail, export); walk_bake → 6,12 (simulation, runway drape);
walk_render → 10,12 (rendering, runway walk). Pipeline stages 7–8 (layering,
trims) produce no autonomous outcome in fitme today, so they honestly report
NOT RECORDED until a stage produces something there to validate.

Kill switch: `FITME_STAGE_VALIDATION=0` disables the gate entirely (no records,
no calls). Default on; when Edna is disabled/unreachable each outcome still gets
an `unavailable` record so the absence is visible in the logs.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path

LOG_NAME = "edna_validation_log.jsonl"
# Advisory stage validation must never stall a run (the deterministic QC
# verdict stands without Edna); 10s caps a hung chat. The pattern-
# approval gate keeps its own 30s in fashion_designer.
CHAT_TIMEOUT_S = 10.0

STAGE_PIPELINE_MAP = {
    "video_to_avatar": (1,),
    "photo_to_asset": (2, 3, 4, 5),
    "fit_outfit": (6, 9, 10, 11),
    "walk_bake": (6, 12),
    "walk_render": (10, 12),
}
_RANK = {"validated": 0, "concerns": 1, "rejected": 2}

_CACHE: dict = {"at": 0.0, "validator": None}
_CACHE_TTL_S = 30.0


def gate_enabled() -> bool:
    return os.environ.get("FITME_STAGE_VALIDATION", "1").strip().lower() not in (
        "0", "false", "no", "off")


def pipeline_stages_for(stage_name: str) -> tuple[int, ...]:
    return STAGE_PIPELINE_MAP.get(stage_name, ())


from fitme.agent.contracts import GateVerdict, StageVerdict, extract_json_obj


def blocks_pass(record: dict) -> bool:
    """A validation blocks an otherwise-passing stage: concerns or rejected.

    `unavailable` never blocks (Edna down must not stop the pipeline — the
    deterministic QC chain already ran), and `validated` never blocks."""
    return GateVerdict.blocks_verdict((record or {}).get("verdict"))


# ---------------------------------------------------------------- deterministic core

def deterministic_checks(stage_name: str, report: dict, request: dict) -> dict:
    """Enterprise coherence checks on one produced outcome. Local and total:
    never raises, returns {verdict: ok|concerns, faults, fashion_check}."""
    report = report or {}
    request = request or {}
    faults: list[str] = []
    outcome = report.get("outcome")
    own_faults = [str(f) for f in (report.get("faults") or []) if f]
    if outcome not in ("fitted", "needs_review", "rejected", "broke"):
        faults.append(f"stage produced an unknown outcome {outcome!r}")
    if outcome == "fitted" and own_faults:
        faults.append("outcome is 'fitted' but faults are recorded: "
                      + "; ".join(own_faults[:3])[:240])
    if outcome in ("broke", "rejected") and not own_faults:
        faults.append(f"outcome {outcome!r} carries no fault explanation")
    inputs = report.get("inputs") or {}
    out = Path(request["out"]) if request.get("out") else None

    def need(cond: bool, message: str) -> None:
        if not cond:
            faults.append(message)

    if stage_name == "video_to_avatar" and outcome == "fitted":
        folder = inputs.get("avatar")
        need(bool(folder) and (Path(folder) / "body.npz").is_file(),
             "fitted avatar has no body.npz at its recorded folder")
    if stage_name == "fit_outfit" and outcome in ("fitted", "needs_review") and out is not None \
            and "check" in report:
        # The real fit always records its QC check; the expectation only applies
        # to reports carrying that evidence (a bare outcome dict must not fail
        # on folder contents it never claimed).
        need((out / "output2.glb").is_file(),
             "no fitted garment output2.glb in the job folder for this fit outcome")
    if stage_name == "walk_bake" and inputs.get("cache"):
        need(Path(inputs["cache"]).exists(),
             "walk bake claims a cloth cache that does not exist")
    if stage_name == "walk_render" and outcome == "fitted" and inputs.get("video_out"):
        need(Path(inputs["video_out"]).is_file(),
             "render claims a walk video that does not exist")
    fashion = None
    if out is not None and (out / "fashion_check.json").is_file():
        try:
            fc = json.loads((out / "fashion_check.json").read_text(encoding="utf-8"))
            if isinstance(fc, dict):
                fashion = {"outcome": fc.get("outcome"),
                           "faults": len(fc.get("faults") or [])}
                if fc.get("outcome") not in ("published", None) and outcome == "fitted":
                    faults.append("fashion-designer gate record is not published "
                                  f"({fc.get('outcome')}) while the stage outcome is 'fitted'")
        except Exception:
            fashion = None
    return {"verdict": "concerns" if faults else "ok", "faults": faults,
            "fashion_check": fashion}


def _metrics(check: dict, limit: int = 24) -> dict:
    """Bounded scalar flattening of a QC check dict for the Edna prompt."""
    out: dict = {}
    stack = [("", check or {})]
    while stack and len(out) < limit:
        prefix, value = stack.pop(0)
        if isinstance(value, dict):
            for key in sorted(value, key=str):
                stack.append((f"{prefix}{key}.", value[key]))
        elif isinstance(value, bool) or isinstance(value, (int, float)):
            out[prefix.rstrip(".")] = round(value, 4) if isinstance(value, float) else value
        elif isinstance(value, str) and value:
            out[prefix.rstrip(".")] = value[:60]
        elif isinstance(value, (list, tuple)):
            out[prefix.rstrip(".")] = f"{len(value)} item(s)"
    return out


def _parse_edna(text: str) -> tuple[str, str]:
    """Verdict extraction: the StageVerdict contract first, lenient
    synonyms and a word-scan second. Anything unparseable is
    `unavailable`, which never blocks — a garbled answer must not
    fail a good outcome."""
    if not text:
        return "unavailable", ""
    data = extract_json_obj(text)
    if isinstance(data, dict):
        try:
            parsed = StageVerdict.model_validate(data)
            return parsed.verdict, parsed.summary.strip()[:300]
        except Exception:
            pass  # loose/legacy replies fall through to the synonym map
        word = str(data.get("verdict") or data.get("decision") or "").strip().lower()
        summary = str(data.get("summary") or data.get("reason") or "").strip()[:300]
        if word in ("validated", "valid", "pass", "passed", "approved", "ok"):
            return "validated", summary
        if word in ("concerns", "concern", "warning", "review", "needs_review"):
            return "concerns", summary
        if word in ("rejected", "reject", "fail", "failed", "invalid"):
            return "rejected", summary
    low = text.lower()[:800]
    if "reject" in low or "not valid" in low or "invalid" in low or "fails enterprise" in low:
        return "rejected", text.strip()[:300]
    if "concern" in low or "warning" in low or "needs review" in low:
        return "concerns", text.strip()[:300]
    if "validated" in low or "approved" in low or "meets enterprise" in low:
        return "validated", text.strip()[:300]
    return "unavailable", text.strip()[:300]


# ---------------------------------------------------------------- the validator

class EdnaStageValidator:
    """Validates one produced stage outcome via the Edna fashion designer.

    Duck-typed like the LLM advisors (available()/validate()); the connector is
    injectable for tests. `validate()` never raises — validation must never break
    a run; worst case it records `unavailable` and the deterministic verdict of
    the stage QC chain stands."""

    name = "edna-fashion-designer"

    def __init__(self, connector=None, timeout: float = CHAT_TIMEOUT_S):
        self._connector = connector
        self.timeout = timeout
        self._probed = False
        self._reachable = False
        self._broken_until = 0.0

    def _conn(self):
        if self._connector is None:
            from fitme.agent.edna import get_connector

            self._connector = get_connector()
        return self._connector

    def available(self) -> bool:
        if time.time() < self._broken_until:
            # Circuit breaker: a recent chat failure (e.g. hung Edna) — don't
            # pay another chat timeout this run; retry after the cooldown.
            return False
        if self._probed and self._connector is not None:
            # Cheap live re-check: a DB that died after the probe must
            # stop paying chat/connect timeouts on every stage; the
            # connector heartbeat (5s retry when down) restores this.
            try:
                return bool(self._connector.available())
            except Exception:
                return False
        if not self._probed:
            self._probed = True
            try:
                conn = self._conn()
                self._reachable = bool(conn.available()
                                       or conn.wait_healthy(timeout=3.0))
            except Exception:
                self._reachable = False
        return self._reachable

    def validate(self, stage_name: str, attempt: int, report: dict,
                 request: dict) -> dict:
        report = report or {}
        request = request or {}
        core = deterministic_checks(stage_name, report, request)
        record = {
            "kind": "edna_stage_validation", "v": 1,
            "at": datetime.now(UTC).isoformat(),
            "job_id": request.get("job_id"),
            "machine_stage": stage_name, "attempt": attempt,
            "pipeline_stages": list(pipeline_stages_for(stage_name)),
            "machine_outcome": report.get("outcome"),
            "deterministic": core,
        }
        faults = [f"enterprise check: {f}" for f in core["faults"]]
        if not self.available():
            record["edna"] = {"called": False, "verdict": "unavailable",
                              "summary": "Edna fashion designer unreachable", "ms": 0}
            record["verdict"] = "concerns" if core["faults"] else "unavailable"
            record["faults"] = faults
            return record
        numbers = ", ".join(str(n) for n in pipeline_stages_for(stage_name)) or "?"
        question = (
            "You are the Edna fashion designer validating one outcome of an autonomous "
            "garment-fitting pipeline against enterprise production standards before it "
            f"is accepted. Pipeline stages: {numbers}. Machine stage: {stage_name}, "
            f"attempt {attempt}. Outcome: {report.get('outcome')}. "
            f"Faults: {json.dumps([str(f)[:160] for f in (report.get('faults') or [])][:10])}. "
            f"Deterministic enterprise checks: {core['verdict']}"
            + (f" ({'; '.join(core['faults'])[:300]})" if core["faults"] else "")
            + f". Fashion-gate record: {json.dumps(core.get('fashion_check'))}. "
            f"Key QC metrics: {json.dumps(_metrics(report.get('check') or {}))[:1200]}. "
            'Judge ONLY whether this outcome meets enterprise garment standards to be '
            'accepted/published as-is. Answer as JSON with exactly two fields: '
            '"verdict": one of validated, concerns, rejected; "summary": one sentence '
            "of at most 40 words saying why.")
        started = time.time()
        try:
            text = self._conn().chat_sync(question, [], timeout=self.timeout)
            edna_verdict, summary = _parse_edna(text if isinstance(text, str) else str(text or ""))
        except Exception as e:
            self._broken_until = time.time() + 60.0  # circuit breaker (see available())
            edna_verdict, summary = "unavailable", f"{type(e).__name__}: {e}"
        record["edna"] = {"called": True, "verdict": edna_verdict,
                          "summary": summary[:300],
                          "ms": int((time.time() - started) * 1000)}
        if edna_verdict == "unavailable":
            record["verdict"] = "concerns" if core["faults"] else "unavailable"
        else:
            record["verdict"] = max((edna_verdict,
                                     "concerns" if core["faults"] else "validated"),
                                    key=lambda v: _RANK[v])
        if edna_verdict in ("concerns", "rejected"):
            faults.append(f"Edna fashion designer {edna_verdict}: "
                          f"{summary or 'standards not met'}")
        record["faults"] = faults
        return record

    def unload(self) -> None:  # parity with the LLM advisors; session stays warm
        pass


def unavailable_record(stage_name: str, attempt: int, report: dict, request: dict,
                       reason: str) -> dict:
    """The record written when the validator itself could not run (defensive:
    EdnaStageValidator.validate never raises, but a foreign validator might)."""
    core = deterministic_checks(stage_name, report or {}, request or {})
    return {
        "kind": "edna_stage_validation", "v": 1,
        "at": datetime.now(UTC).isoformat(),
        "job_id": (request or {}).get("job_id"),
        "machine_stage": stage_name, "attempt": attempt,
        "pipeline_stages": list(pipeline_stages_for(stage_name)),
        "machine_outcome": (report or {}).get("outcome"),
        "deterministic": core,
        "edna": {"called": False, "verdict": "unavailable",
                 "summary": reason[:300], "ms": 0},
        "verdict": "concerns" if core["faults"] else "unavailable",
        "faults": [f"enterprise check: {f}" for f in core["faults"]],
    }


def resolve_validator():
    """The process validator, re-resolved at most every 30 s so a restarted
    Edna is picked up without restarting fitme (same contract as llm.pick()).
    None only when the gate is disabled by FITME_STAGE_VALIDATION=0."""
    if not gate_enabled():
        return None
    now = time.time()
    if _CACHE["validator"] is not None and now - _CACHE["at"] < _CACHE_TTL_S:
        return _CACHE["validator"]
    validator = EdnaStageValidator()
    _CACHE.update(at=now, validator=validator)
    return validator


# ---------------------------------------------------------------- the appended log

def append_record(folder, record: dict) -> None:
    """Append one validation record to the job folder's Edna log. Observability
    must never fail a run, so every error is swallowed."""
    if not folder:
        return
    try:
        path = Path(folder) / LOG_NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=True, default=str) + "\n")
    except OSError:
        pass


def read_records(folder) -> list[dict]:
    records = []
    if not folder:
        return records
    try:
        lines = (Path(folder) / LOG_NAME).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return records
    for line in lines:
        if len(line) > 8192:
            continue
        try:
            record = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(record, dict) and record.get("kind") == "edna_stage_validation":
            records.append(record)
    return records


NOT_RECORDED = {
    "status": "NOT RECORDED",
    "detail": "No autonomous outcome was produced for this stage in this job, "
              "so the Edna fashion designer had nothing to validate.",
    "machine_stage": None, "attempt": None, "at": None, "edna_called": False,
}


def stage_summaries(folder) -> dict[int, dict]:
    """Latest validation per pipeline stage 1–12, for the pipeline projection."""
    latest: dict[int, dict] = {}
    for record in read_records(folder):
        summary = {
            "status": str(record.get("verdict") or "unavailable").upper(),
            "detail": (record.get("edna") or {}).get("summary")
                      or ("; ".join(record.get("faults") or [])[:300]),
            "machine_stage": record.get("machine_stage"),
            "attempt": record.get("attempt"),
            "at": record.get("at"),
            "edna_called": bool((record.get("edna") or {}).get("called")),
        }
        for number in record.get("pipeline_stages") or []:
            if isinstance(number, int) and 1 <= number <= 12:
                latest[number] = summary
    return latest

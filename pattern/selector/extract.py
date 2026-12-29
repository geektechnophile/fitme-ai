"""Brief (and optional photo) -> validated ``spec.json``.

The loop is deliberately boring, because boring is what makes a 3B model safe:

1. ask the backend for JSON;
2. parse it, tolerate fenced code blocks and stray prose;
3. validate with ``GarmentSpec`` (pydantic) - the *same* validator the CLI uses;
4. on failure, hand the validator's message back to the model for one repair round;
5. if it still fails, keep the fields that *did* validate and fill the rest from the
   deterministic parser, so a hallucinating model degrades instead of breaking;
6. write ``spec.json`` into the job directory.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ..contracts.spec import GarmentSpec
from . import prompt
from .backends import Backend, BackendError, HeuristicBackend, get_backend
from .heuristic import garment_name, parse_brief

MAX_REPAIRS = 2

_SELECTOR_KEYS = (
    "category",
    "garment_type",
    "gender",
    "avatar",
    "ease_cm",
    "fabric_gsm",
    "stretch_pct",
    "neckline",
    "sleeve",
    "length",
    "seam_allowance_cm",
    "design",
)


@dataclass
class Extraction:
    """What came back, how it got there, and whether it is trustworthy."""

    spec: GarmentSpec
    source: str  # "vlm" | "heuristic" | "fallback"
    backend: str
    model: str
    raw: str
    attempts: int
    repaired: bool = False
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    latency_ms: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "backend": self.backend,
            "model": self.model,
            "attempts": self.attempts,
            "repaired": self.repaired,
            "notes": self.notes,
            "errors": self.errors,
            "latency_ms": round(self.latency_ms, 1),
            "spec": self.spec.model_dump(),
        }


def _json_from(text: str) -> dict[str, Any]:
    """Pull a JSON object out of a model reply, whatever it wrapped it in."""
    if not text or not text.strip():
        raise ValueError("empty reply")
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.S)
    if fenced:
        cleaned = fenced.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the reply")
    return json.loads(cleaned[start : end + 1])


def _slug(text: str, limit: int = 44) -> str:
    return garment_name(text)[:limit]


_SIZES = {"s", "m", "l"}


def _settle_avatar(body: dict[str, Any]) -> None:
    """A model may pair "male" with a female avatar. Gender is the firmer signal,
    the size suffix is the softer one, so keep the size and fix the prefix."""
    avatar = str(body.get("avatar") or "")
    gender = str(body.get("gender") or "")
    size = avatar.split("-")[1] if avatar.count("-") == 1 and avatar.split("-")[1] in {"s", "m", "l"} else "m"
    if gender not in {"male", "female"}:
        gender = "female" if avatar.startswith("female") else "male"
    body["gender"] = gender
    body["avatar"] = f"{gender}-{size}"


#: category -> block. A model may say "skirt" and mean silhouette "top"; category wins.
_BLOCK = {
    "skirt": "skirt",
    "trousers": "trousers",
    "jeans": "trousers",
    "joggers": "trousers",
    "shorts": "trousers",
    "dress": "dress",
}


def _settle_block(body: dict[str, Any]) -> None:
    """Make the design block agree with the category the customer asked for."""
    want = _BLOCK.get(str(body.get("category") or "").lower())
    if want is None:
        return
    design = body.setdefault("design", {})
    if isinstance(design, dict):
        design["silhouette"] = want
    if want in {"skirt", "trousers"}:
        body["sleeve"] = "none"


def _validated(payload: dict[str, Any], brief: str, *, spec_id: str) -> GarmentSpec:
    body = {k: payload[k] for k in _SELECTOR_KEYS if k in payload}
    _settle_avatar(body)
    _settle_block(body)
    body.setdefault("id", spec_id)
    body.setdefault("name", str(payload.get("name") or _slug(brief)).title())
    if not str(body.get("id", "")).strip():
        body["id"] = spec_id
    return GarmentSpec.model_validate(body)


def _merge_with_heuristic(payload: dict[str, Any], brief: str, *, spec_id: str) -> GarmentSpec:
    """Keep whatever the model got right, take the rest from the parser.

    A hallucinating model is not a reason to lose the brief: every field it emits is
    tried in a validated spec, and only the fields that fail are dropped.
    """
    guessed = parse_brief(brief).fields
    merged: dict[str, Any] = dict(guessed)
    for key, value in payload.items():
        if key in _SELECTOR_KEYS:
            merged[key] = value
    merged["design"] = {**guessed.get("design", {}), **(payload.get("design") or {})}
    merged["id"] = spec_id
    merged["name"] = str(payload.get("name") or _slug(brief)).title()
    _settle_avatar(merged)
    _settle_block(merged)

    for _ in range(12):
        try:
            return GarmentSpec.model_validate(merged)
        except ValidationError as exc:
            problems = exc.errors()
            if not problems:
                break
            for err in problems:
                loc = [str(part) for part in err.get("loc", ())]
                if not loc:
                    continue
                head = loc[0]
                if head in {"gender", "avatar"}:  # required: restore, never drop
                    merged[head] = guessed[head]
                elif len(loc) > 1 and isinstance(merged.get(head), dict):
                    merged[head].pop(loc[1], None)
                else:
                    merged.pop(head, None)
            _settle_avatar(merged)
            _settle_block(merged)
    return GarmentSpec.model_validate(merged)


def extract_spec(
    brief: str,
    *,
    image_b64: str | None = None,
    avatar: str | None = None,
    spec_id: str | None = None,
    backend: Backend | None = None,
    on_event=None,
) -> Extraction:
    """Run the extraction loop and return a validated spec."""
    import time

    started = time.perf_counter()
    if not brief or not brief.strip():
        raise ValueError("empty brief")
    spec_id = spec_id or "ai-" + hashlib.sha1(brief.strip().lower().encode()).hexdigest()[:8]
    model = backend or get_backend()
    emit = on_event or (lambda *_a, **_k: None)

    raw = ""
    errors: list[str] = []
    attempts = 0
    source = "vlm"
    repaired = False

    if isinstance(model, HeuristicBackend):
        source = "heuristic"

    while attempts <= MAX_REPAIRS:
        attempts += 1
        try:
            if attempts == 1:
                raw = model.complete(brief, image_b64=image_b64, avatar=avatar)
            else:
                raw = _repair(model, brief, image_b64, avatar, raw, errors)
        except BackendError as exc:
            errors.append(str(exc))
            source = "heuristic"
            emit("backend unavailable", detail=str(exc), level="WARN")
            break

        try:
            payload = _json_from(raw)
            spec = _validated(payload, brief, spec_id=spec_id)
            if attempts > 1:
                repaired = True
            return Extraction(
                spec=spec,
                source=source,
                backend=model.info.backend,
                model=model.info.name,
                raw=raw,
                attempts=attempts,
                repaired=repaired,
                notes=[f"validated on attempt {attempts}"],
                errors=errors,
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        except (ValueError, ValidationError) as exc:
            errors.extend(_error_lines(exc))
            emit("reject spec", detail=_error_lines(exc)[0][:120], level="WARN")

    # out of repairs: degrade rather than fail
    try:
        payload = _json_from(raw)
    except (ValueError, json.JSONDecodeError):
        payload = {}
    try:
        spec = _merge_with_heuristic(payload, brief, spec_id=spec_id)
        if source in {"vlm", "fallback"}:
            # nothing usable came back, so the answer is the parser's, not a merge
            source = "fallback" if payload else "heuristic"
        if payload:
            errors.append("merged the model answer with the deterministic parser")
    except Exception as exc:  # noqa: BLE001 - last resort
        from .heuristic import build_spec

        spec = build_spec(brief, avatar=avatar, spec_id=spec_id)
        source = "heuristic"
        errors.append(f"heuristic fallback ({type(exc).__name__})")
    return Extraction(
        spec=spec,
        source=source,
        backend=model.info.backend,
        model=model.info.name,
        raw=raw,
        attempts=attempts,
        repaired=repaired,
        notes=["model answer could not be validated; parser took over"],
        errors=errors,
        latency_ms=(time.perf_counter() - started) * 1000.0,
    )


def _repair(model: Backend, brief: str, image_b64: str | None, avatar: str | None, previous: str, errors):
    """Second chance: resend with the validator's own complaints."""
    if isinstance(model, HeuristicBackend):
        # nothing to repair - the parser is deterministic, so re-ask is pointless
        return model.complete(brief, image_b64=image_b64, avatar=avatar)
    return model.complete(
        brief + "\n\n" + prompt.repair_message(errors, previous),
        image_b64=image_b64,
        avatar=avatar,
    )


def _error_lines(exc: Exception) -> list[str]:
    if isinstance(exc, ValidationError):
        out = []
        for err in exc.errors()[:8]:
            loc = ".".join(str(p) for p in err.get("loc", ()))
            out.append(f"{loc}: {err.get('msg')}")
        return out or [str(exc)]
    return [str(exc)]


def write_spec_file(spec: GarmentSpec, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "spec.json"
    path.write_text(json.dumps(spec.model_dump(), indent=2), encoding="utf-8")
    return path


__all__ = ["MAX_REPAIRS", "Extraction", "extract_spec", "write_spec_file"]

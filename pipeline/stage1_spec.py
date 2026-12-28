"""Stage 1: messy input -> strict ``spec.json``.

Backends (all isolated behind this file, all selected by config/flags):

* ``offline``      -- deterministic keyword/regex extractor. No model, no GPU,
                      always available, used as the pipeline's floor.
* ``ollama``       -- local Ollama server (Qwen2.5-VL / LLaVA-NeXT).
* ``openai``       -- any OpenAI-compatible endpoint (vLLM, llama.cpp, TGI).
* ``transformers`` -- in-process HF model (needs ``transformers`` + weights).

Every backend's output goes through the same Pydantic gate, and a failed
validation triggers exactly one repair round-trip with the error text attached.
That is cheaper than a retry loop and it keeps the failure legible.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pipeline.schema import (
    SIZE_TABLE,
    GarmentSpec,
    MaterialType,
    Measurements,
    StitchType,
)
from pipeline.workspace import Workspace

ALLOWED_KEYS = (
    "category, silhouette, neckline, sleeve, length, ease_cm, size, measurements_cm, "
    "fabric_gsm, stretch_pct, material_type, seam_allowance_cm, stitch_type"
)

SYSTEM_PROMPT = f"""You are a garment technical designer. Read the user's request (and the
attached sketch or photo, if any) and return ONE JSON object, nothing else.

Required keys: {ALLOWED_KEYS}.

Rules:
- "category": one lowercase word (shirt, tee, blouse, dress, trousers, skirt, jacket, coat, hoodie, shorts, vest).
- "ease_cm": object {{"chest": n, "waist": n, "hip": n}} in cm (negative for knit/stretch).
- "measurements_cm": object {{"chest","waist","hip","height","shoulder"}} in cm.
  If the user gave no measurements, infer a plausible adult body for the stated size.
- "fabric_gsm": integer grams per square metre (e.g. 160 cotton jersey, 380 denim).
- "material_type": one of cotton, denim, silk, sheer, knit.
- "stitch_type": one of lockstitch, overlock, topstitch.
- "length": a string with units, e.g. "72cm", or a word like "cropped".
- "seam_allowance_cm": number, default 1.0.
No prose. No markdown fences. JSON only."""


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    ws = Workspace(Path(args.workspace))
    try:
        run(ws, args)
    except (FileNotFoundError, RuntimeError, ValueError, ValidationError) as exc:
        print(f"stage1: {exc}", file=sys.stderr)
        return 2
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.stage1_spec",
        description="Stage 1: input (prompt/sketch/photo) -> spec.json",
    )
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--mode", default="text", choices=["text", "sketch", "photo", "scan"])
    parser.add_argument("--backend", default="auto", choices=["auto", "offline", "ollama", "openai", "transformers"])
    parser.add_argument("--model", default=None, help="model name for the chosen backend")
    parser.add_argument("--endpoint", default=None, help="base URL for ollama/openai backends")
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--json", action="store_true")
    return parser


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def run(ws: Workspace, args: argparse.Namespace) -> dict:
    prompt = _read_prompt(ws)
    image = _read_image(ws, args.mode)
    if not prompt and image is None:
        raise ValueError("no input: put text in input/prompt.txt or an image in input/sketch.png / input/photo.png")

    backend = _resolve_backend(args.backend)
    warnings: list[str] = []
    payload: dict[str, Any] | None = None
    error_note = ""

    for attempt in (1, 2):
        try:
            if backend == "offline":
                payload = heuristic_spec(prompt, mode=args.mode, image=image)
            elif backend == "ollama":
                payload = _ollama(prompt, image, args, error_note)
            elif backend == "openai":
                payload = _openai(prompt, image, args, error_note)
            else:
                payload = _transformers(prompt, image, args, error_note)
            spec = GarmentSpec.from_mapping(payload)
            break
        except ValidationError as exc:
            error_note = str(exc)[:1500]
            warnings.append(f"{backend} returned an invalid spec on attempt {attempt}: {exc.errors()[0]['msg']}")
            if backend == "offline" or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if backend == "offline":
                raise
            warnings.append(f"{backend} unavailable ({exc}); falling back to the offline extractor")
            backend = "offline"
            payload = heuristic_spec(prompt, mode=args.mode, image=image)
            spec = GarmentSpec.from_mapping(payload)
            break
    else:  # pragma: no cover - loop always breaks or raises
        raise RuntimeError("spec extraction failed")

    spec.to_json(ws.path("spec"))
    warnings.extend(spec.warnings())
    for warning in warnings:
        ws.warn(f"spec: {warning}")

    report = {
        "backend": backend,
        "mode": args.mode,
        "model": args.model,
        "input": {
            "prompt_chars": len(prompt or ""),
            "image": str(image["path"]) if image else None,
        },
        "spec": spec.model_dump(mode="json"),
        "spec_hash": spec.spec_hash(),
        "warnings": warnings,
    }
    _write_json(ws.root / "qa" / "spec_report.json", report)
    print(f"stage1: {backend} -> spec.json ({spec.category}, size {spec.size}, {spec.material_type.value})")
    for warning in warnings:
        print(f"  warn: {warning}")
    if args.json:
        print(json.dumps(report, indent=2))
    return report


def _resolve_backend(requested: str) -> str:
    if requested != "auto":
        return requested
    env = os.environ.get("FITME_SPEC_BACKEND")
    return env if env else "offline"


def _read_prompt(ws: Workspace) -> str:
    path = ws.path("prompt")
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _read_image(ws: Workspace, mode: str) -> dict | None:
    for name in (("sketch", "photo") if mode == "sketch" else ("photo", "sketch")):
        path = ws.path(name)
        if path.is_file() and path.stat().st_size > 0:
            return {"path": path, "b64": base64.b64encode(path.read_bytes()).decode()}
    return None


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------
def _ollama(prompt: str, image: dict | None, args, error_note: str) -> dict:
    base = args.endpoint or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    model = args.model or os.environ.get("FITME_VLM", "qwen2.5vl:7b")
    body: dict[str, Any] = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": _user_text(prompt, error_note),
                **({"images": [image["b64"]]} if image else {}),
            },
        ],
    }
    data = _post_json(f"{base.rstrip('/')}/api/chat", body, args.timeout)
    return _extract_json(data.get("message", {}).get("content", ""))


def _openai(prompt: str, image: dict | None, args, error_note: str) -> dict:
    base = args.endpoint or os.environ.get("OPENAI_BASE_URL", "http://127.0.0.1:8000/v1")
    model = args.model or os.environ.get("FITME_VLM", "Qwen/Qwen2.5-VL-7B-Instruct")
    content: list[dict[str, Any]] = [{"type": "text", "text": _user_text(prompt, error_note)}]
    if image:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{image['b64']}"},
            }
        )
    body = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
    }
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("OPENAI_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = _post_json(f"{base.rstrip('/')}/chat/completions", body, args.timeout, headers)
    return _extract_json(data["choices"][0]["message"]["content"])


def _transformers(prompt: str, image: dict | None, args, error_note: str) -> dict:
    try:
        from PIL import Image  # type: ignore
        from transformers import AutoModelForVision2Seq, AutoProcessor  # type: ignore
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "transformers backend needs 'transformers' and 'pillow' in this environment"
        ) from exc

    model_id = args.model or os.environ.get("FITME_VLM", "Qwen/Qwen2.5-VL-7B-Instruct")
    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForVision2Seq.from_pretrained(model_id, device_map="auto")
    content: list[dict[str, Any]] = [{"type": "text", "text": _user_text(prompt, error_note)}]
    if image:
        content.append({"type": "image", "image": Image.open(image["path"])})
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content},
    ]
    inputs = processor.apply_chat_template(
        messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt"
    )
    output = model.generate(**inputs.to(model.device), max_new_tokens=1200, do_sample=False)
    text = processor.batch_decode(output[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0]
    return _extract_json(text)


def _user_text(prompt: str, error_note: str) -> str:
    text = f"Design request:\n{prompt.strip() or '(no text: infer from the image)'}"
    if error_note:
        text += (
            "\n\nYour previous answer failed schema validation with these errors:\n"
            f"{error_note}\nReturn corrected JSON only."
        )
    return text


def _post_json(url: str, body: dict, timeout: float, headers: dict | None = None) -> dict:
    payload = json.dumps(body).encode()
    request = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json", **(headers or {})}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


def _extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model response."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"```\s*$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    depth = 0
    start = -1
    for index, char in enumerate(text):
        if char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                return json.loads(text[start : index + 1])
    raise ValueError("no JSON object found in the model response")


# ---------------------------------------------------------------------------
# Offline extractor
# ---------------------------------------------------------------------------
# Order matters: the most specific garment word wins. Matching is on word
# boundaries, so "short sleeve tee" is a tee, not a pair of shorts.
_CATEGORY_HINTS = (
    ("t-shirt", "tee"), ("tshirt", "tee"), ("tee", "tee"),
    ("trousers", "trousers"), ("trouser", "trousers"), ("pants", "trousers"),
    ("jeans", "trousers"), ("chinos", "trousers"), ("slacks", "trousers"),
    ("shorts", "shorts"), ("skirt", "skirt"),
    ("dress", "dress"), ("gown", "dress"), ("frock", "dress"),
    ("hoodie", "hoodie"), ("sweatshirt", "hoodie"), ("sweater", "hoodie"),
    ("jacket", "jacket"), ("blazer", "jacket"), ("coat", "coat"), ("parka", "coat"),
    ("blouse", "blouse"), ("shirt", "shirt"), ("vest", "vest"),
    ("jumpsuit", "jumpsuit"), ("top", "top"), ("suit", "jacket"),
)

# Most specific fabric first: "cotton jersey" must resolve to knit, not cotton.
_MATERIAL_HINTS = (
    ("chiffon", MaterialType.sheer, 60), ("sheer", MaterialType.sheer, 60),
    ("satin", MaterialType.silk, 110), ("silk", MaterialType.silk, 90),
    ("denim", MaterialType.denim, 380), ("jean", MaterialType.denim, 380),
    ("fleece", MaterialType.knit, 320), ("jersey", MaterialType.knit, 180),
    ("rib", MaterialType.knit, 240), ("knit", MaterialType.knit, 200),
    ("linen", MaterialType.cotton, 190), ("poplin", MaterialType.cotton, 130),
    ("wool", MaterialType.cotton, 300), ("cotton", MaterialType.cotton, 160),
)


def heuristic_spec(prompt: str, mode: str = "text", image: dict | None = None) -> dict:
    """Deterministic floor: always produces a valid spec, never a network call."""
    text = (prompt or "").lower()

    category = "shirt"
    for needle, value in _CATEGORY_HINTS:
        if re.search(rf"\b{re.escape(needle)}\b", text):
            category = value
            break

    material = MaterialType.cotton
    gsm = 160
    for needle, value, grams in _MATERIAL_HINTS:
        if needle in text:
            material, gsm = value, grams
            break

    size = "M"
    size_match = re.search(r"\b(size|us|eu)\s*_?([xsml]{1,3}|\d{1,2})\b", text)
    if size_match:
        size = size_match.group(2).upper()
    if size not in SIZE_TABLE:
        size = "M"

    measurements = Measurements.from_size(size)

    def number(pattern: str) -> float | None:
        match = re.search(pattern, text)
        if not match:
            return None
        try:
            return float(match.group(1))
        except (TypeError, ValueError):
            return None

    overrides = {
        "chest": number(r"chest\s*(?:of|:)?\s*(\d{2,3})"),
        "waist": number(r"waist\s*(?:of|:)?\s*(\d{2,3})"),
        "hip": number(r"hip\w*\s*(?:of|:)?\s*(\d{2,3})"),
        "height": number(r"(?:height|tall)\s*(?:of|:)?\s*(\d{3})"),
        "shoulder": number(r"shoulder\w*\s*(?:of|:)?\s*(\d{2})"),
    }
    measurements = measurements.model_copy(
        update={k: v for k, v in overrides.items() if v is not None}
    )

    sleeve = "long"
    if any(word in text for word in ("sleeveless", "tank", "strapless", "tube")):
        sleeve = "sleeveless"
    elif any(word in text for word in ("short sleeve", "short-sleeve", "cap sleeve")):
        sleeve = "short"
    elif any(word in text for word in ("3/4", "three-quarter", "elbow")):
        sleeve = "three-quarter"

    neckline = "crew"
    for needle, value in (
        ("v-neck", "v-neck"), ("v neck", "v-neck"), ("scoop", "scoop"), ("boat", "boat"),
        ("square", "square"), ("halter", "halter"), ("off-shoulder", "off-shoulder"),
        ("collar", "shirt collar"), ("turtle", "turtleneck"), ("hood", "hooded"),
        ("sweetheart", "sweetheart"),
    ):
        if needle in text:
            neckline = value
            break

    silhouette = "regular"
    for needle in ("oversized", "relaxed", "fitted", "slim", "a-line", "bodycon", "boxy"):
        if needle in text:
            silhouette = needle
            break

    length_match = re.search(r"(\d{2,3})\s*cm", text)
    if length_match:
        length = f"{length_match.group(1)}cm"
    else:
        length = next(
            (word for word in ("cropped", "mini", "midi", "maxi", "floor-length", "knee-length") if word in text),
            "regular",
        )

    ease_chest = number(r"ease\s*(?:of|:)?\s*(\d{1,2})")
    ease = ease_chest if ease_chest is not None else (2.0 if material is MaterialType.knit else 6.0)
    stretch = 0.0
    stretch_match = re.search(r"(\d{1,3})\s*%\s*stretch", text)
    if stretch_match:
        stretch = min(100.0, float(stretch_match.group(1)))
    elif material is MaterialType.knit:
        stretch = 25.0

    stitch = "overlock" if material is MaterialType.knit else "lockstitch"
    if "topstitch" in text:
        stitch = "topstitch"

    gsm_match = number(r"(\d{3})\s*(?:gsm|g/m2|g/m²)")
    if gsm_match:
        gsm = int(gsm_match)

    return {
        "category": category,
        "silhouette": silhouette,
        "neckline": neckline,
        "sleeve": sleeve,
        "length": length,
        "ease_cm": {"chest": ease, "waist": max(0.0, ease - 1.5), "hip": max(0.0, ease - 0.5)},
        "size": size,
        "measurements_cm": measurements.model_dump(),
        "fabric_gsm": int(gsm),
        "stretch_pct": stretch,
        "material_type": material.value,
        "seam_allowance_cm": 1.0,
        "stitch_type": StitchType(stitch).value,
    }


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

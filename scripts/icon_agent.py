#!/usr/bin/env python3
"""Autonomous icon agent — generate, verify and cache the viewer pictograms.

Why this exists
---------------
`patterns/icons/*.webp` started life as hand-made plates. Drawing a new one by
hand does not scale, and a viewer that shows a blank tile for a garment family
nobody has drawn yet is a bug. This agent closes that hole by itself: it works
out which icon keys are missing from the cache, asks a local model to draw
them, refuses anything that does not pass a gate, normalises what survives to a
sub-5 KB WebP, and records the result so every later run is a no-op.

It is built for a **2 GB machine**. Three backends, in order of preference:

  images  POST {endpoint}/v1/images/generations   (sd.cpp, ComfyUI bridge,
          LocalAI, anything OpenAI-compatible serving a 256–512 px model;
          SD-Turbo / Tiny-SD at 512 fp16 peaks ≈1.6 GB, one step)
  llm     POST {endpoint}/v1/chat/completions     (a 0.5B–1.1B instruct model
          that emits SVG: Qwen2.5-Coder-0.5B Q4_K_M ≈400 MB RAM, TinyLlama-1.1B
          Q4 ≈700 MB — both comfortably inside 2 GB)
  sketch  built-in deterministic vector art       (scripts/icon_sketch.py, no
          model, no network, always available — this is what runs when nothing
          else is configured)

Every icon that lands is a *drawing*, not a photograph: ink on white, so it can
be multiplied into the cream tile.

The loop, per key
-----------------
    plan → prompt → render → parse → rasterise → gate → normalise → dedupe
         → write WebP + record in _cache.json          (or: repair hint, retry)

The gate is what makes it autonomous rather than optimistic: a candidate must
be a well-formed SVG of real primitives, must put 0.4–45 % ink on the canvas,
must not bleed off the frame, must compress under the byte budget, and must not
be a near-copy of a plate that already exists. A failure is fed straight back
into the next prompt ("your last drawing bled off the left edge"), up to
`--retries`, and then the key is quarantined in the cache with the reason.

Cache
-----
`patterns/icons/_cache.json` is the memo: filename, sha256, bytes, perceptual
hash, backend, model, attempt count, timestamp. Commit it with the plates —
that is what makes the set static and reusable. A second run over a finished
set does nothing at all.

    python3 scripts/icon_agent.py --status
    python3 scripts/icon_agent.py                       # fill what's missing
    python3 scripts/icon_agent.py --all --backend sketch --force
    python3 scripts/icon_agent.py --keys sock,hat --backend llm
    python3 scripts/icon_agent.py --selftest
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "patterns" / "icons"
CACHE = ICONS / "_cache.json"
LOCK = ICONS / ".agent.lock"
RASTER = ROOT / "scripts" / "icon_raster.js"

BUDGET = 5 * 1024          # bytes per plate
CANVAS = 256               # plate coordinate space
QA_RASTER = 512            # px used for the gate
INK_MIN, INK_MAX = 0.004, 0.45
EDGE_PX = 3                # ink must stay this far from the frame
MASK = 32                  # ink mask resolution for the duplicate test
MASK_IOU_MAX = 0.90        # above this a candidate is "the same drawing"

CACHE_VERSION = 1

sys.path.insert(0, str(ROOT / "scripts"))
import icon_plates as plates          # noqa: E402  (shares the normaliser)
import icon_sketch as sketch          # noqa: E402  (the offline backend)


# --------------------------------------------------------------------------
# what each key is, in words — used for prompts and for --status
# --------------------------------------------------------------------------
SPEC: dict[str, str] = {
    "man": "a head-and-shoulders portrait of a man, front view, short hair, plain shirt",
    "woman": "a head-and-shoulders portrait of a woman, front view, shoulder-length hair, plain top",
    "boy": "a head-and-shoulders portrait of a ten-year-old boy, front view, plain sweater",
    "girl": "a head-and-shoulders portrait of a ten-year-old girl, front view, hair tied back, dress collar",
    "tee": "a plain short-sleeve crew-neck t-shirt, flat front view, sleeves out",
    "shirt": "a button-up collared dress shirt with a chest pocket, flat front view",
    "hoodie": "a pullover hooded sweatshirt with a kangaroo pocket, flat front view",
    "blazer": "a single-breasted tailored blazer with notch lapels and flap pockets, flat front view",
    "coat": "a long double-breasted overcoat with a wide lapel and belt, flat front view",
    "dress": "a sleeveless A-line dress with a fitted bodice, flat front view",
    "skirt": "a pleated midi skirt with a waistband, flat front view",
    "jeans": "a pair of straight-leg five-pocket denim jeans, flat front view, legs together",
    "trousers": "a pair of flat-front dress trousers with pressed creases, flat front view",
    "shorts": "a pair of casual chino shorts with turn-ups, flat front view",
    "jumpsuit": "a belted utility jumpsuit with a collar and chest pockets, flat front view",
    "bra": "a lace bralette with thin straps, flat front view",
    "brief": "a pair of plain cotton brief underwear, flat front view",
    "slip": "a bias-cut satin slip dress with thin straps and a lace hem, flat front view",
    "robe": "a long open kimono-style robe with wide sleeves and a belt, flat front view",
    "poncho": "a sleeveless fringed wool poncho with a neck slit, flat front view",
    "apron": "a canvas bib apron with a chest pocket and waist ties, flat front view",
    "sash": "a wide fabric sash knotted in the middle with two tails, flat front view",
    "sock": "a single ribbed crew sock with a cuff, heel and toe, side view",
    "swim": "a one-piece swimsuit with tank straps and high-cut legs, flat front view",
    "hat": "a wide-brim felt hat with a pinched crown and a ribbon band",
}

SVG_PROMPT = (
    "You are a pattern-catalogue illustrator. Draw {spec}.\n"
    "Return ONE SVG element and nothing else — no prose, no markdown fences.\n"
    "Rules: viewBox=\"0 0 {size} {size}\"; black ink strokes only "
    "(stroke=\"#141110\", fill=\"none\"); stroke-width 2 to 2.5; no <text>, "
    "no <image>, no gradients, no background rectangle; the drawing is centred "
    "and keeps a {margin} unit margin on every side."
)
IMAGE_PROMPT = (
    "Black-and-white ink line drawing of {spec}, technical fashion-catalogue "
    "plate. Fine clean contours with light hatching, pure white background, "
    "black ink only, no colour, no shading gradient, no text, no logos, "
    "no person, centred, square composition."
)


# --------------------------------------------------------------------------
# backends
# --------------------------------------------------------------------------
class Backend:
    name = "base"
    kind = "svg"           # "svg" or "raster"

    def available(self) -> tuple[bool, str]:
        return True, "built in"

    def render(self, key: str, spec: str, hint: str) -> str | bytes:
        raise NotImplementedError


class SketchBackend(Backend):
    """Deterministic vector art. Always available, no model, no network."""

    name = "sketch"
    kind = "svg"

    def render(self, key: str, spec: str, hint: str) -> str:
        return sketch.svg_for(key)


class LlmSvgBackend(Backend):
    """A small instruct model that emits SVG, served OpenAI-compatibly."""

    name = "llm"
    kind = "svg"

    def __init__(self, timeout: float = 120.0, temperature: float = 0.7):
        self.endpoint = (os.environ.get("FITME_ICON_LLM")
                         or os.environ.get("FITME_LLM_ENDPOINT") or "").rstrip("/")
        self.key = (os.environ.get("FITME_ICON_LLM_KEY")
                    or os.environ.get("FITME_LLM_API_KEY") or "")
        self.model = (os.environ.get("FITME_ICON_MODEL")
                      or os.environ.get("FITME_LLM_MODEL") or "qwen2.5-coder:0.5b")
        self.timeout = timeout
        self.temperature = temperature

    def available(self) -> tuple[bool, str]:
        if not self.endpoint:
            return False, "set FITME_ICON_LLM (or FITME_LLM_ENDPOINT) to an OpenAI-compatible server"
        return True, f"{self.model} at {self.endpoint}"

    def render(self, key: str, spec: str, hint: str) -> str:
        prompt = SVG_PROMPT.format(spec=spec, size=CANVAS, margin=24)
        if hint:
            prompt += f"\nYour previous attempt was rejected: {hint}. Fix that."
        body = json.dumps({
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": 1200,
            "messages": [
                {"role": "system", "content": "You reply with SVG markup only."},
                {"role": "user", "content": prompt},
            ],
        }).encode()
        req = urllib.request.Request(
            self.endpoint + "/v1/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.key}"} if self.key else {})})
        with urllib.request.urlopen(req, timeout=self.timeout) as res:
            data = json.loads(res.read().decode())
        text = data["choices"][0]["message"]["content"]
        return _extract_svg(text)


class ImageBackend(Backend):
    """Any OpenAI-compatible image endpoint serving a small diffusion model."""

    name = "images"
    kind = "raster"

    def __init__(self, timeout: float = 180.0, size: int = 512):
        self.endpoint = (os.environ.get("FITME_ICON_IMAGE")
                         or os.environ.get("FITME_IMAGE_ENDPOINT") or "").rstrip("/")
        self.key = (os.environ.get("FITME_ICON_IMAGE_KEY")
                    or os.environ.get("FITME_IMAGE_API_KEY") or "")
        self.model = os.environ.get("FITME_ICON_IMAGE_MODEL") or "sd-turbo"
        self.timeout = timeout
        self.size = size

    def available(self) -> tuple[bool, str]:
        if not self.endpoint:
            return False, "set FITME_ICON_IMAGE to an OpenAI-compatible images endpoint"
        return True, f"{self.model} at {self.endpoint}"

    def render(self, key: str, spec: str, hint: str) -> bytes:
        prompt = IMAGE_PROMPT.format(spec=spec)
        if hint:
            prompt += f" Avoid: {hint}."
        body = json.dumps({
            "model": self.model, "prompt": prompt, "n": 1,
            "size": f"{self.size}x{self.size}", "response_format": "b64_json",
        }).encode()
        req = urllib.request.Request(
            self.endpoint + "/v1/images/generations", data=body,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.key}"} if self.key else {})})
        with urllib.request.urlopen(req, timeout=self.timeout) as res:
            data = json.loads(res.read().decode())
        item = (data.get("data") or [{}])[0]
        if item.get("b64_json"):
            return base64.b64decode(item["b64_json"])
        if item.get("url"):
            with urllib.request.urlopen(item["url"], timeout=self.timeout) as res:
                return res.read()
        raise RuntimeError("image endpoint returned no bitmap")


def _extract_svg(text: str) -> str:
    """Pull the first <svg …>…</svg> out of a model reply, fences and all."""
    if not text:
        raise RuntimeError("model returned nothing")
    m = re.search(r"<svg\b.*?</svg>", text, re.S | re.I)
    if not m:
        raise RuntimeError("reply contained no <svg> element")
    return m.group(0)


# --------------------------------------------------------------------------
# rasterising and the gate
# --------------------------------------------------------------------------
def svg_to_png(svg_text: str, size: int = QA_RASTER) -> bytes:
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "plate.svg"
        dst = Path(td) / "plate.png"
        src.write_text(svg_text)
        proc = subprocess.run(
            ["node", str(RASTER), str(src), str(dst), str(size), "white"],
            capture_output=True, text=True)
        if proc.returncode != 0 or not dst.exists():
            raise RuntimeError((proc.stderr or "rasteriser failed").strip()[:200])
        return dst.read_bytes()


def _inkify(data: bytes) -> "Any":
    """Turn a rendered plate (SVG raster or diffusion bitmap) into ink-on-white.

    Diffusion output arrives with tone; posterising here keeps every plate in
    the same idiom as the hand drawings: dark strokes, white paper.
    """
    from PIL import Image, ImageOps

    im = Image.open(io.BytesIO(data)).convert("L")
    im = ImageOps.autocontrast(im, cutoff=0)
    im = im.point(lambda v: 255 if v > 200 else (0 if v < 110 else v))
    return im


def qa(im, budget: int) -> tuple[bool, str, dict]:
    """The gate. Returns (ok, reason, measurements)."""
    from PIL import Image

    w, h = im.size
    px = im.load()
    ink = 0
    edge = 0
    for y in range(h):
        for x in range(w):
            if px[x, y] < 200:
                ink += 1
                if x < EDGE_PX or y < EDGE_PX or x >= w - EDGE_PX or y >= h - EDGE_PX:
                    edge += 1
    frac = ink / float(w * h)
    measures = {"ink": round(frac, 4), "edge": edge}
    if ink == 0:
        return False, "nothing was drawn", measures
    if frac < INK_MIN:
        return False, f"almost empty ({frac:.2%} ink)", measures
    if frac > INK_MAX:
        return False, f"too heavy ({frac:.2%} ink, the plate should read as line art)", measures
    if edge:
        return False, "the drawing bleeds off the canvas", measures
    return True, "", measures


def ink_mask(im) -> bytes:
    """32 × 32 ink mask, packed as bits — the duplicate fingerprint.

    A difference hash is far too coarse for line art: everything sparse hashes
    alike, so unrelated garments collide. A downscaled ink mask keeps the
    layout, and overlap (IoU) answers "is this the same drawing?" directly.
    """
    small = im.resize((MASK, MASK))
    px = small.load()
    out = bytearray((MASK * MASK + 7) // 8)
    for y in range(MASK):
        for x in range(MASK):
            if px[x, y] < 200:
                i = y * MASK + x
                out[i >> 3] |= 1 << (7 - (i & 7))
    return bytes(out)


def mask_iou(a: bytes, b: bytes) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    inter = union = 0
    for x, y in zip(a, b):
        inter += bin(x & y).count("1")
        union += bin(x | y).count("1")
    return (inter / union) if union else 0.0


def mask_b64(mask: bytes) -> str:
    return base64.b64encode(mask).decode()


def mask_from_b64(text: str) -> bytes:
    try:
        return base64.b64decode(text) if text else b""
    except Exception:                                        # noqa: BLE001
        return b""


# --------------------------------------------------------------------------
# cache
# --------------------------------------------------------------------------
def load_cache() -> dict:
    if CACHE.exists():
        try:
            data = json.loads(CACHE.read_text())
            if isinstance(data, dict) and "plates" in data:
                return data
        except json.JSONDecodeError:
            pass
    return {"version": CACHE_VERSION, "budget": BUDGET, "canvas": CANVAS,
            "generated_at": None, "plates": {}}


def save_cache(cache: dict) -> None:
    cache["version"] = CACHE_VERSION
    cache["budget"] = BUDGET
    cache["canvas"] = CANVAS
    cache["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tmp = CACHE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cache, indent=2, sort_keys=True) + "\n")
    tmp.replace(CACHE)


def bootstrap(cache: dict) -> tuple[dict, bool]:
    """Adopt plates that are already on disk as 'seed' entries."""
    changed = False
    for key in SPEC:
        entry = cache["plates"].get(key)
        path = ICONS / f"{key}.webp"
        if entry and entry.get("status") == "ok" and path.exists():
            continue
        if path.exists():
            data = path.read_bytes()
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(data)).convert("L")
                cache["plates"][key] = {
                    "file": path.name, "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "mask": mask_b64(ink_mask(im)), "source": "seed",
                    "model": None, "attempts": 0,
                    "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "status": "ok",
                }
                changed = True
            except Exception:                                  # unreadable plate
                cache["plates"].pop(key, None)
                changed = True
    return cache, changed


def entry_ok(key: str, cache: dict, budget: int) -> tuple[bool, str]:
    entry = cache["plates"].get(key)
    if not entry or entry.get("status") != "ok":
        return False, (entry or {}).get("reason", "no cache entry")
    path = ICONS / entry.get("file", f"{key}.webp")
    if not path.exists():
        return False, "plate file is gone"
    data = path.read_bytes()
    if len(data) > budget:
        return False, f"plate is {len(data)} B, over the {budget} B budget"
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        return False, "plate changed on disk since it was cached"
    return True, ""


# --------------------------------------------------------------------------
# the loop
# --------------------------------------------------------------------------
def run_job(key: str, backend: Backend, cache: dict, budget: int,
            retries: int, verbose: bool = False) -> dict:
    """Attempt one key: render → gate → normalise → dedupe → cache."""
    from PIL import Image

    spec = SPEC.get(key, key)
    others = {k: mask_from_b64(v.get("mask", ""))
              for k, v in cache["plates"].items()
              if k != key and v.get("status") == "ok" and v.get("mask")}
    history: list[dict] = []
    hint = ""

    for attempt in range(1, retries + 2):
        started = time.time()
        try:
            raw = backend.render(key, spec, hint)
            png = raw.encode() if isinstance(raw, str) else raw
            if backend.kind == "svg":
                if "<text" in png.decode("utf-8", "ignore").lower():
                    raise RuntimeError("drawing used <text>")
                png = svg_to_png(png.decode("utf-8"))
            im = _inkify(png)
            ok, reason, measures = qa(im, budget)
            if not ok:
                raise RuntimeError(reason)

            squared = plates._square(im)
            data, quality = plates._encode(squared, budget)
            if len(data) > budget:
                raise RuntimeError(f"will not fit the budget ({len(data)} B)")
            mask = ink_mask(squared)
            for other, om in others.items():
                overlapping = mask_iou(mask, om)
                if overlapping > MASK_IOU_MAX:
                    raise RuntimeError(
                        f"overlaps the existing '{other}' plate "
                        f"({overlapping:.0%}) — that is the same drawing")

            out = ICONS / f"{key}.webp"
            out.write_bytes(data)
            entry = {
                "file": out.name, "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "mask": mask_b64(mask), "quality": quality,
                "source": backend.name,
                "model": getattr(backend, "model", None),
                "prompt": hashlib.sha256(spec.encode()).hexdigest()[:16],
                "attempts": attempt, "status": "ok",
                "ink": measures["ink"],
                "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            cache["plates"][key] = entry
            history.append({"attempt": attempt, "backend": backend.name, "ok": True,
                            "ms": int((time.time() - started) * 1000)})
            if verbose:
                print(f"  ok    {key:10s} {len(data) / 1024:4.2f} KB  "
                      f"q{quality}  ink {measures['ink']:.1%}  "
                      f"{backend.name} attempt {attempt}")
            return {"key": key, "status": "ok", "entry": entry, "attempts": history}

        except Exception as exc:                       # noqa: BLE001 — feedback loop
            reason = str(exc).strip() or exc.__class__.__name__
            history.append({"attempt": attempt, "backend": backend.name,
                            "ok": False, "reason": reason,
                            "ms": int((time.time() - started) * 1000)})
            hint = reason
            if verbose:
                print(f"  retry {key:10s} {reason}")

    cache["plates"][key] = {
        "file": None, "status": "failed", "attempts": len(history),
        "reason": hint, "source": backend.name, "model": getattr(backend, "model", None),
        "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    return {"key": key, "status": "failed", "reason": hint, "attempts": history}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def pick_backend(name: str) -> Backend:
    if name == "sketch":
        return SketchBackend()
    if name == "llm":
        b = LlmSvgBackend()
        ok, why = b.available()
        if not ok:
            raise SystemExit(f"llm backend unavailable: {why}")
        return b
    if name == "images":
        b = ImageBackend()
        ok, why = b.available()
        if not ok:
            raise SystemExit(f"images backend unavailable: {why}")
        return b

    for b in (ImageBackend(), LlmSvgBackend()):
        ok, _why = b.available()
        if ok:
            return b
    return SketchBackend()


def peak_rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def print_status(cache: dict, budget: int) -> int:
    print(f"{'key':10s} {'status':7s} {'KB':>5s} {'src':8s} {'model':22s} updated")
    done = 0
    for key in sorted(SPEC):
        entry = cache["plates"].get(key, {})
        good, _why = entry_ok(key, cache, budget)
        done += 1 if good else 0
        kb = f"{entry.get('bytes', 0) / 1024:.2f}" if entry.get("bytes") else "-"
        print(f"{key:10s} {('ok' if good else entry.get('status', 'missing')):7s} "
              f"{kb:>5s} {str(entry.get('source') or '-'):8s} "
              f"{str(entry.get('model') or '-'):22s} {entry.get('created') or '-'}")
    total = sum(entry.get("bytes", 0) for entry in cache["plates"].values())
    print(f"\n{done}/{len(SPEC)} plates cached · {total / 1024:.1f} KB · "
          f"budget {budget / 1024:.1f} KB each · peak RSS {peak_rss_mb():.0f} MB")
    return 0 if done == len(SPEC) else 1


def verify(budget: int) -> int:
    """Cross-check icons.js, the spec, the cache and what is on disk."""
    js = (ROOT / "patterns" / "icons.js").read_text()
    block = re.search(r"var PLATES = \{(.*?)\};", js, re.S)
    mapped = dict(re.findall(r'(\w+):\s*"([^"]+)"', block.group(1))) if block else {}
    cache = bootstrap(load_cache())[0]

    problems = []
    for key in sorted(SPEC):
        if key not in mapped:
            problems.append(f"{key}: in the spec but not mapped in icons.js")
            continue
        path = ICONS / mapped[key]
        if not path.exists():
            problems.append(f"{key}: icons.js points at {mapped[key]}, which is missing")
            continue
        size = path.stat().st_size
        if size > budget:
            problems.append(f"{key}: {size} B is over the {budget} B budget")
        good, why = entry_ok(key, cache, budget)
        if not good:
            problems.append(f"{key}: cache says {why}")
    for key in sorted(set(mapped) - set(SPEC)):
        problems.append(f"{key}: mapped in icons.js with no spec line")

    total = sum((ICONS / f).stat().st_size for f in mapped.values()
                if (ICONS / f).exists())
    print(f"{len(mapped)} mapped · {len(cache['plates'])} cached · "
          f"{total / 1024:.1f} KB · budget {budget / 1024:.1f} KB each")
    for line in problems:
        print("  " + line)
    print("verify: " + ("ok" if not problems else f"{len(problems)} problem(s)"))
    return 0 if not problems else 1


def selftest() -> int:
    """Prove the gate rejects the four ways a drawing can be wrong."""
    from PIL import Image

    cases = [
        ("a clean sketch plate passes", sketch.svg_for("tee"), True),
        ("an empty svg is refused", '<svg xmlns="http://www.w3.org/2000/svg" '
                                     'viewBox="0 0 256 256"></svg>', False),
        ("a full-canvas block is refused",
         '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
         '<rect x="0" y="0" width="256" height="256" fill="#000"/></svg>', False),
        ("a drawing that bleeds off the frame is refused",
         '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" fill="none" '
         'stroke="#000" stroke-width="3">'
         '<path d="M-10 128 L200 20 L200 236 Z"/></svg>', False),
    ]
    failures = 0
    for label, svg, expect in cases:
        try:
            ok, reason, _m = qa(_inkify(svg_to_png(svg)), BUDGET)
        except Exception as exc:                      # rasteriser refused it
            ok, reason = False, str(exc)
        good = ok == expect
        failures += 0 if good else 1
        print(f"  {'ok  ' if good else 'FAIL'} {label}"
              f"{'' if ok else '  ·  ' + reason if reason else ''}")

    # the same drawing must collide, two different ones must not
    tee = _inkify(svg_to_png(sketch.svg_for("tee")))
    tee2 = _inkify(svg_to_png(sketch.svg_for("tee")))
    jeans = _inkify(svg_to_png(sketch.svg_for("jeans")))
    same = mask_iou(ink_mask(tee), ink_mask(tee2))
    diff = mask_iou(ink_mask(tee), ink_mask(jeans))
    dup_ok = same > MASK_IOU_MAX and diff <= MASK_IOU_MAX
    failures += 0 if dup_ok else 1
    print(f"  {'ok  ' if dup_ok else 'FAIL'} dedupe: same drawing overlaps "
          f"{same:.0%}, tee vs jeans only {diff:.0%}")

    # normalisation must fit a real plate inside the budget
    im = tee
    data, quality = plates._encode(plates._square(im), BUDGET)
    fit_ok = len(data) <= BUDGET
    failures += 0 if fit_ok else 1
    print(f"  {'ok  ' if fit_ok else 'FAIL'} a sketch normalises to {len(data)} B "
          f"(q{quality}, budget {BUDGET} B)")

    print(f"\nselftest: {'ok' if not failures else str(failures) + ' failure(s)'}")
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keys", help="comma-separated keys (default: whatever is missing)")
    ap.add_argument("--all", action="store_true", help="every key in the spec")
    ap.add_argument("--force", action="store_true", help="redraw keys that are already cached")
    ap.add_argument("--allow-seed", action="store_true",
                    help="--force may also overwrite plates that were drawn by hand "
                         "(source 'seed'); they are protected by default")
    ap.add_argument("--backend", default="auto",
                    choices=("auto", "llm", "images", "sketch"))
    ap.add_argument("--retries", type=int, default=2, help="repair attempts per key (default 2)")
    ap.add_argument("--budget", type=int, default=BUDGET, help="max bytes per plate")
    ap.add_argument("--limit", type=int, default=0, help="stop after N keys")
    ap.add_argument("--status", action="store_true", help="show the cache, draw nothing")
    ap.add_argument("--selftest", action="store_true", help="exercise the gate")
    ap.add_argument("--verify", action="store_true",
                    help="cross-check icons.js, the cache and the files")
    ap.add_argument("--dry-run", action="store_true", help="plan only")
    ap.add_argument("--hard-ram", type=int, default=0,
                    help="enforce an address-space ceiling in MB (e.g. 2048)")
    ap.add_argument("--icons-dir", help="draw into another directory (tests, CI)")
    ap.add_argument("--json", action="store_true", help="machine-readable report")
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args(argv)

    if args.hard_ram:
        cap = args.hard_ram * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))

    if args.selftest:
        return selftest()

    if args.verify:
        return verify(args.budget)

    if args.icons_dir:
        global ICONS, CACHE, LOCK
        ICONS = Path(args.icons_dir).resolve()
        CACHE = ICONS / "_cache.json"
        LOCK = ICONS / ".agent.lock"

    ICONS.mkdir(parents=True, exist_ok=True)
    cache, seeded = bootstrap(load_cache())

    if args.status:
        if seeded:
            save_cache(cache)          # adopt what is on disk, memoise it
        return print_status(cache, args.budget)

    if LOCK.exists():
        try:
            pid = int(LOCK.read_text().strip() or 0)
            os.kill(pid, 0)
            print(f"another agent is running (pid {pid})", file=sys.stderr)
            return 2
        except (OSError, ValueError):
            LOCK.unlink(missing_ok=True)                 # stale

    if args.keys:
        wanted = [k.strip() for k in args.keys.split(",") if k.strip()]
        unknown = [k for k in wanted if k not in SPEC]
        if unknown:
            print(f"unknown key(s): {', '.join(unknown)}", file=sys.stderr)
            print(f"known: {', '.join(sorted(SPEC))}", file=sys.stderr)
            return 2
    elif args.all:
        wanted = sorted(SPEC)
    else:
        wanted = sorted(SPEC)

    plan, protected = [], []
    for key in wanted:
        good, why = entry_ok(key, cache, args.budget)
        if good and not args.force:
            continue
        if good and args.force and not args.allow_seed:
            source = str(cache["plates"].get(key, {}).get("source") or "")
            if source == "seed":
                protected.append(key)
                continue
        if not good and args.verbose:
            print(f"  plan  {key:10s} {why}")
        plan.append(key)
    if protected and not args.json:
        print(f"protected: {', '.join(protected)} — drawn by hand, "
              f"pass --allow-seed to redraw them anyway")
    if args.limit:
        plan = plan[: args.limit]

    if not plan:
        print("cache is complete — nothing to draw")
        return 0

    backend = pick_backend(args.backend)
    if not args.json:
        ok, why = backend.available()
        print(f"agent: {len(plan)} key(s) · backend {backend.name} ({why}) · "
              f"budget {args.budget / 1024:.1f} KB · retries {args.retries}")

    if args.dry_run:
        print("would draw: " + ", ".join(plan))
        return 0

    LOCK.write_text(str(os.getpid()))
    started = time.time()
    results = []
    try:
        for key in plan:
            results.append(run_job(key, backend, cache, args.budget,
                                   args.retries, verbose=not args.json))
            save_cache(cache)                # commit progress after every key
    finally:
        LOCK.unlink(missing_ok=True)

    ok = [r for r in results if r["status"] == "ok"]
    bad = [r for r in results if r["status"] != "ok"]
    report = {
        "ok": not bad, "backend": backend.name, "budget": args.budget,
        "seconds": round(time.time() - started, 1), "peak_rss_mb": round(peak_rss_mb()),
        "generated": [{"key": r["key"], "bytes": r["entry"]["bytes"],
                       "attempts": r["entry"]["attempts"]} for r in ok],
        "failed": [{"key": r["key"], "reason": r["reason"]} for r in bad],
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"\n{len(ok)} drawn · {len(bad)} failed · "
              f"{report['seconds']}s · peak RSS {report['peak_rss_mb']} MB")
        for r in bad:
            print(f"  failed {r['key']}: {r['reason']}")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())

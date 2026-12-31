"""Image evidence pipeline for the merged Edna avatar (consolidation §9).

Slim port of the upload-analysis half of Edna's `ingestion/visuals.py`
(OCR + CLIP neighbours) plus the avatar server's two-stage answer
(vision-model description, then a grounded persona answer over labelled
evidence). The ingestion/extraction/geometry half of visuals.py stays
in the Edna repo — this module only serves live user uploads and the
`analyze_image` tool.

Every heavy step degrades honestly to "skip" (logged), never raising
for a missing backend: no tesseract binary -> no OCR text; no
transformers/CLIP -> no visual neighbours; no vision model pulled ->
no VLM description. The corpus + persona answer still run on whichever
evidence remains. Dependencies are lazy (transformers only on first
CLIP use; tesseract is a subprocess), so importing this module is cheap
and the light images never notice it exists.
"""

from __future__ import annotations

import base64
import io
import os
import subprocess
import sys

from fitme.edna import rag_agent
from fitme.edna.rag_agent import EdnaBackendUnavailable

VISION_MODEL_DEFAULT = "openai/clip-vit-base-patch32"
VISION_DIM = 512

IMAGE_GROUNDING_INSTRUCTION = (
    "Answer ONLY from the evidence above. Do not invent measurements, sizes, "
    "pattern pieces, components or validation verdicts that are not in the "
    "evidence. If something is not visible or not verifiable from this image, "
    "say so plainly and state what would be needed to check it (for example a "
    "scale reference, a flat-lay photo straight-on, legible annotations, or "
    "the DXF/SVG vector file for true geometric validation). When citing a "
    "similar corpus image, quote its similarity score and treat scores below "
    "~0.6 as weak/unverified matches, not identifications.")


def _log(msg: str) -> None:
    print(f"[edna-avatar] {msg}", file=sys.stderr, flush=True)


# --------------------------------------------------------------------- OCR

def ocr_image(data: bytes, lang: str = "eng") -> str:
    """OCR one raster image via the tesseract binary (stdin -> stdout).

    Returns '' on any failure (binary missing, unreadable image) — OCR
    is evidence enrichment, never a hard dependency. The light API
    image has no tesseract; the monolith image apt-installs it.
    """
    try:
        proc = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", lang],
            input=data, capture_output=True, timeout=60)
    except Exception as e:
        _log(f"image OCR unavailable ({type(e).__name__}) — continuing without it")
        return ""
    if proc.returncode != 0:
        _log("image OCR failed — continuing without it")
        return ""
    return proc.stdout.decode("utf-8", errors="replace").strip()


# --------------------------------------------------------------------- CLIP

def _coerce_image_features(out):
    """Normalize CLIP get_image_features outputs across transformers
    versions (Tensor / dict / BaseModelOutputWithPooling)."""
    feats = out
    if hasattr(feats, "norm"):
        return feats
    candidates = []
    if isinstance(feats, dict):
        candidates = [feats.get(k) for k in
                      ("image_embeds", "pooler_output", "last_hidden_state", "logits")]
    elif isinstance(feats, (tuple, list)):
        candidates = [feats[0]] if feats else []
    else:
        candidates = [getattr(feats, k, None) for k in
                      ("image_embeds", "pooler_output", "last_hidden_state", "logits")]
    for cand in candidates:
        if cand is not None and hasattr(cand, "norm"):
            return cand
    return feats


class _ClipEmbedder:
    """Lazy CLIP image embedder (transformers). Any failure latches
    `failed` and embed() returns None forever — neighbours degrade off."""

    def __init__(self):
        self.model = None
        self.processor = None
        self.failed = False
        self.model_name = os.environ.get("CORPUS_VISION_MODEL", VISION_MODEL_DEFAULT)
        device = os.environ.get("CORPUS_EMBED_DEVICE", "cpu").lower()
        self.device = device if device in ("cpu", "cuda") else "cpu"

    def embed(self, data: bytes):
        if self.failed:
            return None
        try:
            if self.model is None:
                from transformers import CLIPModel, CLIPProcessor

                _log(f"loading vision model {self.model_name} on {self.device}")
                self.processor = CLIPProcessor.from_pretrained(self.model_name)
                self.model = CLIPModel.from_pretrained(self.model_name)
                self.model.to(self.device)
                self.model.eval()
            import torch
            from PIL import Image

            img = Image.open(io.BytesIO(data)).convert("RGB")
            inputs = self.processor(images=img, return_tensors="pt")
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            with torch.no_grad():
                out = self.model.get_image_features(**inputs)
            feats = _coerce_image_features(out)
            if not isinstance(feats, torch.Tensor):
                raise TypeError(
                    f"unexpected CLIP image feature output: {type(out).__name__}")
            feats = feats / feats.norm(dim=-1, keepdim=True).clamp_min(1e-12)
            vec = [float(x) for x in feats[0].tolist()]
            if len(vec) != VISION_DIM:
                _log(f"vision model dim {len(vec)} != schema dim {VISION_DIM}; "
                     "skipping embedding")
                self.failed = True
                return None
            return vec
        except Exception as e:
            _log(f"image CLIP unavailable ({type(e).__name__}) — neighbours off")
            self.failed = True
            return None


_EMBEDDER: _ClipEmbedder | None = None


def clip_embed(data: bytes):
    """Process-wide lazy CLIP embedder; None when transformers/model absent."""
    global _EMBEDDER
    if _EMBEDDER is None:
        _EMBEDDER = _ClipEmbedder()
    return _EMBEDDER.embed(data)


# ------------------------------------------------------------- neighbours

def visual_neighbours(vec: list, k: int = 5, *, connect=None) -> list:
    """Nearest corpus visual assets by CLIP cosine (best-effort rows:
    (source_kind, source_filename, ocr_text, caption, similarity))."""
    connect = connect or rag_agent.default_connect
    lit = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
    conn = connect()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT source_kind, source_filename, ocr_text, caption,
                              1 - (embedding <=> %s::vector) AS sim
                         FROM garment_knowledge_visual_assets
                        WHERE embedding IS NOT NULL
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s""", (lit, lit, int(k)))
                return cur.fetchall()
    finally:
        try:
            conn.close()
        except Exception:
            pass


# --------------------------------------------------------------- VLM pass

def vision_describe(data: bytes, question: str = "") -> str:
    """Describe ONLY what's visible, via an Ollama vision model through
    the shared gateway. '' when disabled (EDNA_VISION_MODEL=off) or
    unavailable (model not pulled, Ollama down, circuit open)."""
    model = os.environ.get("EDNA_VISION_MODEL", "llava").strip()
    if model.lower() in ("", "off", "none", "0"):
        return ""
    prompt = (
        "Inspect this garment/pattern image for a senior pattern maker. "
        "Describe ONLY what is visibly present: the garment or pattern "
        "pieces shown; every label, number, dimension annotation and "
        "other text exactly as written; visible construction lines "
        "(cut lines, fold/grainlines, seam-allowance lines, stitch "
        "lines, notches, closures, elastic channels). Judge proportions "
        "only qualitatively. Do NOT invent measurements, sizes or "
        "features that are not visible. If detail is unclear, cropped "
        "or illegible, say so explicitly. Finish with one line "
        "starting 'Uncertainty:' listing what cannot be determined "
        "from this image.")
    if question:
        prompt += (f"\nThe user's question is: {question}\nMake sure your "
                   "description covers everything relevant to it.")
    messages = [{"role": "user", "content": prompt,
                 "images": [base64.b64encode(data).decode()]}]
    try:
        from fitme.agent.llm_client import get_llm_client

        text = get_llm_client().chat(messages, model=model, timeout=600,
                                     temperature=0.2)
        return (text or "").strip()
    except Exception as e:
        _log(f"vision model '{model}' unavailable ({type(e).__name__}) — "
             f"continuing without image description (pull it with: ollama pull {model})")
        return ""


# ------------------------------------------------------------- evidence

def _format_neighbours(rows: list) -> str:
    lines = ["Most similar corpus images (CLIP cosine similarity; "
             "below ~0.6 is a weak, unverified match):"]
    for kind, fname, otext, caption, sim in rows:
        desc = (otext or caption or "").strip().replace("\n", " ")[:220]
        lines.append(f"- {fname or kind} (similarity {sim:.2f}) {desc}".strip())
    if rows and max(r[4] for r in rows) < 0.6:
        lines.append("(No close corpus match found — best similarity is low.)")
    return "\n".join(lines)


def _build_evidence(vlm_desc: str, ocr_text: str, neighbour_rows: list,
                    corpus_ctx: str) -> str:
    """Labelled evidence block(s) for an image answer. Pure (unit-tested)."""
    blocks = []
    if vlm_desc:
        blocks.append("Visual description (vision model looking at the image):\n"
                      + vlm_desc.strip()[:3000])
    if ocr_text:
        blocks.append("Text read from the image (OCR):\n" + ocr_text.strip()[:2500])
    if neighbour_rows:
        blocks.append(_format_neighbours(neighbour_rows))
    if corpus_ctx:
        blocks.append("Retrieved corpus context:\n" + corpus_ctx)
    return "\n\n".join(blocks)


# ------------------------------------------------------------ orchestration

def analyze_image_sync(data: bytes, question: str = "", *, connect=None,
                       embed=None, ocr=None, describe=None, chat=None):
    """Vision description + OCR + CLIP neighbours + corpus retrieval,
    answered under the grounding instruction. Returns (text, lang).

    Two-stage, as in Edna's avatar server: a vision model describes
    ONLY what is visible; the persona LLM then answers from the
    labelled evidence (answering from OCR+neighbours alone made the
    text model hallucinate validations). Raises RuntimeError when no
    evidence could be gathered at all; EdnaBackendUnavailable when the
    corpus DB is not configured/reachable (honest upstream handling).
    The keyword seams (connect/embed/ocr/describe/chat) exist for tests.
    """
    if connect is None and not os.environ.get("SUPABASE_DB_URL"):
        raise RuntimeError(
            "SUPABASE_DB_URL is not set (Supabase -> Settings -> "
            "Database -> connection string)")
    lang = rag_agent.detect_lang(question or "")

    describe = describe or vision_describe
    ocr = ocr or ocr_image
    embed = embed or clip_embed

    vlm_desc = describe(data, question or "")

    ocr_text = ""
    try:
        ocr_text = (ocr(data) or "").strip()
    except Exception as e:
        _log(f"image OCR unavailable ({type(e).__name__}) — continuing without it")

    neighbour_rows = []
    try:
        vec = embed(data)
        if vec:
            neighbour_rows = visual_neighbours(vec, connect=connect)
    except EdnaBackendUnavailable:
        raise
    except Exception as e:
        _log(f"image CLIP search unavailable ({type(e).__name__})")

    combined = " ".join(p for p in [(question or "").strip(), vlm_desc[:500],
                                     ocr_text[:400]] if p) \
        or "garment image analysis"
    rows, lang = rag_agent.retrieve_rows(
        combined, lang=lang, k=int(os.environ.get("EDNA_RAG_K", "6")),
        connect=connect)
    corpus_ctx = rag_agent.format_context(rows)[0] if rows else ""
    evidence = _build_evidence(vlm_desc, ocr_text, neighbour_rows, corpus_ctx)
    if not evidence:
        raise RuntimeError("no image description, readable text or matching "
                           "corpus context was found for that image")
    q = (question or "").strip() or (
        "Analyse this image: describe what it shows — garment, pattern "
        "pieces, labels or measurements — and relate it to the corpus guidance.")
    answer = (chat or rag_agent.ollama_chat)(
        f"{q}\n\n{IMAGE_GROUNDING_INSTRUCTION}", evidence)
    return answer, lang

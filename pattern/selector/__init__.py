"""Stage 1: a local vision-language model turns a brief (text and/or a photo) into
a validated ``spec.json``.

Design rules this package follows:

* the model never invents geometry - it fills the eight selector fields plus the
  typed ``design`` block, exactly like a human operator would;
* every answer is validated by pydantic before it is allowed near the drafting
  engine, and a failed answer gets one repair round with the validator's own
  error message;
* the runtime is a *local* server (llama.cpp or Ollama) reached over HTTP, so the
  drafting engine never imports torch and never holds a GPU;
* if no model is reachable the deterministic :mod:`pattern.selector.heuristic` parser
  answers instead, so the whole pipeline still works offline and in CI.
"""

from __future__ import annotations

from .backends import Backend, BackendError, HeuristicBackend, LlamaCppBackend, OllamaBackend, get_backend
from .extract import MAX_REPAIRS, Extraction, extract_spec, write_spec_file

__all__ = [
    "MAX_REPAIRS",
    "Backend",
    "BackendError",
    "Extraction",
    "HeuristicBackend",
    "LlamaCppBackend",
    "OllamaBackend",
    "extract_spec",
    "get_backend",
    "write_spec_file",
]

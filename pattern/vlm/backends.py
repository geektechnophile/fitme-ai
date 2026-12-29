"""Pluggable local inference backends.

Every backend is an HTTP client for a process that owns the GPU:

* ``llama``  - `llama-server --mmproj qwen2.5-vl-3b-mmproj-f16.gguf -m ...Q4_K_M.gguf`
* ``ollama`` - `ollama run qwen2.5vl:3b`
* ``heuristic`` - no model at all; the deterministic parser in ``heuristic.py``.

Nothing here imports torch, and nothing keeps state between requests: the worker is a
stateless translator from pixels/text to JSON.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from . import prompt


class BackendError(RuntimeError):
    """The model process could not be reached or refused to answer."""


@dataclass(frozen=True)
class ModelInfo:
    name: str
    backend: str
    url: str
    context: int = 4096
    vram_gb: float = 0.0
    licence: str = ""


class Backend(Protocol):
    """What the extractor needs from a model runtime."""

    info: ModelInfo

    def complete(self, brief: str, *, image_b64: str | None = None, avatar: str | None = None) -> str:
        """Return the model's raw reply (expected to be JSON)."""

    def health(self) -> dict[str, Any]:
        """Best-effort liveness probe for /health."""


# --------------------------------------------------------------------------- #
# llama.cpp
# --------------------------------------------------------------------------- #


class LlamaCppBackend:
    """llama.cpp's OpenAI-compatible server.

    Started by ``setup_ubuntu24.sh``/compose as::

        llama-server -m qwen2.5-vl-3b-instruct-q4_k_m.gguf \\
                     --mmproj qwen2.5-vl-3b-mmproj-f16.gguf \\
                     -c 4096 -ngl 99 --host 0.0.0.0 --port 8081 --jinja

    ``--jinja`` is what enables ``response_format: json_schema``; the server then
    constrains sampling to the schema, so a 3B model cannot emit an illegal key.
    """

    def __init__(self, url: str | None = None, model: str | None = None, timeout: float | None = None):
        self.url = (url or os.environ.get("FITME_VLM_URL") or "http://127.0.0.1:8081").rstrip("/")
        name = model or os.environ.get("FITME_VLM_MODEL") or "qwen2.5-vl-3b-instruct-q4_k_m"
        self.info = ModelInfo(
            name=name,
            backend="llama.cpp",
            url=self.url,
            context=int(os.environ.get("FITME_VLM_CTX", "4096")),
            vram_gb=float(os.environ.get("FITME_VLM_VRAM_GB", "3.0")),
            licence="Apache-2.0 (Qwen2.5-VL-3B-Instruct)",
        )
        self.timeout = float(timeout or os.environ.get("FITME_VLM_TIMEOUT", "120"))

    def _post(self, payload: dict) -> dict:
        req = urllib.request.Request(
            f"{self.url}/v1/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as res:  # noqa: S310 - local host
                return json.loads(res.read().decode())
        except (urllib.error.URLError, TimeoutError) as exc:
            raise BackendError(f"llama.cpp at {self.url} is not answering: {exc}") from exc
        except json.JSONDecodeError as exc:  # pragma: no cover - defensive
            raise BackendError(f"llama.cpp returned non-JSON: {exc}") from exc

    def complete(self, brief: str, *, image_b64: str | None = None, avatar: str | None = None) -> str:
        user_parts: list[dict[str, Any]] = [
            {"type": "text", "text": prompt.user_message(brief, has_image=bool(image_b64), avatar=avatar)}
        ]
        if image_b64:
            user_parts.append(
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}
            )
        messages: list[dict[str, Any]] = [{"role": "system", "content": prompt.SYSTEM_PROMPT}]
        for shot_brief, shot_answer in prompt.FEW_SHOT:
            messages.append({"role": "user", "content": shot_brief})
            messages.append({"role": "assistant", "content": json.dumps(shot_answer)})
        messages.append({"role": "user", "content": user_parts})
        data = self._post(
            {
                "model": self.info.name,
                "messages": messages,
                "temperature": 0.0,
                "top_p": 0.9,
                "max_tokens": 512,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "GarmentSpec", "schema": prompt.json_schema()},
                },
            }
        )
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise BackendError(f"unexpected llama.cpp reply: {str(data)[:200]}") from exc

    def health(self) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(f"{self.url}/health", timeout=3) as res:  # noqa: S310
                return {"ok": res.status == 200, "detail": res.read().decode()[:200]}
        except Exception as exc:  # noqa: BLE001 - a probe reports, never raises
            return {"ok": False, "detail": str(exc)[:200]}


# --------------------------------------------------------------------------- #
# Ollama
# --------------------------------------------------------------------------- #


class OllamaBackend:
    """`ollama serve` on the host; the model is `qwen2.5vl:3b`."""

    def __init__(self, url: str | None = None, model: str | None = None, timeout: float | None = None):
        self.url = (url or os.environ.get("FITME_OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
        name = model or os.environ.get("FITME_OLLAMA_MODEL") or "qwen2.5vl:3b"
        self.info = ModelInfo(
            name=name,
            backend="ollama",
            url=self.url,
            context=int(os.environ.get("FITME_VLM_CTX", "4096")),
            vram_gb=float(os.environ.get("FITME_VLM_VRAM_GB", "3.0")),
            licence="Apache-2.0 (Qwen2.5-VL-3B-Instruct)",
        )
        self.timeout = float(timeout or os.environ.get("FITME_VLM_TIMEOUT", "120"))

    def complete(self, brief: str, *, image_b64: str | None = None, avatar: str | None = None) -> str:
        message: dict[str, Any] = {
            "role": "user",
            "content": prompt.user_message(brief, has_image=bool(image_b64), avatar=avatar),
        }
        if image_b64:
            message["images"] = [image_b64]
        messages = [{"role": "system", "content": prompt.SYSTEM_PROMPT}]
        for shot_brief, shot_answer in prompt.FEW_SHOT:
            messages.append({"role": "user", "content": shot_brief})
            messages.append({"role": "assistant", "content": json.dumps(shot_answer)})
        messages.append(message)
        payload = {
            "model": self.info.name,
            "messages": messages,
            "stream": False,
            "format": prompt.json_schema(),
            "options": {"temperature": 0.0, "num_ctx": self.info.context, "num_predict": 512},
        }
        req = urllib.request.Request(
            f"{self.url}/api/chat",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as res:  # noqa: S310 - local host
                data = json.loads(res.read().decode())
        except (urllib.error.URLError, TimeoutError) as exc:
            raise BackendError(f"ollama at {self.url} is not answering: {exc}") from exc
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise BackendError(f"unexpected ollama reply: {str(data)[:200]}") from exc

    def health(self) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=3) as res:  # noqa: S310
                models = [m.get("name") for m in json.loads(res.read().decode()).get("models", [])]
            return {"ok": self.info.name in models, "models": models[:10]}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "detail": str(exc)[:200]}


# --------------------------------------------------------------------------- #
# Offline
# --------------------------------------------------------------------------- #


class HeuristicBackend:
    """No model. Emits the deterministic parser's answer as if it were the model's.

    Keeping this in the same interface is what lets the pipeline run in CI and on a
    laptop with no GPU: the extractor, the repair loop and the API are identical.
    """

    def __init__(self) -> None:
        self.info = ModelInfo(
            name="heuristic-brief-parser",
            backend="heuristic",
            url="in-process",
            context=0,
            vram_gb=0.0,
            licence="MIT (part of this repository)",
        )

    def complete(self, brief: str, *, image_b64: str | None = None, avatar: str | None = None) -> str:
        from .heuristic import garment_name, parse_brief

        drafted = parse_brief(brief, avatar=avatar)
        payload = {"name": garment_name(brief), **drafted.fields}
        return json.dumps(payload)

    def health(self) -> dict[str, Any]:
        return {"ok": True, "detail": "offline parser, no model needed"}


def get_backend(kind: str | None = None) -> Backend:
    """Resolve a backend from ``FITME_VLM_BACKEND`` (llama | ollama | heuristic | auto)."""
    choice = (kind or os.environ.get("FITME_VLM_BACKEND") or "auto").strip().lower()
    if choice in {"llama", "llamacpp", "llama.cpp"}:
        return LlamaCppBackend()
    if choice == "ollama":
        return OllamaBackend()
    if choice in {"heuristic", "offline", "none"}:
        return HeuristicBackend()
    # auto: prefer a real model, fall back to the parser so the app always works
    llama = LlamaCppBackend()
    if llama.health().get("ok"):
        return llama
    ollama = OllamaBackend()
    if ollama.health().get("ok"):
        return ollama
    return HeuristicBackend()


__all__ = [
    "Backend",
    "BackendError",
    "HeuristicBackend",
    "LlamaCppBackend",
    "ModelInfo",
    "OllamaBackend",
    "get_backend",
]

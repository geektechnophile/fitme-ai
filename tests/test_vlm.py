"""The local VLM/LLM layer: brief -> validated spec, with no cloud and no torch.

Three layers are tested separately and then together:

1. the deterministic parser, which is also the offline fallback;
2. the extraction loop (validation, one repair round, graceful degradation);
3. the HTTP backends, against a real socket that speaks llama.cpp/Ollama replies.

Nothing here needs a checkpoint, a GPU, or the internet.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from pattern import server
from pattern.contracts.spec import GarmentSpec
from pattern.drafter.blocks import draft as draft_blocks
from pattern.drafter.measure import body as load_body
from pattern.drafter.qa import run_qa
from pattern.selector import (
    MAX_REPAIRS,
    BackendError,
    HeuristicBackend,
    LlamaCppBackend,
    OllamaBackend,
    extract_spec,
    get_backend,
    prompt,
)
from pattern.selector.heuristic import garment_name, parse_brief
from pattern.selector.worker import create_app as create_worker

# --------------------------------------------------------------------------- #
# 1. the parser
# --------------------------------------------------------------------------- #

#: (brief, expected field -> value). Only fields the brief actually states.
PARSER_TABLE = [
    (
        "a relaxed crew neck tee in soft cotton jersey, short sleeves, hip length",
        {"category": "tee", "silhouette": "top", "neckline": "crew", "sleeve": "short", "length": "hip"},
    ),
    (
        "women's a line midi skirt in linen, high waist",
        {"category": "skirt", "silhouette": "skirt", "sleeve": "none", "length": "midi", "flare_mm": 90.0},
    ),
    (
        "slim fit men's chinos in cotton twill, straight leg",
        {"category": "trousers", "silhouette": "trousers", "sleeve": "none", "trouser_hem_mm": 160.0},
    ),
    (
        "long sleeve formal oxford shirt with collar, tailored fit",
        {"category": "shirt", "silhouette": "top", "neckline": "collar", "sleeve": "long", "fabric_gsm": 200},
    ),
    (
        "oversized boxy sweatshirt in fleece, crew neck",
        {"category": "sweatshirt", "sleeve": "long", "fabric_gsm": 320, "ease_cm": 16.0},
    ),
    (
        "women's bodycon pencil skirt in ponte jersey, midi length",
        {"category": "skirt", "flare_mm": -30.0, "length": "midi"},
    ),
    (
        "palazzo trousers in linen, wide leg, women",
        {"category": "trousers", "trouser_hem_mm": 300.0, "gender": "female"},
    ),
    (
        "short sleeve polo in pique cotton, band collar",
        {"category": "polo", "neckline": "band", "sleeve": "short"},
    ),
    (
        "a sleeveless maxi dress in silk, v neck",
        {"category": "dress", "silhouette": "dress", "neckline": "v", "sleeve": "none", "length": "maxi"},
    ),
    (
        "men's joggers in fleece, tapered leg, size large",
        {"category": "joggers", "silhouette": "trousers", "gender": "male", "avatar": "male-l"},
    ),
    (
        "denim jeans with a straight leg for men",
        {"category": "jeans", "silhouette": "trousers", "fabric_gsm": 380, "seam_allowance_cm": 1.5},
    ),
    (
        "boxy crop tee, oversized, crew neck",
        {"category": "tee", "length": "crop", "ease_cm": 16.0},
    ),
    (
        "a kurta in cotton, mandarin collar, long sleeve",
        {"category": "kurta", "neckline": "band", "sleeve": "long", "silhouette": "top"},
    ),
    (
        "women's flared skater skirt in cotton, knee length",
        {"category": "skirt", "flare_mm": 180.0, "length": "knee"},
    ),
    (
        "a hoodie in fleece for men, oversized",
        {"category": "sweatshirt", "gender": "male", "silhouette": "top"},
    ),
]


@pytest.mark.parametrize("brief,expected", PARSER_TABLE)
def test_parser_reads_the_brief(brief, expected):
    fields = parse_brief(brief).fields
    for key, want in expected.items():
        if key == "silhouette":
            assert fields["design"]["silhouette"] == want, (brief, key)
        elif key in {"flare_mm", "trouser_hem_mm"}:
            assert fields["design"][key] == pytest.approx(want), (brief, key)
        else:
            assert fields[key] == want, (brief, key, fields[key])


def test_short_sleeve_is_not_a_pair_of_shorts():
    fields = parse_brief("short sleeve polo in pique cotton").fields
    assert fields["category"] == "polo"
    assert fields["sleeve"] == "short"


def test_skirts_and_trousers_never_get_a_sleeve():
    for brief in ("a pencil skirt", "slim trousers", "denim jeans", "linen wide leg palazzo"):
        assert parse_brief(brief).fields["sleeve"] == "none"


def test_names_read_like_garments():
    assert garment_name("a relaxed crew neck tee in soft cotton jersey") == "Relaxed Crew Neck Tee"
    assert garment_name("women's a line midi skirt in linen") == "Women A Line Midi Skirt"
    assert garment_name("palazzo trousers in linen, wide leg") == "Palazzo Trousers"
    assert garment_name("@@@") == "Garment"


@pytest.mark.parametrize("brief,_expected", PARSER_TABLE)
def test_every_parsed_brief_drafts_and_passes_qa(brief, _expected):
    """The point of the whole layer: a sentence becomes a cuttable, matched pattern."""
    spec = parse_brief(brief)
    built = GarmentSpec.model_validate({"id": "t", "name": "t", **spec.fields})
    drafted = draft_blocks(built, load_body(built.avatar))
    report = run_qa(drafted)
    assert report.passed, (brief, report.summary_line())
    worst = max(abs(s.net_mm) for s in report.seams)
    assert worst < 1e-6


# --------------------------------------------------------------------------- #
# 2. the extraction loop
# --------------------------------------------------------------------------- #


class StubBackend:
    """A backend that replays canned replies, so the loop can be tested exactly."""

    def __init__(self, *replies, image_b64=None):
        self.replies = list(replies)
        self.seen: list[str] = []
        self.images: list[str | None] = []
        from pattern.selector.backends import ModelInfo

        self.info = ModelInfo(name="stub-3b", backend="stub", url="in-process", licence="test")

    def complete(self, brief, *, image_b64=None, avatar=None):
        self.seen.append(brief)
        self.images.append(image_b64)
        if not self.replies:
            raise BackendError("out of replies")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def health(self):
        return {"ok": True}


GOOD = json.dumps(
    {
        "name": "Test Shift Dress",
        "gender": "female",
        "category": "dress",
        "garment_type": "dress",
        "avatar": "female-m",
        "ease_cm": 8,
        "fabric_gsm": 165,
        "stretch_pct": 8,
        "neckline": "scoop",
        "sleeve": "cap",
        "length": "knee",
        "seam_allowance_cm": 1.0,
        "design": {"silhouette": "dress", "darts": False, "flare_mm": 60, "hem_sag_mm": 10},
    }
)


def test_valid_answer_is_used_as_is():
    stub = StubBackend(GOOD)
    out = extract_spec("a scoop neck shift dress in jersey, cap sleeves, knee length", backend=stub)
    assert out.spec.name == "Test Shift Dress"
    assert out.source == "vlm"
    assert out.attempts == 1 and not out.repaired
    assert out.spec.design.silhouette == "dress"
    assert len(stub.seen) == 1


def test_fenced_json_is_accepted():
    stub = StubBackend(f"Sure! Here it is:\n```json\n{GOOD}\n```\nHope that helps.")
    out = extract_spec("a dress", backend=stub)
    assert out.spec.name == "Test Shift Dress"


def test_prose_only_answer_falls_back_to_the_parser():
    stub = StubBackend(*["I think it is a nice dress, roughly knee length."] * (MAX_REPAIRS + 1))
    out = extract_spec("a scoop neck shift dress in jersey, knee length", backend=stub)
    assert out.source == "heuristic"
    assert out.attempts == MAX_REPAIRS + 1
    assert isinstance(out.spec, GarmentSpec)


def test_invalid_fields_trigger_a_repair_round():
    bad = json.dumps({**json.loads(GOOD), "sleeve": "three-quarter", "neckline": "boat"})
    stub = StubBackend(bad, GOOD)
    out = extract_spec("a dress with three quarter sleeves", backend=stub)
    assert out.attempts == 2
    assert out.repaired
    assert out.spec.name == "Test Shift Dress"
    # the repair prompt carries the validator's complaint, not a vague "try again"
    assert "rejected by the spec validator" in stub.seen[1]
    assert "sleeve" in stub.seen[1]


def test_an_impossible_combination_is_repaired_not_obeyed():
    """A skirt cannot have sleeves: the category wins, because that is the ask."""
    payload = json.dumps({**json.loads(GOOD), "category": "skirt", "sleeve": "long"})
    out = extract_spec("a long sleeve skirt, which is impossible", backend=StubBackend(payload))
    assert out.spec.design.silhouette == "skirt"
    assert out.spec.sleeve == "none"


def test_repair_budget_is_bounded():
    bad = json.dumps({**json.loads(GOOD), "ease_cm": 95, "seam_allowance_cm": 9})
    stub = StubBackend(*[bad] * (MAX_REPAIRS + 1))
    out = extract_spec("a scoop neck dress in jersey", backend=stub)
    assert out.attempts == MAX_REPAIRS + 1
    assert len(stub.seen) == MAX_REPAIRS + 1
    assert out.repaired is False  # never validated on a retry
    assert out.source in {"fallback", "heuristic"}
    # the impossible numbers are dropped, the rest of the model's answer survives
    assert out.spec.ease_cm <= 40 and out.spec.seam_allowance_cm <= 2.5
    assert out.spec.name == "Test Shift Dress"


def test_partial_answer_is_completed_by_the_contract():
    """A legal-but-terse model answer is accepted: defaults fill what it skipped."""
    partial = json.dumps({"name": "Velvet Opera Coat", "category": "tee", "neckline": "v"})
    out = extract_spec("a lightweight cotton tee for women, hip length", backend=StubBackend(partial))
    assert out.source == "vlm"
    assert out.spec.name == "Velvet Opera Coat"
    assert out.spec.neckline == "v"
    assert out.spec.fabric_gsm == 180  # contract default, not a crash


def test_broken_answer_is_merged_with_the_parser():
    broken = json.dumps({"name": "Studio Jacket", "sleeve": "poncho", "ease_cm": 300})
    stub = StubBackend(*[broken] * (MAX_REPAIRS + 1))
    out = extract_spec("a linen a line midi skirt, women, high waist", backend=stub)
    assert out.source == "fallback"
    assert out.spec.name == "Studio Jacket"  # the model's one good field
    assert out.spec.category == "skirt"  # the parser's reading of the brief
    assert out.spec.sleeve == "none"


def test_dead_backend_degrades_instead_of_raising():
    stub = StubBackend(BackendError("connection refused"))
    out = extract_spec("a linen a line skirt for women, knee length", backend=stub)
    assert out.source == "heuristic"
    assert out.spec.design.silhouette == "skirt"
    assert any("connection refused" in e for e in out.errors)


def test_photo_is_passed_to_the_backend():
    stub = StubBackend(GOOD)
    extract_spec("this dress, please", image_b64="QUJD", backend=stub)
    assert stub.images == ["QUJD"]


def test_mismatched_gender_and_avatar_is_settled():
    payload = json.dumps({**json.loads(GOOD), "gender": "male", "avatar": "female-l"})
    out = extract_spec("a dress", backend=StubBackend(payload))
    assert out.spec.avatar == "male-l"
    assert out.spec.gender == "male"


def test_empty_brief_is_rejected():
    with pytest.raises(ValueError):
        extract_spec("   ", backend=StubBackend(GOOD))


def test_heuristic_backend_needs_no_model():
    out = extract_spec("a relaxed crew neck tee in cotton jersey, short sleeves", backend=HeuristicBackend())
    assert out.backend == "heuristic"
    assert out.spec.category == "tee"
    assert out.spec.design.silhouette == "top"


def test_get_backend_defaults_to_heuristic_when_nothing_is_listening(monkeypatch):
    monkeypatch.setenv("FITME_VLM_BACKEND", "auto")
    monkeypatch.setenv("FITME_VLM_URL", "http://127.0.0.1:9")  # discard port: nothing there
    monkeypatch.setenv("FITME_OLLAMA_URL", "http://127.0.0.1:9")
    assert isinstance(get_backend(), HeuristicBackend)
    monkeypatch.setenv("FITME_VLM_BACKEND", "llama")
    assert isinstance(get_backend(), LlamaCppBackend)
    monkeypatch.setenv("FITME_VLM_BACKEND", "ollama")
    assert isinstance(get_backend(), OllamaBackend)


# --------------------------------------------------------------------------- #
# 3. the HTTP backends, against a local socket
# --------------------------------------------------------------------------- #


class _Handler(BaseHTTPRequestHandler):
    reply: dict = {}
    seen: list[dict] = []
    status: int = 200

    def do_POST(self):  # noqa: N802 - http.server naming
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        _Handler.seen.append({"path": self.path, "body": body})
        payload = json.dumps(_Handler.reply).encode()
        self.send_response(_Handler.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):  # noqa: N802
        payload = json.dumps({"status": "ok", "models": [{"name": "qwen2.5vl:3b"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):  # silence the test output
        pass


@pytest.fixture
def http_stub():
    _Handler.seen = []
    _Handler.status = 200
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def test_llama_backend_speaks_openai_json_schema(http_stub):
    _Handler.reply = {"choices": [{"message": {"content": GOOD}}]}
    backend = LlamaCppBackend(url=http_stub, model="qwen2.5-vl-3b-instruct-q4_k_m")
    out = extract_spec("a scoop neck dress, cap sleeves", image_b64="QUJD", backend=backend)

    assert out.spec.name == "Test Shift Dress"
    sent = _Handler.seen[-1]
    assert sent["path"] == "/v1/chat/completions"
    body = sent["body"]
    assert body["temperature"] == 0.0
    assert body["response_format"]["type"] == "json_schema"
    assert "properties" in body["response_format"]["json_schema"]["schema"]
    messages = body["messages"]
    assert messages[0]["role"] == "system"
    assert any(m["role"] == "assistant" for m in messages)  # few-shot examples
    parts = messages[-1]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,QUJD")


def test_ollama_backend_sends_the_schema_and_the_image(http_stub):
    _Handler.reply = {"message": {"content": GOOD}}
    backend = OllamaBackend(url=http_stub, model="qwen2.5vl:3b")
    out = extract_spec("a scoop neck dress", image_b64="QUJD", backend=backend)

    assert out.spec.neckline == "scoop"
    sent = _Handler.seen[-1]
    assert sent["path"] == "/api/chat"
    assert sent["body"]["stream"] is False
    assert sent["body"]["format"]["title"] == "GarmentSpec"
    assert sent["body"]["messages"][-1]["images"] == ["QUJD"]


def test_backend_error_when_the_server_is_down():
    backend = LlamaCppBackend(url="http://127.0.0.1:9", timeout=0.4)
    with pytest.raises(BackendError):
        backend.complete("a dress")
    assert backend.health()["ok"] is False
    out = extract_spec("a linen skirt for women, knee length", backend=backend)
    assert out.source == "heuristic"


def test_backend_error_on_a_broken_reply(http_stub):
    _Handler.reply = {"nonsense": True}
    backend = LlamaCppBackend(url=http_stub)
    with pytest.raises(BackendError):
        backend.complete("a dress")


# --------------------------------------------------------------------------- #
# 4. contract, worker and studio endpoints
# --------------------------------------------------------------------------- #


def test_prompt_forbids_geometry_and_keeps_the_eight_fields():
    system = prompt.SYSTEM_PROMPT
    for field in (
        "ease_cm",
        "fabric_gsm",
        "stretch_pct",
        "neckline",
        "sleeve",
        "length",
        "seam_allowance_cm",
    ):
        assert field in system
    assert "never invent" in system.lower()


def test_schema_matches_the_spec_contract():
    schema = prompt.json_schema()
    assert schema["title"] == "GarmentSpec"
    assert "id" not in schema["properties"]
    assert "design" in schema["properties"]
    for key in ("neckline", "sleeve", "length", "avatar", "gender"):
        assert key in schema["properties"]
    # every enum the model can emit is one the validator accepts
    assert "enum" in schema["properties"]["sleeve"]


def test_worker_gateway_health_schema_and_extract(monkeypatch):
    monkeypatch.setenv("FITME_VLM_BACKEND", "heuristic")
    client = TestClient(create_worker())
    health = client.get("/health").json()
    assert health["backend"] == "heuristic"
    assert health["offline_ready"] is True
    assert client.get("/schema").json()["schema"]["title"] == "GarmentSpec"

    out = client.post("/extract", json={"brief": "a linen a line skirt, midi"}).json()
    assert out["spec"]["design"]["silhouette"] == "skirt"
    assert out["spec"]["category"] == "skirt"
    assert out["source"] in {"heuristic", "vlm", "fallback"}

    assert client.post("/extract", json={"brief": "x"}).status_code == 422


def test_studio_extract_and_draft_spec(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "JOBS_DIR", tmp_path / "jobs")
    (tmp_path / "jobs").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("FITME_VLM_BACKEND", "heuristic")
    client = TestClient(server.app)

    vlm = client.get("/api/vlm").json()
    assert vlm["backend"] == "heuristic" and vlm["reachable"] is True

    out = client.post(
        "/api/extract",
        json={"brief": "women's a line midi skirt in linen, high waist", "avatar": "female-m"},
    ).json()
    assert out["spec"]["id"].startswith("ai-")
    assert out["panels_preview"]["ok"] is True
    assert out["panels_preview"]["passed"] is True
    assert out["panels_preview"]["seams_total"] >= 2

    with client.stream("POST", "/api/draft/spec", json={"spec": out["spec"], "pdf": False}) as res:
        assert res.status_code == 200
        events = [json.loads(line) for line in res.iter_lines() if line.strip()]
    assert events[-1]["type"] == "done"
    job = events[-1]["job"]
    assert job["passed"] is True
    assert job["spec_id"] == out["spec"]["id"]
    assert (tmp_path / "jobs" / job["job_id"] / "panel" / "panels_raw.svg").exists() or (
        tmp_path / "jobs" / job["job_id"] / "panels_raw.svg"
    ).exists()


def test_studio_rejects_an_invalid_spec(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "JOBS_DIR", tmp_path / "jobs")
    (tmp_path / "jobs").mkdir(parents=True, exist_ok=True)
    client = TestClient(server.app)
    res = client.post("/api/draft/spec", json={"spec": {"id": "x", "name": "x", "avatar": "nope"}})
    assert res.status_code == 422

#!/usr/bin/env python3
"""Self-test for the dual-engine gate — deterministic pre-check + Brain.

    python3 scripts/check_brain.py

* a stub OpenAI-compatible endpoint proves the model path: the PNG snapshot and
  the structured manifest reach it as a vision payload, the ``web_search`` tool
  is executed, and the strict-JSON answer drives the gate;
* a critical-defect answer below 95 blocks the run (no sheet, no flat);
* an unreachable endpoint falls back to the local vision critic, labelled as
  such, without crashing the pipeline;
* the deterministic pre-check rejects broken SVG / DXF / metadata.
"""
import http.server
import json
import os
import socketserver
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from patterncad import garments                          # noqa: E402
from patterncad.agent import (brain, precheck, master,   # noqa: E402
                              standards, pattern_validator, snapshot)

FAILS = []
STUB = {"mode": "pass", "calls": [], "tools_seen": []}


def check(name, ok, detail=""):
    print(("  ok   " if ok else "  FAIL ") + name + (f"  · {detail}" if detail else ""))
    if not ok:
        FAILS.append(name)


class Stub(http.server.BaseHTTPRequestHandler):
    """Minimal OpenAI-compatible /chat/completions with tool calling."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        STUB["calls"].append(body)
        msgs = body.get("messages") or []
        user = msgs[1] if len(msgs) > 1 else {}
        content = user.get("content")
        has_image = isinstance(content, list) and any(
            isinstance(c, dict) and c.get("type") == "image_url" for c in content)
        tool_msgs = [m for m in msgs if m.get("role") == "tool"]
        STUB.setdefault("vision", []).append(has_image)

        if STUB["mode"] == "pass" and not tool_msgs:
            # first turn: ask for a web lookup
            reply = {"choices": [{"message": {
                "role": "assistant", "content": "",
                "tool_calls": [{"id": "call_1", "type": "function",
                                "function": {"name": "web_search",
                                             "arguments": json.dumps(
                                                 {"query": "jeans back yoke "
                                                           "topstitch standard"})}}]}}]}
        elif STUB["mode"] == "pass":
            STUB["tools_seen"] = [json.loads(m.get("content") or "{}")
                                  for m in tool_msgs]
            reply = {"choices": [{"message": {"role": "assistant", "content": json.dumps({
                "total_score": 97,
                "subscores": {"piece_completeness": 25,
                              "geometric_and_visual_accuracy": 24,
                              "stitching_and_construction_fidelity": 24,
                              "clo3d_and_enterprise_compliance": 24},
                "passed": True,
                "defects": [],
                "web_sources_used": [{"title": "Yoke topstitch standard",
                                      "url": "https://example.com/yoke"}]})}}],
                "usage": {"total_tokens": 1234}}
        else:                     # a strict reviewer rejecting the drawing
            reply = {"choices": [{"message": {"role": "assistant", "content": json.dumps({
                "total_score": 61,
                "subscores": {"piece_completeness": 14,
                              "geometric_and_visual_accuracy": 16,
                              "stitching_and_construction_fidelity": 15,
                              "clo3d_and_enterprise_compliance": 16},
                "passed": False,
                "defects": [{"severity": "critical", "piece_or_view": "back_view",
                             "issue": "Missing angled back yoke seam and double-row "
                                      "0.6 cm topstitching",
                             "fix_instruction": "Add curved back yoke seam at 10.0 cm "
                                                "CB drop / 7.8 cm side drop with twin "
                                                "dashed topstitch lines"}],
                "web_sources_used": []})}}],
                "usage": {"total_tokens": 999}}
        payload = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def start_stub():
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.TCPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"


def _cleanup(out):
    """Remove the sheets this test generated, then refresh the manifest."""
    import glob
    for path in glob.glob(os.path.join(out, "gen_men_outerwear_jeans_*")):
        try:
            os.remove(path)
        except OSError:
            pass
    from patterncad import manifest as manifest_mod
    manifest_mod.write(out)


def main():
    os.environ.setdefault("FITME_WEB_PROBE", "0")
    srv, endpoint = start_stub()
    out = os.path.join(ROOT, "patterns")

    # ---------------------------------------------------------------- 1. LLM
    os.environ.update({"FITME_LLM_ENDPOINT": endpoint,
                       "FITME_LLM_API_KEY": "test-key",
                       "FITME_LLM_MODEL": "stub-vision-1"})
    run = master.generate("men", "outerwear", "Jeans", "32", out_dir=out,
                          style_id="FM-BRAIN-TEST")
    pr, fr = run["pattern_report"], run["flat_report"]
    b2, b3 = pr.get("brain") or {}, fr.get("brain") or {}
    check("brain engine is the model when configured",
          b2.get("engine") == "llm" and b3.get("engine") == "llm",
          f"{b2.get('engine')} / {b3.get('engine')}")
    check("the model is sent the rendered snapshot (vision payload)",
          bool(STUB.get("vision")) and all(STUB["vision"]),
          f"{len(STUB['vision'])} calls, all with image_url")
    check("tool calling round-trip reached the model",
          any(c.get("role") == "tool" for c in STUB["calls"][1]["messages"]),
          f"{len(STUB['calls'])} model calls")
    check("structured rubric is parsed and clamped to 4×25",
          sum((b2.get("subscores") or {}).values()) == b2.get("total_score"),
          json.dumps(b2.get("subscores")))
    check("model verdict gates the run (97 >= 95)",
          run["state"] == master.STATE_PASS and b2.get("passed"),
          f"{b2.get('total_score')} → {run['state']}")
    check("snapshot image is kept next to the sheet",
          bool(b2.get("snapshot")) and os.path.exists(
              os.path.join(out, b2["snapshot"])), b2.get("snapshot"))
    check("the report carries the model's web sources",
          bool(b2.get("web_sources_used")), json.dumps(b2.get("web_sources_used")))

    sheet_svg = open(os.path.join(out, run["stem"] + ".svg")).read()

    # ------------------------------------------- 2. unreachable endpoint
    os.environ["FITME_LLM_ENDPOINT"] = "http://127.0.0.1:9/v1"
    doc = brain.Brain().critique(
        "pattern", svg=sheet_svg, png_path="/tmp/preview/brain_fallback.png",
        manifest={"pieces": [{"name": "FRONT LEG"}]},
        standard={"pieces": [{"name": "FRONT LEG"}], "sources": []},
        spec={"garment": "Jeans", "size": "32", "fabric": "Denim"})
    check("an unreachable model falls back to the local vision critic",
          doc.get("engine") == "local-vision" and bool(doc.get("llm_error")),
          str(doc.get("llm_error"))[:80])
    os.environ["FITME_LLM_ENDPOINT"] = endpoint

    # ------------------------------------------------- 3. model says "no"
    STUB.update({"mode": "block", "calls": [], "vision": []})
    run2 = master.generate("men", "outerwear", "Jeans", "33", out_dir=out,
                           style_id="FM-BRAIN-REJECT")
    b2 = (run2["pattern_report"] or {}).get("brain") or {}
    check("a model rejection below 95 blocks the run",
          run2["state"] == master.STATE_FAIL and run2["step"] == 2,
          f"{b2.get('total_score')} → {run2['state']}")
    check("the critical defect is carried into the report",
          any(d.get("severity") == "critical"
              for d in b2.get("defects") or []),
          json.dumps((b2.get("defects") or [{}])[0])[:110])
    check("no flat is emitted after a blocked Step 2",
          run2.get("flat") is None and run2.get("flat_report") is None)

    # ------------------------------------------- 4. deterministic pre-check
    st = standards.lookup(garments.resolve("Jeans", "men", "outerwear", "32"),
                          "Jeans")
    broken = precheck.run("pattern", svg="<svg><path d='M 0 0 L 1 1'/>",
                          standard=st, pieces=[], spec={"size": "32"},
                          manifest={"pieces": []})
    check("pre-check rejects a broken / empty sheet",
          not broken["pass"] and len(broken["blocking"]) >= 3,
          f"{broken['score']} · {[c['id'] for c in broken['blocking']][:4]}")

    svg_ok = sheet_svg
    pieces = [{"name": "FRONT LEG", "spec": "CUT 2", "material": "Denim"}]
    pre_meta = precheck.run("pattern", svg=svg_ok, standard=st, pieces=[],
                            manifest={"pieces": pieces},
                            spec={"size": "L", "fabric": "WRONG FABRIC",
                                  "style_id": "NOPE"})
    check("pre-check catches metadata that does not match the sheet",
          any(c["id"].startswith("meta_") for c in pre_meta["blocking"]),
          str([c["id"] for c in pre_meta["blocking"]])[:90])

    check("snapshot reports the raster engine it used",
          snapshot.snapshot(svg_ok, "/tmp/preview/snap_check.png")["vector"][
              "well_formed"] is True)
    srv.shutdown()
    _cleanup(out)
    print(f"\n{'OK — dual-engine gate verified' if not FAILS else 'FAILED: ' + ', '.join(FAILS)}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

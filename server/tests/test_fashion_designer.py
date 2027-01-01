"""The fashion-designer architect: 2D pattern + front/back pose accuracy gate."""

import copy
import json

import pytest

from fitme.agent import fashion_designer as fd

BODY = {"chest": 960, "waist": 840, "hip": 980, "neck": 390, "bicep": 320,
        "sleeve_length": 610, "shoulder_width": 440, "back_length": 440,
        "armhole_depth": 235}


def _line(name, a, b):
    return {"id": name, "kind": "line", "start": list(a), "end": list(b)}


def _rect(name, w, h, qty, fold=False, mirror=False):
    edges = [_line("top_edge", (0, 0), (w, 0)), _line("side_seam", (w, 0), (w, h)),
             _line("hem", (w, h), (0, h)), _line("center_line", (0, h), (0, 0))]
    return {"id": name.lower(), "name": name, "seamline": edges, "seam_allowance_mm": 10.0,
            "grainline": [[w / 2, 0.1 * h], [w / 2, 0.85 * h]], "notches": [],
            "internal_lines": [], "fold_flag": fold, "mirror_flag": mirror,
            "cut_qty": qty, "fabric_role": "main"}


def valid_doc():
    """A dimensionally accurate shirt block: garment chest 1100over960 body
    (+140 ease), sleeve flat 210 -> 420 over a 320 bicep (+100)."""
    front = _rect("Front", 275, 704, 2, mirror=True)
    back = _rect("Back", 275, 704, 1, fold=True)
    back["seamline"][3]["id"] = "center_fold"  # lab convention for fold pieces
    sleeve = _rect("Sleeve", 210, 610, 2, mirror=True)
    sleeve["seamline"][1]["id"] = "side_a"
    sleeve["seamline"][3]["id"] = "side_b"
    return {
        "schema": "fitme.pattern-first/1",
        "status": "DRAFT — PENDING PHYSICAL SAMPLE FIT",
        "metadata": {"garment_id": "fixture shirt", "category": "shirt",
                     "archetype_block": "fixture", "base_size": "individual measurements",
                     "revision_id": "fixture-v1", "unit": "mm",
                     "fabric_map": {"main": "cotton", "rib": None, "lining": None, "interfacing": None}},
        "pieces": [front, back, sleeve],
        "seam_graph": [
            {"id": "side", "edge_a": [{"piece": "front", "edge": "side_seam"}],
             "edge_b": [{"piece": "back", "edge": "side_seam"}],
             "seam_type": "flat", "expected_ratio_min": 1.0, "expected_ratio_max": 1.0, "tolerance_mm": 0.5},
            {"id": "shoulder", "edge_a": [{"piece": "front", "edge": "top_edge"}],
             "edge_b": [{"piece": "back", "edge": "top_edge"}],
             "seam_type": "flat", "expected_ratio_min": 1.0, "expected_ratio_max": 1.0, "tolerance_mm": 0.5},
        ],
        "poms": [{"id": "shirt_length", "base_mm": 704, "method": "fixture", "tolerance_mm": 10},
                 {"id": "sleeve_length", "base_mm": 610, "method": "fixture", "tolerance_mm": 10}],
        "grade_rules": {},
        "provenance": {"measurements": {k: {"value_mm": v, "source": "fixture"} for k, v in BODY.items()}},
    }


class _ApprovingEdna:
    """Fake Edna connector that approves every 2D pattern it is asked about."""

    def __init__(self, verdict="approved"):
        self.verdict = verdict
        self.questions = []

    def available(self):
        return True

    def wait_healthy(self, timeout=3.0):
        return True

    def chat_sync(self, question, history, timeout=120):
        self.questions.append(question)
        return json.dumps({"verdict": self.verdict,
                           "summary": "geometry and measurements look right for this garment"})


def _fault_checks(report):
    return {f["check"] for f in report["faults"]}


def test_accurate_pattern_publishes_with_measurement_table():
    report = fd.validate_document(valid_doc())
    assert report["published"] is True and report["outcome"] == "published"
    table = {row["zone"]: row for row in report["measurement_table"]}
    assert table["chest"]["ease_mm"] == 140 and table["chest"]["verdict"] == "pass"
    assert table["waist"]["ease_mm"] == 260 and table["bicep"]["ease_mm"] == 100
    assert table["sleeve_length"]["garment_mm"] == 610
    assert fd.validate_document(valid_doc())["sections"]["pose_front_back"]["faults"] == []


def test_too_small_chest_is_held_by_the_fitter():
    doc = valid_doc()
    for edge in doc["pieces"][0]["seamline"]:  # narrow the front piece
        for pt in (edge["start"], edge["end"]):
            if pt[0] == 275:
                pt[0] = 190
    report = fd.validate_document(doc)
    assert report["published"] is False
    assert "chest_ease" in _fault_checks(report)
    chest = [f for f in report["faults"] if f["check"] == "chest_ease"][0]
    assert chest["role"] == "fitter" and "Widen" in chest["guidance"]


def test_open_seamline_and_hem_imbalance_are_held():
    doc = valid_doc()
    doc["pieces"][0]["seamline"][0]["end"][0] = 280  # break the front outline chain
    report = fd.validate_document(doc)
    assert report["published"] is False
    # pattern-maker core is the lab validator: its exact-connectivity fault surfaces
    assert any(f["role"] == "pattern_maker" and "open or disconnected" in f["message"]
               for f in report["faults"])
    # and the shoulder seam pair now disagrees (280 vs 275 mm, fixture tolerance 0.5)
    assert any(f["check"] == "lab_seam" for f in report["faults"])

    doc = valid_doc()
    back = doc["pieces"][1]
    for edge in back["seamline"]:
        for pt in (edge["start"], edge["end"]):
            if pt[1] == 704:
                pt[1] = 640
    report = fd.validate_document(doc)
    assert "hem_balance" in _fault_checks(report)


def test_pattern_maker_rules_hold_bad_drafting():
    doc = valid_doc()
    doc["pieces"][0]["seam_allowance_mm"] = 4
    doc["pieces"][1]["grainline"] = [[137, 70], [237, 600]]  # ~11 deg off grain
    report = fd.validate_document(doc)
    checks = _fault_checks(report)
    assert report["published"] is False
    assert "seam_allowance" in checks and "grainline_angle" in checks


def test_no_measurements_cannot_publish():
    report = fd.validate_document(valid_doc(), body_mm={})
    assert report["published"] is False
    assert "no_measurements" in _fault_checks(report)


def test_lab_shirt_draft_is_held_on_its_bicep():
    """The lab shirt draft feeds the arm *circumference* in as a flat sleeve
    width, so its garment bicep carries ~459 mm of ease: the gate must hold it
    (this is the accuracy fault the fashion check exists to catch)."""
    from fitme.pattern_first.shirt import draft

    report = fd.validate_document(draft({}, "Cotton shirt"))
    assert report["published"] is False
    assert "bicep_ease" in _fault_checks(report)
    bicep = [r for r in report["measurement_table"] if r["zone"] == "bicep"][0]
    assert bicep["ease_mm"] > 400


def test_publish_gate_caches_by_document_hash(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    (folder / "pattern-first.json").write_text(json.dumps(valid_doc()))
    edna = _ApprovingEdna()
    allowed, report = fd.publish_gate(valid_doc(), folder, edna_connector=edna)
    assert allowed is True and (folder / "fashion_check.json").is_file()
    # stage-2 Edna approval is recorded on the published report
    assert report["edna_approval"]["verdict"] == "validated"
    assert report["edna_approval"]["called"] is True
    tampered = valid_doc()
    tampered["pieces"][0]["seam_allowance_mm"] = 2
    allowed2, report2 = fd.publish_gate(tampered, folder, edna_connector=edna)
    assert allowed2 is False and report2["doc_sha256"] != report["doc_sha256"]
    # a deterministic hold never reaches Edna (approval recorded as skipped)
    assert report2["edna_approval"]["verdict"] == "skipped"
    # unchanged document hits the cache (no rewrite needed for equality)
    allowed3, report3 = fd.publish_gate(valid_doc(), folder, edna_connector=edna)
    assert allowed3 is True and report3["edna_approval"]["verdict"] == "validated"


def test_cli_exit_codes(tmp_path, monkeypatch):
    # exit-code mapping for the deterministic gate; the Edna approval layer
    # has its own suite (test_pattern_edna_approval.py).
    monkeypatch.setenv("FITME_PATTERN_EDNA_APPROVAL", "0")
    folder = tmp_path / "job"
    folder.mkdir()
    path = folder / "pattern-first.json"
    path.write_text(json.dumps(valid_doc()))
    assert fd.main([str(path)]) == 0
    assert (folder / "fashion_check.json").is_file()
    bad = valid_doc()
    bad["pieces"][2]["seamline"][0]["end"][0] = 120  # sleeve too narrow for the bicep
    path.write_text(json.dumps(bad))
    assert fd.main([str(path)]) == 3
    assert fd.main([str(tmp_path / "missing.json")]) == 2
    assert fd.main(["--probe"]) == 0


def test_orchestrator_qc_pair(monkeypatch):
    from fitme.agent.machine import qc_fashion, run_fashion_check

    monkeypatch.setattr("fitme.agent.edna.get_connector", lambda: _ApprovingEdna())
    good = run_fashion_check({"pattern": valid_doc()})
    assert good["outcome"] == "fitted"
    assert qc_fashion(good)["passed"] is True
    bad_doc = valid_doc()
    bad_doc["pieces"][0]["pieces"] = None  # still a doc; allowance fault below holds it
    bad_doc["pieces"][0]["seam_allowance_mm"] = 1
    bad = run_fashion_check({"pattern": bad_doc})
    assert bad["outcome"] == "rejected"
    verdict = qc_fashion(bad)
    assert verdict["passed"] is False and verdict["faults"]


def test_api_blueprint_gate_publishes_only_accurate_patterns(tmp_path, monkeypatch):
    monkeypatch.setattr("fitme.agent.edna.get_connector", lambda: _ApprovingEdna())
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")

    def job_with(doc, job_id):
        folder = root.job(job_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "pattern-first.json").write_text(json.dumps(doc))
        (folder / "job.json").write_text(json.dumps({"job_id": job_id, "template": "outfit_fit"}))
        db.submit_job(job_id, "outfit_fit", {}, str(folder))
        return folder

    app = App(db, root, builder=lambda *a, **k: None, agent=lambda *a: None)
    good_folder = job_with(valid_doc(), "fashion-good")
    resp = app.dispatch("GET", "/api/jobs/fashion-good/pipeline/stage2/blueprint.svg", {}, b"")
    assert resp.status == 200, resp.body if isinstance(resp.body, str) else resp.status
    assert (good_folder / "fashion_check.json").is_file()

    bad_doc = valid_doc()
    bad_doc["pieces"][0]["seam_allowance_mm"] = 2
    job_with(bad_doc, "fashion-bad")
    resp = app.dispatch("GET", "/api/jobs/fashion-bad/pipeline/stage2/blueprint.svg", {}, b"")
    assert resp.status == 409
    body = json.loads(resp.body)
    assert body["error"] == "pattern held by the fashion-designer check"
    assert body["faults"] and body["report"].endswith("fashion_check.json")
    db.close()

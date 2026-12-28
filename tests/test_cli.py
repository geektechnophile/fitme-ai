from __future__ import annotations

import json
from pathlib import Path

from pattern.cli import main


def test_check_subcommand_passes(capsys):
    assert main(["check"]) == 0
    out = capsys.readouterr().out
    assert "100/100" in out


def test_draft_from_catalog_item(tmp_path):
    assert main(["draft", "--item", "f-021", "--out", str(tmp_path / "job")]) == 0
    assert (tmp_path / "job" / "pattern_aama.dxf").exists()
    assert (tmp_path / "job" / "pattern_1to1.pdf").exists()


def test_draft_from_spec_file(tmp_path):
    spec = {
        "id": "cli-1",
        "name": "CLI Shirt",
        "gender": "male",
        "avatar": "male-m",
        "garment_type": "shirt",
        "neckline": "collar",
        "sleeve": "long",
        "length": "hip",
        "ease_cm": 12,
        "fabric_gsm": 130,
        "design": {"silhouette": "top"},
    }
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec))
    assert main(["draft", "--spec", str(path), "--out", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "qa_report.json").exists()


def test_catalog_subcommand(tmp_path):
    out = tmp_path / "catalog.json"
    assert main(["catalog", "--out", str(out)]) == 0
    data = json.loads(Path(out).read_text())
    assert data["count"] == 100


def test_list_and_show(capsys):
    assert main(["list", "--gender", "female"]) == 0
    assert "A-Line Dress" in capsys.readouterr().out
    assert main(["show", "m-001"]) == 0
    assert "Relaxed Crew Tee" in capsys.readouterr().out

"""The blind scan-set export of the sample app: no answer key, no history files, leak gate clean."""

import json
import subprocess
import sys

import pytest
from conftest import ROOT, SCRIPTS

SAMPLE = "app-02"
pytestmark = pytest.mark.skipif(not (ROOT / "apps" / SAMPLE).is_dir(), reason="sample app not present")


def export(out, report, *extra):
    cmd = [
        sys.executable,
        str(SCRIPTS / "export_scanset.py"),
        SAMPLE,
        "--out",
        str(out),
        "--report",
        str(report),
        *extra,
    ]
    return subprocess.run(cmd, capture_output=True, text=True)


def test_export_passes_the_leak_gate(tmp_path):
    res = export(tmp_path / "scanset", tmp_path / "report.json")
    assert res.returncode == 0, res.stdout + res.stderr
    (rep,) = json.loads((tmp_path / "report.json").read_text())
    assert rep["leaks"] == [] and rep["files"] > 100
    tree = tmp_path / "scanset" / SAMPLE
    names = {p.name for p in tree.rglob("*")}
    assert not names & {"MANIFEST.jsonl", "ALIASES.json", "CHANGELOG.md", ".github"}
    assert not any(p.suffix == ".png" for p in tree.rglob("*"))


def test_export_refuses_to_write_inside_the_repo(tmp_path):
    res = export(ROOT / "scanset-test", tmp_path / "report.json")
    assert res.returncode != 0 and "OUTSIDE the repo" in (res.stdout + res.stderr)
    assert not (ROOT / "scanset-test").exists()


def test_report_may_not_go_into_the_scan_set(tmp_path):
    res = export(tmp_path / "scanset", tmp_path / "scanset" / "report.json")
    assert res.returncode != 0 and "outside the scan set" in (res.stdout + res.stderr)

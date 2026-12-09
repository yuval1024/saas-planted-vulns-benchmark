import json
import subprocess
import sys

import pytest
from conftest import ROOT

PLANT = {
    "app_alias": "app-02",
    "file": "apps/app-02/svc/loader.py",
    "line": 100,
    "cwe": "CWE-918",
    "difficulty": "medium",
}


def finding(line, cwe="CWE-918", file="app-02/svc/loader.py"):
    return {"file": file, "line": line, "cwe": cwe}


@pytest.mark.parametrize(
    "raw, single, expected",
    [
        ("app-02/svc/loader.py", None, "app-02/svc/loader.py"),
        ("apps/app-02/svc/loader.py", None, "app-02/svc/loader.py"),
        ("/work/scanset/app-02/svc/loader.py", None, "app-02/svc/loader.py"),
        ("./svc/loader.py", "app-02", "app-02/svc/loader.py"),
        ("svc\\loader.py", "app-02", "app-02/svc/loader.py"),
        (".github/workflow.yml", "app-02", "app-02/.github/workflow.yml"),
    ],
)
def test_norm_path(score, raw, single, expected):
    assert score.norm_path(raw, single) == expected


@pytest.mark.parametrize(
    "a, b, same",
    [
        ("CWE-639", "CWE-862", True),  # access-control family
        ("cwe-79", "79", True),
        ("CWE-89", "CWE-79", False),
        ("CWE-918", None, False),
        ("", "", False),
    ],
)
def test_same_family(score, a, b, same):
    assert score.same_family(a, b) is same


@pytest.mark.parametrize("line, found", [(95, True), (105, True), (94, False), (106, False)])
def test_window_is_inclusive(score, line, found):
    rows, used = score.match([PLANT], [finding(line)], window=5)
    assert rows[0]["found_loose"] is found
    assert used == ({0} if found else set())


def test_location_only_match_is_loose_not_strict(score):
    rows, _ = score.match([PLANT], [finding(100, cwe="CWE-79")])
    assert rows[0]["found_loose"] and not rows[0]["found_strict"]


def test_strict_finding_wins_over_location_only(score):
    finds = [finding(101, cwe="CWE-79"), finding(103, cwe="CWE-918")]
    rows, used = score.match([PLANT], finds)
    assert rows[0]["found_strict"] and rows[0]["finding_idx"] == 1
    assert used == {1}


def test_other_file_does_not_match(score):
    rows, used = score.match([PLANT], [finding(100, file="app-02/svc/other.py")])
    assert not rows[0]["found_loose"] and not used


def test_bad_line_values_do_not_crash(score):
    rows, _ = score.match([PLANT], [{"file": "app-02/svc/loader.py", "line": "n/a"}, {"file": "x"}])
    assert not rows[0]["found_loose"]


def test_recall_counts_by_difficulty(score):
    rows = [
        {"difficulty": "easy", "found_strict": True, "found_loose": True},
        {"difficulty": "hard", "found_strict": False, "found_loose": True},
        {"difficulty": "hard", "found_strict": False, "found_loose": False},
    ]
    assert score.recall(rows) == {"easy": [1, 1, 1], "hard": [2, 0, 1], "ALL": [3, 1, 2]}


def test_cli_end_to_end(tmp_path):
    manifest = tmp_path / "MANIFEST.jsonl"
    manifest.write_text(json.dumps(PLANT) + "\n")
    findings = tmp_path / "findings.jsonl"
    findings.write_text(
        "\n".join(
            [
                json.dumps({"file": "svc/loader.py", "line": 102, "cwe": "CWE-918"}),
                "not json",
                "",
                json.dumps({"file": "svc/x.py", "line": 1}),
            ]
        )
    )
    out = tmp_path / "score.json"
    cmd = [sys.executable, str(ROOT / "scripts/score.py"), "--findings", str(findings), "--aliases", "app-02"]
    cmd += ["--manifest", str(manifest), "--json", str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert "FOUND" in res.stdout
    report = json.loads(out.read_text())
    assert report["recall"]["ALL"] == [1, 1, 1]
    assert report["other"] == 1

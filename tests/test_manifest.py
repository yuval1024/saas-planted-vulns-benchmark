"""The answer key must stay consistent with the corpus it describes."""

import ast
import json

import pytest
from conftest import ROOT

RECORDS = [json.loads(line) for line in (ROOT / "MANIFEST.jsonl").read_text().splitlines() if line.strip()]
IDS = [f"{r['app_alias']}:{r['cwe']}" for r in RECORDS]
# app-01 is the pilot. Its PoCs are functions called by the original feasibility runner, written
# before the stand-alone script contract (LESSONS L10) existed.
PILOT = {"app-01"}


def test_manifest_is_not_empty():
    assert RECORDS


@pytest.mark.parametrize("rec", RECORDS, ids=IDS)
def test_record_passes_merge_validation(merge_manifest, rec):
    assert merge_manifest.validate(rec, rec["app_alias"]) == []


@pytest.mark.parametrize("rec", RECORDS, ids=IDS)
def test_added_lines_of_the_diff_are_in_the_file(rec):
    text = (ROOT / rec["file"]).read_text(encoding="utf-8", errors="replace")
    body = {line.strip() for line in text.splitlines()}
    added = [ln[1:].strip() for ln in rec["diff"].splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    if any(ln.startswith(("+++", "---")) for ln in rec["diff"].splitlines()):
        pytest.skip("multi-file diff: the diff text names several files, so its lines are not checked against one file")
    missing = [a for a in added if a and a not in body]
    assert not missing


@pytest.mark.parametrize("rec", RECORDS, ids=IDS)
def test_poc_follows_the_contract(rec):
    poc = rec["poc_python"]
    ast.parse(poc)
    if rec["app_alias"] in PILOT:
        pytest.skip("pilot PoC: a function driven by the feasibility runner, not a stand-alone script")
    assert "BASE_URL" in poc and "VULNERABLE" in poc

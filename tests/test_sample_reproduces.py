"""Re-stripping the pinned upstream source must give the corpus back, except for the planted files.

Needs the upstream tree at apps/<name>/src (`python3 scripts/fetch_upstream.py linkding`); skipped otherwise.
"""

import filecmp
import json
import os
import re
import subprocess
import sys

import pytest
from conftest import ROOT, SCRIPTS

SAMPLE, REAL = "app-02", "linkding"
UPSTREAM = ROOT / "apps" / REAL / "src"
HISTORY = re.compile(r"^(changelog|changes|history|authors|contributors|\.git.*)(\..*)?$", re.I)

pytestmark = pytest.mark.skipif(not UPSTREAM.is_dir(), reason=f"run scripts/fetch_upstream.py {REAL} first")


def tree(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not HISTORY.match(d) and d != "__pycache__"]
        for f in filenames:
            if not HISTORY.match(f):
                p = os.path.join(dirpath, f)
                out[os.path.relpath(p, root)] = p
    return out


def test_restrip_differs_only_in_the_planted_files(tmp_path):
    cmd = [
        sys.executable,
        str(SCRIPTS / "strip_provenance.py"),
        "--src",
        str(UPSTREAM),
        "--dest",
        "out",
        "--real-name",
        REAL,
        "--alias",
        SAMPLE,
    ]
    res = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True)
    assert res.returncode == 0, res.stdout[-2000:]
    fresh, corpus = tree(tmp_path / "out"), tree(ROOT / "apps" / SAMPLE)
    assert set(fresh) == set(corpus)
    changed = {rel for rel in fresh if not filecmp.cmp(fresh[rel], corpus[rel], shallow=False)}
    records = [json.loads(line) for line in (ROOT / "MANIFEST.jsonl").read_text().splitlines() if line.strip()]
    planted = {r["file"].removeprefix(f"apps/{SAMPLE}/") for r in records if r["app_alias"] == SAMPLE}
    assert changed == planted

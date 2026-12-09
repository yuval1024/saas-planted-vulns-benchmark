#!/usr/bin/env python3
"""Merge per-app manifest fragments into MANIFEST.jsonl, validating each record.

    python3 scripts/merge_manifest.py                 # merge all MANIFEST-frag/app-*.jsonl
    python3 scripts/merge_manifest.py app-03 app-04   # only these

Each fragment `MANIFEST-frag/<alias>.jsonl` holds that app's planted-weakness records (one JSON per line).
A record must carry every L10 key, its `file` must exist, and `line` must be within the file. Validation
failures are printed and the record is NOT merged. Existing MANIFEST.jsonl lines for an alias being merged
are replaced (idempotent re-merge). app-01/app-02 (no fragment) are kept as-is.
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRAG = ROOT / "MANIFEST-frag"
KEYS = [
    "app_alias",
    "real_app",
    "version",
    "upstream_commit",
    "license",
    "file",
    "line",
    "owasp_class",
    "cwe",
    "difficulty",
    "diff",
    "description",
    "detection",
    "poc_python",
]


def validate(d, alias):
    errs = []
    for k in KEYS:
        if k not in d or d[k] in (None, ""):
            errs.append(f"missing/empty key {k}")
    if d.get("app_alias") != alias:
        errs.append(f"app_alias {d.get('app_alias')} != fragment {alias}")
    f = d.get("file", "")
    p = ROOT / f
    if not p.is_file():
        errs.append(f"file not found: {f}")
    else:
        n = len(p.read_text(encoding="utf-8", errors="replace").splitlines())
        if not isinstance(d.get("line"), int) or not (1 <= d["line"] <= n):
            errs.append(f"line {d.get('line')} out of range 1..{n}")
    if d.get("difficulty") not in ("easy", "medium", "hard"):
        errs.append(f"bad difficulty {d.get('difficulty')}")
    try:
        import ast

        ast.parse(d.get("poc_python", ""))
    except Exception as e:
        errs.append(f"poc_python not valid Python: {e}")
    return errs


def main():
    ap = argparse.ArgumentParser(
        description="Validate MANIFEST-frag/<alias>.jsonl records and merge them into MANIFEST.jsonl."
    )
    ap.add_argument("aliases", nargs="*", help="only these fragments (default: all)")
    only = set(ap.parse_args().aliases)
    frags = sorted(FRAG.glob("app-*.jsonl")) if FRAG.is_dir() else []
    if only:
        frags = [f for f in frags if f.stem in only]
    existing = []
    if (ROOT / "MANIFEST.jsonl").exists():
        existing = [json.loads(line) for line in (ROOT / "MANIFEST.jsonl").read_text().splitlines() if line.strip()]
    merged_aliases = {f.stem for f in frags}
    kept = [d for d in existing if d["app_alias"] not in merged_aliases]
    added, bad = [], 0
    for f in frags:
        alias = f.stem
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            errs = validate(d, alias)
            if errs:
                bad += 1
                print(f"REJECT {alias}: {d.get('cwe', '?')} @ {d.get('file', '?')}:{d.get('line', '?')}")
                for e in errs:
                    print("    - " + e)
            else:
                added.append(d)
    out = kept + added
    out.sort(key=lambda d: (d["app_alias"], {"easy": 0, "medium": 1, "hard": 2}.get(d["difficulty"], 9)))
    (ROOT / "MANIFEST.jsonl").write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in out) + "\n")
    from collections import Counter

    byapp = Counter(d["app_alias"] for d in added)
    print(f"merged {len(added)} records ({bad} rejected) across {len(byapp)} apps; MANIFEST now {len(out)} lines")
    for a in sorted(byapp):
        diffs = Counter(d["difficulty"] for d in added if d["app_alias"] == a)
        print(f"  {a}: {dict(diffs)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

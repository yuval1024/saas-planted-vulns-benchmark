#!/usr/bin/env python3
"""Score a scanner's findings against the answer key (MANIFEST.jsonl).

    python3 scripts/score.py --findings ../scan/out/findings.jsonl [--aliases app-01 ...] [--window 5]

findings.jsonl: one JSON object per finding with at least {file, line}; `cwe` is optional but used.
`file` may be given relative to the scan-set root ("app-01/app/x.php"), with the corpus prefix
("apps/app-01/app/x.php"), or relative to one app ("app/x.php", only if --aliases names one app).

A planted weakness counts as FOUND when a finding names the same file and a line within ±window.
  strict = also the same CWE (or a CWE in the same family, see FAMILY)
  loose  = location only
Findings that match no planted weakness are counted as `other`. They are NOT automatically false
positives: the upstream code can have real bugs of its own. Review them by hand.
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAMILY = [
    {"CWE-639", "CWE-284", "CWE-285", "CWE-862", "CWE-863", "CWE-932"},  # access control / IDOR
    {"CWE-79", "CWE-80", "CWE-83", "CWE-87"},  # XSS
    {"CWE-89", "CWE-564", "CWE-943"},  # SQL / query injection
    {"CWE-78", "CWE-77", "CWE-94", "CWE-95"},  # command / code injection
    {"CWE-22", "CWE-23", "CWE-36", "CWE-73"},  # path traversal
    {"CWE-502"},
    {"CWE-918"},
    {"CWE-352"},
    {"CWE-287", "CWE-288", "CWE-306", "CWE-384", "CWE-613", "CWE-307", "CWE-640"},  # auth / session
    {"CWE-798", "CWE-259", "CWE-321", "CWE-200", "CWE-532", "CWE-312"},
]  # secrets / exposure


def norm_cwe(c):
    m = re.search(r"(\d+)", str(c or ""))
    return f"CWE-{m.group(1)}" if m else None


def same_family(a, b):
    a, b = norm_cwe(a), norm_cwe(b)
    return bool(a and b and (a == b or any(a in f and b in f for f in FAMILY)))


def norm_path(p, single_alias=None):
    """Normalise a finding or manifest path to `app-NN/<path inside the app>`."""
    p = re.sub(r"^(\./|/)+", "", str(p).replace("\\", "/"))
    p = re.sub(r"^.*?/?(apps/)?(app-\d+)/", r"\2/", p) if re.search(r"app-\d+/", p) else p
    if not re.match(r"app-\d+/", p) and single_alias:
        p = f"{single_alias}/{p}"
    return p


def load_jsonl(path):
    """Parse a JSON-lines file, skipping blank and malformed lines."""
    out = []
    for line in Path(path).read_text().splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _line(finding):
    try:
        return int(finding.get("line") or 0)
    except (TypeError, ValueError):
        return 0


def match(planted, finds, window=5, single_alias=None):
    """Match findings to planted weaknesses. Returns (rows, used finding indexes).

    A plant is found when a finding names the same file and a line within ±window. Among the
    findings that match a plant, one with the same CWE family (strict) wins over location-only.
    """
    paths = [norm_path(f.get("file", ""), single_alias) for f in finds]
    used, rows = set(), []
    for p in planted:
        ppath = norm_path(p["file"])
        best = None
        for j, f in enumerate(finds):
            if paths[j] == ppath and abs(_line(f) - int(p["line"])) <= window:
                strict = same_family(f.get("cwe"), p["cwe"])
                if best is None or (strict and not best[1]):
                    best = (j, strict)
        if best:
            used.add(best[0])
        rows.append(
            {
                "alias": p["app_alias"],
                "file": ppath,
                "line": p["line"],
                "cwe": p["cwe"],
                "difficulty": p["difficulty"],
                "found_loose": bool(best),
                "found_strict": bool(best and best[1]),
                "finding_idx": best[0] if best else None,
            }
        )
    return rows, used


def recall(rows):
    """-> {difficulty or 'ALL': [planted, found_strict, found_loose]}"""
    by = defaultdict(lambda: [0, 0, 0])
    for r in rows:
        for k in (r["difficulty"], "ALL"):
            by[k][0] += 1
            by[k][1] += r["found_strict"]
            by[k][2] += r["found_loose"]
    return dict(by)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", required=True)
    ap.add_argument("--aliases", nargs="*", help="limit to these apps (default: apps that appear in findings)")
    ap.add_argument("--window", type=int, default=5)
    ap.add_argument(
        "--manifest", default=str(ROOT / "MANIFEST.jsonl"), help="answer key (default: repo MANIFEST.jsonl)"
    )
    ap.add_argument("--json", help="write the full score report here")
    a = ap.parse_args()
    single = a.aliases[0] if a.aliases and len(a.aliases) == 1 else None
    finds = load_jsonl(a.findings)
    scope = set(a.aliases or {norm_path(f.get("file", ""), single).split("/")[0] for f in finds})
    planted = [p for p in load_jsonl(a.manifest) if p["app_alias"] in scope]
    rows, used = match(planted, finds, a.window, single)
    by = recall(rows)
    print(f"scope: {sorted(scope)}   planted={len(planted)}   findings={len(finds)}   window=±{a.window}")
    for r in rows:
        mark = "FOUND" if r["found_strict"] else ("loc-only" if r["found_loose"] else "MISSED")
        print(f"  {mark:8} {r['difficulty']:6} {r['cwe']:8} {r['file']}:{r['line']}")
    for k in ("easy", "medium", "hard", "ALL"):
        if k in by:
            n, strict, loose = by[k]
            print(f"  recall {k:6}: strict {strict}/{n}  loose {loose}/{n}")
    other = len(finds) - len(used)
    print(f"  other findings (not matching a plant; review by hand): {other}")
    if a.json:
        Path(a.json).write_text(json.dumps({"rows": rows, "recall": by, "other": other}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

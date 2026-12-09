#!/usr/bin/env python3
"""Export the BLIND scan set: only aliased corpus trees (apps/app-NN), none of the answer key.

    python3 scripts/export_scanset.py app-01 [app-02 ...]      # or --all (every alias in ALIASES.json)
        [--out ../scanset]                                    # default: ../scanset

Output layout:  <out>/<alias>/...   (one tree per app, nothing else; no MANIFEST/ALIASES/results/evidence)

What is dropped from each tree (history/attribution files that name the upstream project; not code):
  ChangeLog / CHANGELOG* / HISTORY* / AUTHORS* / CONTRIBUTORS* / .git / .github / .gitlab-ci.yml
LICENSE files are KEPT (docs/LESSONS.md ground rule 6). Their copyright line can name the upstream
author; the gate lists these hits as `licence-exception` and does not fail on them.

LEAK GATE (fails with exit 1): searches every exported text file, case-insensitive, for the
app's provenance tokens: real name, product name, namespace, author names/surnames, upstream URL hosts and
repo slugs, docker image names, plus any `leak_tokens` from the per-app config. The export
only counts when the gate passes with 0 hits outside LICENSE files.
"""

import argparse
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # repo root: the answer key lives here
DEFAULT_OUT = ROOT.parent / "scanset"
DROP_NAMES = re.compile(
    r"^(changelog|changes|history|authors|contributors|\.git|\.github|\.gitlab-ci\.yml)(\..*)?$", re.I
)
ANSWER_KEY = {"MANIFEST.jsonl", "ALIASES.json", "results", "evidence"}
# binary media are not scanned for code weaknesses, and screenshots/logos show the brand visually (L13)
DROP_SUFFIX = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".bmp",
    ".tiff",
    ".svg",
    ".mp4",
    ".webm",
    ".mov",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".zip",
    ".gz",
    ".tgz",
    ".pdf",
    ".shortcut",
}
# real names that are ordinary words: only matched as whole words AND case-sensitively capitalised
COMMON_WORDS = {"docs", "answer", "ghost", "grist", "accent"}


def load_per_app():
    spec = importlib.util.spec_from_file_location("sp", ROOT / "scripts" / "strip_provenance.py")
    mod = importlib.util.module_from_spec(spec)
    sys.argv, saved = ["sp"], sys.argv  # strip_provenance parses args only in main()
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return getattr(mod, "PER_APP", {})


def leak_tokens(real, cfg):
    """Return (case-insensitive substrings, word-boundary regexes) that would reveal the upstream."""
    subs, words = set(), set()
    if real.lower() in COMMON_WORDS:
        words.add(r"\b" + re.escape(real.capitalize()) + r"\b")
    elif len(real) >= 4:
        subs.add(real.lower())
    for k in ("product", "namespace", "product_lower"):
        v = cfg.get(k)
        if v and v.lower() not in COMMON_WORDS and len(v) >= 4:
            subs.add(v.lower())
    for a in cfg.get("authors", []):
        subs.add(a.lower())
        parts = [p for p in re.split(r"[\s.]+", a) if len(p) >= 5]
        if parts:
            subs.add(parts[-1].lower())  # surname: catches typo'd first names
    for u in cfg.get("urls", []):
        u = re.sub(r"^https?://", "", u).lstrip("@").lower()
        subs.add(u)
    for img in cfg.get("images", []):
        subs.add(img.split(":")[0].lower())
    for t in cfg.get("leak_tokens", []):
        subs.add(t.lower())
    for old, _new in cfg.get("extra_subs", []):
        subs.add(old.lower())
    subs.discard("")
    return sorted(subs), sorted(words)


def scan_tree(tree: Path, subs, words, rel_to: Path = None):
    """-> (leaks, licence_exception) lists of 'path:line: [token] text'."""
    rel_to = rel_to or tree
    hits, lic = [], []
    for p in sorted(tree.rglob("*")):
        rp = str(p.relative_to(tree)).lower()  # L13: file/dir NAMES leak too
        tok = next((s for s in subs if s in rp), None) or next(
            (w for w in words if re.search(w, str(p.relative_to(tree)))), None
        )
        if tok:
            hits.append(f"{p.relative_to(rel_to)}: [{tok}] <path name>")
        if not p.is_file() or p.is_symlink() or not is_text(p):
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            low = line.lower()
            tok = next((s for s in subs if s in low), None) or next((w for w in words if re.search(w, line)), None)
            if tok:
                rec = f"{p.relative_to(rel_to)}:{n}: [{tok}] {line.strip()[:120]}"
                (lic if p.name.upper().startswith(("LICENSE", "LICENCE", "COPYING")) else hits).append(rec)
    return hits, lic


def is_text(p: Path):
    try:
        p.read_bytes().decode("utf-8")
        return True
    except (UnicodeDecodeError, OSError):
        return False


def export_one(alias, info, per_app, out):
    src = ROOT / info["dest"]
    if not src.is_dir():
        return {"alias": alias, "error": f"missing {src}"}
    dst = out / alias
    if dst.exists():
        shutil.rmtree(dst)
    dropped = []

    def ignore(d, names):
        bad = [
            n
            for n in names
            if DROP_NAMES.match(n) or n in ANSWER_KEY or n == "__pycache__" or Path(n).suffix.lower() in DROP_SUFFIX
        ]
        dropped.extend(str((Path(d) / n).relative_to(src)) for n in bad)
        return bad

    shutil.copytree(src, dst, ignore=ignore, symlinks=True)
    cfg = per_app.get(info["real_name"], {})
    subs, words = leak_tokens(info["real_name"], cfg)
    hits, lic = scan_tree(dst, subs, words, rel_to=out)
    return {
        "alias": alias,
        "files": sum(1 for _ in dst.rglob("*") if _.is_file()),
        "dropped": dropped,
        "tokens_checked": subs + words,
        "leaks": hits,
        "licence_exception": lic,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("aliases", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument(
        "--report",
        help="leak-gate report (default: <out>-report.json beside the scan set; it lists the tokens, so never inside it)",
    )
    a = ap.parse_args()
    aliases = json.loads((ROOT / "ALIASES.json").read_text())
    todo = sorted(aliases) if a.all else a.aliases
    if not todo:
        sys.exit("give aliases or --all")
    out = Path(a.out).resolve()
    if out == ROOT or ROOT in out.parents:
        sys.exit("refusing: the scan set must live OUTSIDE the repo (the answer key lives here)")
    out.mkdir(parents=True, exist_ok=True)
    per_app = load_per_app()
    report, fail = [], False
    for al in todo:
        if al not in aliases:
            sys.exit(f"{al} not in ALIASES.json")
        r = export_one(al, aliases[al], per_app, out)
        report.append(r)
        bad = bool(r.get("error") or r.get("leaks"))
        fail |= bad
        print(
            f"{al}: {'FAIL' if bad else 'ok'}  files={r.get('files')} dropped={len(r.get('dropped', []))} "
            f"leaks={len(r.get('leaks', []))} licence-exception={len(r.get('licence_exception', []))} {r.get('error', '')}"
        )
        for h in r.get("leaks", [])[:40]:
            print("   LEAK " + h)
    # the report lists the leak tokens: it goes beside the scan set, never into it
    report_path = Path(a.report).resolve() if a.report else out.parent / f"{out.name}-report.json"
    if report_path == out or out in report_path.parents:
        sys.exit("refusing: the report lists the leak tokens; write it outside the scan set")
    report_path.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())

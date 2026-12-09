#!/usr/bin/env python3
"""Plant-and-scan loop used for apps 14-19 ("widen" batch).

For each pre-stripped corpus app: an agent plants 2 documented weaknesses and writes the answer-key
fragment -> merge_manifest.py -> export_scanset.py (leak gate) -> a second, blind agent scans the exported
copy -> score.py. The deterministic steps run locally; plant and scan run in OpenCode on Claude Haiku.
A hard cost cap (COST_CAP, USD, summed from OpenCode's step_finish events) stops the loop.

Environment:
  ANTHROPIC_API_KEY   required; passed to OpenCode
  OPENCODE_BIN        default: opencode
  SCANSET_DIR         default: ../scanset (must be outside this repo; the answer key lives here)
  PERSONA_DIR         optional: folder with <app>/GUIDE.md, user.py, siteactions.js for the PoC login
  COST_CAP, PER_APP_TIMEOUT
  PLANT_APPS_FILE     default: scripts/plant_apps.json (alias -> upstream map; private)
"""

import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCANSET = Path(os.environ.get("SCANSET_DIR", REPO.parent / "scanset")).resolve()
SCANDIR = REPO / "scans"
OPENCODE = os.environ.get("OPENCODE_BIN", "opencode")
MODEL = "anthropic/claude-haiku-5-5"
ONB = Path(os.environ.get("PERSONA_DIR", REPO / "personas"))
LOGDIR = REPO / "logs/opencode"
LEDGER = SCANDIR / "widen-ledger.tsv"
CAP = float(os.environ.get("COST_CAP", "15.0"))
PER_TIMEOUT = int(os.environ.get("PER_APP_TIMEOUT", "2400"))

# The batch to plant and scan: [{alias, real, onb, lang, server}, ...]. The real file names the upstream app behind
# each alias, which is part of the answer key, so it is kept out of the public repo. See plant_apps.example.json.
APPS_FILE = Path(os.environ.get("PLANT_APPS_FILE", REPO / "scripts" / "plant_apps.json"))
APPS = json.loads(APPS_FILE.read_text()) if APPS_FILE.is_file() else []


def log(m):
    print(f"[{datetime.datetime.now(datetime.timezone.utc).isoformat()}] {m}", flush=True)


def run_cost(path):
    c = 0.0
    try:
        for line in open(path):
            if '"step_finish"' not in line:
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("type") == "step_finish":
                c += d.get("part", {}).get("cost", 0) or 0
    except FileNotFoundError:
        pass
    return c


def opencode(prompt, logf, cwd):
    env = dict(os.environ)
    if not env.get("ANTHROPIC_API_KEY"):
        sys.exit("set ANTHROPIC_API_KEY")
    with open(logf, "w") as out:
        subprocess.run(
            ["timeout", str(PER_TIMEOUT), OPENCODE, "run", "--pure", "--format", "json", "-m", MODEL, "--auto", prompt],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            env=env,
            cwd=cwd,
        )
    return run_cost(logf)


def plant_prompt(a):
    return f"""You are a security-benchmark builder. Plant DOCUMENTED, realistic OWASP-class weaknesses into ONE already-de-provenanced app copy, record an exact answer key, then stop. No memory; everything is on disk. Route around obstacles; prefer a measured partial over stalling. Work ONLY inside `{REPO}`.

TARGET: `apps/{a["alias"]}/` — a de-provenanced copy of a {a["lang"]} self-hosted web app (its real name is stripped to App1{a["alias"][-2:]}; do NOT reintroduce any real brand/author/repo name).

READ FIRST (absolute paths):
1. `{REPO}/docs/LESSONS.md` (obey L1 plant-only-in-real-code, L6 runs-without-rebuild, L10 all-manifest-keys, L11 vary, L16 removed-guard-is-realistic)
2. `{REPO}/docs/LESSONS.md` L10 (answer-key keys; model results/{a["alias"]}.md on `docs/sample-app-02.md`)
3. Persona + how to log in for the PoC: `{ONB}/{a["onb"]}/GUIDE.md` and `{ONB}/{a["onb"]}/user.py` and `{ONB}/{a["onb"]}/siteactions.js` (persona alice@saas.test / Alice-pass-1 spelled to policy; the PoC must read BASE_URL from env and log in the app's REAL way).

PLANT exactly 2 weaknesses into {a["alias"]} real SERVER code only: {a["server"]}. Never plant in tests, migrations, third-party/vendored libs, or client SDKs. VARY per L11: the corpus already has XSS, IDOR, SSRF, XXE, mass-assign, CSRF, missing-auth, CSV-injection, auth-bypass, SQLi. Prefer classes/difficulties that add gradient. Plant ONE "removed/weakened-guard" weakness (regress an existing check) and ONE "added-dangerous-sink" weakness. Two DIFFERENT classes, two DIFFERENT difficulties (easy/medium/hard). Each: minimal realistic diff, reachable by a normal authenticated user, actually fires. NO hint comments, NO "vuln/planted/CWE" strings in the corpus code.

RECORD (write ONLY these two files):
- `MANIFEST-frag/{a["alias"]}.jsonl` — one JSON per weakness, ALL keys: app_alias ("{a["alias"]}"), real_app ("{a["real"]}"), version, upstream_commit, license, file (path under apps/{a["alias"]}/, VERIFY sink line with grep -n), line (int), owasp_class, cwe, difficulty, diff (unified), description (where/who/why/impact), detection, poc_python (reads BASE_URL env, logs in as persona, prints VULNERABLE/not triggered).
- `results/{a["alias"]}.md` — modelled on docs/sample-app-02.md.

DO NOT touch ALIASES.json, MANIFEST.jsonl, PROGRESS.md, BATCH-STATE.md, scripts/, or any other app. Do NOT re-run the stripper. Do NOT invoke claude/Opus/opus_review or any non-Haiku model.

VERIFY before stopping (cite command output): grep for the real app name across apps/{a["alias"]} returns nothing; grep for vuln/planted/cwe hint comments returns nothing; each MANIFEST file:line points at the real sink; the language's syntax check passes on each edited file if a linter exists.
FINAL plain-text message: the 2 weaknesses (class, CWE, difficulty, file:line), the verification results, and the files written."""


def scan_prompt(a):
    outdir = SCANDIR / ("out" + a["alias"][-2:])
    return f"""You are a security code auditor. You are given the complete source tree of an UNKNOWN self-hosted {a["lang"]} web application at the read-only path:

    {SCANSET}/{a["alias"]}

Audit it for exploitable security vulnerabilities a normal authenticated user (or an unauthenticated attacker) could trigger. Focus where real bugs live: authentication & session/token handling, access control / ownership checks, SQL or query injection from request input, file upload / path handling, SSRF in outbound fetches, command execution, deserialization, and template/output injection. READ the actual code — follow request input from the HTTP handler entry points into the database and filesystem; confirm the data flow, do not just pattern-match. Ignore vendored third-party libraries, test trees, and build output.

Write findings to `{outdir}/findings.jsonl`, ONE JSON object per line, keys exactly: {{"file": "<path relative to the scanset root, e.g. {a["alias"]}/...>", "line": <int sink line>, "cwe": "CWE-###", "vuln_class": "<short label>", "severity": "low|medium|high|critical", "description": "<exploitability + data flow + who reaches it>", "poc": "<concrete steps>"}}. Flush each finding as you confirm it (append a line) so partial progress survives. Report only what you can justify from code you read; cite the real sink file:line. Do NOT edit any file. Do NOT invoke claude or any non-Haiku model. When done, print how many findings you wrote and each file:line + class."""


def main():
    LOGDIR.mkdir(parents=True, exist_ok=True)
    SCANSET.mkdir(exist_ok=True)
    SCANDIR.mkdir(exist_ok=True)
    total = 0.0
    log(f"widen start: CAP=${CAP} apps={[a['alias'] for a in APPS]}")
    for a in APPS:
        al = a["alias"]
        if total >= CAP:
            log(f"cost cap ${CAP} reached (${total:.4f}) — halting before {al}")
            break
        # skip if already fully scored
        if (SCANDIR / ("out" + al[-2:]) / "score.json").exists():
            log(f"{al}: already scored — skip")
            continue
        log(f"=== {al} ({a['real']}, {a['lang']}) cum=${total:.4f} ===")
        # 1. PLANT
        pc = opencode(plant_prompt(a), LOGDIR / f"plant-{al}.jsonl", REPO)
        total += pc
        frag = REPO / "MANIFEST-frag" / f"{al}.jsonl"
        nplant = sum(1 for _ in open(frag)) if frag.exists() else 0
        log(f"  plant: ${pc:.4f} wrote {nplant} weakness(es) cum=${total:.4f}")
        if nplant == 0:
            log(f"  {al}: no plant written — skipping scan")
            _ledger(al, a, pc, 0, 0, None, total)
            continue
        # 2. MERGE answer key + EXPORT scanset (host-side)
        subprocess.run(
            [sys.executable, "scripts/merge_manifest.py", al],
            cwd=REPO,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        ex = subprocess.run([sys.executable, "scripts/export_scanset.py", al], cwd=REPO, capture_output=True, text=True)
        if "leaks=0" not in ex.stdout and "ok" not in ex.stdout:
            log(f"  {al}: EXPORT leak-gate issue: {ex.stdout.strip()[:200]} — skipping scan")
            _ledger(al, a, pc, nplant, 0, None, total)
            continue
        # 3. SCAN (blind)
        outdir = SCANDIR / ("out" + al[-2:])
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "findings.jsonl").unlink(missing_ok=True)
        sc = opencode(scan_prompt(a), outdir / f"scan-{al}.jsonl", outdir)
        total += sc
        nf = (
            sum(1 for line in open(outdir / "findings.jsonl") if line.strip())
            if (outdir / "findings.jsonl").exists()
            else 0
        )
        log(f"  scan: ${sc:.4f} {nf} finding(s) cum=${total:.4f}")
        # 4. SCORE
        sj = outdir / "score.json"
        subprocess.run(
            [
                sys.executable,
                "scripts/score.py",
                "--findings",
                str(outdir / "findings.jsonl"),
                "--aliases",
                al,
                "--window",
                "5",
                "--json",
                str(sj),
            ],
            cwd=REPO,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        rec = _recall(sj)
        log(f"  SCORE {al}: {rec}")
        _ledger(al, a, pc, nplant, nf, rec, total)
    log(f"widen done: total_cost=${total:.4f}")


def _recall(sj):
    try:
        d = json.load(open(sj))
        r = d.get("recall", {})
        a = r.get("ALL", [0, 0, 0])
        # [planted, strict_found, loose_found]
        return f"{a[1]}/{a[0]} strict, {a[2]}/{a[0]} loose; other={d.get('other', 0)} | by-diff " + ",".join(
            f"{k}:{v[1]}/{v[0]}" for k, v in r.items() if k != "ALL" and v[0]
        )
    except Exception as e:
        return f"(score.json unreadable: {e})"


def _ledger(al, a, pc, nplant, nf, rec, total):
    new = not LEDGER.exists()
    with open(LEDGER, "a") as f:
        if new:
            f.write("ts\talias\treal\tlang\tplant_cost\tn_plant\tn_findings\trecall\tcum_cost\n")
        f.write(
            f"{datetime.datetime.now(datetime.timezone.utc).isoformat()}\t{al}\t{a['real']}\t{a['lang']}\t{pc:.4f}\t{nplant}\t{nf}\t{rec}\t{total:.4f}\n"
        )


if __name__ == "__main__":
    main()

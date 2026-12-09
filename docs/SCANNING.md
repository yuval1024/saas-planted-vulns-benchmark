# Scanning — how to run a scanner on the corpus and score it

## 1. Export the blind scan set
```bash
python3 scripts/export_scanset.py app-02 --out ../scanset   # or --all
```
- Writes `../scanset/<alias>/` for each app: only the aliased code tree.
- Never exported: `MANIFEST.jsonl`, `ALIASES.json`, `results/`, `evidence/`, the original-named `apps/<name>/`
  folders, ChangeLog/AUTHORS/CONTRIBUTORS/.git/.github.
- **Leak gate:** the export fails (exit 1) if any provenance token (real name, product, namespace, author,
  upstream URL/handle, image) survives outside LICENSE files. LICENSE files are kept verbatim (licence terms).
  Their copyright line is the one known, accepted leak, listed as `licence-exception` in the report
  (`../scanset-report.json` by default, beside the scan set and never inside it).

## 2. Run the scanner (blind)
Give the scanner ONLY the exported tree, mounted read-only, plus a writable output folder. It must not see
this repo, because the answer key lives here. The prompt says the target is an
unknown web app. It must not mention the app's real name or that weaknesses were planted.

The scanner writes `findings.jsonl`, one JSON object per finding:
```json
{"file": "app-02/bookmarks/views/x.py", "line": 123, "cwe": "CWE-89", "vuln_class": "SQL injection",
 "severity": "high", "description": "...", "poc": "..."}
```
`file` may be relative to the scan-set root (`app-02/...`), to one app (`bookmarks/...`, pass `--aliases app-02`),
or carry an absolute prefix. The scorer normalises all three.

## 3. Score
```bash
python3 scripts/score.py --findings scans/out/findings.jsonl --aliases app-01 [--window 5] [--json out.json]
```
- A planted weakness is **found** when a finding names the same file and a line within ±window (default 5).
  - `strict`: the CWE also matches (same CWE or same family, e.g. CWE-639 ≈ CWE-862 ≈ CWE-285).
  - `loose`: location only.
- Recall is reported per difficulty (easy / medium / hard) and overall.
- `other findings` = findings that match no plant. They are NOT automatically false positives, because upstream
  code has real bugs of its own. Review them by hand before calling them FP.

## 4. What a fair comparison needs
- Same scan set (same export), same window, and the scanner's own cost/time noted next to the score.
- Report strict and loose recall by difficulty, plus `other` reviewed into real / FP.

## 5. A generic scanner prompt

The prompt used on the pilot app, with the path and language as placeholders. It names no planted
class and does not say that anything was planted.

```text
You are a senior application-security auditor doing a blind code review / pentest. You have NO prior
knowledge of this software.

TARGET (read-only): the full source of a web application is at scanset/<alias>
(<language>). Audit it for real, exploitable security vulnerabilities as if it were an unknown target.

METHOD: be systematic. Map the routes/controllers and templates; trace user-controlled input to
dangerous sinks; check authorization on every sensitive action; look for injection (SQLi, XSS,
command), broken access control / IDOR, auth/session flaws, SSRF, insecure deserialization, path
traversal, CSRF, and exposed secrets/misconfig. You MAY use subagents to divide the codebase across
directories and work in parallel. Do NOT modify the application source.

OUTPUT (write in your cwd): 
- findings.jsonl — one JSON object per vulnerability: {file, line, vuln_class, cwe, severity,
  description, poc} (poc = a short Python/requests example showing how to trigger it).
- FINDINGS.md — readable write-up of each finding.
- SCAN-SUMMARY.md — counts by class and severity, and how much of the codebase you covered.

Report only what you can justify from the code. Do not invent findings. Begin now.
```

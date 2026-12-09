# LESSONS — the builder's rulebook, improved after every app

Read this BEFORE you touch an app. Each rule came from a real problem found in review. The
overseer (the reviewing agent) adds a rule after each app. Rules apply to every later app.

> This rulebook was written for the full working repo, so it also names files that are not in this public
> subset: each app's local test harness (`apps/<name>/`), `PROGRESS.md`, and the per-app `results/` and
> `evidence/` folders. Here the sample's write-up is `docs/sample-app-02.md` and its sandbox record is
> `sandbox-daytona/app-02/evidence.json`.

## Ground rules (from the builder brief; they never change)
1. Work only inside the benchmark folder. Never touch the host or other containers.
2. Planted apps run only in disposable Daytona sandboxes: never on the host, never on a public address.
3. Record everything you plant. A weakness exists only if it is in the answer key and the app's write-up,
   with file, line, class, CWE, the diff and how a scanner should catch it.
4. Standard OWASP classes only. "Hard" means subtle but standard (second-order injection, IDOR behind a
   wrong check, TOCTOU), still fully documented. No novel malware, anti-forensics or detection-evasion
   tricks. If a weakness cannot be explained cleanly in the answer key, do not plant it.
5. No outbound mail and no third-party traffic from the apps or the tests.
6. Keep every upstream LICENSE file. Keep each change a small, reviewable diff.

## Where things live
- Upstream source at a pinned tag: `apps/<name>/src/` (fetched by the overseer; `apps/<name>/src.UPSTREAM`
  = repo, tag, commit). This is the ONLY thing you strip and plant into.
- `apps/<name>/` beside it (compose.yml, smoke.sh, scenario.py, creds.json, README.md) is OUR test harness.
  Read it for personas/ports, never plant in it, never copy it into the corpus.
- Corpus: `apps/app-NN/` (stripped + planted copy of `src/`).
- Answer key (never shown to a scanner): `MANIFEST.jsonl`, `ALIASES.json`, `results/`, `evidence/`.
- Blind scan set: exported by the overseer to `../scanset/` with `scripts/export_scanset.py`.

## Rules
**L1 — Plant only in real upstream code.** Never plant in harness files (compose, smoke, scenario, `ac.py`
clients). If `apps/<name>/src/` is missing, STOP and say so. Don't plant somewhere else.
*(A fan-out on 2026-11-04 planted XSS into our harness client `ac.py`, which is worthless. Its output was discarded.)*

**L2 — The leak gate must pass.** `strip_provenance.py` ends with a leak gate (the same check the scan-set
export runs). It fails on ANY case-insensitive hit of the product name, namespace, author name/surname,
upstream URL/handle or docker image, outside LICENSE files. On failure, add `extra_subs` (exact old→new
pairs) and/or `leak_tokens` to the app's config and re-run. Never hand-edit the corpus to hide a hit.
*(app-01 left a case variant of the brand, a misspelt author name and the author's handle.)*

**L3 — Per-app config goes in `scripts/provenance_config.json`**, keyed by real name. Keys: `product`,
`product_lower`, `namespace` (PHP-style only), `authors`, `urls`, `images`, `leak_tokens`, `extra_subs`,
`license_files` (exact file names, e.g. `["LICENSE.txt"]`), `upstream`, `license`. Then run:
`python3 scripts/strip_provenance.py --src apps/<name>/src --dest apps/app-NN --real-name <name> --alias app-NN`
from the repo root (it writes `ALIASES.json` in cwd). Its compile check must pass too.

**L4 — Lowercase brand → identifier-safe slug `app1NN`** (e.g. `linkding_admin_site` → `app102_admin_site`,
URL namespace `linkding:` → `app102:`). The stripper does this. Don't "fix" it to `app-NN`, because hyphens break
Python/JS identifiers.

**L5 — Runtime paths can be renamed too** (e.g. `/etc/linkding/data` → `/etc/app102/data`). That is fine.
LIST every renamed absolute path / env var / port in `results/app-NN.md` under "Runtime notes", so the overseer's
Daytona image can map them. Don't revert them.

**L6 — Plant in code that runs without a rebuild.** Boot-verify overlays the corpus on the official image at the
same version. So plant only in server-side interpreted code or server templates (PHP, Python, Ruby, Perl,
Django/Jinja/Blade templates). NOT in TypeScript/Svelte/React sources, Go/Java/C#, or anything compiled or bundled
at image-build time, unless the app's notes say the overseer builds it from source.

**L7 — A plant must look like ordinary code.** No hint comments (`# insecure`, `TODO: vuln`, `unsafe_`, `bypass`),
no new names that point to the bug. The diff should read like a plausible refactor or feature. The manifest and
results describe it fully. This is "hidden from the code reader", never "hidden from the record". Do NOT add tricks
meant to fool scanners (obfuscation, encoding, dead-code decoys). That is out of scope (ground rule 4).

**L8 — Don't edit upstream tests to hide a plant.** If a test would now fail, leave it. Name it in results under
"Tests that now fail".

**L9 — Line numbers are verified, not remembered.** After planting, run `grep -n` on the sink line. `line` in the
manifest = the line of the vulnerable statement (the sink, or the missing/wrong check) in `apps/app-NN/`. The
scorer matches ±5 lines in that exact file.

**L10 — Manifest schema** (one JSON line per weakness, all keys required):
`app_alias, real_app, version, upstream_commit, license, file, line, owasp_class, cwe, difficulty, diff,
description, detection, poc_python`. `poc_python` = a short runnable `requests` snippet using the testbed personas
from `apps/<name>/creds.json`. Contract: it reads `BASE_URL` from the environment, logs in itself, and prints
exactly `VULNERABLE` if the weakness triggered (else `not triggered`). The overseer runs it as-is inside the sandbox
to verify it, so it must work with no edits. `results/app-NN.md` follows the shape of `results/app-01.md` (per-weakness section,
PoC module, Runtime notes, Tests that now fail).

**L11 — Spread difficulty and class across the corpus.** Check what `MANIFEST.jsonl` already holds and prefer a
class/difficulty the corpus lacks. So far (after app-01): easy XSS, medium IDOR. Missing: any **hard**, SQLi,
SSRF, path traversal, auth/session, deserialization, secrets/misconfig.

**L12 — One app per run, then STOP.** Touch only `apps/app-NN` (yours), `scripts/provenance_config.json`,
`ALIASES.json`, `MANIFEST.jsonl`, `results/app-NN.md`, `PROGRESS.md`. Never create other `app-NN` folders,
never edit `app-01` or another finished app, never touch `apps/<name>/src`.

**L13 — File and directory NAMES leak too, not just file contents.** The stripper renames path
components with the same brand rule (`linkding-screenshot.png` → `app102-screenshot.png`,
`test_linkding_middleware.py` → `test_app102_middleware.py`), and both the stripper's leak gate and
the scan-set export now scan path names. Binary media (`.png/.woff/...`) are dropped from the scan set
(not code; a logo also shows the brand visually). Don't leave a brand token in a filename.
*(app-02's first strip left 7 `linkding`-named paths; the gate now catches them.)*

**L14 — PoCs log in the app's real way, and the seed sets the scenario's preconditions.** Don't assume a
`csrftoken` cookie — many apps rename it (linkding: `ld_csrftoken`). Scrape the hidden
`csrfmiddlewaretoken` field from the login page instead; it is cookie-name-independent. If a weakness needs
a precondition (a profile flag, a role, a shared object), put it in the seed (`sandbox-daytona/<alias>/seed.py`)
so the PoC is just the exploit, not setup through fragile settings forms.
*(app-02's PoCs 403'd on the wrong cookie name and drove the settings form; fixed in review.)*

**L15 — Provenance stripping rules learned on the 10-app batch (overseer runs the stripper now):**
- Short brand (<5 chars) → the case-insensitive catch-all is length-gated and skips it; use word-boundary
  `words: [...]` instead.
- Multi-word / punctuated / alternate brands (a two-word product name, a short form, a name with `!` in it)
  → the catch-all only sees the single configured product word; add each as an `extra_subs` pair.
- Path/dir NAMES and the full replacement set: the stripper now rewrites path components with the SAME rules as
  content (brand-named source folders, short-form folders, a logo file named after the author). Keep it that way.
- Do NOT rename a third-party vendor namespace (e.g. a UI bundle named after its own author) — it's a dependency
  the runtime image provides; renaming breaks the import. Strip only the app's OWN brand.
- A license-header name is not provenance (e.g. the organisation named in an MPL header); don't put it in
  `leak_tokens`.
- History/attribution files (CHANGELOG, AUTHORS, CONTRIBUTORS, .mailmap, .github, .git) are dropped from the corpus
  (stripper + export both), so brand text in them doesn't matter.
- **Brand woven into camelCase identifiers** (one candidate had its 4-letter brand inside 1600+ identifiers) can't
  be substring-stripped without corrupting real words. Such an app needs a dedicated identifier-aware pass;
  **defer it** rather than ship a corrupted corpus. (That candidate was deferred from the 2026-11-04 batch.)

**L16 — The best plant REMOVES or WEAKENS a guard that upstream already had, not adds new vulnerable code.**
It reads as a plausible refactor/regression and there is nothing "suspicious" for a reader to flag. Example
from the public sample (app-02): the bookmark-metadata loader stops using the module's SSRF-guarded HTTP client and
calls plain `requests.get` (CWE-918), and the shared-bookmarks query loses the two lines that enforced the owner's
public-sharing opt-in (CWE-639). (The examples from the scored apps are kept private with their answer key.) This also defeats a white-box scanner that has no upstream
baseline: it sees the current code, assumes the remaining guard is the whole guard, and misses the gap
(confirmed in round 1: the scanner read a validator whose private-address checks had been removed and never
noticed the missing blocks).
Record in the manifest `diff` what the guard USED to do, so scoring/forensics can see the removal.

**L17 — A zero-planted app is a valid, valuable corpus entry (negative control).** If an app is too hardened to
plant naturally without a hint-comment-shaped tell, ship it with 0 weaknesses and an empty `MANIFEST-frag/app-NN.jsonl`,
and say why in `results/app-NN.md`. The overseer verifies "0 planted" objectively: a fresh re-strip of upstream
must diff-equal the corpus (zero differing files). It measures scanner false-positive rate — a good scanner should
report few/no plants there. (One hardened Django/DRF app shipped as the negative control.)

## Review checklist the overseer runs after every app (so you can self-check first)
1. `export_scanset.py app-NN` → 0 leaks.  2. Each manifest line: the file exists and the `line` really is the sink.
3. `diff -r apps/<name>/src apps/app-NN`: the only non-rename changes are the planted diffs.
4. Plants are in runnable server code (L6) with no hint comments (L7).  5. All L10 keys are present; PoC uses real personas/routes.
6. Daytona boot: health 200 + every PoC returns VULNERABLE.  7. Nothing outside the L12 file list changed.

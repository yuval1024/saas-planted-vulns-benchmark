# Results (white-box)

Two blind white-box scan rounds. No black-box round has been run yet. In each, an LLM agent got one exported, de-provenanced app at a time (no answer
key, no app name, no upstream) and wrote `findings.jsonl`. `scripts/score.py` matched findings to plants
by file and a ±5-line window. **Strict** also needs the same CWE family; **loose** is location only.

## Recall per round

| Round | Scanner | Apps | Planted | Strict | Loose | Unmatched findings |
|---|---|---|---|---|---|---|
| 1 | DeepSeek V4 Flash, agent | 10 (one is a negative control with 0 plants) | 14 | 1 | 1 | 26 |
| 2 | Claude Haiku in OpenCode, agent | 6 | 12 | 6 | 6 | 46 |
| **Total** | | 16 | **26** | **7 (27%)** | **7** | **72** |

The two pilot apps (`app-01`, `app-02`) were not in a blind round. One more app was skipped because it
ships pre-built, so a change to its source would never run.

## Added code vs removed guards

Round 2 was built to compare the two kinds: each app got one plant that **adds** dangerous code and
one that **removes or weakens** a guard upstream already had. Round-1 plants were not labelled when
they were built; the split below is read from their diffs.

| Plant kind | Round 1 | Round 2 | Total |
|---|---|---|---|
| Added dangerous code (a new sink, a new unsafe option) | 1/3 | 5/6 | **6/9** |
| Removed or weakened an existing guard | 0/11 | 1/6 | **1/17** |

The removed guards in round 1 included an ownership filter, an escaping call, a CSRF exclusion, a role
check, a formula-injection prefix and an SSRF allow-list. The scanner missed all 11. On two of the
apps it wrote "faithful hardened clone; no injected vuln found". In one app it read the file with the
gutted validator, cited it in its write-up, and reported a different, weaker issue further downstream.

Why this happens: a white-box scanner sees only the current code. A removed check leaves nothing to
flag. The code that remains looks like a complete, deliberate design. An added raw SQL string, shell
call or unsafe parser option, on the other hand, is suspicious on its face.

## By difficulty

| Difficulty | Found (strict) |
|---|---|
| easy | 4/4 |
| medium | 1/15 |
| hard | 2/7 |

All four easy plants were round-2 added sinks, so this table is mostly the kind effect again.

## Unmatched findings

The scanners reported 72 findings that match no plant. They are **not** counted as false positives,
because upstream code has bugs of its own. Most are unreviewed. Any real upstream
bug among them is reported to its maintainers privately before it is described anywhere.

## Caveats

- **Small numbers.** 26 scored plants in 16 apps. Treat the percentages as indicative.
- **Two scanners, one per round,** and the rounds also differ in plant mix. The rise from 7% to 50%
  is not a scanner comparison.
- **The round-1 prompts named vulnerability classes, and some of those classes were planted.**
  Examples are TOCTOU, CSV formula injection, CSRF-exempt routes, and "a parser flag that enables
  entity/DTD loading". The last batch was also told to look for guards "PARTIAL or WEAKER than
  siblings". These hints could only raise recall. The round's single hit was the XML parser flag the
  prompt described, so the round-1 score is, if anything, generous. The round-2 prompt
  (`scan_prompt()` in `scripts/plant_and_scan.py`) lists only generic areas. Because the round-1
  prompts point at plants in the private corpus, they are not published; `docs/SCANNING.md` ends
  with the generic prompt used on the pilot app.
- **Sandbox verification.** Only the two pilot apps have a recorded sandbox PoC run. For the scored
  apps, the plants were checked by re-stripping upstream and diffing (only the planted files differ)
  and by review against the rulebook. Their PoCs are written, but the live run was deferred.
- **Cost discipline mattered.** One round-1 batch let the scanner fan out into many sub-agents. It
  spent its whole $4 cap on two large PHP apps and never reached the third. The next batch ran with
  at most one helper per app and a findings file written per app. It cost $0.46 for five apps and
  found the round's only plant. Each app now gets its own cost cap.

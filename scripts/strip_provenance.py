#!/usr/bin/env python3
"""Strip provenance (brand / repo-slug / product / namespace identifiers) from a vendored
app source tree and produce a stable, aliased corpus copy. Reusable for all apps in the
benchmark: the identifier set is described by arguments + a small per-app config block.

Usage:
    scripts/strip_provenance.py --src apps/<name>/src --dest apps/app-NN --real-name <name> --alias app-NN \
        [--namespace App1NN]          # only for apps with a code namespace (PHP-style)

What it does, in order (order matters):
  1. NS_SER double-backslash form  (PHP strings / serialized maps:  'Brand\\Foo')
  2. NS_SER single-backslash form  (namespace / use / new / fqcn:         Brand\\Foo)
  3. URLs / slugs                  example.com/App101, app-01 alias slug
  4. Product display words         "Brand" -> "App1NN", "brand" -> "app1NN"
  5. Author / attribution          "<author name>" -> "<alias> Maintainers"
Every replaced token pair is recorded in ALIASES.json (the answer key, kept separable from
the corpus). LICENSE is copied verbatim (benchmark HARD RULE 6). After the rewrite the script
verifies that no residual "<namespace>\\" token survives in the aliased tree (a stray one would
break PSR-4 autoloading) and fails the run if any is found.

The weakness-plant and record steps happen in the *aliased* tree (--dest), so manifest/report
line numbers are stable against the corpus, not the pristine upstream.
"""

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

# --- per-app identifier config (extend per app) ------------------------------------------
# real-name -> config. 'license_files' are copied verbatim, never token-rewritten.
# The bulk of the corpus is scenario harness folders (world maps, seed/smoke scripts, compose
# files); their brand tokens are product names, docker image refs, upstream repo slugs and unique
# branded phrases. Configs for all scenario apps live in scripts/provenance_config.json and are
# layered over this base dict at startup (generic path, namespace-optional).
PER_APP = {}  # filled from scripts/provenance_config.json below

# Configs for the other apps live in scripts/provenance_config.json (same keys as above) and are
# layered over this dict. The SOURCE an app is stripped from is ALWAYS the real upstream code at a
# pinned tag (apps/<name>/src, fetched on the host by the overseer), never the harness folder
# (compose/smoke/scenario scripts). Weaknesses planted in harness scripts are worthless (LESSONS.md L1).
_cfg_path = Path(os.environ.get("PROVENANCE_CONFIG") or Path(__file__).resolve().parent / "provenance_config.json")
if _cfg_path.exists():
    try:
        PER_APP.update(json.loads(_cfg_path.read_text()))
    except Exception as _e:  # pragma: no cover - config is ours, fail loudly
        print(f"WARNING: could not load {_cfg_path}: {_e}", file=sys.stderr)


def replacements(cfg, alias, product_display, product_slug, namespace):
    """Ordered (needle, replacement) pairs. Returns dict with 'sub' (plain text.replace)
    and 're' (word-boundary regex) lists, applied in sequence over every text file."""
    R = {"sub": [], "re": [], "ci": []}
    # 1 & 2) namespace forms (double backslash first, then single) — only when a namespace exists
    ns = cfg.get("namespace")
    if ns:
        R["sub"].append((ns + "\\\\", namespace + "\\\\"))
        R["sub"].append((ns + "\\", namespace + "\\"))
    # 3) upstream urls / repo slugs
    host = cfg.get("repo_host", "github.com/example")
    for u in cfg.get("urls", []):
        if u.startswith("@"):
            R["sub"].append((u, "@" + alias))
        else:
            R["sub"].append((u, f"{host}/{alias}"))
    # 3b) docker image refs -> neutral example org (org/image:tag -> example/app-NN:tag)
    for img in cfg.get("images", []):
        R["sub"].append((img, f"example/{alias}"))
    # 4b) unique branded phrases FIRST (most specific, e.g. "Accent 1.32.1"), so the bare
    #     product display below cannot partially consume them; compose-project /
    #     container-name prefixes ("saas-<app>", "<app>-db" ...) -> alias-prefixed form
    for b in cfg.get("brands", []):
        if b.startswith("saas-"):
            R["sub"].append((b, f"saas-{alias}"))
        elif b.endswith(("-db", "-app", "-web", "-proxy", "-server", "-webui", "-api")):
            base = alias + "-" + b.rsplit("-", 1)[1]
            R["sub"].append((b, base))
        else:
            R["sub"].append((b, product_display))
    # 4) product display words (case variants) -> softened alias brand
    if cfg.get("product"):
        R["sub"].append((cfg["product"], product_display))
    # 4a) lowercase product name -> alias slug, matched on word boundaries only so a common
    #     word (docs / answer / ghost) cannot corrupt unrelated words or paths
    for w in cfg.get("words", []):
        R["re"].append((r"\b" + re.escape(w) + r"\b", product_slug))
    if cfg.get("product_upper"):
        R["sub"].append((cfg["product_upper"], product_slug.upper().replace("-", "")))
    # 5) authors -> neutral project component owner (keep LICENSE untouched)
    for a in cfg.get("authors", []):
        R["sub"].append((a, f"{alias} Maintainers"))
    # 6) explicit extra pairs from the per-app config (variants found in review)
    for old, new in cfg.get("extra_subs", []):
        R["sub"].append((old, new))
    # 7) LAST: case-insensitive catch-all for the product name (BrAnd, BRAND, brAnd ...).
    #    Lowercase hits become the alias slug (safe in paths/ids), others the display brand.
    for name in {cfg.get("product"), cfg.get("product_lower")} - {None}:
        if len(name) >= 5 and name.lower() not in COMMON_WORDS:
            R["ci"].append(name)
    return R


# real names that are ordinary English words: never catch-all replaced (would corrupt code)
COMMON_WORDS = {"docs", "answer", "ghost", "grist", "accent"}


def apply_all(text, repl, display, slug):
    """Apply the whole ordered replacement set to a string (file content OR a path component).
    namespace/url subs simply won't match in a path, which is harmless. Returns (text, n_changes)."""
    n = 0
    for old, new in repl["sub"]:
        if old in text:
            n += 1
            text = text.replace(old, new)
    for pat, new in repl["re"]:
        m = re.sub(pat, new, text)
        if m != text:
            n += 1
            text = m
    for name in repl["ci"]:
        text, k = ci_replace(text, name, display, slug)
        n += k
    return text, n


def rename_path(rel, repl, display, slug):
    """Apply the full replacement set to every path component (linkding-screenshot.png ->
    app102-screenshot.png, Brand/ -> App1NN/, brand-short/ -> app1NN/). In-file references were rewritten
    by the same rules, so they still match. Display has spaces removed so a path stays one token."""
    parts = [apply_all(part, repl, display.replace(" ", ""), slug)[0] for part in rel.parts]
    return Path(*parts)


def ci_replace(text, name, display, slug):
    def f(m):
        w = m.group(0)
        return slug if w.islower() else display

    return re.subn(re.escape(name), f, text, flags=re.I)


# History / attribution / CI files: not application code. Dropped from the corpus (and so from the
# scan set) exactly like export_scanset.py's DROP_NAMES, so they are neither copied nor leak-gated.
SKIP_FILE = re.compile(
    r"^(changelog|changes|change-log|history|authors|contributors|\.mailmap|\.git.*|\.gitlab-ci\.yml|codeowners)(\..*)?$",
    re.I,
)


def is_text(data: bytes) -> bool:
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--real-name", required=True)
    ap.add_argument("--alias", required=True)
    ap.add_argument("--namespace", default=None, help="new namespace prefix (e.g. App101); only when the app has one")
    ap.add_argument("--product", default=None, help="display brand for the alias (default: App 1NN)")
    ap.add_argument("--product-lower", default=None)
    args = ap.parse_args()

    if args.real_name not in PER_APP:
        sys.exit(f"no per-app config for {args.real_name!r}; add one to PER_APP")
    cfg = PER_APP[args.real_name]
    num = "".join(ch for ch in args.alias if ch.isdigit())
    # Identifier-safe alias brand ("App102"), analog of the App1NN namespace rename used for
    # PHP apps: it must be safe in code (class App102:), URLs and prose alike.
    args.product = args.product or f"App{100 + int(num)}"
    src, dest = Path(args.src), Path(args.dest)
    product_slug = args.product_lower or args.alias
    ident_slug = args.product.lower().replace(" ", "")  # "App102" -> "app102"

    repl = replacements(cfg, args.alias, args.product, product_slug, args.namespace)
    if dest.exists():
        shutil.rmtree(dest)
    copied = renamed = 0
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if rel.name in cfg["license_files"]:  # HARD RULE 6: keep LICENSE verbatim
            dst = dest / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            continue
        if not p.is_file():
            continue
        if "__pycache__" in rel.parts or rel.suffix in (".pyc", ".pyo"):  # stale bytecode, skip
            continue
        if SKIP_FILE.match(rel.name) or ".github" in rel.parts or ".git" in rel.parts:  # history/attribution
            continue
        dst = dest / rename_path(rel, repl, args.product, ident_slug)  # L13: paths leak too
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = p.read_bytes()
        _ns = cfg.get("namespace")
        if (_ns and "namespace " + _ns in data.decode("utf-8", "ignore")) or is_text(data):
            # lowercase hits -> identifier-safe slug (app102): valid as a Python/JS identifier,
            # Django URL namespace, path segment and package name. "app-02" is NOT (LESSONS L4).
            text, n = apply_all(data.decode("utf-8", "replace"), repl, args.product, ident_slug)
            renamed += n
            data = text.encode("utf-8")
        dst.write_bytes(data)
        copied += 1

    # verification: no residual "OldNamespace\\" token anywhere in the aliased tree
    residual = []
    if cfg.get("namespace"):
        ns_esc = cfg["namespace"] + "\\"
        for p in dest.rglob("*"):
            if not p.is_file() or p.name in cfg["license_files"]:
                continue
            if not is_text(p.read_bytes()):
                continue
            if ns_esc in p.read_text(encoding="utf-8", errors="replace"):
                residual.append(str(p.relative_to(dest)))
    if residual:
        print("RESIDUAL namespace tokens still present (autoload would break):")
        for r in residual[:50]:
            print("  " + r)
        print(f"count={len(residual)}")
        return 1

    # verification #2: aliased code must still compile (identifier-safe brand; the aliasing
    # must never mangle a class/import). Python files are py_compile'd; shell files bash -n'd.
    broken = []
    for p in dest.rglob("*"):
        if not p.is_file() or p.name in cfg.get("license_files", set()):
            continue
        if p.suffix == ".py":
            import py_compile

            try:
                py_compile.compile(str(p), doraise=True)
            except py_compile.PyCompileError as e:
                broken.append(f"{p.relative_to(dest)}: {e.msg}")
        elif p.suffix == ".sh":
            import subprocess

            if subprocess.run(["bash", "-n", str(p)], capture_output=True).returncode != 0:
                broken.append(str(p.relative_to(dest)))
    if broken:
        print("BROKEN aliased code after strip (alias mangles an identifier):")
        for b in broken[:50]:
            print("  " + b)
        print(f"count={len(broken)}")
        return 1

    # verification #3: drop the .pyc bytecode the compile check just wrote (keeps the corpus clean)
    for p in list(dest.rglob("__pycache__")):
        shutil.rmtree(p, ignore_errors=True)
    for p in dest.rglob("*.pyc"):
        p.unlink(missing_ok=True)

    # verification #4: LEAK GATE, the same check export_scanset.py runs. No provenance token may
    # survive outside LICENSE files. Fix the config (extra_subs / leak_tokens) and re-run on failure.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from export_scanset import leak_tokens, scan_tree

    subs, words = leak_tokens(args.real_name, cfg)
    leaks, lic = scan_tree(dest, subs, words)
    if leaks:
        print(f"LEAK GATE FAILED: {len(leaks)} provenance hits outside LICENSE files:")
        for h in leaks[:60]:
            print("  " + h)
        return 1
    print(f"  leak gate          : 0 leaks ({len(lic)} licence-exception lines kept verbatim)")

    aliases_path = Path("ALIASES.json")
    aliases = {}
    if aliases_path.exists():
        aliases = json.loads(aliases_path.read_text())
    aliases[args.alias] = {
        "real_name": args.real_name,
        "upstream": cfg.get("upstream", f"https://github.com/example/{args.alias}"),
        "namespace": {"old": cfg.get("namespace"), "new": args.namespace} if cfg.get("namespace") else None,
        "brand": {"old": cfg.get("product"), "new": args.product},
        "license": cfg.get("license", "unknown"),
        "dest": str(dest),
        "tokens_replaced": renamed,
    }
    aliases_path.write_text(json.dumps(aliases, indent=2) + "\n")

    print(f"stripped {args.real_name} -> {args.alias}:")
    print(f"  files copied      : {copied}")
    print(f"  token hits replaced: {renamed}")
    print(f"  alias map         : {aliases_path}")
    print(f"  output            : {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

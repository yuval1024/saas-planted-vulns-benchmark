#!/usr/bin/env python3
"""Fetch an app's upstream source at the pinned commit into apps/<name>/src.

    python3 scripts/fetch_upstream.py linkding [--dest DIR]

Reads `apps/<name>/src.UPSTREAM` ("<repo url> <version> <commit>"), fetches exactly that commit
(shallow) and removes `.git`, so the tree matches what the stripper was run on. Apps whose commit
was not recorded ("unrecorded") cannot be fetched reproducibly and are refused.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_pin(name):
    pin = ROOT / "apps" / name / "src.UPSTREAM"
    if not pin.is_file():
        sys.exit(f"no pin file: {pin}")
    parts = pin.read_text().split()
    if len(parts) < 3 or len(parts[2]) != 40:
        sys.exit(f"{name}: upstream commit not recorded ({pin.read_text().strip()!r}); cannot fetch reproducibly")
    return parts[0], parts[1], parts[2]


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, stdout=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name", help="real app name, e.g. linkding")
    ap.add_argument("--dest", help="default: apps/<name>/src")
    a = ap.parse_args()
    url, version, commit = read_pin(a.name)
    dest = Path(a.dest) if a.dest else ROOT / "apps" / a.name / "src"
    if dest.exists():
        sys.exit(f"{dest} exists; remove it first")
    dest.mkdir(parents=True)
    git("init", "-q", cwd=dest)
    git("fetch", "-q", "--depth", "1", url, commit, cwd=dest)
    git("-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD", cwd=dest)
    shutil.rmtree(dest / ".git")
    print(f"{a.name} {version} @ {commit[:12]} -> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

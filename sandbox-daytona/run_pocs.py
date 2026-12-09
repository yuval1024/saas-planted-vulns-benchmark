#!/usr/bin/env python3
"""Boot one benchmark app in a Daytona sandbox and run its answer-key PoCs there.

    DAYTONA_API_KEY=... python3 sandbox-daytona/run_pocs.py app-02 [--lifecycle] [--keep] [--out FILE]

The planted apps never run on a shared host. This runner:
  1. stages the corpus (apps/<alias>/) into the build context sandbox-daytona/<alias>/app/ (git-ignored);
  2. builds sandbox-daytona/<alias>/Dockerfile on Daytona, which overlays the corpus on the app's official image;
  3. creates a small sandbox (1 vCPU, 1 GiB, 3 GiB) with ALL outbound network blocked and a time-to-live,
     so a planted SSRF can only reach loopback and a crashed run cannot leave a sandbox behind;
  4. starts the app, waits for its health URL from inside the sandbox, seeds the test personas;
  5. runs every `poc_python` for the alias from MANIFEST.jsonl inside the sandbox against localhost.
     Each must print VULNERABLE;
  6. with --lifecycle, repeats 4-5 after stop/start and after archive/start (state survives cold wakes);
  7. deletes the sandbox (unless --keep) and writes sandbox-daytona/<alias>/evidence.json
     (or --out) with every step's timing.

Per-app settings live in sandbox-daytona/<alias>/sandbox.json: port, health path, start command, seed command,
log file and the Python interpreter the PoCs run with. Exit code 0 only if every PoC printed VULNERABLE.
Needs `pip install daytona==0.226.1` (the SDK 2.x API differs).
"""

import argparse
import base64
import datetime
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def load_cfg(alias):
    path = HERE / alias / "sandbox.json"
    if not path.is_file():
        sys.exit(f"no sandbox config: {path}")
    return json.loads(path.read_text())


def manifest_pocs(alias, manifest=ROOT / "MANIFEST.jsonl"):
    rows = [json.loads(line) for line in manifest.read_text().splitlines() if line.strip()]
    return [r for r in rows if r["app_alias"] == alias]


def stage(alias):
    dst = HERE / alias / "app"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(ROOT / "apps" / alias, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules"))
    return dst


def poc_command(poc, port, py):
    """Shell command that writes the PoC into the sandbox and runs it against the app on localhost."""
    b64 = base64.b64encode(poc.encode()).decode()
    return f"sh -c 'echo {b64} | base64 -d > /tmp/poc.py && BASE_URL=http://127.0.0.1:{port} {py} /tmp/poc.py'"


def health_command(port, path, py):
    code = f"import urllib.request as u; print(u.urlopen('http://127.0.0.1:{port}{path}', timeout=5).status)"
    return f'{py} -c "{code}"'


class Run:
    def __init__(self, alias, out, keep):
        from daytona import Daytona, DaytonaConfig

        key = os.environ.get("DAYTONA_API_KEY")
        if not key:
            sys.exit("set DAYTONA_API_KEY")
        self.alias, self.cfg, self.out, self.keep = (
            alias,
            load_cfg(alias),
            Path(out) if out else HERE / alias / "evidence.json",
            keep,
        )
        self.pocs = manifest_pocs(alias)
        if not self.pocs:
            sys.exit(f"{alias}: no PoCs in MANIFEST.jsonl")
        self.dt = Daytona(
            DaytonaConfig(api_key=key, api_url=os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api"))
        )
        self.sb = None
        self.rec = {"app": alias, "date": datetime.date.today().isoformat(), "pocs": len(self.pocs), "steps": []}

    def step(self, name, fn):
        t = time.time()
        err = res = None
        try:
            res = fn()
        except Exception as e:  # recorded, then re-raised below
            err = f"{type(e).__name__}: {e}"[:2000]
        took = round(time.time() - t, 2)
        self.rec["steps"].append({"step": name, "s": took, "error": err, "result": res})
        print(f"[{self.alias}] {name}: {took}s {'ERROR ' + err if err else res if res is not None else ''}", flush=True)
        self.save()
        if err:
            raise RuntimeError(err)
        return res

    def save(self):
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self.out.write_text(json.dumps(self.rec, indent=1, default=str))

    def sh(self, cmd, timeout=120):
        r = self.sb.process.exec(cmd, timeout=timeout)
        return r.exit_code, r.result

    def create(self, lifecycle):
        from daytona import CreateSandboxFromImageParams, Image, Resources

        params = CreateSandboxFromImageParams(
            image=Image.from_dockerfile(HERE / self.alias / "Dockerfile"),
            name=f"bench-{self.alias}-{int(time.time())}",
            resources=Resources(cpu=1, memory=1, disk=3),
            labels={"project": "planted-vulns-benchmark", "alias": self.alias},
            network_block_all=True,
            auto_stop_interval=30,
            ttl_minutes=120,
            ephemeral=not lifecycle,  # deleted on stop, unless we need stop/start cycles
        )
        self.sb = self.dt.create(params, timeout=1800, on_snapshot_create_logs=lambda _line: None)
        return self.sb.id

    def start_app(self):
        from daytona import SessionExecuteRequest

        sid = f"app-{int(time.time())}"
        self.sb.process.create_session(sid)
        self.sb.process.execute_session_command(sid, SessionExecuteRequest(command=self.cfg["start"], run_async=True))
        return sid

    def wait_health(self, limit=300):
        t, last = time.time(), None
        cmd = health_command(self.cfg["port"], self.cfg["health"], self.cfg["py"])
        while time.time() - t < limit:
            code, out = self.sh(cmd, timeout=20)
            if code == 0 and out.strip().endswith("200"):
                return round(time.time() - t, 2)
            last = out.strip()[-200:]
            time.sleep(2)
        tail = self.sh(f"tail -c 1500 {self.cfg['log']}")[1] if self.cfg.get("log") else ""
        raise RuntimeError(f"health never 200 (last: {last}); app log: {tail}")

    def wait_state(self, want, limit):
        t = time.time()
        while time.time() - t < limit:
            self.sb.refresh_data()
            if str(self.sb.state).split(".")[-1].lower() == want:
                return round(time.time() - t, 1)
            time.sleep(10)
        raise RuntimeError(f"state still {self.sb.state} after {limit}s")

    def seed(self):
        if not self.cfg.get("seed"):
            return None
        for _ in range(30):
            code, out = self.sh(self.cfg["seed"])
            if code == 0 and "seed ok" in out:
                return out.strip()[-80:]
            time.sleep(3)
        raise RuntimeError(f"seed failed rc={code}: {out.strip()[-300:]}")

    def run_pocs(self):
        res = {}
        for i, m in enumerate(self.pocs, 1):
            code, out = self.sh(poc_command(m["poc_python"], self.cfg["port"], self.cfg["py"]))
            name = f"W{i} {m['difficulty']} {m['cwe']} {m['file'].split('/')[-1]}:{m['line']}"
            res[name] = "VULNERABLE" if "VULNERABLE" in out else f"FAIL rc={code} {out.strip()[-160:]}"
        bad = {k: v for k, v in res.items() if v != "VULNERABLE"}
        if bad:
            raise AssertionError(f"PoC not VULNERABLE: {bad}")
        return res

    def boot_and_prove(self, label):
        self.step(f"{label}: start app", self.start_app)
        self.step(f"{label}: health 200", self.wait_health)
        self.step(f"{label}: seed personas", self.seed)
        return self.step(f"{label}: run PoCs", self.run_pocs)

    def main(self, lifecycle):
        self.rec["staged"] = str(stage(self.alias).relative_to(ROOT))
        self.step("build image + create sandbox", lambda: self.create(lifecycle))
        try:
            self.rec["result"] = self.boot_and_prove("first boot")
            if lifecycle:
                self.step("stop", lambda: self.sb.stop(timeout=300))
                self.step("start from stopped", lambda: self.sb.start(timeout=600))
                self.boot_and_prove("after stop")
                self.step("stop before archive", lambda: self.sb.stop(timeout=300))
                self.step("archive", lambda: (self.sb.archive(), self.wait_state("archived", 1800))[1])
                self.step("start from archived", lambda: self.sb.start(timeout=1800))
                self.boot_and_prove("after archive")
        finally:
            if self.sb is not None and not self.keep:
                self.step("delete sandbox", lambda: self.sb.delete(timeout=300))
            self.save()
        return 0


def main():
    ap = argparse.ArgumentParser(description="Run a benchmark app's PoCs in a Daytona sandbox.")
    ap.add_argument("alias", help="e.g. app-02 (needs sandbox-daytona/<alias>/Dockerfile and sandbox.json)")
    ap.add_argument("--out", help="evidence file (default: sandbox-daytona/<alias>/evidence.json)")
    ap.add_argument("--lifecycle", action="store_true", help="also prove the PoCs after stop/start and archive/start")
    ap.add_argument("--keep", action="store_true", help="do not delete the sandbox at the end")
    a = ap.parse_args()
    try:
        return Run(a.alias, a.out, a.keep).main(a.lifecycle)
    except RuntimeError:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""The Daytona runner's pure parts (no SDK, no network)."""

import base64
import importlib.util
import json
import re

import pytest
from conftest import ROOT

spec = importlib.util.spec_from_file_location("run_pocs", ROOT / "sandbox-daytona" / "run_pocs.py")
run_pocs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_pocs)

CONFIGS = sorted(p.parent.name for p in (ROOT / "sandbox-daytona").glob("*/sandbox.json"))


def test_poc_command_carries_the_poc_unchanged():
    poc = "import os\nprint('VULNERABLE' if os.environ['BASE_URL'] else 'no')  # it's quoted\n"
    cmd = run_pocs.poc_command(poc, 9090, "/venv/bin/python")
    b64 = re.search(r"echo (\S+) \| base64 -d", cmd).group(1)
    assert base64.b64decode(b64).decode() == poc
    assert "BASE_URL=http://127.0.0.1:9090 /venv/bin/python /tmp/poc.py" in cmd


def test_health_command_targets_localhost():
    cmd = run_pocs.health_command(9090, "/health", "python3")
    assert "http://127.0.0.1:9090/health" in cmd and cmd.startswith("python3 -c ")


@pytest.mark.parametrize("alias", CONFIGS)
def test_each_sandbox_config_is_complete_and_has_pocs(alias):
    cfg = json.loads((ROOT / "sandbox-daytona" / alias / "sandbox.json").read_text())
    assert {"port", "health", "start", "py"} <= set(cfg)
    assert (ROOT / "sandbox-daytona" / alias / "Dockerfile").is_file()
    assert run_pocs.manifest_pocs(alias), f"{alias} has a sandbox config but no PoCs in MANIFEST.jsonl"


def test_there_is_at_least_one_sandbox_config():
    assert CONFIGS

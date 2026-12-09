"""The stripper on a small synthetic app: renames, keeps LICENSE, drops history, and the leak gate bites."""

import json
import os
import subprocess
import sys

import pytest
from conftest import SCRIPTS

CONFIG = {
    "widgetly": {
        "product": "Widgetly",
        "product_lower": "widgetly",
        "authors": ["Jane Doe-Smith"],
        "urls": ["https://github.com/janedoe/widgetly", "github.com/janedoe/widgetly"],
        "images": ["janedoe/widgetly"],
        "license_files": ["LICENSE"],
        "upstream": "https://github.com/janedoe/widgetly",
        "license": "MIT",
        "leak_tokens": [],
        "extra_subs": [],
    }
}


def make_app(root, extra=""):
    src = root / "src"
    (src / "widgetly").mkdir(parents=True)
    (src / "LICENSE").write_text("MIT License\nCopyright (c) Jane Doe-Smith\n")
    (src / "CHANGELOG.md").write_text("# Widgetly changelog\n")
    (src / "README.md").write_text(
        "Widgetly by Jane Doe-Smith. Docker: janedoe/widgetly:1.0\n"
        "Source: https://github.com/janedoe/widgetly\n" + extra
    )
    (src / "widgetly" / "__init__.py").write_text("")
    (src / "widgetly" / "widgetly_utils.py").write_text(
        "WIDGETLY_HOME = '/etc/widgetly'\n\nclass WidgetlyApp:\n    pass\n"
    )
    return src


def run_strip(root, config):
    cfg = root / "config.json"
    cfg.write_text(json.dumps(config))
    env = {**os.environ, "PROVENANCE_CONFIG": str(cfg)}
    cmd = [
        sys.executable,
        str(SCRIPTS / "strip_provenance.py"),
        "--src",
        "src",
        "--dest",
        "out",
        "--real-name",
        "widgetly",
        "--alias",
        "app-77",
    ]
    return subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True)


@pytest.fixture()
def stripped(tmp_path):
    make_app(tmp_path)
    res = run_strip(tmp_path, CONFIG)
    assert res.returncode == 0, res.stdout + res.stderr
    return tmp_path / "out"


def test_paths_are_renamed(stripped):
    assert (stripped / "app177" / "app177_utils.py").is_file()
    assert not any("widgetly" in str(p).lower() for p in stripped.rglob("*"))


def test_content_is_aliased_and_still_compiles(stripped):
    code = (stripped / "app177" / "app177_utils.py").read_text()
    assert (
        "class App177App" in code and "/etc/app177" in code and "App177_HOME" in code
    )  # no product_upper configured: upper case gets the display brand
    compile(code, "x.py", "exec")
    readme = (stripped / "README.md").read_text()
    assert "app-77 Maintainers" in readme
    assert "github.com/example/app-77" in readme and "example/app-77:1.0" in readme


def test_licence_is_kept_verbatim(stripped):
    assert (stripped / "LICENSE").read_text() == "MIT License\nCopyright (c) Jane Doe-Smith\n"


def test_history_files_are_dropped(stripped):
    assert not (stripped / "CHANGELOG.md").exists()


def test_alias_map_is_written_next_to_the_run(stripped):
    aliases = json.loads((stripped.parent / "ALIASES.json").read_text())
    assert aliases["app-77"]["real_name"] == "widgetly"
    assert aliases["app-77"]["brand"] == {"old": "Widgetly", "new": "App177"}


def test_leak_gate_fails_on_a_surviving_token(tmp_path):
    make_app(tmp_path, extra="Ask jdsmith on the forum.\n")
    config = json.loads(json.dumps(CONFIG))
    config["widgetly"]["leak_tokens"] = ["jdsmith"]  # a handle the substitutions do not cover
    res = run_strip(tmp_path, config)
    assert res.returncode == 1
    assert "LEAK GATE FAILED" in res.stdout and "README.md:3: [jdsmith]" in res.stdout


def test_leak_gate_catches_a_typo_of_the_author_surname(tmp_path):
    make_app(tmp_path, extra="Thanks to Jne Doe-Smith.\n")  # typo'd first name: exact author sub misses it
    res = run_strip(tmp_path, CONFIG)
    assert res.returncode == 1 and "[doe-smith]" in res.stdout

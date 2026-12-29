"""Tests for the TIMER_UNSET alert of scripts/harness-usage-check.sh (only the ontology builder host is warned).

Run: uv run --no-project --with pytest python -m pytest scripts/tests/test_usage_check_timer.py -q -p no:cacheprovider
Each case builds a throwaway HOME holding copies of the script and harness_registry.py. systemctl is a fake on PATH,
so no real unit is queried. A python3 wrapper on PATH records its arguments to show when the registry is read.
"""

import os
import shlex
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]


def run_check(tmp_path, registry, timer_enabled=False):
    home = tmp_path / "home"
    claude = home / ".claude"
    (claude / "scripts").mkdir(parents=True)
    for name in ("harness-usage-check.sh", "harness_registry.py"):
        shutil.copy(SCRIPTS / name, claude / "scripts" / name)
    if registry is not None:
        (claude / "config/hosts").mkdir(parents=True)
        (claude / "config/hosts" / f"{socket.gethostname()}.json").write_text(
            registry, encoding="utf-8"
        )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "python3-calls.log"
    fakes = {
        "systemctl": f"exit {0 if timer_enabled else 1}\n",
        "python3": f'printf "%s\\n" "$*" >> {shlex.quote(str(calls))}\n'
        f'exec {shlex.quote(sys.executable)} "$@"\n',
    }
    for name, body in fakes.items():
        (bindir / name).write_text("#!/bin/sh\n" + body, encoding="utf-8")
        (bindir / name).chmod(0o755)
    proj = tmp_path / "proj"
    proj.mkdir()
    r = subprocess.run(
        ["bash", str(claude / "scripts/harness-usage-check.sh")],
        capture_output=True,
        text=True,
        env={**os.environ, "HOME": str(home), "PATH": f"{bindir}:{os.environ['PATH']}"},
        cwd=str(proj),
        timeout=120,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    log = calls.read_text(encoding="utf-8") if calls.exists() else ""
    return r.stdout, log


def timer_lines(out):
    return [ln for ln in out.splitlines() if "TIMER_UNSET" in ln]


def test_builder_host_is_warned(tmp_path):
    out, log = run_check(tmp_path, '{"graphify": {"builder": true}}')
    assert len(timer_lines(out)) == 1
    assert "host graphify.builder" in log


@pytest.mark.parametrize(
    "registry",
    [
        '{"graphify": {"builder": false}}',
        '{"graphify": {}}',
        None,
        '{"graphify": {"builder": true',
    ],
    ids=["false", "no-key", "no-file", "broken-json"],
)
def test_other_hosts_are_silent(tmp_path, registry):
    out, _ = run_check(tmp_path, registry)
    assert timer_lines(out) == []


def test_enabled_timer_keeps_its_branch_and_skips_the_lookup(tmp_path):
    out, log = run_check(
        tmp_path, '{"graphify": {"builder": true}}', timer_enabled=True
    )
    assert timer_lines(out) == []
    assert "TIMER_SILENT(로그 부재)" in out
    assert "graphify.builder" not in log

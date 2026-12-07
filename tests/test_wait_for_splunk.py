# -*- coding: utf-8 -*-
"""Tests for the fail-fast Splunk wait script, run against a fake ``docker``."""

import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "wait-for-splunk.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "playwright.yml"
MAKEFILE = ROOT / "Makefile"

# The fake answers `docker inspect` from the files FAKE_RUNNING / FAKE_HEALTH
# (consumed line by line, the last line repeats) and `docker logs` with a marker.
FAKE_DOCKER = r"""#!/usr/bin/env bash
state="${FAKE_STATE_DIR}"
next() {
  f="$state/$1"; n="$state/$1.n"
  [ -f "$f" ] || { echo "missing"; return 1; }
  i=$(cat "$n" 2>/dev/null || echo 1)
  line=$(sed -n "${i}p" "$f")
  if [ -z "$line" ]; then line=$(tail -n 1 "$f"); else echo $((i + 1)) > "$n"; fi
  echo "$line"
}
case "$1" in
  inspect)
    case "$3" in
      *State.Running*) next running ;;
      *) next health ;;
    esac ;;
  logs) echo "FAKE-LOG-LINE for $3 $4" ;;
esac
"""


@pytest.fixture
def fake(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    state = tmp_path / "state"
    state.mkdir()

    def run(running="true", health="healthy", timeout="0", args=()):
        if running is not None:
            (state / "running").write_text(running + "\n")
        if health is not None:
            (state / "health").write_text(health + "\n")
        env = {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "FAKE_STATE_DIR": str(state),
            "TIMEOUT_SECONDS": timeout,
            "INTERVAL_SECONDS": "1",
        }
        return subprocess.run(
            [str(SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    return run


# happy path


def test_healthy_container_succeeds(fake):
    result = fake()
    assert result.returncode == 0
    assert "is healthy" in result.stdout


def test_becomes_healthy_after_starting(fake):
    result = fake(health="starting\nstarting\nhealthy", timeout="30")
    assert result.returncode == 0
    assert "waiting until splunk is healthy" in result.stdout


# sad path


def test_exited_container_fails_fast_with_logs(fake):
    result = fake(running="false", health="starting", timeout="600")
    assert result.returncode == 1
    assert "::error title=Splunk did not become healthy::" in result.stdout
    assert "not running" in result.stdout
    assert "FAKE-LOG-LINE" in result.stdout


def test_container_that_exits_while_waiting_fails(fake):
    result = fake(running="true\nfalse", health="starting", timeout="30")
    assert result.returncode == 1
    assert "not running" in result.stdout


def test_missing_container_fails(fake):
    result = fake(running=None, health=None)
    assert result.returncode == 1
    assert "missing" in result.stdout


def test_timeout_fails_with_logs(fake):
    result = fake(health="starting", timeout="2")
    assert result.returncode == 1
    assert "still 'starting' after 2s" in result.stdout
    assert "FAKE-LOG-LINE" in result.stdout


# edge cases


def test_zero_timeout_still_accepts_already_healthy(fake):
    assert fake(timeout="0").returncode == 0


def test_container_without_healthcheck_times_out(fake):
    result = fake(health="none", timeout="1")
    assert result.returncode == 1
    assert "'none'" in result.stdout


def test_custom_container_name_is_used(fake):
    result = fake(args=["other"])
    assert result.returncode == 0
    assert "Container 'other'" in result.stdout


def test_default_container_name_is_splunk(fake):
    assert "Container 'splunk'" in fake().stdout


# seam / conformance


def test_script_is_executable():
    assert os.access(SCRIPT, os.X_OK)


def test_workflow_runs_script_before_make_wait():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    steps = workflow["jobs"]["test"]["steps"]
    runs = [s.get("run", "") for s in steps]
    idx = next(i for i, r in enumerate(runs) if "scripts/wait-for-splunk.sh" in r)
    assert "make dev-wait-for-splunk" in runs[idx]
    assert runs[idx].index("wait-for-splunk.sh") < runs[idx].index(
        "make dev-wait-for-splunk"
    )


def test_workflow_container_name_matches_makefile():
    # the script defaults to the container name that the docker run targets create
    assert MAKEFILE.read_text().startswith("CONTAINER_NAME=splunk\n")


def test_makefile_accepts_splunk_general_terms():
    text = MAKEFILE.read_text()
    assert "SPLUNK_GENERAL_TERMS=--accept-sgt-current-at-splunk-com" in text
    assert text.count("-e SPLUNK_GENERAL_TERMS=$(SPLUNK_GENERAL_TERMS)") == 2

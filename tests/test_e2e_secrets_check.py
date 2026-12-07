# -*- coding: utf-8 -*-
"""Tests for the early secrets check of the e2e workflow."""

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check-e2e-secrets.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "playwright.yml"

NAMES = [
    "SPLUNK_USER",
    "SPLUNK_PASSWORD",
    "DATASET_URL",
    "DATASET_LOG_ACCESS_READ",
    "DATASET_LOG_ACCESS_WRITE",
]


def run_check(env):
    # an empty base environment: nothing leaks in from the developer's shell
    base = {"PATH": os.environ["PATH"]}
    return subprocess.run(
        [str(SCRIPT)],
        env={**base, **env},
        capture_output=True,
        text=True,
        check=False,
    )


def all_set(**overrides):
    env = {name: f"value-of-{name}" for name in NAMES}
    env.update(overrides)
    return env


def workflow_steps():
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["test"]["steps"]


# happy path


def test_passes_when_all_secrets_are_set():
    result = run_check(all_set())
    assert result.returncode == 0
    assert "available" in result.stdout


# sad path


def test_fails_when_no_secret_is_set():
    result = run_check({})
    assert result.returncode == 1
    for name in NAMES:
        assert name in result.stdout


@pytest.mark.parametrize("name", NAMES)
def test_fails_and_names_the_single_missing_secret(name):
    env = all_set()
    del env[name]
    result = run_check(env)
    assert result.returncode == 1
    assert name in result.stdout
    for other in set(NAMES) - {name}:
        assert other not in result.stdout


@pytest.mark.parametrize("name", NAMES)
def test_empty_value_counts_as_missing(name):
    # GitHub passes an unavailable secret as an empty string, not as unset
    result = run_check(all_set(**{name: ""}))
    assert result.returncode == 1
    assert name in result.stdout


# edge cases


def test_values_with_spaces_and_special_characters_are_accepted():
    result = run_check(all_set(SPLUNK_PASSWORD='p a$$ "w\'ord" *'))
    assert result.returncode == 0


def test_secret_values_are_never_printed():
    secret = "super-secret-value-123"
    ok = run_check(all_set(SPLUNK_PASSWORD=secret))
    bad = run_check(all_set(SPLUNK_PASSWORD=secret, DATASET_URL=""))
    assert secret not in ok.stdout + ok.stderr
    assert secret not in bad.stdout + bad.stderr


def test_error_explains_where_dependabot_secrets_live():
    result = run_check({})
    assert "Dependabot" in result.stdout


# seam: workflow <-> script


def test_check_is_the_first_step_after_checkout():
    steps = workflow_steps()
    assert steps[0]["uses"].startswith("actions/checkout")
    assert "check-e2e-secrets.sh" in steps[1]["run"]


def test_check_runs_before_the_slow_steps():
    runs = [s.get("run", "") + s.get("uses", "") for s in workflow_steps()]
    check = next(i for i, r in enumerate(runs) if "check-e2e-secrets" in r)
    for marker in ("pack.sh", "docker-splunk-run", "e2e-install"):
        slow = next(i for i, r in enumerate(runs) if marker in r)
        assert check < slow, f"{marker} runs before the secrets check"


def test_workflow_maps_every_checked_secret_to_the_environment():
    env = workflow_steps()[1]["env"]
    for name in NAMES:
        assert env[name] == "${{ secrets.%s }}" % name


# conformance


def test_script_is_executable_with_a_shebang():
    assert os.access(SCRIPT, os.X_OK)
    assert SCRIPT.read_text().startswith("#!/usr/bin/env bash")


def test_checked_names_match_the_secrets_used_to_build_env_file():
    text = WORKFLOW.read_text()
    used = set(re.findall(r"\$\{\{ secrets\.(\w+) \}\}", text))
    assert used == set(NAMES)
    script = SCRIPT.read_text()
    for name in NAMES:
        assert name in script

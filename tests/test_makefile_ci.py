# -*- coding: utf-8 -*-
"""Tests for the `make ci*` targets that run the CI checks locally."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"

pytestmark = pytest.mark.skipif(
    shutil.which("make") is None, reason="make not installed"
)


def make(*args, cwd=ROOT, makefile=ROOT / "Makefile"):
    return subprocess.run(
        ["make", "-f", str(makefile), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def dry_run(target):
    result = make("-n", target)
    assert result.returncode == 0, result.stderr
    return result.stdout


# happy path


def test_ci_runs_lint_unittest_and_validate():
    out = dry_run("ci")
    assert "pre-commit run -a" in out
    assert "pytest" in out
    assert "scripts/pack.sh" in out


def test_ci_all_includes_e2e():
    out = dry_run("ci-all")
    assert "pre-commit run -a" in out
    assert "npm run playwright" in out


def test_ci_install_installs_every_requirements_file():
    out = dry_run("ci-install")
    for requirements in (
        "requirements-pack.txt",
        "TA_dataset/lib/requirements.txt",
        "requirements-dev.txt",
    ):
        assert requirements in out


# sad path


def test_ci_e2e_fails_clearly_without_env_file(tmp_path):
    # run from an empty directory: no .env, and nothing else may be started
    result = make("ci-e2e", cwd=tmp_path)
    assert result.returncode != 0
    assert "Missing .env" in result.stdout + result.stderr
    assert not list(tmp_path.iterdir())


def test_unknown_ci_target_is_rejected():
    assert make("-n", "ci-does-not-exist").returncode != 0


# edge cases


def test_ci_validate_does_not_write_to_tracked_release_folder():
    out = dry_run("ci-validate")
    assert "--release output/release" in out
    assert "--release release" not in out


def test_ci_e2e_cleans_up_container_after_tests():
    out = dry_run("ci-e2e")
    # the container is removed again after the tests, and the tests' exit status is kept
    tests_at = (
        out.index("make e2e-test") if "make e2e-test" in out else out.rindex("e2e-test")
    )
    assert "docker-splunk-kill" in out[tests_at:]
    assert "exit $status" in out[tests_at:] or "exit $$status" in out[tests_at:]


def test_ci_e2e_uses_e2e_testing_version_suffix():
    assert "-E2ETesting" in dry_run("ci-e2e")


# seam: Makefile <-> workflows


def workflow_make_targets():
    targets = set()
    for workflow in WORKFLOWS.glob("*.y*ml"):
        for match in re.finditer(
            r"^\s*(?:run:\s*)?make\s+([a-z0-9-]+)", workflow.read_text(), re.M
        ):
            targets.add((workflow.name, match.group(1)))
    return sorted(targets)


@pytest.mark.parametrize("workflow,target", workflow_make_targets())
def test_every_make_target_used_by_a_workflow_exists(workflow, target):
    result = make("-n", target)
    assert (
        "No rule to make target" not in result.stderr
    ), f"{workflow} uses missing target {target}"


# conformance: local targets mirror the workflows they stand for


@pytest.mark.parametrize(
    "workflow,command",
    [
        ("check-code-quality.yaml", "pre-commit run -a"),
        ("unittests.yml", "make test"),
        ("validate.yaml", "scripts/pack.sh"),
    ],
)
def test_ci_targets_cover_what_workflows_run(workflow, command):
    assert command in (WORKFLOWS / workflow).read_text()


def test_every_ci_target_is_documented():
    contributing = (ROOT / "CONTRIBUTING.md").read_text()
    makefile = (ROOT / "Makefile").read_text()
    ci_targets = re.findall(r"^(ci(?:-[a-z0-9]+)?):", makefile, re.M)
    assert ci_targets, "no ci targets found"
    for target in ci_targets:
        assert (
            f"`make {target}`" in contributing
        ), f"{target} is not documented in CONTRIBUTING.md"

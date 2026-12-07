# -*- coding: utf-8 -*-
"""Tests for the workflow that stores a package build of every commit on main."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "build-main.yaml"
MAKEFILE = ROOT / "Makefile"


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def steps(workflow):
    return workflow["jobs"]["build"]["steps"]


def triggers(workflow):
    # PyYAML parses the bare key `on` as boolean True
    return workflow.get("on", workflow.get(True))


# happy path


def test_runs_on_push_to_main(workflow):
    assert triggers(workflow)["push"]["branches"] == ["main"]


def test_uploads_package_artifact(steps):
    upload = next(s for s in steps if "upload-artifact" in s.get("uses", ""))
    assert upload["with"]["path"] == "output/release/TA_dataset-*.tar.gz"
    assert "${{ github.sha }}" in upload["with"]["name"]


# sad path


def test_missing_package_fails_the_job(steps):
    upload = next(s for s in steps if "upload-artifact" in s.get("uses", ""))
    assert upload["with"]["if-no-files-found"] == "error"


def test_upload_is_not_forced_after_failure(steps):
    # a failed build must not publish a stale or partial package
    upload = next(s for s in steps if "upload-artifact" in s.get("uses", ""))
    assert "if" not in upload


# edge cases


def test_can_be_started_manually(workflow):
    assert "workflow_dispatch" in triggers(workflow)


def test_runs_do_not_cancel_each_other(workflow):
    assert workflow["concurrency"]["cancel-in-progress"] is False


# seam


def test_builds_with_the_ci_validate_target(steps):
    assert any(s.get("run", "").strip().endswith("make ci-validate") for s in steps)


def test_ci_validate_writes_where_the_upload_reads():
    makefile = MAKEFILE.read_text()
    block = makefile.split("ci-validate:", 1)[1].split("\n\n", 1)[0]
    assert "--release output/release" in block


# conformance


def test_pinned_runner_and_python(workflow, steps):
    assert workflow["jobs"]["build"]["runs-on"] == "ubuntu-26.04"
    setup = next(s for s in steps if "setup-python" in s.get("uses", ""))
    assert setup["with"]["python-version"] == "3.13"


def test_read_only_permissions(workflow):
    assert workflow["permissions"] == {"contents": "read"}


def test_does_not_modify_release_folder(steps):
    text = "\n".join(s.get("run", "") for s in steps)
    assert "--release release" not in text

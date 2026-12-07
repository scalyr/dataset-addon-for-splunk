# -*- coding: utf-8 -*-
"""Tests for .github/dependabot.yml and the Dockerfile it tracks."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / ".github" / "dependabot.yml"
DOCKERFILE = ROOT / "docker" / "splunk" / "Dockerfile"

ECOSYSTEMS = {"pip", "npm", "github-actions", "docker", "pre-commit"}
INTERVALS = {"daily", "weekly", "monthly"}


@pytest.fixture(scope="module")
def config():
    return yaml.safe_load(CONFIG.read_text())


def entries(config, ecosystem):
    return [u for u in config["updates"] if u["package-ecosystem"] == ecosystem]


def directories(config, ecosystem):
    return {u["directory"].rstrip("/") or "/" for u in entries(config, ecosystem)}


# happy path


def test_config_is_version_2(config):
    assert config["version"] == 2


def test_every_ecosystem_we_use_is_configured(config):
    assert {u["package-ecosystem"] for u in config["updates"]} == ECOSYSTEMS


def test_pip_covers_both_requirements_locations(config):
    assert directories(config, "pip") == {"/", "/TA_dataset/lib"}


# sad path


def test_all_entries_have_required_keys(config):
    for update in config["updates"]:
        assert update["directory"].startswith("/"), update
        assert update["schedule"]["interval"] in INTERVALS, update


def test_ecosystem_names_are_valid(config):
    unknown = {u["package-ecosystem"] for u in config["updates"]} - ECOSYSTEMS
    assert not unknown


def test_no_duplicate_ecosystem_and_directory_pairs(config):
    pairs = [(u["package-ecosystem"], u["directory"]) for u in config["updates"]]
    assert len(pairs) == len(set(pairs))


# edge cases


def test_httpx_is_held_below_0_28(config):
    pip = entries(config, "pip")
    lib = next(u for u in pip if u["directory"].startswith("/TA_dataset"))
    ignored = {i["dependency-name"]: i for i in lib["ignore"]}
    assert ">=0.28" in ignored["httpx"]["versions"]


def test_cooldown_days_are_within_allowed_range(config):
    for update in config["updates"]:
        days = update.get("cooldown", {}).get("default-days")
        if days is not None:
            assert 1 <= days <= 90


def test_playwright_packages_are_grouped_together(config):
    npm = entries(config, "npm")[0]
    patterns = npm["groups"]["playwright"]["patterns"]
    assert "@playwright/*" in patterns and "playwright*" in patterns


# seam: config <-> files it points at


def test_every_configured_directory_exists_with_a_manifest(config):
    manifests = {
        "pip": ["requirements*.txt"],
        "npm": ["package.json"],
        "docker": ["Dockerfile"],
        "pre-commit": [".pre-commit-config.yaml"],
        "github-actions": [".github/workflows/*.y*ml"],
    }
    for update in config["updates"]:
        ecosystem = update["package-ecosystem"]
        base = ROOT / update["directory"].strip("/")
        found = [p for glob in manifests[ecosystem] for p in base.glob(glob)]
        message = f"no manifest for {ecosystem} in {update['directory']}"
        assert found, message


def test_dockerfile_pins_a_splunk_version():
    from_lines = re.findall(r"^FROM\s+(\S+)", DOCKERFILE.read_text(), re.M)
    assert len(from_lines) == 1
    assert re.fullmatch(r"splunk/splunk:\d+(\.\d+)*", from_lines[0])


def test_makefile_uses_the_dockerfile_image_not_a_hardcoded_tag():
    makefile = (ROOT / "Makefile").read_text()
    assert "splunk/splunk:" not in makefile
    assert "docker/splunk" in makefile


# conformance: every dependency manifest in the repo is covered


def test_every_requirements_file_is_covered(config):
    covered = directories(config, "pip")
    for path in ROOT.rglob("requirements*.txt"):
        if {"node_modules", "output"} & set(path.parts):
            continue
        relative = path.parent.relative_to(ROOT).as_posix()
        directory = "/" if relative == "." else "/" + relative
        message = f"{path.relative_to(ROOT)} is not covered by dependabot"
        assert directory in covered, message

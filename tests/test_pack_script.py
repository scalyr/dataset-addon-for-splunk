# -*- coding: utf-8 -*-
"""Tests for scripts/pack.sh argument handling and step chaining."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "scripts" / "pack.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("getopt") is None,
    reason="bash/getopt not installed",
)


def run_pack(*args, cwd=ROOT):
    return subprocess.run(
        ["bash", str(PACK), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def test_help_prints_usage_and_exits_2():
    result = run_pack("--help")
    assert result.returncode == 2
    assert "Usage: pack.sh" in result.stdout


def test_missing_input_dir_fails_loudly(tmp_path):
    result = run_pack("--input", "nope", "--version", "1.0.0", cwd=tmp_path)
    assert result.returncode == 1
    assert "does not exist" in result.stdout


def test_missing_version_fails_loudly(tmp_path):
    (tmp_path / "in").mkdir()
    result = run_pack("--input", "in", cwd=tmp_path)
    assert result.returncode == 1
    assert "Version has to be specified" in result.stdout


def test_short_options_are_accepted(tmp_path):
    result = run_pack(
        "-i", "nope", "-v", "1.2.3", "-o", "out", "-r", "rel", cwd=tmp_path
    )
    assert "Input: nope" in result.stdout
    assert "Version: 1.2.3" in result.stdout
    assert "Output: out" in result.stdout
    assert "Release: rel" in result.stdout


def test_lib_file_copies_are_chained_to_the_build():
    # Seam: a failed ucc-gen build must stop the script before the copy steps.
    lines = PACK.read_text().splitlines()
    first_cp = next(i for i, ln in enumerate(lines) if ln.startswith("cp -f"))
    assert lines[first_cp - 1].rstrip().endswith("&& \\")


def test_pack_script_is_executable_and_has_shebang():
    assert PACK.read_text().startswith("#!/usr/bin/env bash")
    assert PACK.stat().st_mode & 0o111

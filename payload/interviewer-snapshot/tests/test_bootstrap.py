import subprocess
import sys
from pathlib import Path

import pytest

from lint import bootstrap


def test_checker_python_creates_venv_with_system_packages(monkeypatch, tmp_path):
    venv = tmp_path / "checker-venv"
    monkeypatch.setenv("ACCOUNT_CRACKER_VENV", str(venv))
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(bootstrap.subprocess, "run", run)

    assert bootstrap.checker_python() == venv / "bin" / "python"
    assert calls[0][0] == [
        sys.executable,
        "-m",
        "venv",
        "--system-site-packages",
        str(venv),
    ]
    assert calls[0][1]["check"] is True
    assert calls[1][0] == [str(venv / "bin" / "python"), "-c", "import yaml"]


def test_checker_python_fails_closed_when_yaml_is_unavailable(monkeypatch, tmp_path):
    venv = tmp_path / "checker-venv"
    (venv / "bin").mkdir(parents=True)
    python = venv / "bin" / "python"
    python.touch()
    monkeypatch.setenv("ACCOUNT_CRACKER_VENV", str(venv))
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(bootstrap.subprocess, "run", run)

    with pytest.raises(SystemExit, match="needs PyYAML"):
        bootstrap.checker_python()

    assert calls == [[str(python), "-c", "import yaml"]]


def test_main_runs_checker_from_source_root(monkeypatch):
    python = Path("/session/account-cracker-venv/bin/python")
    args = ["examples/dry-run/workspace/record.yml", "--rules", "rules.yml"]
    calls = []
    monkeypatch.setattr(bootstrap, "checker_python", lambda: python)

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(bootstrap.subprocess, "run", run)

    assert bootstrap.main(args) == 0
    assert calls == [
        (
            [str(python), "-m", "lint.check", *args],
            {"cwd": bootstrap.ROOT, "check": False},
        )
    ]

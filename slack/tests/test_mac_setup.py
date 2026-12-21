"""tools/mac_setup.sh: only Python 3.14 from python.org, and the right row in Full Disk Access.

Runs the real script against a made-up kit folder and a stand-in Python, so nothing is
downloaded, installed or opened.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "mac_setup.sh"

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Mac only")


def fake_python(path: Path, version: str) -> Path:
    """Answers --version, the version question, -m venv (links itself in) and -m pip."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "#!/bin/bash\n"
        f'case "$1" in\n  --version) echo "Python {version}.4" ;;\n  -c) echo "{version}" ;;\n'
        '  -m) if [ "$2" = venv ]; then mkdir -p "$3/bin" && ln -s "$0" "$3/bin/python"; fi ;;\nesac\n'
    )
    path.chmod(0o755)
    return path


@pytest.fixture
def kit(tmp_path):
    root = tmp_path / "kit"
    (root / "tools").mkdir(parents=True)
    shutil.copy(TOOL, root / "tools" / "mac_setup.sh")
    (root / "texts").mkdir()
    return root


def run(kit: Path, python: Path, *args: str):
    env = dict(os.environ, WVH_PYTHON=str(python), WVH_OPEN="echo OPENED", WVH_COPY=f"tee {kit}/copied")
    return subprocess.run(["bash", str(kit / "tools" / "mac_setup.sh"), *args], env=env, capture_output=True, text=True)


def test_missing_python_stops_with_the_steps(kit, tmp_path):
    out = run(kit, tmp_path / "nowhere" / "python3.14", "install", "texts")
    assert out.returncode == 1
    assert "STOP: this Mac needs Python 3.14 from python.org." in out.stdout
    assert "python.org/downloads/macos" in out.stdout and "Install Certificates.command" in out.stdout
    assert not (kit / "texts" / ".venv").exists()


def test_another_version_is_refused(kit, tmp_path):
    out = run(kit, fake_python(tmp_path / "py" / "python3.14", "3.11"), "check")
    assert out.returncode == 1 and "STOP" in out.stdout


def test_installs_on_the_right_python(kit, tmp_path):
    python = fake_python(tmp_path / "py" / "python3.14", "3.14")
    out = run(kit, python, "install", "texts")
    assert out.returncode == 0, out.stdout + out.stderr
    assert (kit / "texts" / ".venv" / "bin" / "python").resolve() == python.resolve()
    again = run(kit, python, "install", "texts")
    assert again.returncode == 0 and "different Python" not in again.stdout


def test_an_environment_on_another_python_is_moved_aside_not_deleted(kit, tmp_path):
    wrong = fake_python(tmp_path / "brew" / "python3.14", "3.14")
    right = fake_python(tmp_path / "py" / "python3.14", "3.14")
    assert run(kit, wrong, "install", "texts").returncode == 0
    out = run(kit, right, "install", "texts")
    assert out.returncode == 0 and "different Python" in out.stdout
    assert (kit / "texts" / ".venv" / "bin" / "python").resolve() == right.resolve()
    assert len(list((kit / "texts").glob(".venv-old-*"))) == 1


def test_access_copies_the_exact_file_and_opens_the_pane(kit, tmp_path):
    python = fake_python(tmp_path / "py" / "python3.14", "3.14")
    out = run(kit, python, "access")
    assert out.returncode == 0
    assert (kit / "copied").read_text() == str(python.resolve())
    assert "Privacy_AllFiles" in out.stdout and "Turn on Claude" in out.stdout


def test_an_unknown_connector_is_refused(kit, tmp_path):
    assert run(kit, fake_python(tmp_path / "py" / "python3.14", "3.14"), "install", "../elsewhere").returncode == 2


@pytest.mark.parametrize("name", ["slack", "mail", "texts", "whatsapp"])
def test_every_guide_and_package_asks_for_3_14_only(name):
    setup = (ROOT / name / "SETUP.md").read_text()
    assert f"tools/mac_setup.sh install {name}" in setup
    assert "-m venv" not in setup and "3.11" not in setup
    assert 'requires-python = ">=3.14,<3.15"' in (ROOT / name / "pyproject.toml").read_text()

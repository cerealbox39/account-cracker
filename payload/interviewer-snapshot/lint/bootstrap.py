"""Create a session-local checker environment and run the offline email lint."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def checker_python():
    configured_venv = os.environ.get("ACCOUNT_CRACKER_VENV")
    venv = Path(configured_venv).expanduser() if configured_venv else Path.home() / "account-cracker-venv"
    python = venv / "bin" / "python"
    if not python.is_file():
        subprocess.run(
            [sys.executable, "-m", "venv", "--system-site-packages", str(venv)],
            check=True,
        )
    dependency_check = subprocess.run(
        [str(python), "-c", "import yaml"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if dependency_check.returncode:
        raise SystemExit(
            "The email checker needs PyYAML from the session's system Python; "
            "the offline bootstrap does not install packages."
        )
    return python


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    python = checker_python()
    return subprocess.run(
        [str(python), "-m", "lint.check", *args],
        cwd=ROOT,
        check=False,
    ).returncode


if __name__ == "__main__":
    sys.exit(main())

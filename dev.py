"""Common checkout commands for contributors. Run python dev.py --help."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def doctor():
    if sys.version_info < (3, 10):
        raise SystemExit("Install Python 3.10 or later and run doctor with that interpreter.")
    try:
        import sqlite3
    except ImportError:
        raise SystemExit("Install a Python distribution with sqlite3 and rerun doctor.") from None
    from ontograph.studio import ASSETS

    missing = [route for route, (path, _) in ASSETS.items() if not path.is_file()]
    if missing:
        raise SystemExit("Missing Studio resources: " + ", ".join(missing))
    with sqlite3.connect(":memory:") as db:
        db.execute("SELECT 1").fetchone()
    print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, {len(ASSETS)} Studio routes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("doctor", "setup", "test", "lint", "demo", "studio"))
    parser.add_argument("args", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    doctor()
    if options.task == "doctor":
        return
    if options.task in ("setup", "lint"):
        uv = shutil.which("uv")
        if not uv:
            raise SystemExit("Install uv 0.13.7 to run development commands.")
        sync = [uv, "sync", "--locked", "--only-group", "quality", "--python", "3.13"]
        subprocess.run(sync, cwd=ROOT, check=True)
        if options.task == "lint":
            bindir = ROOT / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")
            subprocess.run([bindir / "ruff", "check", "ontograph", "tools", "tests", "examples", "deploy", "dev.py"], cwd=ROOT, check=True)
            subprocess.run([bindir / "mypy"], cwd=ROOT, check=True)
        return
    args = ["unittest", "discover", "-s", "tests", "-v"] if options.task == "test" else ["ontograph", options.task]
    raise SystemExit(subprocess.call([sys.executable, "-m", *args, *options.args], cwd=ROOT))


if __name__ == "__main__":
    main()

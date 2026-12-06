# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Verify notices in first-party source files that support comments."""

from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
COPYRIGHT = "SPDX-FileCopyrightText: 2026 OnToGraPh contributors"
LICENSE = "SPDX-License-Identifier: MIT"
SOURCE_TYPES = {
    ".cjs", ".css", ".dot", ".html", ".js", ".mjs", ".php", ".properties",
    ".py", ".rego", ".sh", ".toml", ".ts", ".yaml", ".yml",
}
VENDOR = ("ontograph/web/process/vendor/", "site/research-room/vendor/")


def first_party_sources():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, text=True)
    for name in tracked.rstrip("\0").split("\0"):
        path = Path(name)
        has_comments = path.suffix in SOURCE_TYPES or path.name in {".htaccess", ".sonarcloud.properties"}
        if has_comments and not name.startswith(VENDOR):
            yield path


def check():
    missing = []
    for path in first_party_sources():
        head = (ROOT / path).read_text(encoding="utf-8")[:512]
        if COPYRIGHT not in head or LICENSE not in head:
            missing.append(path.as_posix())
    if missing:
        raise SystemExit("Source notices missing:\n" + "\n".join(missing))


if __name__ == "__main__":
    check()

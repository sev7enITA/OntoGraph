#!/usr/bin/env bash
set -euo pipefail
tool_dir="$HOME/.local/share/ontograph-tools"
python3 -m venv "$tool_dir"
"$tool_dir/bin/python" -m pip install --disable-pip-version-check uv==0.13.7
export PATH="$tool_dir/bin:$PATH"
python3 dev.py setup
python3 dev.py doctor

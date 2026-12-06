# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Generate the supported Python API from its declaration without importing optional tools."""

import argparse
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render():
    module = ast.parse((ROOT / "ontograph/sql_context.py").read_text(encoding="utf-8"))
    nodes = {node.name: node for node in module.body if isinstance(node, (ast.ClassDef, ast.FunctionDef))}
    api = nodes["project_sql_context"]
    lines = ["# Public Python API", "", "Generated from the supported SQL projection. "
             "See the [integration guide](AGENT-INTEGRATION.md) for executable examples.", "",
             "`from ontograph.sql_context import project_sql_context`", "", "```python",
             f"def {api.name}({ast.unparse(api.args)}) -> {ast.unparse(api.returns)}", "```", "",
             ast.get_docstring(api), ""]
    for name in ("SqlContext", "GlossaryTerm"):
        lines.extend([f"## {name}", "", "| Key | Type |", "|---|---|"])
        for field in nodes[name].body:
            if isinstance(field, ast.AnnAssign):
                lines.append(f"| `{ast.unparse(field.target)}` | `{ast.unparse(field.annotation)}` |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = ROOT / "docs/API.md"
    content = render()
    if args.check:
        if not output.is_file() or output.read_bytes() != content.encode():
            raise SystemExit("Regenerate docs/API.md with python tools/build_api_reference.py")
    else:
        output.write_bytes(content.encode())

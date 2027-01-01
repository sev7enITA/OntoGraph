# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Generate the supported Python API from its declaration without importing optional tools."""

import argparse
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def declarations(module):
    tree = ast.parse((ROOT / "ontograph" / f"{module}.py").read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef))}


def signature(node, name):
    args = ast.unparse(node.args)
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"{name}({args}){returns}"


def typed_api(module, heading, public):
    nodes = declarations(module)
    lines = [f"## {heading}", "", f"`ontograph.{module}`", ""]
    for name in public:
        class_name, dot, member = name.partition(".")
        node = nodes[class_name]
        if dot:
            node = next(
                child for child in node.body if isinstance(child, ast.FunctionDef) and child.name == member
            )
        if isinstance(node, ast.ClassDef):
            fields = (
                child
                for child in node.body
                if isinstance(child, ast.AnnAssign)
                and isinstance(child.target, ast.Name)
                and not child.target.id.startswith("_")
                and not (
                    isinstance(child.value, ast.Call)
                    and isinstance(child.value.func, ast.Name)
                    and child.value.func.id == "field"
                    and any(
                        option.arg == "init"
                        and isinstance(option.value, ast.Constant)
                        and option.value.value is False
                        for option in child.value.keywords
                    )
                )
            )
            params = [
                f"{ast.unparse(field.target)}: {ast.unparse(field.annotation)}"
                + (f" = {ast.unparse(field.value)}" if field.value else "")
                for field in fields
            ]
            call = f"{name}({', '.join(params)})"
        else:
            call = signature(node, name)
        lines.extend([f"### `{name}`", "", "```python", call, "```", "", ast.get_docstring(node) or "", ""])
    return lines


def render():
    nodes = declarations("sql_context")
    api = nodes["project_sql_context"]
    lines = [
        "# Public Python API",
        "",
        "Generated from the Python declarations. The"
        " [Zion API examples](releases/1.0.0/SDK.md) explain inputs, results and failure states.",
        "",
        "## Scoped SQL context projection",
        "",
        "`from ontograph.sql_context import project_sql_context`",
        "",
        "```python",
        signature(api, api.name),
        "```",
        "",
        ast.get_docstring(api),
        "",
    ]
    for name in ("SqlContext", "GlossaryTerm"):
        lines.extend([f"### {name}", "", "| Key | Type |", "|---|---|"])
        for field in nodes[name].body:
            if isinstance(field, ast.AnnAssign):
                lines.append(f"| `{ast.unparse(field.target)}` | `{ast.unparse(field.annotation)}` |")
        lines.append("")
    lines.extend(
        typed_api(
            "semantic_contract",
            "Typed semantic contracts",
            (
                "Contract",
                "Witness",
                "Assessment",
                "Selection",
                "evaluate_contract",
                "choose_candidate",
            ),
        )
    )
    lines.extend(
        typed_api(
            "sql_prediction",
            "Local candidate evidence and ranking",
            (
                "PredictionScope",
                "PredictionStore.__init__",
                "PredictionStore.view",
                "PredictionStore.observe",
                "PredictionStore.approve",
                "PredictionStore.revoke",
                "PredictionView.rank",
                "PredictionView.approved",
            ),
        )
    )
    lines.extend(
        [
            "The return alias `_Approval` is a pair `(candidate, evidence_id)` of strings. "
            "`PredictionScope.digest` is computed by the constructor. Call `store.view(scope)` to obtain a view.",
            "",
            "## Lexical evidence helper",
            "",
            "The wheel also includes `ontograph.sql_grounding`."
            " `ground_scoped_sql_request` uses a pinned, already authorized `SqlContext` and caller-visible fields."
            " The helper produces lexical references and candidates. See the [integration guide](AGENT-INTEGRATION.md).",
            "",
        ]
    )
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

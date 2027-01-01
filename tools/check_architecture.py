# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Check internal Python imports, including imports inside runtime functions."""

import ast
from graphlib import TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

# Modules may import only a lower layer. Package metadata is available to all.
LAYERS = [
    {"ontograph"},
    {"_local_files", "model", "report", "sql_prediction", "semantic_contract"},
    {"exchange", "workbook_cells", "pilot", "verification_priority", "source_review"},
    {"sql_context", "policy", "workbook", "semantic"},
    {"policy_ci", "sql_grounding"},
    {"store", "github_policy"},
    {"aurora", "semantic_mcp"},
    {"studio"},
    {"__main__"},
]


def internal_imports(source, module, modules, is_package=False):
    dependencies = set()
    package = "ontograph" if module == "ontograph" else ("ontograph." + module).rpartition(".")[0]
    if is_package and module != "ontograph":
        package = "ontograph." + module
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [entry.name for entry in node.names]
        elif isinstance(node, ast.ImportFrom):
            parent = resolve_name("." * node.level + (node.module or ""), package)
            names = [parent, *(parent + "." + entry.name for entry in node.names)]
        else:
            continue
        for name in names:
            if name == "ontograph" and module != "ontograph":
                dependencies.add(name)
            elif name.startswith("ontograph.") and name.removeprefix("ontograph.") in modules:
                dependencies.add(name.removeprefix("ontograph."))
    return dependencies


def check(package):
    files = {}
    for file in package.rglob("*.py"):
        parts = list(file.relative_to(package).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        files[".".join(parts) or "ontograph"] = file
    rank = {name: index for index, layer in enumerate(LAYERS) for name in layer}
    if set(rank) != set(files):
        raise ValueError(f"Update layer assignments for {set(rank) ^ set(files)}")
    graph = {
        name: internal_imports(file.read_text(), name, files, file.name == "__init__.py")
        for name, file in files.items()
    }
    tuple(TopologicalSorter(graph).static_order())
    for name, dependencies in graph.items():
        for dep in dependencies:
            if rank[dep] >= rank[name]:
                raise ValueError(f"Forbidden dependency: {name} -> {dep}")


if __name__ == "__main__":
    check(Path(__file__).resolve().parents[1] / "ontograph")

# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compare source observations with an immutable registry release."""

from copy import deepcopy

from .model import assertion_basis, digest, edge_key, edge_reference, equal, impact, indexed, require, validate

MISSING = object()


def changes(before, after, limit=150):
    """Deterministic JSON leaf changes. Domain collections align by stable ID."""
    rows = []
    total = 0

    def walk(left, right, path):
        nonlocal total
        if left is MISSING or right is MISSING:
            total += 1
            if len(rows) < limit:
                rows.append({
                    "path": path, "op": "add" if left is MISSING else "remove",
                    **({"before": left} if left is not MISSING else {}),
                    **({"after": right} if right is not MISSING else {}),
                })
        elif type(left) is dict and type(right) is dict:
            for key in sorted(left.keys() | right.keys()):
                walk(left.get(key, MISSING), right.get(key, MISSING), [*path, key])
        elif type(left) is list and type(right) is list:
            if len(path) == 1 and path[0] in {"nodes", "evidence", "rules", "probes", "edges"}:
                def by_key(items):
                    if path[0] == "edges":
                        return {f"{item['source']} {item['predicate']} {item['target']}": item for item in items}
                    return indexed(items, path[0])

                old, new = by_key(left), by_key(right)
                for key in sorted(old.keys() | new.keys()):
                    walk(old.get(key, MISSING), new.get(key, MISSING), [*path, key])
            else:
                for i in range(max(len(left), len(right))):
                    walk(left[i] if i < len(left) else MISSING,
                         right[i] if i < len(right) else MISSING, [*path, i])
        elif not equal(left, right):
            total += 1
            if len(rows) < limit:
                rows.append({"path": path, "op": "replace", "before": left, "after": right})

    walk(before, after, [])
    return {"items": rows, "total": total}


def _comparable(model):
    value = deepcopy(model)
    value.pop("effective_at")
    for node in value["nodes"]:
        if "aliases" in node:
            node["aliases"] = sorted(node["aliases"])
    if "required_assessment_origins" in value:
        value["required_assessment_origins"].sort()
    return value


def _evidence_references(model):
    references = {item["id"]: {"rules": [], "nodes": [], "edges": []} for item in model["evidence"]}
    for item in model["rules"]:
        references[item["evidence"]]["rules"].append(item["id"])
    for node in model["nodes"]:
        if "rdf_source" in node:
            references[node["rdf_source"]["evidence"]]["nodes"].append(node["id"])
    for edge in model["edges"]:
        ratings = [edge["assessment"]] if "assessment" in edge else edge.get("assertions", [])
        for source in {item["evidence"] for item in ratings}:
            references[source]["edges"].append(edge_reference(edge_key(edge)))
    for refs in references.values():
        refs["rules"].sort()
        refs["nodes"].sort()
        refs["edges"].sort(key=edge_key)
    return references


def source_report(base, observed):
    validate(observed)
    require(base["domain"] == observed["domain"], "Source domain does not match the active release")
    left, right = _comparable(base), _comparable(observed)
    delta = changes(left, right)
    old, new = indexed(base["evidence"], "evidence"), indexed(observed["evidence"], "evidence")
    old_refs, new_refs = _evidence_references(base), _evidence_references(observed)
    evidence = []
    for key in sorted(old.keys() | new.keys()):
        previous, current = old.get(key), new.get(key)
        if equal(previous, current):
            continue
        changed = sorted(name for name in (previous or {}).keys() | (current or {}).keys()
                         if not equal((previous or {}).get(name), (current or {}).get(name)))
        evidence.append({"id": key, "before": previous, "after": current, "changed": changed,
                         "observation_only": changed == ["observed_at"],
                         "references_before": old_refs.get(key), "references_after": new_refs.get(key)})
    stale = [edge_reference(edge_key(edge)) for edge in observed["edges"] if "resolution" in edge
             and edge["resolution"]["basis"] != assertion_basis(edge, new)]
    for model, original in ((left, base), (right, observed)):
        model["effective_at"] = base["effective_at"]
        model["evidence"] = sorted(original["evidence"], key=lambda item: item["id"])
    affected = set(impact(left, right)) if delta["total"] else set()
    roles = {node["id"]: node["kind"] for model in (base, observed) for node in model["nodes"]}
    return {"draft_sha256": digest(observed), "diff": delta, "evidence": evidence,
            "stale_resolutions": sorted(stale, key=edge_key),
            "affected": {kind: sorted(node for node in affected if roles[node] == kind)
                         for kind in ("application", "process", "control")}}

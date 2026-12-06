# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Project the SQL glossary from an explicitly pinned OnToGraPh release."""

from collections import defaultdict
from collections.abc import Set
from typing import Any, TypedDict

from .exchange import verify_release
from .model import require


class GlossaryTerm(TypedDict):
    id: str
    term: str
    definition: str
    aliases: list[str]
    columns: list[str]


class SqlContext(TypedDict):
    release: str
    effective_at: str
    terms: list[GlossaryTerm]


def project_sql_context(
    bundle: dict[str, Any], expected_release: str, allowed_columns: Set[str]
) -> SqlContext:
    """Select concepts mapped wholly to the caller's allowed table.column labels.

    The caller supplies a trusted release digest and controls distribution of the
    definitions. Verification establishes bundle integrity, independent of activation.
    """
    require(
        isinstance(expected_release, str) and len(expected_release) == 64,
        "A pinned OnToGraPh release digest is required",
    )
    release = verify_release(bundle, expected_release)
    payload = bundle["payload"]
    return {
        "release": release,
        "effective_at": payload["effective_at"],
        "terms": scoped_terms(payload, allowed_columns),
    }


def mapped_terms(payload: dict[str, Any]) -> list[GlossaryTerm]:
    """Enumerate field-to-concept mappings in an already validated payload."""
    nodes = {node["id"]: node for node in payload["nodes"]}
    mappings: dict[str, set[str]] = defaultdict(set)
    for edge in payload["edges"]:
        source, target = nodes[edge["source"]], nodes[edge["target"]]
        if edge["predicate"] == "mapsTo" and source["kind"] == "field" and target["kind"] == "concept":
            mappings[target["id"]].add(source["label"])
    terms: list[GlossaryTerm] = []
    for concept_id, columns in sorted(mappings.items()):
        node = nodes[concept_id]
        terms.append(
            {
                "id": concept_id,
                "term": node["label"],
                "definition": node["definition"],
                "aliases": node.get("aliases", []),
                "columns": sorted(columns),
            }
        )
    return terms


def scoped_terms(payload: dict[str, Any], allowed_columns: Set[str]) -> list[GlossaryTerm]:
    return [term for term in mapped_terms(payload) if set(term["columns"]) <= allowed_columns]


def index_sql_columns(context: dict[str, Any] | SqlContext) -> dict[str, Any]:
    """Expose the field-to-concept links of an already scoped, pinned SQL projection."""
    columns: dict[str, list[dict[str, str]]] = defaultdict(list)
    for term in context["terms"]:
        for label in term["columns"]:
            columns[label].append(
                {
                    "concept": term["id"],
                    "term": term["term"],
                    "definition": term["definition"],
                }
            )
    return {"release": context["release"], "columns": dict(sorted(columns.items()))}

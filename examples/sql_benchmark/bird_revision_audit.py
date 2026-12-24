# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Offline PostgreSQL AST audit of a first-rejection correction claim."""

import json
import re
from dataclasses import dataclass

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers


_CLAIM = re.compile(r"Evidence:\s*(.+?)\s*\|\s*Old:\s*(.+?)\s*\|\s*Change:\s*(.+)", re.I | re.S)
_CLAUSE = re.compile(r"^(WHERE|HAVING|GROUP\s+BY|ORDER\s+BY)\b", re.I)
_DIALECT = "postgres"


@dataclass(frozen=True)
class RevisionAudit:
    status: str
    reason: str
    quote_found: bool | None = None
    location: str | None = None
    other_sql_changed: bool | None = None


def _parse(sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 16000:
        return None
    statements = parse(sql, dialect=_DIALECT)
    if len(statements) != 1 or statements[0] is None:
        return None
    tree = normalize_identifiers(statements[0], dialect=_DIALECT)
    # Treat explicit parentheses like the implicit grouping already encoded in the tree.
    while isinstance(tree, exp.Paren):
        tree = tree.this
    for paren in reversed(list(tree.find_all(exp.Paren))):
        paren.replace(paren.this)
    return tree


def _strip_wrappers(value, pairs):
    value = value.strip()
    for start, end in pairs:
        if len(value) > len(start) + len(end) and value.startswith(start) and value.endswith(end):
            return value[len(start):-len(end)].strip()
    return value


def _fragment(text):
    text = _strip_wrappers(text, (("```", "```"), ("`", "`")))
    if _CLAUSE.match(text):
        tree = _parse("SELECT 1 " + text)
        if isinstance(tree, exp.Select):
            extras = tuple((key, value) for key, value in tree.args.items()
                           if key != "expressions" and value is not None)
            keys = {key for key, _ in extras}
            if keys in ({"where"}, {"having"}, {"group"}) or (
                    "order" in keys and keys <= {"order", "limit", "offset"}):
                return "clause", dict(extras)
        return None
    tree = _parse(text)
    if not isinstance(tree, exp.Expr) or isinstance(tree, (exp.Query, exp.Command, exp.DDL, exp.DML)):
        return None
    if isinstance(tree, exp.Alias) and not re.search(r"\sAS\s", text, re.I):
        return None
    return "expression", tree


def _path(node):
    path = []
    while node.parent is not None:
        path.append((node.arg_key, node.index))
        node = node.parent
    return tuple(reversed(path))


def _at(tree, path):
    for key, index in path:
        child = tree.args.get(key)
        if index is not None:
            child = child[index] if isinstance(child, list) and index < len(child) else None
        if not isinstance(child, exp.Expr):
            return None
        tree = child
    return tree


def _location(path, fragment):
    label = ".".join(key if index is None else f"{key}[{index}]" for key, index in path)
    if fragment[0] == "clause":
        label = ".".join(filter(None, (label, "+".join(fragment[1]))))
    return label or "root"


def _matches(node, fragment):
    kind, value = fragment
    if kind == "expression":
        return node == value
    return isinstance(node, exp.Select) and all(node.args.get(key) == part for key, part in value.items())


def _compare_claim(rejected, proposed, old, new, quote_found):
    if old is None or new is None or old[0] != new[0] or (
            old[0] == "clause" and old[1].keys() != new[1].keys()):
        return RevisionAudit("abstain", "unsupported_fragment", quote_found)
    if old == new:
        return RevisionAudit("abstain", "same_claim_fragments", quote_found)
    matches = [node for node in rejected.walk() if _matches(node, old)]
    if len(matches) != 1:
        reason = "ambiguous_old_fragment" if matches else "old_fragment_not_found"
        return RevisionAudit("abstain", reason, quote_found)
    path = _path(matches[0])
    location = _location(path, old)
    candidate_slot = _at(proposed, path)
    if _matches(candidate_slot, new):
        expected = rejected.copy()
        replaced = _at(expected, path)
        if new[0] == "expression":
            replaced.replace(new[1].copy())
        else:
            for key, clause in new[1].items():
                replaced.set(key, clause.copy())
        return RevisionAudit("aligned", "replacement_at_original_site", quote_found, location, expected != proposed)
    if _matches(candidate_slot, old):
        reason = ("replacement_at_different_site" if any(_matches(node, new) for node in proposed.walk())
                  else "old_fragment_retained")
        return RevisionAudit("conflict", reason, quote_found, location)
    return RevisionAudit("abstain", "original_site_changed_without_exact_replacement", quote_found, location)


def audit_revision(rejected_sql, raw_action, evidence_sources=()):
    """Compare the archived proposal with the rejected SQL without executing either."""
    try:
        action = json.loads(raw_action)
    except (TypeError, ValueError):
        return RevisionAudit("skip", "no_action")
    if not isinstance(action, dict) or action.get("action") != "SUBMIT":
        return RevisionAudit("skip", "no_submission")
    measure = action.get("measure")
    if not isinstance(measure, str) or not measure.strip():
        return RevisionAudit("skip", "no_measure")
    measure = measure.strip()
    claim = _CLAIM.fullmatch(measure)
    supplied_query = re.match(r"^(SELECT|WITH)\b", measure, re.I)
    if not claim and not supplied_query:
        return RevisionAudit("skip", "no_structured_claim")
    try:
        rejected = _parse(rejected_sql)
        proposed = _parse(action.get("value"))
        if not isinstance(rejected, exp.Query) or not isinstance(proposed, exp.Query):
            return RevisionAudit("abstain", "unsupported_query")
        if claim:
            quote, old, new = claim.groups()
            quote = _strip_wrappers(quote, (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"), ("`", "`")))
            quote_found = bool(quote and any(quote in source for source in evidence_sources if isinstance(source, str)))
            return _compare_claim(rejected, proposed, _fragment(old), _fragment(new), quote_found)

        # Some responses put a planned query into measure. Compare only an explicit
        # top-level order discrepancy when value repeats the entire rejected AST.
        planned = _parse(measure)
        if (isinstance(planned, exp.Select) and isinstance(rejected, exp.Select)
                and rejected == proposed and planned.args.get("from_") == rejected.args.get("from_")
                and planned.args.get("order") is not None and rejected.args.get("order") is not None
                and planned.args["order"] != rejected.args["order"]):
            return RevisionAudit("conflict", "planned_order_differs_from_repeated_sql", location="order")
        return RevisionAudit("abstain", "sql_in_measure_without_comparable_order")
    except (SqlglotError, RecursionError):
        return RevisionAudit("abstain", "unparseable_sql")

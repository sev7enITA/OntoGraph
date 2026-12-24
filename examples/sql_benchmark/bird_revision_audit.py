# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Offline PostgreSQL AST audit of a first-rejection correction claim."""

import json
import re
from dataclasses import dataclass

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

from .bird_contract_agent import REVISION_CLAUSES


_CLAIM = re.compile(r"Evidence:\s*(.+?)\s*\|\s*Old:\s*(.+?)\s*\|\s*Change:\s*(.+)", re.I | re.S)
_CLAUSE = re.compile(r"^(WHERE|HAVING|GROUP\s+BY|ORDER\s+BY|LIMIT)\b", re.I)
_JOIN = re.compile(r"^(?:(?:NATURAL|INNER|LEFT|RIGHT|FULL|OUTER|CROSS)\s+)*JOIN\b", re.I)
_DIALECT = "postgres"
_CLAUSE_ARGS = dict(zip(REVISION_CLAUSES, ("expressions", "joins", "where", "group", "having", "order", "limit")))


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


def _fragment(text, declared=None):
    text = _strip_wrappers(text, (("```", "```"), ("`", "`")))
    if _CLAUSE.match(text):
        tree = _parse("SELECT 1 " + text)
        if isinstance(tree, exp.Select):
            extras = tuple((key, value) for key, value in tree.args.items()
                           if key != "expressions" and value is not None)
            keys = {key for key, _ in extras}
            if keys in ({"where"}, {"having"}, {"group"}, {"limit"}) or (
                    "order" in keys and keys <= {"order", "limit", "offset"}):
                return "clause", dict(extras)
        return None
    if declared == "JOIN" and _JOIN.match(text):
        tree = _parse("SELECT 1 FROM __audit_source__ " + text)
        if isinstance(tree, exp.Select) and len(tree.args.get("joins", ())) == 1 and not (
                {key for key, value in tree.args.items() if value is not None} - {"expressions", "from_", "joins"}):
            return "expression", tree.args["joins"][0]
        return None
    if declared == "ORDER BY" and re.search(r"\s(?:ASC|DESC)(?:\s+NULLS\s+(?:FIRST|LAST))?$", text, re.I):
        tree = _parse("SELECT 1 ORDER BY " + text)
        if isinstance(tree, exp.Select) and tree.args.get("order") and len(tree.args["order"].expressions) == 1:
            return "expression", tree.args["order"].expressions[0]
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


def _in_clause(node, fragment, declared):
    if declared is None:
        return True
    key = _CLAUSE_ARGS[declared]
    if fragment[0] == "clause":
        return key in fragment[1]
    while node.parent is not None and not isinstance(node.parent, exp.Select):
        node = node.parent
    return isinstance(node.parent, exp.Select) and node.arg_key == key


def _compare_claim(rejected, proposed, old, new, quote_found, declared=None):
    if old is None or new is None or old[0] != new[0] or (
            old[0] == "clause" and old[1].keys() != new[1].keys()):
        return RevisionAudit("abstain", "unsupported_fragment", quote_found)
    if old == new:
        return RevisionAudit("abstain", "same_claim_fragments", quote_found)
    matches = [node for node in rejected.walk() if _matches(node, old) and _in_clause(node, old, declared)]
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


def _compare_presence(rejected, proposed, fragment, declared, quote_found, addition):
    if declared == "JOIN" and fragment and isinstance(fragment[1], exp.Join):
        fragment = "clause", {"joins": [fragment[1]]}
    key = _CLAUSE_ARGS[declared]
    if not fragment or fragment[0] != "clause" or set(fragment[1]) != {key}:
        return RevisionAudit("abstain", "presence_requires_full_clause", quote_found)
    with_clause, without_clause = (proposed, rejected) if addition else (rejected, proposed)
    matches = [node for node in with_clause.walk() if _matches(node, fragment)]
    if len(matches) != 1:
        return RevisionAudit("abstain", "clause_presence_not_unique", quote_found)
    path = _path(matches[0])
    location = _location(path, fragment)
    counterpart = _at(without_clause, path)
    if not isinstance(counterpart, exp.Select) or counterpart.args.get(key) is not None:
        return RevisionAudit("abstain", "clause_absence_not_confirmed", quote_found, location)
    expected = rejected.copy()
    if addition:
        clause = fragment[1][key]
        _at(expected, path).set(key, [item.copy() for item in clause] if key == "joins" else clause.copy())
    else:
        _at(expected, path).set(key, None)
    reason = "clause_added" if addition else "clause_removed"
    return RevisionAudit("aligned", reason, quote_found, location, expected != proposed)


def _quote_found(quote, sources):
    return bool(quote and any(quote in source for source in sources if isinstance(source, str)))


def _unquote(value):
    return _strip_wrappers(value, (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"), ("`", "`")))


def _top_level_edits(rejected, selected):
    for clause in ("JOIN", "WHERE", "GROUP BY", "HAVING", "ORDER BY", "SELECT", "LIMIT"):
        key = _CLAUSE_ARGS[clause]
        before, after = ((rejected.expressions, selected.expressions) if clause == "SELECT" else
                         (rejected.args.get(key), selected.args.get(key)))
        if before == after:
            continue
        if clause == "SELECT":
            if len(before) != len(after):
                continue
            for left, right in zip(before, after):
                left, right = left.unalias(), right.unalias()
                if left != right:
                    yield clause, left, right
        elif clause == "JOIN":
            if len(before or ()) <= 1 and len(after or ()) <= 1:
                yield clause, before[0] if before else None, after[0] if after else None
        else:
            yield clause, before, after


def _matches_declared_fragment(node, text, clause):
    try:
        fragment = _fragment(text, clause)
    except SqlglotError:
        return False
    if node is None or fragment is None:
        return False
    if fragment[0] == "expression":
        return any(part == fragment[1] for part in node.walk())
    return fragment[1].get(_CLAUSE_ARGS[clause]) == node


def describe_selected_revision(rejected_sql, selected_sql, measure, evidence_sources):
    """Record one verifiable edit from the chosen SQL, without revising the action."""
    claim = _CLAIM.fullmatch(measure.strip())
    if not claim:
        return None
    quote, claimed_old, claimed_new = claim.groups()
    quote = _unquote(quote)
    if not _quote_found(quote, evidence_sources):
        return None
    try:
        rejected, selected = _parse(rejected_sql), _parse(selected_sql)
        if not isinstance(rejected, exp.Select) or not isinstance(selected, exp.Select):
            return None
        edits = []
        for clause, before, after in _top_level_edits(rejected, selected):
            revision = {"source": quote, "clause": clause,
                        "before": before.sql(dialect=_DIALECT) if before else None,
                        "after": after.sql(dialect=_DIALECT) if after else None}
            result = _structured_claim(rejected, selected, revision, (quote,))
            if result.status == "aligned":
                # Prefer the edit that also agrees with the model's original fragments.
                affinity = int(_matches_declared_fragment(before, claimed_old, clause)) + int(
                    _matches_declared_fragment(after, claimed_new, clause))
                edits.append((affinity, revision))
        return max(edits, key=lambda item: item[0])[1] if edits else None
    except (SqlglotError, RecursionError):
        return None


def _structured_claim(rejected, proposed, claim, sources):
    if claim is None:
        return RevisionAudit("skip", "revision_declined")
    if not isinstance(claim, dict) or set(claim) != {"source", "clause", "before", "after"}:
        return RevisionAudit("abstain", "invalid_revision_fields")
    quote, declared, before, after = (claim[key] for key in ("source", "clause", "before", "after"))
    if (not isinstance(quote, str) or not quote.strip() or declared not in REVISION_CLAUSES
            or before is None and after is None
            or any(item is not None and (not isinstance(item, str) or not item.strip()) for item in (before, after))):
        return RevisionAudit("abstain", "invalid_revision_fields")
    found = _quote_found(quote.strip(), sources)
    if before is None or after is None:
        fragment = _fragment(after if before is None else before, declared)
        return _compare_presence(rejected, proposed, fragment, declared, found, before is None)
    return _compare_claim(rejected, proposed, _fragment(before, declared), _fragment(after, declared),
                          found, declared)


def audit_revision(rejected_sql, raw_action, evidence_sources=()):
    """Compare the archived proposal with the rejected SQL without executing either."""
    try:
        action = json.loads(raw_action)
    except (TypeError, ValueError):
        return RevisionAudit("skip", "no_action")
    if not isinstance(action, dict) or action.get("action") != "SUBMIT":
        return RevisionAudit("skip", "no_submission")
    structured = "revision" in action
    raw_measure = action.get("measure")
    measure = raw_measure.strip() if isinstance(raw_measure, str) else ""
    claim = None if structured else _CLAIM.fullmatch(measure)
    if not structured and not claim and not re.match(r"^(SELECT|WITH)\b", measure, re.I):
        return RevisionAudit("skip", "no_structured_claim" if measure else "no_measure")
    try:
        rejected = _parse(rejected_sql)
        proposed = _parse(action.get("value"))
        if not isinstance(rejected, exp.Query) or not isinstance(proposed, exp.Query):
            return RevisionAudit("abstain", "unsupported_query")
        if structured:
            return _structured_claim(rejected, proposed, action["revision"], evidence_sources)
        if claim:
            quote, old, new = claim.groups()
            quote = _unquote(quote)
            quote_found = _quote_found(quote, evidence_sources)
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

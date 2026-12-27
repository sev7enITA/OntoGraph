# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Request-local evidence for planning a retry after a generic P1 rejection."""

import json
import re
from dataclasses import dataclass

from sqlglot import exp
from sqlglot.errors import SqlglotError

from .bird_blind_retry import answered
from .bird_clarification_grounding import _field_domains, _field_reference, _mentioned, _positive_enum_filters
from .bird_revision_audit import _parse, audit_revision


_UNANSWERED = re.compile(
    r"^(?:<\s*/?\s*(?:think|s)\s*>|(?:i(?:'m| am) not sure|i (?:cannot|can't|don't know)|"
    r"no (?:answer|clarification)|unable to answer)\b)", re.I,
)
_EXACT = re.compile(r"\b(?:case[- ]sensitive|verbatim|exact (?:case|spelling|text)|without trimming)\b", re.I)
_TAGGED = re.compile(r"<s>\s*(.*?)\s*</s>", re.S)
_SIMULATOR_ACTION = re.compile(r'(?:labeled|unlabeled)\(\s*["\'].*["\']\s*\)|unanswerable\(\)', re.S)
_VALUE_WITNESS = "case_or_space_variant"
_SEMANTIC_CLAUSES = {"select", "joins", "where", "group", "having", "with_"}
_CLAUSE_BY_SLOT = {
    "measure": {"select", "with_", "having", "where"},
    "population": {"where", "having", "joins", "with_"},
    "grain": {"group", "joins", "select", "with_"},
    "coverage": {"where", "joins", "with_"},
    "intent": _SEMANTIC_CLAUSES,
}


class ClarificationObservation(str):
    """Keep the original reply and attach an adapter's delivery status."""

    def __new__(cls, reply, status):
        observation = super().__new__(cls, reply)
        observation.evidence_status = status
        return observation


def simulator_clarification_status(stages):
    """Keep the pinned simulator behavior while withholding incomplete replies as semantic evidence."""
    ((parser_finish, parser), (reply_finish, reply)) = stages
    tag = _TAGGED.search(parser)
    if tag is None and parser_finish == "length":
        return "parser_truncated"
    first_line = parser.partition("\n")[0].removesuffix("</s>").strip()
    if not _SIMULATOR_ACTION.fullmatch(tag[1] if tag else first_line):
        return "parser_invalid"
    if reply_finish == "length" and not _TAGGED.search(reply):
        return "reply_truncated"
    return "complete"


def clarification_received(question, reply):
    words = lambda text: re.findall(r"[^\W_]+", text.casefold())
    return (getattr(reply, "evidence_status", "complete") == "complete" and answered(reply)
            and not _UNANSWERED.match(reply.strip()) and words(question) != words(reply))


def parsed_sql(sql):
    try:
        return _parse(sql)
    except (SqlglotError, RecursionError):
        return None


@dataclass(frozen=True)
class ValueProbe:
    field: tuple[str, str]
    value: str

    @property
    def sql(self):
        table, column = (exp.to_identifier(part, quoted=True).sql(dialect="postgres") for part in self.field)
        value = exp.Literal.string(self.value).sql(dialect="postgres")
        return (f"SELECT CASE WHEN COUNT(*) FILTER (WHERE {column} <> {value}) > 0 "
                f"THEN '{_VALUE_WITNESS}' ELSE 'no_variant' END AS literal_comparison "
                f"FROM {table} WHERE LOWER(BTRIM({column})) = LOWER(BTRIM({value}))")

    def patch(self, sql):
        tree, target = _direct_filters(sql)
        nodes = [(eq, column, value) for eq, field, column, value in target
                 if field == self.field and value.this.casefold() == self.value.casefold()]
        if len(nodes) != 1:
            return sql
        eq, column, value = nodes[0]
        normalized = exp.EQ(
            this=exp.Lower(this=exp.Trim(this=column.copy())),
            expression=exp.Lower(this=exp.Trim(this=value.copy())),
        )
        eq.replace(normalized)
        return tree.sql(dialect="postgres")


def _direct_filters(sql):
    tree = parsed_sql(sql)
    if (not isinstance(tree, exp.Select) or tree.args.get("with_")
            or not tree.args.get("where") or not tree.args.get("from_")):
        return tree, []
    sources = {}
    for relation in [tree.args["from_"].this] + [join.this for join in tree.args.get("joins", [])]:
        if isinstance(relation, exp.Table):
            sources[relation.alias_or_name] = relation
    # Do not resolve an unqualified column through a hidden subquery or CTE.
    if len(sources) != 1 + len(tree.args.get("joins", [])):
        return tree, []
    condition = tree.args["where"].this
    predicates = condition.flatten() if isinstance(condition, exp.And) else (condition,)
    matches = []
    for eq in predicates:
        if not isinstance(eq, exp.EQ):
            continue
        column, value = eq.this, eq.expression
        if isinstance(column, exp.Literal):
            column, value = value, column
        if isinstance(column, exp.Column) and isinstance(value, exp.Literal) and value.is_string:
            field = _field_reference(column, sources)
            if field:
                matches.append((eq, field, column, value))
    return tree, matches


def value_probe(sql, request, catalog, paid):
    """Probe only a request-named literal on a uniquely bound textual field."""
    if _EXACT.search(request):
        return None
    _, matches = _direct_filters(sql)
    domains = _field_domains(paid)
    plans = set()
    for _, field, _, value in matches:
        metadata = catalog.fields.get(".".join(field))
        if (metadata is not None and not metadata.path and metadata.meaning and field not in domains
                and re.match(r"^(?:TEXT|VARCHAR|CHAR|CHARACTER)(?:\b|\()", metadata.kind, re.I)
                and len(value.this.strip()) >= 2 and _mentioned(value.this, request)):
            plans.add(ValueProbe(field, value.this))
    return next(iter(plans)) if len(plans) == 1 else None


def value_variant_observed(observation):
    return any(line.strip() == _VALUE_WITNESS for line in observation.splitlines())


class RecoveryEvidence:
    def __init__(self, unresolved):
        self.obligations = {
            f"p{i}": {**gap, "status": "open"} for i, gap in enumerate(unresolved, 1)
        }
        self.replies = []
        self.pending_value_probe = None
        self.value_witness = None
        self.needs_clarification = False
        self.compact_retry = False
        self.rejected_plans = set()

    def clarified(self, question, reply):
        self.needs_clarification = not clarification_received(question, reply)
        if self.needs_clarification:
            return False
        if reply not in self.replies:
            self.replies.append(reply)
        return True

    def record_rejection(self, sql):
        tree = parsed_sql(sql)
        if tree is not None:
            self.rejected_plans.add(tree.sql(dialect="postgres"))

    def follow_up(self):
        gap = next((item for item in self.obligations.values() if item["status"] == "open"), None)
        if gap is None:
            return None
        phrase = gap["phrase"].rstrip("?.")
        if gap["slot"] == "measure":
            return f"What components make up {phrase!r}, and which records qualify?"
        if gap["slot"] == "intent":
            return "Which conditions and cutoffs qualify a row or group for inclusion?"
        return f"What exact rule should I use for {phrase!r}?"

    def verified_change(self, previous, sql, measure, authoritative):
        """A claim needs a real SQL edit and an exact quote from an authorized source."""
        before, after = parsed_sql(previous), parsed_sql(sql)
        if before is None or after is None:
            return "unparsed"
        if before == after or after.sql(dialect="postgres") in self.rejected_plans:
            return "already_rejected"
        if self.value_witness and self.value_witness.patch(previous) == sql:
            return "witnessed_value"
        changed = {key for key in _SEMANTIC_CLAUSES if before.args.get(key) != after.args.get(key)}
        if not changed:
            return "no_material_edit"
        claim = audit_revision(previous, json.dumps({"action": "SUBMIT", "value": sql, "measure": measure}),
                               (*authoritative, *self.replies))
        supported = claim.status == "aligned" and claim.quote_found
        if not supported:
            try:
                predicates = set(_positive_enum_filters(sql) or ()) - set(_positive_enum_filters(previous) or ())
            except (SqlglotError, RecursionError):
                predicates = ()
            supported = any(values and all(any(_mentioned(value, reply) for reply in self.replies)
                                            for value in values) for _, values in predicates)
        if not supported:
            return "no_verified_source"
        for obligation in self.obligations.values():
            if obligation["status"] == "open" and changed & _CLAUSE_BY_SLOT.get(obligation["slot"], set()):
                # This maps a supported edit to an obligation. The evaluator's verdict still decides acceptance.
                obligation["status"] = "candidate_bound"
                obligation["clauses"] = sorted(changed & _CLAUSE_BY_SLOT[obligation["slot"]])
        return "verified_revision"

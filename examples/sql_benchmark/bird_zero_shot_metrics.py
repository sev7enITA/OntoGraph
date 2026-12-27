# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compile first-SQL metric obligations from the request and its paid metadata."""

from dataclasses import dataclass
import re

from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import build_scope

from ontograph.semantic_contract import CONTRADICTED, UNKNOWN, VERIFIED
from .bird_p1_semantic_contract import _declared_links, _definition, _field, _join_edges, _lineage, _live_scopes
from .bird_zero_shot import ZeroShotCheck, _parsed_select


VENUE = ("exchanges", "tradingvenue")
VENUE_LINK = (("funds", "listingvenue"), ("exchanges", "marketcode"))
VOLUME = ("funds", "tradingdata", "volume_metrics", "Vol_3M")
PRICE = ("funds", "tradingdata", "moving_averages", "MA_200")
ADVT_FIELDS = {VOLUME, PRICE}
OPERATION = ("humanresources", "hr_ops_ref")
OPERATION_ID = ("operations", "opsregistry")
HEALTH_LINKS = (
    (("humanresources", "hrdistref"), ("disasterevents", "distregistry")),
    (("environmentandhealth", "env_dist_ref"), ("disasterevents", "distregistry")),
    (OPERATION, OPERATION_ID),
)
STAFF = ("humanresources", "staffing_details", "staff_counts", "medical")
CASUALTIES = ("disasterevents", "impact_summary", "population_impact", "casualties")
INJURIES = ("disasterevents", "impact_summary", "population_impact", "injured")
HEALTH = ("environmentandhealth", "health_environment_profile")
DISEASE = (*HEALTH, "health", "disease_risk")
ENVIRONMENT = {(*HEALTH, "environment", "sanitation_coverage"), (*HEALTH, "environment", "water_quality_index")}

_ADVT_REQUEST = re.compile(
    r"(?:please\s+)?(?:which\s+(?:(?:stock|trading)\s+)?(?:venue|exchange)\s+is\s+(?:the\s+)?most liquid"
    r"|what is the most liquid (?:(?:stock|trading)\s+)?(?:venue|exchange))"
    r"(?:\s+by\s+(?:total\s+)?(?:advt|average daily value traded))?\s*[?.!]?",
    re.I,
)
_PHRS_REQUEST = re.compile(r"\b(?:list|show|return)\b[^.!?]{0,90}\boperations\b", re.I)
_NUMERIC_TYPES = ("DECIMAL", "FLOAT", "DOUBLE")


@dataclass(frozen=True)
class MetricContract:
    kind: str
    sources: tuple[str, ...]
    threshold: str | None = None

    def prompt(self):
        if self.kind == "venue_advt":
            return {
                "metric": self.kind, "sources": self.sources,
                "measure": "Order venues by SUM(numeric Vol_3M * numeric MA_200) over funds with both values.",
                "price_binding": "MA_200 is the price example in the paid ADVT definition.",
                "grain": "Group by exchanges.tradingvenue via funds.listingvenue = exchanges.marketcode.",
                "output": "Return only the top venue name. Use ADVT for ordering, not as an output column.",
            }
        return {
            "metric": self.kind, "sources": self.sources,
            "measure": "Use the documented PHRS and MSR formulas. Compute PHRS once and filter on the unrounded score.",
            "population": f"Public Health Emergency requires PHRS > {self.threshold}.",
            "grain": "Tie medical staffing to its operation and disaster, and health observations to that disaster. "
                     "Preserve contribution grain unless uniqueness or an aggregation rule is documented.",
            "output": "For a generic operation list, start with the operation ID and PHRS; honor any explicit fields.",
            "null_policy": "Prevent division by zero. The paid formulas give no imputation for missing environmental "
                           "values or undefined MSR. Require an explicit policy before imputing them.",
        }


def _fields(paid):
    fields = {}
    for key, value in paid.items():
        parts = key.split("|")
        if len(parts) != 3:
            continue
        name = tuple(parts[1:])
        if name in fields and fields[name] != value:
            return {}
        fields[name] = value
    return fields


def _has_field(fields, path):
    value = fields.get(path[:2])
    if len(path) == 2:
        return isinstance(value, str) and bool(value.strip())
    if not isinstance(value, dict):
        return False
    value = value.get("fields_meaning")
    for key in path[2:]:
        if not isinstance(value, dict) or key not in value:
            return False
        value = value[key]
    return isinstance(value, str) and bool(value.strip())


def compile_metric_contract(request, paid, definitions):
    """Recognize bounded intents with independent formula and physical sources."""
    fields = _fields(paid)
    if _ADVT_REQUEST.fullmatch(request.strip()):
        definition = _definition(definitions, "Average Daily Value Traded (3M)")
        # Some catalog observations decode the LaTeX multiplication command's leading \t as a tab.
        formula = (definition or "").replace("\t" + "imes", " times ")
        if (re.search(r"average daily volume \(3m\).*?(?:\btimes\b|×|[*]).*?average share price",
                      formula, re.I | re.S)
                and re.search(r"200-day\s+ma\b", definition, re.I)
                and all(_has_field(fields, path) for path in (VENUE, VOLUME, PRICE))
                and _declared_links(fields, (VENUE_LINK,), {})
                and "unique" in fields[VENUE_LINK[1]].casefold()):
            return MetricContract("venue_advt", ("Average Daily Value Traded (3M)", "paid fund and exchange fields"))
    text = request.casefold()
    if (_PHRS_REQUEST.search(request) and re.search(r"\b(?:health crisis|public health emergency|phrs)\b", text)
            and re.search(r"\b(?:high(?: public health)? risk(?: score)?|phrs)\b", text)):
        score = _definition(definitions, "Public Health Risk Score")
        msr = _definition(definitions, "Medical Support Ratio")
        emergency = _definition(definitions, "Public Health Emergency")
        limit = re.search(r"\bphrs\)\s+exceeds\s+(?:a critical threshold of\s+)?(\d+(?:\.\d+)?)\b",
                          emergency or "", re.I)
        if (score and msr and limit
                and all(_has_field(fields, path) for path in (STAFF, CASUALTIES, INJURIES, DISEASE, *ENVIRONMENT))
                and all(term in score.casefold() for term in ("(1 - msr) * 40", "disease_risk_score * 10",
                    "sanitation_risk * 0.15", "water_quality_risk * 0.15"))
                and "medical_personnel / (casualties + injured)" in msr.casefold()
                and _declared_links(fields, HEALTH_LINKS, {})):
            return MetricContract("public_health_risk", ("Public Health Risk Score (PHRS)", "Medical Support Ratio (MSR)",
                                                          "Public Health Emergency", "paid event and operation links"),
                                  limit[1])
    return None


def _json_path(node, scope):
    node, scope = _lineage(node, scope)
    path = []
    while isinstance(node, (exp.JSONExtract, exp.JSONExtractScalar, exp.JSONBExtract, exp.JSONBExtractScalar)):
        selector = node.expression
        if isinstance(selector, exp.JSONPath):
            keys = selector.expressions[1:]
            if not all(isinstance(part, exp.JSONPathKey) for part in keys):
                return None
            path[:0] = [part.this for part in keys]
        elif isinstance(selector, exp.Literal) and selector.is_string and re.fullmatch(r"\{\w+(?:,\w+)*\}", selector.this):
            path[:0] = selector.this[1:-1].split(",")
        else:
            return None
        node, scope = _lineage(node.this, scope)
    field = _field(node, scope)
    return (*field, *path) if field and path and isinstance(node, exp.Column) and node.name == field[1] else None


def _numeric_json_path(node, scope):
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.Cast) and node.to.is_type(*_NUMERIC_TYPES):
        return _json_path(node.this, scope)
    return None


def _metric_expression(node, scope):
    node, scope = _lineage(node, scope)
    if not isinstance(node, exp.Sum):
        return None
    if _numeric_json_path(node.this, scope) == VOLUME:
        return "volume"
    value, value_scope = _lineage(node.this, scope)
    if (isinstance(value, exp.Mul)
            and {_numeric_json_path(value.left, value_scope), _numeric_json_path(value.right, value_scope)} == ADVT_FIELDS):
        return "advt"
    return None


def _advt_null_filters(where, scope):
    found = set()
    if where is not None:
        for predicate in where.this.flatten() if isinstance(where.this, exp.And) else (where.this,):
            predicate, _ = _lineage(predicate, scope)
            if isinstance(predicate, exp.Not):
                inner = predicate.this
                negated = not inner.args.get("negate") if isinstance(inner, exp.Is) else False
            else:
                inner = predicate
                negated = inner.args.get("negate") if isinstance(inner, exp.Is) else False
            if (not negated or not isinstance(inner.expression, exp.Null)
                    or (field := _json_path(inner.this, scope)) not in ADVT_FIELDS):
                return None
            found.add(field)
    return found


def _venue_scope(statement, scope):
    supported = {"expressions", "from_", "joins", "where", "group", "order", "limit"}
    if ({key for key, value in statement.args.items() if value} - supported
            or len(statement.args.get("joins", ())) != 1):
        return False
    sources = [source for _, source in scope.selected_sources.values()]
    if (len(sources) != 2 or not all(isinstance(source, exp.Table) and source.db in ("", "public")
            and not source.catalog and set(key for key, value in source.args.items() if value)
            <= {"this", "db", "alias"} and not source.alias_column_names for source in sources)
            or {source.name for source in sources} != {"funds", "exchanges"}):
        return False
    join = statement.args["joins"][0]
    on, _ = _lineage(join.args.get("on"), scope)
    group = statement.args.get("group")
    limit = statement.args.get("limit")
    return (not join.side and join.kind in ("", "INNER") and not join.method and isinstance(on, exp.EQ)
            and {_field(on.left, scope), _field(on.right, scope)} == set(VENUE_LINK)
            and group is not None and len(group.expressions) == 1
            and not (set(group.args) - {"expressions"})
            and _field(group.expressions[0], scope) == VENUE
            and limit is not None and isinstance(limit.expression, exp.Literal)
            and limit.expression.is_int and limit.expression.this == "1")


def _venue_review(sql, statement, scope):
    shape = [item for item in statement.selects if _field(item, scope) == VENUE]
    checks = [ZeroShotCheck("advt_projection", VERIFIED if len(shape) == len(statement.selects) == 1
                           else CONTRADICTED if len(shape) == 1 else UNKNOWN,
                           "Return only the venue; keep measures in ORDER BY.")]
    coverage = _advt_null_filters(statement.args.get("where"), scope)
    if len(shape) != 1 or coverage is None or not _venue_scope(statement, scope):
        return sql, (*checks, ZeroShotCheck("advt_plan", UNKNOWN, "Draft scope does not permit a local repair."))

    order = statement.args.get("order")
    ordered = order.expressions if order is not None else []
    if len(ordered) != 1 or not ordered[0].args.get("desc"):
        return sql, (*checks, ZeroShotCheck("advt_order", UNKNOWN, "The descending measure is not established."))
    ranking = ordered[0].this
    if isinstance(ranking, exp.Column) and not ranking.table:
        by_alias = [item for item in statement.selects if item.alias_or_name == ranking.name]
        if len(by_alias) == 1:
            ranking = by_alias[0]
    measure = _metric_expression(ranking, scope)
    checks.append(ZeroShotCheck("advt_measure", VERIFIED if measure == "advt" else CONTRADICTED if measure == "volume"
                               else UNKNOWN, "ADVT is trade volume times share price, summed by venue."))
    checks.append(ZeroShotCheck("advt_coverage", VERIFIED if coverage == ADVT_FIELDS else UNKNOWN,
                               "Only funds with both price and volume contribute."))
    extra = [item for item in statement.selects if item is not shape[0]]
    if not measure or any(not _metric_expression(item, scope) for item in extra):
        return sql, tuple(checks)
    if measure == "advt" and not extra and coverage == ADVT_FIELDS:
        return sql, tuple(checks)

    fund = next(alias for alias, (_, source) in scope.selected_sources.items() if source.name == "funds")
    prefix = exp.column("tradingdata", table=fund, quoted=True).sql(dialect="postgres")
    volume = f"{prefix} -> 'volume_metrics' ->> 'Vol_3M'"
    price = f"{prefix} -> 'moving_averages' ->> 'MA_200'"
    updated = statement.copy()
    updated.set("expressions", [shape[0].copy()])
    updated.order_by(f"SUM(CAST({volume} AS NUMERIC) * CAST({price} AS NUMERIC)) DESC",
                     dialect="postgres", append=False, copy=False)
    updated.where(f"{volume} IS NOT NULL AND {price} IS NOT NULL", dialect="postgres", append=False, copy=False)
    return updated.sql(dialect="postgres"), (*checks, ZeroShotCheck(
        "advt_revision", VERIFIED, "Bound price and volume, enforced input coverage, and projected only the venue."))


def _phrs_review(statement, scope):
    scopes = _live_scopes(scope)
    edges = _join_edges(scopes)
    event_path = all(frozenset(edge) in edges for edge in HEALTH_LINKS[:2])
    preaggregated = False
    defaults = set()
    protected_denominator = False
    for current in scopes:
        for node in current.expression.walk(prune=lambda item: item is not current.expression
                                             and isinstance(item, exp.Query)):
            if isinstance(node, exp.Sum) and any(_json_path(part, current) == STAFF for part in node.this.walk()):
                preaggregated = True
            if isinstance(node, exp.Coalesce):
                value, source = _lineage(node.this, current)
                for part in value.walk():
                    path = _json_path(part, source)
                    if path in ENVIRONMENT:
                        defaults.add(path[-1])
            if isinstance(node, exp.Div):
                denominator, source = _lineage(node.right, current)
                if (isinstance(denominator, exp.Nullif) and denominator.expression == exp.Literal.number(0)
                        and {CASUALTIES, INJURIES} <= {_json_path(part, source) for part in denominator.this.walk()}):
                    protected_denominator = True
    projection = any(_field(item, scope) in {OPERATION, OPERATION_ID} for item in statement.selects)
    return (
        ZeroShotCheck("phrs_event_links", VERIFIED if event_path else UNKNOWN, "Link staffing and health by disaster."),
        ZeroShotCheck("phrs_grain", UNKNOWN, "Staffing is summed before scoring; equivalence is unproven."
                      if preaggregated else "Paid links alone do not prove one contribution per operation and disaster."),
        ZeroShotCheck("phrs_null_policy", UNKNOWN,
                      f"Unspecified defaults applied to {', '.join(sorted(defaults))}." if defaults
                      else "The paid formulas do not specify missing-value defaults."),
        ZeroShotCheck("phrs_zero_denominator", VERIFIED if protected_denominator else UNKNOWN,
                      "Check that zero casualties plus injuries cannot cause division by zero."),
        ZeroShotCheck("phrs_projection_shape", VERIFIED if projection and len(statement.selects) == 2 else UNKNOWN,
                      "Check for the operation identifier and one other output; shape does not establish the formula."),
    )


def review_metric_submission(contract, sql):
    """Repair only a bounded ADVT draft. Report unresolved PHRS assumptions without guessing."""
    try:
        statement = _parsed_select(sql)
        scope = build_scope(statement) if isinstance(statement, exp.Select) else None
        if scope is not None:
            if contract.kind == "venue_advt":
                return _venue_review(sql, statement, scope)
            return sql, _phrs_review(statement, scope)
    except (SqlglotError, ValueError, RecursionError):
        pass
    return sql, (ZeroShotCheck("metric_scope", UNKNOWN, "The AST shape does not establish a metric binding."),)

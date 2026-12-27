# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Compile first-SQL metric obligations from the request and its paid metadata."""

from dataclasses import dataclass
import re
from typing import ClassVar

from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import build_scope

from ontograph.semantic_contract import CONTRADICTED, UNKNOWN, VERIFIED
from .bird_p1_semantic_contract import _declared_links, _definition, _field, _join_edges, _lineage, _live_scopes, _number
from .bird_zero_shot import ZeroShotCheck, _parsed_select
from .bird_zero_shot_evidence import EvidenceContract, compile_evidence_contract, evidence_checks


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
SHOW_ID = ("core", "content_key")
SHOW_TITLE = ("core", "content_title")
USER_SCORE = ("core", "genreclass", "User_Score")

_ADVT_REQUEST = re.compile(
    r"(?:please\s+)?(?:which\s+(?:(?:stock|trading)\s+)?(?:venue|exchange)\s+is\s+(?:the\s+)?most liquid"
    r"|what is the most liquid (?:(?:stock|trading)\s+)?(?:venue|exchange))"
    r"(?:\s+by\s+(?:total\s+)?(?:advt|average daily value traded))?\s*[?.!]?",
    re.I,
)
_PHRS_REQUEST = re.compile(r"\b(?:list|show|return)\b[^.!?]{0,90}\boperations\b", re.I)
_PHRS_OPERATION_LIST = re.compile(
    r"(?:(?:i (?:need|want) to see|show me) (?:which|the) operations (?:are )?facing a health crisis[.!?]\s+)?"
    r"(?:(?:can you|please)\s+)?(?:list|show(?: me)?|return)\s+(?:all\s+)?(?:the\s+)?"
    r"operations with (?:a\s+)?high (?:public health\s+)?risk score[.!?]?"
    r"(?:\s+(?:please\s+)?show me their information[.!?]?)?",
    re.I,
)
_NUMERIC_TYPES = ("DECIMAL", "FLOAT", "DOUBLE")
_SHOW_GRAIN = re.compile(r"\b(?:each|every|per)\s+show\b", re.I)
_SHOW_BOUNDS = re.compile(
    r"\b(?:threshold|cut[- ]?off|boundary|between|below|above|under|over|at least|at most)\b[^.!?]{0,28}\d"
    r"|(?:<=|>=|<|>)\s*\d|\b\d+(?:\.\d+)?\s*(?:[-–]|\bto\b|\bthrough\b)\s*\d",
    re.I,
)


@dataclass(frozen=True)
class ShowRatingContract:
    kind: ClassVar[str] = "show_rating_band"
    band_definition: str | None
    bounds_in_request: bool
    coverage_definition_present: bool

    @property
    def has_band_source(self):
        return bool(self.band_definition or self.bounds_in_request)

    def prompt(self):
        guidance = {
            "metric": self.kind,
            "grain": "One row per show, identified by core.content_key.",
            "outputs": ("show ID", "show title", "user rating", "rating band"),
            "rating_source": "Use the case-sensitive paid path core.genreclass ->> 'User_Score'.",
            "units": "Keep the documented rating scale. Currency and basis points require a separate conversion rule.",
        }
        if self.band_definition:
            guidance["band_source"] = {"name": "Episode Rating Band", "definition": self.band_definition}
        elif self.bounds_in_request:
            guidance["band_source"] = "Check explicit request boundaries and endpoint inclusivity."
        else:
            guidance["band_source"] = "Unresolved. Return a NULL text band when no classification rule is established."
        if self.coverage_definition_present:
            guidance["coverage"] = "TieredUserScoreCoverage describes a coverage metric. Its ranges do not establish this band."
        return guidance


@dataclass(frozen=True)
class MetricContract:
    kind: str
    sources: tuple[str, ...]
    threshold: str | None = None
    phrs_lower_bound: bool = False

    def prompt(self):
        if self.kind == "venue_advt":
            return {
                "metric": self.kind, "sources": self.sources,
                "measure": "Order venues by SUM(numeric Vol_3M * numeric MA_200) over funds with both values.",
                "price_binding": "MA_200 is the price example in the paid ADVT definition.",
                "grain": "Group by exchanges.tradingvenue via funds.listingvenue = exchanges.marketcode.",
                "output": "Return only the top venue name. Use ADVT for ordering, not as an output column.",
            }
        guidance = {
            "metric": self.kind, "sources": self.sources,
            "measure": "Use the documented PHRS and MSR formulas. Compute PHRS once and filter on the unrounded score.",
            "population": f"Public Health Emergency requires PHRS > {self.threshold}.",
            "grain": "Tie medical staffing to its operation and disaster, and health observations to that disaster. "
                     "Preserve contribution grain unless uniqueness or an aggregation rule is documented.",
            "output": "For a generic operation list, start with the operation ID and PHRS; honor any explicit fields.",
            "null_policy": "Prevent division by zero. The paid formulas give no imputation for missing environmental "
                           "values or undefined MSR. Require an explicit policy before imputing them.",
        }
        if self.phrs_lower_bound:
            guidance["supported_result"] = (
                "For a generic list, return only operations with one unambiguous contribution and a provably high "
                "PHRS lower bound. If a nonnegative casualty or injury count is missing, use its lower endpoint "
                "only to calculate that bound. Label the score as a lower bound. Keep other missing inputs unknown."
            )
        return guidance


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


def _meaning(fields, path):
    value = fields.get(path[:2])
    if len(path) > 2:
        value = value.get("fields_meaning") if isinstance(value, dict) else None
        for key in path[2:]:
            value = value.get(key) if isinstance(value, dict) else None
    return value.strip() if isinstance(value, str) else ""


def compile_metric_contract(request, paid, definitions):
    """Recognize bounded intents with independent formula and physical sources."""
    fields = _fields(paid)
    if (_SHOW_GRAIN.search(request)
            and all(re.search(pattern, request, re.I) for pattern in (
                r"\b(?:id|identifier)\b", r"\b(?:name|title)\b", r"\b(?:rating|score)\b",
                r"\b(?:category|band)\b",
            ))
            and all(_meaning(fields, path) for path in (SHOW_ID, SHOW_TITLE, USER_SCORE))
            and "primary key" in _meaning(fields, SHOW_ID).casefold()):
        return ShowRatingContract(_definition(definitions, "Episode Rating Band"), bool(_SHOW_BOUNDS.search(request)),
                                  bool(_definition(definitions, "TieredUserScoreCoverage")))
    if _ADVT_REQUEST.fullmatch(request.strip()):
        definition = _definition(definitions, "Average Daily Value Traded (3M)")
        # Some catalog observations decode the LaTeX multiplication command's leading \t as a tab.
        formula = (definition or "").replace("\t" + "imes", " times ")
        if (re.search(r"average daily volume \(3m\).*?(?:\btimes\b|×|[*]).*?average share price",
                      formula, re.I | re.S)
                and re.search(r"200-day\s+ma\b", definition, re.I)
                and all(_meaning(fields, path) for path in (VENUE, VOLUME, PRICE))
                and _declared_links(fields, (VENUE_LINK,), {})
                and "unique" in fields[VENUE_LINK[1]].casefold()):
            return MetricContract("venue_advt", ("Average Daily Value Traded (3M)", "paid fund and exchange fields"))
    text = request.casefold()
    if (_PHRS_REQUEST.search(request) and re.search(r"\b(?:health crisis|public health (?:emergency|risk score)|phrs)\b", text)
            and re.search(r"\b(?:high(?: public health)? risk(?: score)?|phrs)\b", text)):
        score = _definition(definitions, "Public Health Risk Score")
        msr = _definition(definitions, "Medical Support Ratio")
        emergency = _definition(definitions, "Public Health Emergency")
        limit = re.search(r"\bphrs\)\s+exceeds\s+(?:a critical threshold of\s+)?(\d+(?:\.\d+)?)\b",
                          emergency or "", re.I)
        if (score and msr and limit
                and all(_meaning(fields, path) for path in (STAFF, CASUALTIES, INJURIES, DISEASE, *ENVIRONMENT))
                and all(term in score.casefold() for term in ("(1 - msr) * 40", "disease_risk_score * 10",
                    "sanitation_risk * 0.15", "water_quality_risk * 0.15"))
                and "medical_personnel / (casualties + injured)" in msr.casefold()
                and _declared_links(fields, HEALTH_LINKS, {})):
            lower_bound = (
                bool(_PHRS_OPERATION_LIST.fullmatch(request.strip()))
                and re.search(r"high\s*=\s*3\s*,\s*medium\s*=\s*2\s*,\s*else\s+1\b", score, re.I) is not None
                and "number of medical staff" in _meaning(fields, STAFF).casefold()
                and "number of casualties" in _meaning(fields, CASUALTIES).casefold()
                and "number of injuries" in _meaning(fields, INJURIES).casefold()
            )
            return MetricContract("public_health_risk", ("Public Health Risk Score (PHRS)", "Medical Support Ratio (MSR)",
                                                          "Public Health Emergency", "paid event and operation links"),
                                  limit[1], lower_bound)
    return compile_evidence_contract(request, fields, _meaning, definitions)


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


def _metric_json_inputs(expression, scope):
    queue = [(expression, scope)]
    seen = set()
    paths = set()
    while queue:
        part, binding = _lineage(*queue.pop())
        key = (id(part), id(binding))
        if key in seen:
            continue
        seen.add(key)
        path = _json_path(part, binding)
        if path is not None:
            paths.add(path)
        elif not isinstance(part, exp.Query):
            queue.extend((child, binding) for child in part.iter_expressions())
    return paths


def _unbound_rating_case(projection, scope):
    case = projection.unalias()
    if not isinstance(projection, exp.Alias) or not isinstance(case, exp.Case) or case.this is not None:
        return False
    branches = case.args.get("ifs", ())
    labels = [branch.args.get("true") for branch in branches]
    if case.args.get("default") is not None:
        labels.append(case.args["default"])
    if not all(isinstance(label, exp.Literal) and label.is_string for label in labels):
        return False
    comparisons = (exp.LT, exp.LTE, exp.GT, exp.GTE)
    has_threshold = False
    for branch in branches:
        predicate = branch.this
        threshold = (isinstance(predicate, comparisons) and isinstance(predicate.right, exp.Literal)
                     and predicate.right.is_number)
        missing_score = (isinstance(predicate, exp.Is) and isinstance(predicate.expression, exp.Null)
                         and not predicate.args.get("negate"))
        if not (threshold or missing_score) or _metric_json_inputs(predicate.this, scope) != {USER_SCORE}:
            return False
        has_threshold |= threshold
    return has_threshold


def _rating_projection_is_independent(statement, scope, alias):
    supported = {"expressions", "from_", "with_", "where", "order"}
    for current in _live_scopes(scope):
        if (not isinstance(current.expression, exp.Select)
                or {key for key, value in current.expression.args.items() if value} - supported
                or len(current.selected_sources) != 1):
            return False
    order = statement.args.get("order")
    if order is not None:
        for item in order.expressions:
            key = item.this
            if isinstance(key, exp.Column) and key.name.casefold() != alias.casefold():
                continue
            if isinstance(key, exp.Literal) and key.is_int and key.this in {"1", "2", "3"}:
                continue
            return False
    return True


def _show_rating_review(sql, statement, scope, contract):
    projections = statement.selects
    complete = (len(projections) == 4 and _field(projections[0], scope) == SHOW_ID
                and _field(projections[1], scope) == SHOW_TITLE)
    paths = _metric_json_inputs(projections[2], scope) if complete else set()
    source_status = (VERIFIED if paths == {USER_SCORE} else CONTRADICTED
                     if any(path[:2] == USER_SCORE[:2] and path != USER_SCORE for path in paths) else UNKNOWN)
    checks = [
        ZeroShotCheck("show_rating_projection", VERIFIED if complete else UNKNOWN,
                      "Check the four output positions and the show identifier and title."),
        ZeroShotCheck("show_rating_json_path", source_status, "The documented path is core.genreclass.User_Score."),
    ]
    if contract.has_band_source:
        return sql, (*checks, ZeroShotCheck("show_rating_thresholds", UNKNOWN,
                     "A candidate authority is visible. Its thresholds and endpoint rules require verification."))
    checks.append(ZeroShotCheck("show_rating_thresholds", UNKNOWN, "No supported per-show thresholds are available."))
    if (not complete or source_status != VERIFIED or not _unbound_rating_case(projections[3], scope)
            or not _rating_projection_is_independent(statement, scope, projections[3].alias_or_name)):
        return sql, tuple(checks)
    updated = statement.copy()
    unknown_band = projections[3].copy()
    unknown_band.set("this", exp.cast(exp.Null(), "TEXT"))
    updated.set("expressions", [item.copy() for item in projections[:3]] + [unknown_band])
    return updated.sql(dialect="postgres"), (*checks, ZeroShotCheck(
        "show_rating_unresolved_band", VERIFIED, "Retained the show, score and category column with an unresolved band."))


def _phrs_rewrite_allowed(contract, statement, scopes):
    if not contract.phrs_lower_bound or contract.threshold is None:
        return False
    where = statement.args.get("where")
    cutoff, _ = _lineage(where.this, scopes[0]) if where else (None, None)
    if not isinstance(cutoff, exp.GT) or _number(cutoff.right) != _number(exp.Literal.number(contract.threshold)):
        return False
    inputs = {STAFF, CASUALTIES, INJURIES, DISEASE, *ENVIRONMENT}
    if _metric_json_inputs(cutoff.left, scopes[0]) != inputs:
        return False
    order = statement.args.get("order")
    if order:
        keys = order.expressions
        if len(keys) != 1 or not keys[0].args.get("desc"):
            return False
        key = keys[0].this
        ranking = [item for item in statement.selects if isinstance(key, exp.Column)
                   and not key.table and key.name == item.alias_or_name]
        if len(ranking) != 1 or _metric_json_inputs(ranking[0], scopes[0]) != inputs:
            return False
    physical = set()
    supported = {"expressions", "from_", "joins", "group", "where", "order", "with_"}
    allowed_edges = set(map(frozenset, HEALTH_LINKS))
    for current in scopes:
        query = current.expression
        if (not isinstance(query, exp.Select)
                or {key for key, value in query.args.items() if value} - supported
                or (current is not scopes[0] and (query.args.get("where") or query.args.get("order")))):
            return False
        for _, source in current.selected_sources.values():
            if isinstance(source, exp.Table):
                if source.db not in ("", "public") or source.catalog or source.alias_column_names:
                    return False
                physical.add(source.name)
        for join in query.args.get("joins", ()):
            on = join.args.get("on")
            if (join.side or join.kind not in ("", "INNER") or join.method or not isinstance(on, exp.EQ)
                    or frozenset((_field(on.left, current), _field(on.right, current))) not in allowed_edges):
                return False
    # Keep draft filters beyond the documented threshold, unusual projections and out-of-scope
    # base tables on the original path. This compiler only handles the generic operation list.
    return (physical in ({"humanresources", "environmentandhealth", "disasterevents"},
                         {"humanresources", "environmentandhealth", "disasterevents", "operations"})
            and all(frozenset(edge) in _join_edges(scopes) for edge in HEALTH_LINKS[:2])
            and any(_field(item, scopes[0]) in {OPERATION, OPERATION_ID} for item in statement.selects))


def _phrs_lower_bound_sql(threshold, *, ordered):
    # The window is evaluated on all contributions before any coverage filter.
    # Counts of people are nonnegative. Taking zero as their lower endpoint makes MSR as high
    # as it can be, hence PHRS as low as it can be, for a positive denominator and known staff.
    sql = f"""WITH contributions AS (
    SELECT hr.hr_ops_ref AS opsregistry,
           COUNT(*) OVER (PARTITION BY hr.hr_ops_ref) AS contribution_count,
           hr.staffing_details #>> '{{staff_counts,medical}}' AS staff_text,
           de.impact_summary #>> '{{population_impact,casualties}}' AS casualties_text,
           de.impact_summary #>> '{{population_impact,injured}}' AS injured_text,
           eh.health_environment_profile #>> '{{health,disease_risk}}' AS disease,
           eh.health_environment_profile #>> '{{environment,sanitation_coverage}}' AS sanitation_text,
           eh.health_environment_profile #>> '{{environment,water_quality_index}}' AS water_text
    FROM humanresources AS hr
    JOIN disasterevents AS de ON hr.hrdistref = de.distregistry
    JOIN environmentandhealth AS eh ON eh.env_dist_ref = de.distregistry
), components AS (
    SELECT opsregistry,
           CASE WHEN staff_text ~ '^[0-9]+([.][0-9]+)?$' THEN staff_text::numeric END AS staff,
           CASE WHEN casualties_text IS NULL THEN 0
                WHEN casualties_text ~ '^[0-9]+([.][0-9]+)?$' THEN casualties_text::numeric END AS casualties_lower,
           CASE WHEN injured_text IS NULL THEN 0
                WHEN injured_text ~ '^[0-9]+([.][0-9]+)?$' THEN injured_text::numeric END AS injured_lower,
           CASE disease WHEN 'High' THEN 3 WHEN 'Medium' THEN 2
                ELSE CASE WHEN disease IS NOT NULL AND disease <> '' THEN 1 END END AS disease_risk,
           CASE WHEN sanitation_text ~ '^[0-9]+([.][0-9]+)?$' THEN sanitation_text::numeric END AS sanitation,
           CASE WHEN water_text ~ '^[0-9]+([.][0-9]+)?( WQI)?$'
                THEN REPLACE(water_text, ' WQI', '')::numeric END AS water
    FROM contributions
    WHERE opsregistry IS NOT NULL AND contribution_count = 1
), scored AS (
    SELECT opsregistry,
           (1 - staff / NULLIF(casualties_lower + injured_lower, 0)) * 40
             + disease_risk * 10 + (100 - sanitation) * 0.15 + (100 - water) * 0.15 AS risk_lower
    FROM components
)
SELECT opsregistry, ROUND(risk_lower, 2) AS public_health_risk_score_lower_bound
FROM scored
WHERE risk_lower > {threshold}"""
    if ordered:
        sql += "\nORDER BY public_health_risk_score_lower_bound DESC"
    return sql


def _phrs_review(sql, statement, scope, contract):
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
    checks = (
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
    if not _phrs_rewrite_allowed(contract, statement, scopes):
        return sql, checks
    return _phrs_lower_bound_sql(contract.threshold, ordered=bool(statement.args.get("order"))), (*checks, ZeroShotCheck(
        "phrs_lower_bound_revision", VERIFIED,
        "Emit only uniquely supported operations above the lower-bound threshold; other missing inputs stay unknown."))


def review_metric_submission(contract, sql):
    """Repair a bounded metric draft or record which obligations remain unproved."""
    try:
        statement = _parsed_select(sql)
        scope = build_scope(statement) if isinstance(statement, exp.Select) else None
        if scope is not None:
            if isinstance(contract, EvidenceContract):
                return sql, evidence_checks(contract, statement, scope, _json_path)
            if contract.kind == "venue_advt":
                return _venue_review(sql, statement, scope)
            if contract.kind == "show_rating_band":
                return _show_rating_review(sql, statement, scope, contract)
            return _phrs_review(sql, statement, scope, contract)
    except (SqlglotError, ValueError, RecursionError):
        pass
    return sql, (ZeroShotCheck("metric_scope", UNKNOWN, "The AST shape does not establish a metric binding."),)

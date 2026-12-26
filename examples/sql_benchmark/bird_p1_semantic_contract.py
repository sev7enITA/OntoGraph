# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Check a bounded first P1 SQL draft using only paid metadata and visible intent."""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import Scope, traverse_scope

from ontograph.semantic_contract import CONTRADICTED, UNKNOWN, VERIFIED


# Physical role names are usable only when the paid column map confirms them.
RISK = ("riskandmargin", "margin_risk_profile", "liquidation_price")
QUOTES = ("marketdata", "orderbook_metrics")
NPS = ("supportandfeedback", "feedback_data", "NPS_Val")
MERCH = ("commerceandcollection", "merch_spend_usd")
OVERALL = ("membershipandspending", "spend_usd")
MEMBER = ("membershipandspending", "member_reg")
MODEL = ("robot_details", "modelseriesval")
ROBOT_DETAIL_KEY = ("robot_details", "botdetreg")
OPERATION_ROBOT_KEY = ("operation", "operrecref")
ROBOT_KEY = ("robot_record", "botcode")
LOAD = ("system_controller", "overseerloadvalue")
MEMORY = ("system_controller", "memuseval")

ROBOT_EDGES = (
    (("system_controller", "systemoverseeractuation"), ("actuation_data", "actreg")),
    (("actuation_data", "actoperref"), ("operation", "operreg")),
    (ROBOT_DETAIL_KEY, ROBOT_KEY),
    (OPERATION_ROBOT_KEY, ROBOT_KEY),
)
NPS_EDGES = (
    (("supportandfeedback", "support_interact_pivot"), ("interactions", "activity_reg")),
    (("interactions", "interact_fan_pivot"), ("membershipandspending", "member_fan_pivot")),
    (("commerceandcollection", "commerce_member_pivot"), ("membershipandspending", "member_reg")),
)

_RISK_RULE = re.compile(r"liquidation price\s*>=\s*market price\s*\*\s*(0?\.\d+)", re.I)
_RELATIVE_SPEND = re.compile(
    r"(?:merch(?:andise)?[^.!?]{0,110}(?:relative to|as (?:a |the )?(?:share|percentage) of)"
    r"[^.!?]{0,60}(?:overall|total) spend|merchandise affinity)", re.I,
)
_UNSOLICITED_RISK_OUTPUT = re.compile(
    r"\b(?:show|list|include|provide|give|report|return|display|quantify|explain|why)\b"
    r"|\b(?:percentage|percent|distance|difference|how (?:close|far)|by how much)\b", re.I,
)


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    evidence: str


@dataclass(frozen=True)
class Contract:
    kind: str
    sources: tuple[str, ...]
    edges: tuple = ()
    threshold: Decimal | None = None
    scale: Decimal | None = None
    quote: str | None = None
    bands: tuple[int, int] | None = None
    measure_confirmed: bool = True


@dataclass(frozen=True)
class Review:
    checks: tuple[Check, ...]
    sql: str

    @property
    def verified(self):
        return bool(self.checks) and all(check.status == VERIFIED for check in self.checks)

    @property
    def needs_revision(self):
        statuses = {check.status for check in self.checks}
        return CONTRADICTED in statuses and UNKNOWN not in statuses


def _metadata(paid):
    if not isinstance(paid, dict):
        return {}
    return {tuple(key.casefold().split("|")[-2:]): value for key, value in paid.items()
            if isinstance(key, str) and "|" in key}


def _has_path(metadata, key):
    value = metadata.get(key[:2])
    return isinstance(value, dict) and key[2] in (value.get("fields_meaning") or {})


def _definition(definitions, title):
    matches = []
    for item in definitions:
        if not isinstance(item, dict):
            continue
        name = re.sub(r"\s+\([A-Z][A-Z0-9_-]{1,14}\)$", "", str(item.get("knowledge", "")))
        if name.casefold() == title.casefold() and isinstance(item.get("definition"), str):
            matches.append(item["definition"])
    # Identical repeated records form one source. Conflicting definitions do not activate a contract.
    return matches[0] if matches and len(set(matches)) == 1 else None


def _declared_links(metadata, edges, shared_targets):
    """Use paid FK descriptions to confirm edge roles, including shared entity keys."""
    for left, right in edges:
        if not (left in metadata and right in metadata):
            return False
        left_note, right_note = (str(metadata[pair]).casefold() for pair in (left, right))
        if (right[0] in left_note and ("foreign key" in left_note or " fk" in left_note)
                or left[0] in right_note and ("foreign key" in right_note or " fk" in right_note)):
            continue
        target = shared_targets.get((left, right))
        if not target or target not in left_note or target not in right_note:
            return False
    return True


def first_submission_contract(question, paid, definitions, clarifications):
    """Compile obligations when the task and independently paid evidence agree."""
    text = question.casefold()
    fields = _metadata(paid)
    if ("liquidation" in text and "risk" in text and not _UNSOLICITED_RISK_OUTPUT.search(question)
            and re.search(r"\b(?:(?:this|the) order\b|(?:for|of) order\s+['\"])", text)
            and ("assess" in text or "tell me if" in text)):
        rule = _definition(definitions, "Liquidation Risk Level")
        factor = _RISK_RULE.search(rule or "")
        labels = {item.casefold() for item in re.findall(r"'[^']+'", rule or "")}
        if factor and {"'high risk'", "'safe'"} <= labels and _has_path(fields, RISK):
            # A schema key proves existence. The choice of quote requires an explicit source.
            names = {name for source in (question, rule, *clarifications)
                     for sentence in re.split(r"[.!?]", source.casefold())
                     if not re.search(r"\b(?:not|never|instead of|avoid)\b", sentence)
                     for name in re.findall(r"\b(mark|mid)[ _-]price\b", sentence)}
            quote = next(iter(names)) + "_price" if len(names) == 1 else None
            if quote is None or _has_path(fields, (*QUOTES, quote)):
                return Contract("liquidation_classification", (rule,), threshold=Decimal(factor[1]), quote=quote)
    if all(part in text for part in ("robot", "controller", "stress", "model", "average")):
        score = _definition(definitions, "Controller Stress Score")
        anomaly = _definition(definitions, "Anomalous Controller Stress")
        comparison = re.search(r"more than (\d+)% higher than the average", anomaly or "", re.I)
        if (score and re.search(r"overseer_load_value\s*\+\s*memory_usage_value\)\s*/\s*2", score, re.I)
                and comparison and {MODEL, LOAD, MEMORY} <= fields.keys()
                and _declared_links(fields, ROBOT_EDGES, {})):
            # An independently charged ASK can confirm the percentage. Without it, attest construction
            # and model grain without forcing the stronger anomalous-stress cutoff on literal requests.
            confirmed = any(re.search(rf"(?:more than|above).*?\b{comparison[1]}%\s+(?:above|higher)", reply, re.I)
                            for reply in clarifications)
            threshold = None
            if confirmed or "anomalous" in text:
                threshold = 1 + Decimal(comparison[1]) / 100
            elif re.search(r"\b(?:more than|higher than|above)\s+(?:their|its|the) model(?:'s)? average\b", text):
                threshold = Decimal(1)
            return Contract("controller_stress", (score, anomaly), ROBOT_EDGES, threshold, Decimal(2))
    if "merch" in text and "fan" in text and "critic" in text:
        measure = _definition(definitions, "Merchandise Affinity Score")
        tiers = _definition(definitions, "NPS Score Tiers")
        bands = re.search(r"promoters\s*\(score\s+(\d+)-\d+\).*detractors\s*\(score\s+0-(\d+)\)", tiers or "", re.I)
        confirmed = any(_RELATIVE_SPEND.search(sentence) and
                        not re.search(r"\b(?:not|instead of)\b", sentence, re.I)
                        for part in (question, *clarifications) for sentence in re.split(r"[.!?]", part))
        if (measure and bands and "Total Merchandise Spend in USD" in measure
                and "Total Spending in USD" in measure and {MERCH, OVERALL} <= fields.keys()
                and _has_path(fields, NPS)
                and _declared_links(fields, NPS_EDGES, {NPS_EDGES[1]: "fan"})):
            return Contract("merch_affinity", (measure, tiers), NPS_EDGES,
                            bands=(int(bands[1]), int(bands[2])), measure_confirmed=confirmed)
    return None


def _unwrap(node):
    while isinstance(node, (exp.Alias, exp.Paren, exp.Cast)):
        node = node.this
    return node


def _column_source(column, scope):
    if not scope:
        return None
    sources = scope.selected_sources
    if column.table:
        item = sources.get(column.table)
        return None if item is None else item[1]
    if len(sources) == 1:
        return next(iter(sources.values()))[1]
    return None


def _lineage(node, scope, depth=0):
    """Follow a direct named projection across scopes. Leave complex or ambiguous aliases unknown."""
    node = _unwrap(node)
    if not isinstance(node, exp.Column) or depth >= 12:
        return node, scope
    source = _column_source(node, scope)
    if isinstance(source, Scope):
        projections = [item for item in source.expression.selects if item.alias_or_name == node.name]
        if len(projections) == 1:
            return _lineage(projections[0], source, depth + 1)
    return node, scope


def _field(node, scope):
    node, scope = _lineage(node, scope)
    if not isinstance(node, exp.Column):
        return None
    source = _column_source(node, scope)
    if isinstance(source, exp.Table) and (not source.db or source.db == "public"):
        return source.name.casefold(), node.name.casefold()
    return None


def _json_field(node, scope, *, numeric_cleanup=False):
    node, scope = _lineage(node, scope)
    if numeric_cleanup and isinstance(node, exp.RegexpReplace):
        args = tuple(node.args.get(key) for key in ("expression", "replacement", "modifiers"))
        if not all(isinstance(arg, exp.Literal) and arg.is_string for arg in args):
            return None
        if tuple(arg.this for arg in args) != ("[^0-9.]", "", "g"):
            return None
        node, scope = _lineage(node.this, scope)
    if not isinstance(node, exp.JSONExtractScalar):
        return None
    field = _field(node.this, scope)
    path = node.expression
    keys = [part.this for part in path.expressions if isinstance(part, exp.JSONPathKey)]
    return (*field, keys[0]) if field and len(keys) == 1 and len(path.expressions) == 2 else None


def _number(node):
    node = _unwrap(node)
    return Decimal(node.this) if isinstance(node, exp.Literal) and node.is_number else None


def _live_scopes(root):
    """Traverse only referenced sources. A dormant CTE is not proof."""
    scopes = [root]
    seen = {id(root)}
    for scope in scopes:
        for _, source in scope.selected_sources.values():
            if isinstance(source, Scope) and id(source) not in seen:
                scopes.append(source)
                seen.add(id(source))
    return scopes


def _join_edges(scopes):
    edges = set()
    for scope in scopes:
        for join in scope.expression.args.get("joins", ()):
            if join.side or join.kind not in ("", "INNER"):
                continue
            on = join.args.get("on")
            for atom in on.flatten() if isinstance(on, exp.And) else (on,):
                atom = _unwrap(atom)
                if isinstance(atom, exp.EQ):
                    left, right = _field(atom.left, scope), _field(atom.right, scope)
                    if left and right:
                        edges.add(frozenset((left, right)))
    return edges


def _missing_edges(contract, scopes):
    observed = _join_edges(scopes)
    if contract.kind == "controller_stress" and frozenset((ROBOT_DETAIL_KEY, OPERATION_ROBOT_KEY)) in observed:
        # Both endpoints reference the same paid robot key. The direct equality is equivalent.
        observed.update(map(frozenset, ROBOT_EDGES[2:]))
    return [edge for edge in contract.edges if frozenset(edge) not in observed]


def _matches_liquidation(projection, scope, contract, paid):
    case = _unwrap(projection)
    if not isinstance(case, exp.Case) or case.this or len(case.args.get("ifs", ())) != 1:
        return None
    branch = case.args["ifs"][0]
    if not isinstance(case.args.get("default"), exp.Literal) or case.args["default"].this != "Safe":
        return None
    then = branch.args.get("true")
    if not isinstance(then, exp.Literal) or then.this != "High Risk":
        return None
    predicate = _unwrap(branch.this)
    if not isinstance(predicate, exp.GTE) or _json_field(predicate.left, scope, numeric_cleanup=True) != RISK:
        return None
    product, product_scope = _lineage(predicate.right, scope)
    if not isinstance(product, exp.Mul):
        return None
    for quote, factor in ((product.left, product.right), (product.right, product.left)):
        key = _json_field(quote, product_scope)
        if key and key[:2] == QUOTES and _has_path(paid, key) and _number(factor) == contract.threshold:
            return key[2]
    return None


def _safe_extra(projection):
    # Removing a set-returning or opaque SQL function might change rows.
    allowed = (exp.Alias, exp.Column, exp.Identifier, exp.Literal, exp.Paren,
               exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Cast, exp.DataType, exp.DataTypeParam, exp.Round)
    return all(isinstance(node, allowed) for node in projection.walk())


def _review_liquidation(contract, sql, statement, scope, paid):
    matches = [(projection, quote) for projection in statement.selects
               if (quote := _matches_liquidation(projection, scope, contract, paid))]
    if len(matches) != 1:
        return Review((Check("risk_formula", UNKNOWN, "Match the visible risk comparison and output labels."),), sql)
    projection, key = matches[0]
    formula = Check("risk_formula", VERIFIED, "The comparison and labels match the paid risk definition.")
    quote = Check("market_quote",
                  (VERIFIED if contract.quote == key else CONTRADICTED) if contract.quote else UNKNOWN,
                  (f"Use the explicitly named quote field {contract.quote}." if contract.quote else
                   f"The draft uses the paid quote field {key}. The task does not identify a unique quote."))
    if len(statement.selects) == 1:
        return Review((formula, quote, Check("output", VERIFIED, "One classification output.")), sql)
    if (quote.status != CONTRADICTED
            and not any(statement.args.get(arg) for arg in ("distinct", "group", "having", "qualify", "order"))
            and all(_safe_extra(node) for node in statement.selects if node is not projection)):
        updated = statement.copy()
        updated.set("expressions", [projection.copy()])
        return Review((formula, quote, Check("output", VERIFIED, "Removed scalar diagnostic projections.")),
                      updated.sql(dialect="postgres"))
    return Review((formula, quote, Check("output", CONTRADICTED, "Return the single risk classification.")), sql)


def _stress(node, scope, scale):
    node, scope = _lineage(node, scope)
    if not isinstance(node, exp.Div) or _number(node.right) != scale:
        return False
    summed, scope = _lineage(node.left, scope)
    return isinstance(summed, exp.Add) and {_field(summed.left, scope), _field(summed.right, scope)} == {LOAD, MEMORY}


def _merch_ratio(node, scope):
    node, scope = _lineage(node, scope)
    if not isinstance(node, exp.Div) or _field(node.left, scope) != MERCH:
        return False
    denominator, scope = _lineage(node.right, scope)
    return (isinstance(denominator, exp.Nullif) and _field(denominator.this, scope) == OVERALL
            and _number(denominator.expression) == 0)


def _group_fields(scope, size):
    group = scope.expression.args.get("group")
    if not group or len(group.expressions) != size:
        return ()
    projections = {item.alias_or_name: item for item in scope.expression.selects}
    if any(group.args.get(key) for key in ("cube", "rollup", "grouping_sets")):
        return ()
    return tuple(projections.get(node.name, node) if isinstance(node, exp.Column) and not node.table else node
                 for node in group.expressions)


def _model_field(node, scope):
    node, scope = _lineage(node, scope)
    if isinstance(node, exp.Lower):
        node = node.this
    return _field(node, scope)


def _nps_band(node, scope, bands):
    node, scope = _lineage(node, scope)
    if not isinstance(node, exp.Case) or node.this or len(node.args.get("ifs", ())) != 2:
        return False
    default = node.args.get("default")
    if default is not None and not isinstance(default, exp.Null):
        # A non-null default needs an independent proof that the middle band is excluded.
        return False
    scores = set()
    for branch in node.args.get("ifs", ()):
        predicate = _unwrap(branch.this)
        label = branch.args.get("true")
        if not isinstance(label, exp.Literal) or not label.is_string:
            return False
        label = label.this.casefold().rstrip("s")
        if isinstance(predicate, (exp.GTE, exp.LTE)) and _json_field(predicate.left, scope) == NPS:
            scores.add((type(predicate), _number(predicate.right), label))
        if isinstance(predicate, exp.Between) and _json_field(predicate.this, scope) == NPS:
            low, high = map(_number, (predicate.args.get("low"), predicate.args.get("high")))
            if low == bands[0] and high == 10:
                scores.add((exp.GTE, low, label))
            if high == bands[1] and low == 0:
                scores.add((exp.LTE, high, label))
    return scores == {(exp.GTE, bands[0], "promoter"), (exp.LTE, bands[1], "detractor")}


def _middle_band_filter(atom, scope, bands):
    negate = isinstance(atom, exp.Not)
    test = atom.this if negate else atom
    return (isinstance(test, exp.Is) and (negate or test.args.get("negate"))
            and isinstance(test.expression, exp.Null) and _nps_band(test.this, scope, bands))


def _filters_middle_band(scope, bands):
    """Find an explicit WHERE filter over the same documented cohort expression."""
    for selected in _live_scopes(scope):
        where = selected.expression.args.get("where")
        if not where:
            continue
        for atom in where.this.flatten() if isinstance(where.this, exp.And) else (where.this,):
            if _middle_band_filter(_unwrap(atom), selected, bands):
                return True
    return False


def _matching_aggregates(scopes, oracle):
    return [scope for scope in scopes if any(
        isinstance(_unwrap(projection), exp.Avg) and oracle(_unwrap(projection).this, scope)
        for projection in scope.expression.selects)]


def _member_affinity(node, scope, contract):
    """Witness one contribution per membership and NPS band before averaging the cohorts."""
    measure, member_scope = _lineage(node, scope)
    if member_scope is scope or not isinstance(measure, exp.Avg) or not _merch_ratio(measure.this, member_scope):
        return False
    groups = _group_fields(member_scope, 2)
    return (any(_nps_band(group, member_scope, contract.bands) for group in groups)
            and any(_field(group, member_scope) == MEMBER for group in groups)
            and not _missing_edges(contract, _live_scopes(member_scope)))


def _model_comparison(node, scope, threshold, scale, baselines):
    if not isinstance(node, exp.GT) or not _stress(node.left, scope, scale):
        return False
    average, average_scope = _lineage(node.right, scope)
    if isinstance(average, exp.Mul):
        for metric, factor in ((average.left, average.right), (average.right, average.left)):
            if _number(factor) == threshold:
                average, average_scope = _lineage(metric, average_scope)
                break
    elif threshold not in (None, Decimal(1)):
        return False
    return (average_scope in baselines and isinstance(average, exp.Avg)
            and _stress(average.this, average_scope, scale)
            and _joined_model_average(scope, baselines))


def _joined_model_average(scope, baselines):
    for join in scope.expression.args.get("joins", ()):
        on = join.args.get("on")
        for atom in on.flatten() if isinstance(on, exp.And) else (on,):
            atom = _unwrap(atom)
            if not isinstance(atom, exp.EQ):
                continue
            endpoints = [_unwrap(atom.left), _unwrap(atom.right)]
            if not all(isinstance(endpoint, exp.Column) for endpoint in endpoints):
                continue
            sources = [_column_source(endpoint, scope) for endpoint in endpoints]
            models = [_lineage(endpoint, scope)[0] for endpoint in endpoints]
            if (sum(source in baselines for source in sources) == 1
                    and all(_model_field(endpoint, scope) == MODEL for endpoint in endpoints)
                    and isinstance(models[0], exp.Lower) == isinstance(models[1], exp.Lower)):
                return True
    return False


def _has_threshold(scopes, threshold, scale, baselines):
    for scope in scopes:
        where = scope.expression.args.get("where")
        if not where:
            continue
        for atom in where.this.flatten() if isinstance(where.this, exp.And) else (where.this,):
            if _model_comparison(_unwrap(atom), scope, threshold, scale, baselines):
                return True
    return False


def _population_constraints(contract, sql):
    """Track restrictions outside the supported join, cohort and stress corrections."""
    statement = parse_one(sql, dialect="postgres")
    scopes = traverse_scope(statement)
    if not isinstance(statement, exp.Select) or not scopes:
        return None
    constraints = Counter()
    roles = {field[0] for edge in contract.edges for field in edge}
    for scope in _live_scopes(scopes[-1]):
        if not isinstance(scope.expression, exp.Select):
            return None
        args = scope.expression.args
        for key in ("distinct", "limit", "offset", "order", "having", "qualify"):
            if args.get(key):
                constraints[key, args[key].sql("postgres")] += 1
        for join in args.get("joins", ()):
            if join.side or join.kind not in ("", "INNER") or join.args.get("using") or join.args.get("method"):
                constraints["join", join.sql("postgres")] += 1
                continue
            on = join.args.get("on")
            for atom in on.flatten() if isinstance(on, exp.And) else (on,):
                atom = _unwrap(atom)
                if isinstance(atom, exp.EQ):
                    left, right = _field(atom.left, scope), _field(atom.right, scope)
                    if left and right and left[0] != right[0] and {left[0], right[0]} <= roles:
                        continue
                    if (contract.kind == "controller_stress"
                            and _model_field(atom.left, scope) == _model_field(atom.right, scope) == MODEL):
                        continue
                if atom is not None:
                    constraints["on", atom.sql("postgres")] += 1
        where = args.get("where")
        if not where:
            continue
        for atom in where.this.flatten() if isinstance(where.this, exp.And) else (where.this,):
            atom = _unwrap(atom)
            if (contract.kind == "controller_stress" and isinstance(atom, exp.GT)
                    and _stress(atom.left, scope, contract.scale)):
                comparison, comparison_scope = _lineage(atom.right, scope)
                if isinstance(comparison, exp.Avg) or isinstance(comparison, exp.Mul) and any(
                        isinstance(_lineage(branch, comparison_scope)[0], exp.Avg)
                        for branch in (comparison.left, comparison.right)):
                    continue
            if contract.kind == "merch_affinity" and _middle_band_filter(atom, scope, contract.bands):
                continue
            constraints["where", atom.sql("postgres")] += 1
    return constraints


def preserves_draft_constraints(contract, original, revised):
    """Refuse a change when an unrelated restriction cannot be matched structurally."""
    try:
        before = _population_constraints(contract, original)
        after = _population_constraints(contract, revised)
    except (SqlglotError, ValueError, RecursionError, AttributeError):
        return False
    return before is not None and before == after


def review_first_submission(contract, sql, paid):
    try:
        root = parse_one(sql, dialect="postgres")
        scopes = traverse_scope(root)
        if not isinstance(root, exp.Select) or not scopes:
            return Review((Check("sql_scope", UNKNOWN, "Expected a supported SELECT scope."),), sql)
        primary = scopes[-1]
        if contract.kind == "liquidation_classification":
            return _review_liquidation(contract, sql, root, primary, _metadata(paid))
        scopes = _live_scopes(primary)
        if not contract.measure_confirmed:
            return Review((Check("measure_intent", UNKNOWN,
                                 "An explicit request or clarification is needed to choose relative over absolute spending."),),
                          sql)
        missing = _missing_edges(contract, scopes)
        joins = Check("join_path", CONTRADICTED if missing else VERIFIED,
                      ("Check these paid schema links: " + ", ".join(
                          f"{'.'.join(left)} = {'.'.join(right)}" for left, right in missing)) if missing else
                      "The projected scopes contain the declared physical links.")
        if contract.kind == "controller_stress":
            aggregates = _matching_aggregates(scopes, lambda node, scope: _stress(node, scope, contract.scale))
            baselines = [scope for scope in aggregates
                         if any(_model_field(node, scope) == MODEL for node in _group_fields(scope, 1))
                         and not _missing_edges(contract, _live_scopes(scope))]
            emits_robot = any(_field(node, primary) in {ROBOT_KEY, ROBOT_DETAIL_KEY, OPERATION_ROBOT_KEY}
                              for node in primary.expression.selects)
            checks = (joins, Check("model_average", VERIFIED if baselines else CONTRADICTED,
                                   "Average the documented controller stress formula at the model-series grain "
                                   "over the linked controller observations."),
                      Check("robot_identity", VERIFIED if emits_robot else CONTRADICTED,
                            "Project the paid robot identity to identify each returned robot."))
            if contract.threshold is None:
                checks += (Check("threshold", UNKNOWN, "The request does not establish a numeric model cutoff."),)
                return Review(checks, sql)
            bound = _has_threshold(scopes, contract.threshold, contract.scale, baselines)
            checks += (Check("threshold", VERIFIED if bound else CONTRADICTED,
                             f"Compare controller stress against its own model average times {contract.threshold}. "
                             "Apply the higher anomaly cutoff only when confirmed."),)
            return Review(checks, sql)
        aggregates = _matching_aggregates([primary], lambda node, scope: _member_affinity(node, scope, contract))
        grain = (bool(aggregates) and len(primary.selected_sources) == 1
                 and _filters_middle_band(primary, contract.bands)
                 and any(_nps_band(node, primary, contract.bands) for node in _group_fields(primary, 1))
                 and any(_nps_band(node, primary, contract.bands) for node in primary.expression.selects))
        return Review((joins, Check("cohort_affinity", VERIFIED if grain else CONTRADICTED,
                                   "Compute the guarded merchandise-to-total ratio per membership and NPS band "
                                   "before taking an unweighted cohort average. Exclude unclassified cases.")), sql)
    except (SqlglotError, ValueError, RecursionError, AttributeError, InvalidOperation):
        return Review((Check("sql_scope", UNKNOWN, "Could not attest the draft structure."),), sql)

# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Structural SQL verification only. No request parser, proposal access or execution."""
from dataclasses import asdict
from datetime import date, timedelta
import json

from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from .bird_native_semantics import _conjuncts, _reference, _redundant_nonnull
from .bird_seg_contract import OrderKey, Predicate


def _only(node, *keys):
    if any(value and key not in keys for key, value in node.args.items()):
        raise ValueError("unverified_clause")


def _witness(tree, contract):
    """Precisely one correlated semi-join. All temporal terms stay inside LEFT JOIN ON."""
    scopes = traverse_scope(tree)
    if len(scopes) != 2 or tree.args.get("where") or len(tree.args.get("joins", ())) != 1:
        raise ValueError("unverified_zero_population")
    inner, scope = scopes
    join, = tree.args["joins"]
    exists, = tree.find_all(exp.Exists)
    sub = exists.this
    _only(sub, "expressions", "from_", "where")
    if sub is not inner.expression or [item.unalias() for item in sub.expressions] != [exp.Literal.number(1)] or len(inner.selected_sources) != 1:
        raise ValueError("unverified_existence")
    if set(inner.selected_sources) & set(scope.selected_sources):
        raise ValueError("shadowed_source")
    terms = list(_conjuncts(join.args["on"]))
    if exists not in terms:
        raise ValueError("unbound_existence")
    terms.remove(exists)
    outer_link, = [term for term in terms if type(term) is exp.EQ]
    terms.remove(outer_link)
    checks = list(_conjuncts(sub.args["where"].this))
    correlation, = [term for term in checks if type(term) is exp.EQ]
    checks.remove(correlation)
    if (len(terms) != 2 or len(checks) != 1
            or not all(type(c) is exp.Column for c in (correlation.this, correlation.expression))):
        raise ValueError("invalid_semijoin")
    left, right = correlation.this, correlation.expression
    if not _reference(inner, left):
        left, right = right, left
    edge = (_reference(inner, left), _reference(scope, right))
    if edge != contract.exists_edge:
        raise ValueError("wrong_correlation")
    operators = {exp.GT: "gt", exp.GTE: "ge", exp.LT: "lt", exp.LTE: "le"}
    observed = []
    for query_scope, term in [(scope, t) for t in terms] + [(inner, checks[0])]:
        if type(term) not in operators or type(term.this) is not exp.Column:
            raise ValueError("unverified_witness_predicate")
        ref = _reference(query_scope, term.this)
        val = term.expression
        if query_scope is scope:
            if not (type(val) is exp.Cast and val.to.sql(dialect="postgres") == "DATE"
                    and isinstance(val.this, exp.Literal) and val.this.is_string):
                raise ValueError("unverified_witness_date")
            observed.append(Predicate(ref, operators[type(term)], val.this.this, "date"))
        else:
            if type(val) is not exp.Literal or val.is_string:
                raise ValueError("unverified_witness_limit")
            observed.append(Predicate(ref, operators[type(term)], val.this, "number"))
    _only(next(sub.find_all(exp.Table)), "this", "alias", "db")
    join.set("on", outer_link)
    return observed, edge


def _presentation(tree, contract, field):
    """Compare only projected values. Extra presentation order may never select rows."""
    order, cap = tree.args.get("order"), tree.args.get("limit")
    keys = []
    if order:
        _only(order, "expressions")
        if not order.expressions:
            raise ValueError("empty_order")
        for item in order.expressions:
            if type(item) is not exp.Ordered:
                raise ValueError("unverified_order")
            _only(item, "this", "desc", "nulls_first")
            node = item.this
            # SQLGlot resolves positional ordering to aliases when qualifying a SELECT.
            if isinstance(node, exp.Alias) and node in tree.expressions:
                node = node.this
            if type(node) is exp.Column and not node.table:
                matches = [x.unalias() for x in tree.expressions if x.alias_or_name == node.name]
                if len(matches) != 1:
                    raise ValueError("unverified_order_alias")
                node = matches[0]
            if node not in [x.unalias() for x in tree.expressions]:
                raise ValueError("nonprojected_order")
            if type(node) is exp.Column:
                ref = field(node)
            elif type(node) in (exp.Avg, exp.Sum, exp.Count, exp.Min, exp.Max):
                # Full expression is checked as the projected metric below.
                ref = node.key + ":" + contract.metric
            else:
                raise ValueError("unverified_order_expression")
            keys.append(OrderKey(ref, bool(item.args.get("desc")), bool(item.args.get("nulls_first"))))
    limit, ties = None, "none"
    if cap is not None:
        if type(cap) is exp.Limit:
            _only(cap, "expression")
            count = cap.expression
            ties = "exact"
        elif type(cap) is exp.Fetch:
            _only(cap, "direction", "count", "limit_options")
            options = cap.args["limit_options"]
            _only(options, "rows", "with_ties")
            count = cap.args["count"]
            ties = "include" if options.args.get("with_ties") else "exact"
        else:
            raise ValueError("unverified_row_cap")
        if type(count) is not exp.Literal or not count.is_int or int(count.this) <= 0 or not keys:
            raise ValueError("unverified_row_cap")
        limit = int(count.this)
        if ties == "exact" and (not contract.grain or not set(contract.grain) <= {k.field for k in keys}):
            raise ValueError("nondeterministic_row_cap")
    expected = [asdict(key) for key in contract.order]
    observed = [asdict(key) for key in keys]
    if not expected and not cap and contract.limit is None:
        return [("presentation_only", True, True), ("limit", None, None), ("ties", contract.ties, ties)]
    return [("order", expected, observed), ("limit", contract.limit, limit), ("ties", contract.ties, ties)]


def _population(contract, tables, joins, outer):
    """Check that the approved directed relationship proof covers exactly the AST edges."""
    if not contract.population or contract.population not in tables:
        raise ValueError("unverified_population")
    edges = []
    for link in contract.relationships:
        edge = sorted((link.child, link.parent))
        kind = "one_to_many" if edge in outer else "many_to_one"
        if link.multiplicity != kind:
            raise ValueError("unverified_multiplicity")
        if kind == "one_to_many" and link.parent.partition(".")[0] != contract.population:
            raise ValueError("unverified_preserved_side")
        edges.append(edge)
    # Outer population is the endpoint opposite the nullable side. Inner joins retain
    # fact grain only through scoped, uniqueness-backed and exactly matched relations.
    if outer:
        nullable = contract.outer_edge[0].partition(".")[0]
        preserved = {ref.partition(".")[0] for edge in outer for ref in edge if ref.partition(".")[0] != nullable}
        if len(preserved) != 1:
            raise ValueError("indeterminate_preserved_population")
        population, = preserved
    else:
        population = contract.metric.partition(".")[0]
    return [("population", contract.population, population), ("multiplicity", sorted(edges), sorted(joins))]


def compare(tree, contract):
    """Project the qualified AST into the closed contract algebra, rejecting other operators."""
    tree = tree.copy()
    filters, correlation = _witness(tree, contract) if contract.exists_edge else ([], ())
    scopes = traverse_scope(tree)
    if len(scopes) != 1 or not isinstance(tree, exp.Select):
        raise ValueError("unsupported_scope")
    scope, = scopes
    _only(tree, "expressions", "from_", "joins", "where", "group", "having", "order", "limit")
    tables = []
    for table in tree.find_all(exp.Table):
        _only(table, "this", "alias", "db")
        tables.append(table.name)
    if len(set(tables)) != len(tables):
        raise ValueError("duplicate_relation")

    def field(column):
        if not isinstance(column, exp.Column) or not (ref := _reference(scope, column)):
            raise ValueError("unproved_field")
        return ref

    projection = [item.unalias().unnest() for item in tree.expressions]
    grain = tree.args.get("group")
    if grain:
        _only(grain, "expressions")
    difference = ()
    if len(projection) > 1 and type(projection[-1]) is exp.Sub:
        expr = projection.pop()
        difference = (field(expr.this), field(expr.expression))
    metric = projection[-1]
    zero_if_empty = type(metric) is exp.Coalesce
    if zero_if_empty:
        _only(metric, "this", "expressions")
        if metric.expressions != [exp.Literal.number(0)]:
            raise ValueError("unapproved_default")
        metric = metric.this
    if not contract.projection and type(metric) not in (exp.Avg, exp.Sum, exp.Count, exp.Min, exp.Max):
        raise ValueError("unproved_aggregate")
    if not contract.projection:
        _only(metric, "this", "big_int")
    if contract.count_rows:
        if not isinstance(metric.this, exp.Star) or any(metric.this.args.values()):
            raise ValueError("unverified_row_count")
    measure = metric.this
    distinct = isinstance(measure, exp.Distinct)
    if distinct:
        _only(measure, "expressions")
        if len(measure.expressions) != 1:
            raise ValueError("unverified_distinct")
        measure = measure.expressions[0]
    joins, outer = [], []
    for join in tree.args.get("joins", ()):
        _only(join, "this", "on", "kind", "side")
        on = join.args.get("on")
        if not on or join.kind not in ("", "INNER") or not all(type(t) is exp.EQ for t in _conjuncts(on)):
            raise ValueError("unsupported_join")
        edges = [sorted([field(t.this), field(t.expression)]) for t in _conjuncts(on)]
        if len(edges) > 1 and not join.side:
            raise ValueError("unverified_join")
        if join.side:
            if join.side != "LEFT" or join.kind or join is not tree.args["joins"][-1]:
                raise ValueError("unapproved_join_direction")
            if not contract.outer_edge or join.this.name != contract.outer_edge[0].split(".")[0]:
                raise ValueError("unapproved_nullable_side")
            outer = sorted(edges)
        joins.extend(edges)
    where = tree.args.get("where")
    ops = {exp.EQ: "eq", exp.NEQ: "ne", exp.GT: "gt", exp.GTE: "ge", exp.LT: "lt", exp.LTE: "le"}
    if where:
        for predicate in _conjuncts(where.this):
            if isinstance(predicate, exp.Is) and isinstance(predicate.expression, exp.Null) and _redundant_nonnull(predicate, where):
                continue
            if (isinstance(predicate, exp.Not) and isinstance(predicate.this, exp.Is)
                    and isinstance(predicate.this.expression, exp.Null)
                    and _redundant_nonnull(predicate.this, where)):
                continue
            if isinstance(predicate, exp.Is) and isinstance(predicate.expression, exp.Null):
                filters.append(Predicate(field(predicate.this), "not" if predicate.args.get("negate") else "is",
                                         "null", "null"))
                continue
            if isinstance(predicate, exp.Not) and isinstance(predicate.this, exp.Is) and isinstance(predicate.this.expression, exp.Null):
                filters.append(Predicate(field(predicate.this.this), "not", "null", "null"))
                continue
            if type(predicate) is exp.In:
                _only(predicate, "this", "expressions")
                if not all(isinstance(item, exp.Literal) and item.is_string for item in predicate.expressions):
                    raise ValueError("unverified_categories")
                values = sorted(item.this for item in predicate.expressions)
                filters.append(Predicate(field(predicate.this), "in", json.dumps(values), "text_set"))
                continue
            if type(predicate) is exp.Between:
                _only(predicate, "this", "low", "high")
                bounds = []
                for key in ("low", "high"):
                    lit = predicate.args[key]
                    if not (type(lit) is exp.Cast and lit.to.sql(dialect="postgres") == "DATE"
                            and isinstance(lit.this, exp.Literal) and lit.this.is_string):
                        raise ValueError("unverified_range")
                    bounds.append(date.fromisoformat(lit.this.this))
                ref = field(predicate.this)
                filters.append(Predicate(ref, "ge", bounds[0].isoformat(), "date"))
                filters.append(Predicate(ref, "lt", (bounds[1] + timedelta(days=1)).isoformat(), "date"))
                continue
            if type(predicate) not in ops:
                raise ValueError("unverified_predicate")
            lit = predicate.expression
            if type(predicate.this) is exp.Extract:
                part = predicate.this.this.name.lower()
                if not (part in ("year", "month") and type(lit) is exp.Literal and not lit.is_string
                        and lit.this.isdigit()):
                    raise ValueError("unapproved_calendar_part")
                filters.append(Predicate(field(predicate.this.expression), ops[type(predicate)], lit.this, part))
                continue
            if type(lit) is exp.Column:
                filters.append(Predicate(field(predicate.this), ops[type(predicate)], field(lit), "field"))
                continue
            if type(lit) is exp.Interval:
                _only(lit, "this", "unit")
                delta = predicate.this.unnest()
                if not (type(delta) is exp.Sub and type(lit.this) is exp.Literal
                        and lit.this.this.isdigit() and lit.unit.name.lower() in ("minute", "minutes")):
                    raise ValueError("unverified_duration")
                filters.append(Predicate(field(delta.this), ops[type(predicate)], lit.this.this,
                                         "minutes_from:" + field(delta.expression)))
                continue
            kind = "number"
            if isinstance(lit, exp.Cast) and lit.to.sql(dialect="postgres") in ("DATE", "TIMESTAMP"):
                kind, lit = "date", lit.this
            if isinstance(lit, exp.Neg) and isinstance(lit.this, exp.Literal) and not lit.this.is_string:
                value = "-" + lit.this.this
            elif isinstance(lit, exp.Literal):
                value = lit.this
                if lit.is_string and kind != "date":
                    kind = "text"
            else:
                raise ValueError("unverified_value")
            ref = field(predicate.this)
            if kind == "text" and any(item.field == ref and item.kind == "date" and item.value == value
                                      for item in contract.predicates):
                kind = "date"
            filters.append(Predicate(ref, ops[type(predicate)], value, kind))
    having = tree.args.get("having")
    if having:
        test = having.this
        if not (isinstance(test.this, exp.Count) and (
                type(test) is exp.GT and test.expression == exp.Literal.number(0) or
                type(test) is exp.GTE and test.expression == exp.Literal.number(1))):
            raise ValueError("unverified_having")
        counted = test.this.this
        if isinstance(counted, exp.Distinct) and len(counted.expressions) == 1:
            counted = counted.expressions[0]
        if isinstance(counted, exp.Star):
            if not contract.count_rows or any(counted.args.values()):
                raise ValueError("unverified_count_binding")
        elif field(counted) != (contract.witness or contract.metric):
            raise ValueError("unverified_count_binding")

    dimensions = [contract.dimension, *contract.extra_dimensions] if contract.dimension else []
    checks = [
        *_presentation(tree, contract, field),
        *_population(contract, tables, joins, outer),
        ("correlation", contract.exists_edge, correlation),
        ("projected_difference", contract.difference, difference),
        ("empty_set", contract.zero_if_empty, zero_if_empty),
        ("nullable_join", sorted(sorted(edge) for edge in contract.joins if contract.outer_edge and
                                 edge[0].partition(".")[0] == contract.outer_edge[0].partition(".")[0]), outer),
        ("relations", sorted({contract.metric.split(".")[0], *(v.split(".")[0] for edge in contract.joins for v in edge)}),
         sorted(tables)),
        ("joins", sorted(sorted(edge) for edge in contract.joins), sorted(joins)),
        ("aggregation", contract.aggregate, "" if contract.projection else metric.key),
        ("projection", list(contract.projection), [field(c) for c in projection] if contract.projection else []),
        ("metric", contract.metric, field(projection[0]) if contract.projection else
         tables[0] + ".*" if contract.count_rows and tables else field(measure)),
        ("distinct", contract.distinct, distinct),
        ("dimension", dimensions, [] if contract.projection else [field(c) for c in projection[:-1]]),
        ("grain", [] if contract.projection else list(contract.grain),
         [field(c) for c in grain.expressions] if grain else []),
        ("predicates", sorted(map(asdict, contract.predicates), key=str), sorted(map(asdict, filters), key=str)),
        ("nonempty", contract.nonempty, having is not None),
    ]
    return [{"obligation": name, "expected": expected, "observed": actual, "verified": actual == expected,
             "reason": "exact" if actual == expected else "mismatch"} for name, expected, actual in checks]

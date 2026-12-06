# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Resolve unquoted physical identifiers against tables visible in a PostgreSQL scope."""

from collections import defaultdict


def physical_identifiers(sql, physical_columns):
    from sqlglot import exp, parse_one
    from sqlglot.errors import SqlglotError
    from sqlglot.optimizer.scope import traverse_scope

    tables = defaultdict(set)
    for label in physical_columns:
        relation, column = label.split(".", 1)
        tables[relation].add(column)

    def unique(names, spelling):
        matches = {name for name in names if name.casefold() == spelling.casefold()}
        return next(iter(matches)) if len(matches) == 1 else None

    def fix(node, canonical):
        if (isinstance(node, exp.Identifier) and not node.quoted and canonical
                and canonical != canonical.lower() and node.name.casefold() == canonical.casefold()):
            node.set("this", canonical)
            node.set("quoted", True)
            return True
        return False

    changed = False
    try:
        tree = parse_one(sql, dialect="postgres")
        for scope in traverse_scope(tree):
            sources = list(scope.selected_sources.items())
            physical = {}
            for key, (_, source) in sources:
                if isinstance(source, exp.Table) and (not source.db or source.db == "public"):
                    name = unique(tables, source.name)
                    if name:
                        physical[key.casefold()] = (name, source)
            aliases = {item.alias.casefold() for item in scope.expression.selects if item.alias}
            for column in scope.columns:
                if column.table:
                    sources_for_column = [physical[column.table.casefold()]] if column.table.casefold() in physical else []
                elif len(physical) == len(sources) and column.name.casefold() not in aliases:
                    sources_for_column = list(physical.values())
                else:
                    sources_for_column = []
                found = [(name, src, exact) for name, src in sources_for_column
                         if (exact := unique(tables[name], column.name))]
                if len(found) == 1:
                    name, src, exact = found[0]
                    changed |= fix(column.this, exact)
                    if not src.alias:
                        changed |= fix(column.args.get("table"), name)
            for name, source in physical.values():
                changed |= fix(source.this, name)
        return tree.sql(dialect="postgres") if changed else sql
    except (SqlglotError, ValueError, AttributeError):
        return sql

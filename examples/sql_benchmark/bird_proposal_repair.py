# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Optional pre-review normalizations. This module cannot authorize dispatch."""
from sqlglot import exp
from sqlglot.errors import SqlglotError

from ontograph.model import digest
from .bird_seg_validator import compare


def repair_proposal(sql, choice, evidence, check, trace):
    """Remove a spurious default or restore a missing group key before a new verification."""
    try:
        contract = evidence(choice)
        if not contract.entity_key and not (contract.unit and contract.aggregate == "sum" and not contract.dimension):
            return sql
        checked = check(sql)
        if not checked.sql or checked.sql != sql:
            return sql
        tree = checked.tree.copy()
        checks = compare(tree, contract)
        changes = [v for v in checks if not v["verified"]]
        if (len(changes) == 1 and changes[0]["obligation"] == "empty_set"
                and not contract.zero_if_empty and not contract.dimension and contract.aggregate == "sum"):
            # No authority for a zero default. Only the bare aggregate can be reviewed.
            default = tree.expressions[0].unalias()
            default.replace(default.this.copy())
            revised = tree.sql(dialect="postgres")
            trace["repairs"].append({"reason": "remove_unrequested_zero",
                "before": digest(sql), "after": digest(revised)})
            return revised
        if len(changes) != 1 or changes[0]["obligation"] != "grain" or changes[0]["observed"] != [contract.dimension, *contract.extra_dimensions]:
            return sql
        group = tree.args["group"]
        aliases = {t.name: t.alias_or_name for t in tree.find_all(exp.Table)}
        for key in contract.entity_key:
            if key not in changes[0]["observed"]:
                table, column = key.split(".")
                group.append("expressions", exp.column(column, table=aliases[table], quoted=True))
        revised = tree.sql(dialect="postgres")
        trace["repairs"].append({"reason": "unprojected_entity_key",
            "before": digest(sql), "after": digest(revised), "key": contract.entity_key})
        return revised
    except (ValueError, SqlglotError, RecursionError, KeyError, TypeError):
        return sql

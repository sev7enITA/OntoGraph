# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Serve the submitted BIRD adapter with an experimental numeric first submission."""

import argparse
import re
from pathlib import Path

from . import bird_interact

REQUESTED_FLOAT = re.compile(r"\b(?:float4|single[- ]precision|(?:type|as|cast to)\s+real)\b", re.I)


def exact_decimal_casts(sql, question):
    """Replace scalar PostgreSQL ::real/::float4 casts, preserving other source text."""
    from sqlglot import Dialect
    from sqlglot.errors import TokenError
    from sqlglot.tokens import TokenType

    if "::" not in sql or REQUESTED_FLOAT.search(question):
        return sql
    try:
        tokens = Dialect.get_or_raise("postgres").tokenize(sql)
    except TokenError:
        return sql
    edits = []
    for index, token in enumerate(tokens[1:], 1):
        if (tokens[index - 1].token_type == TokenType.DCOLON
                and token.token_type == TokenType.FLOAT
                and token.text.casefold() in {"real", "float4"}
                and not (index + 1 < len(tokens) and tokens[index + 1].token_type == TokenType.L_BRACKET)):
            edits.append((token.start, token.end + 1))
    for start, end in reversed(edits):
        sql = sql[:start] + "numeric" + sql[end:]
    return sql


def wrap_first_submission(original):
    async def before_tool(tool, args, tool_context):
        response = await original(tool, args, tool_context)
        if response is not None or tool.name != "submit_sql":
            return response
        state = tool_context.state
        if (state.get("current_phase") == 1 and not state.get("ontograph_first_precision_checked")
                and not any(e.get("tool") == "submit_sql" for e in state.get("tool_trajectory", ()))):
            state["ontograph_first_precision_checked"] = True
            args["sql"] = exact_decimal_casts(args["sql"], state.get("user_query", ""))
        return None

    return before_tool


def main():
    import uvicorn
    from shared.config import settings
    from system_agent import agent

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    bird_interact.install_adapter(bird_interact.load_catalog(args.catalog))
    build_submitted = agent.build_agent

    def build(mode="a-interact"):
        model = build_submitted(mode)
        model.before_tool_callback = wrap_first_submission(model.before_tool_callback)
        return model

    agent.build_agent = build
    uvicorn.run("system_agent.server:app", host="127.0.0.1", port=settings.system_agent_port)


if __name__ == "__main__":
    main()

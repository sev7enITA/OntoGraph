# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Read-only stdio MCP for one active release, one consumer and an operator-set column ceiling."""

import re
from pathlib import Path
from typing import Any

from .model import require
from .store import Registry


def create_server(database, token, pinned_release, columns):
    try:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations
    except ImportError as error:
        raise ValueError("Install the optional MCP tools with pip install '.[mcp]'") from error

    require(Path(database).is_file(), "Registry does not exist")
    require(isinstance(pinned_release, str) and re.fullmatch(r"[a-f0-9]{64}", pinned_release),
            "Supply an independently trusted release digest")
    require(isinstance(columns, (list, tuple)) and len(columns) <= 200
            and all(isinstance(item, str) and 0 < len(item) <= 160 for item in columns),
            "Expected up to 200 scoped column labels")
    ceiling = frozenset(columns)
    registry = Registry(database)
    server = FastMCP("OnToGraPh release reader")
    annotations = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)

    @server.tool(annotations=annotations, structured_output=True)
    def release_info() -> dict[str, Any]:
        """Read metadata for the active release pinned by the server operator."""
        source = registry.consumer_context(token, pinned_release, set())
        keys = ("release", "activation", "payload_sha256", "delivery_sha256",
                "semantic_validation", "consumer_behavior", "rollback")
        return {key: source[key] for key in keys if key in source}

    @server.tool(annotations=annotations, structured_output=True)
    def consumer_rules() -> dict[str, Any]:
        """Read the approved rules delivered to this application."""
        source = registry.consumer_context(token, pinned_release, set())
        return {"release": source["release"], "delivery_sha256": source["delivery_sha256"],
                "application": source["payload"]["application"],
                "effective_at": source["payload"]["effective_at"],
                "rules": [{key: value for key, value in rule.items() if key != "evidence"}
                          for rule in source["payload"]["rules"]]}

    @server.tool(annotations=annotations, structured_output=True)
    def sql_glossary(requested_columns: list[str]) -> dict[str, Any]:
        """Return definitions whose complete mapping is inside the requested column scope."""
        require(len(requested_columns) <= 200, "Too many requested columns")
        requested = set(requested_columns)
        require(requested <= ceiling, "Requested column is outside the configured scope")
        source = registry.consumer_context(token, pinned_release, requested)
        return {"release": source["release"], "effective_at": source["payload"]["effective_at"],
                "terms": source["terms"]}

    return server

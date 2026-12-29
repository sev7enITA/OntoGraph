# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Drive the actual service handlers with a synthetic local transport and a SQL spy."""
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from examples.sql_benchmark.bird_grounded_server import build_service
from test_bird_seg import COSTS, MEANINGS, SCHEMA, TOTAL, THRESHOLD, environment


class Transport(dict):
    def get(self, route):
        def register(handler):
            self[route] = handler
            return handler
        return register

    post = get


class DispatchBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, mode):
        state, record, _, _ = environment("Total volume")
        state.update(db_name="yard", task_id="session")
        request = SimpleNamespace(mode="a-interact", state=state, task_id="session", reset=False)
        seen = []
        catalog = {"yard": record}

        async def before(spec, args, context):
            if spec.name == "submit_sql":
                if mode == "sql":
                    args["sql"] = THRESHOLD
                if mode == "context":
                    context.state["principal"] = "other"
                if mode == "rotated":
                    catalog["yard"] = {**record, "physical_columns": ()}
            context.state["budget_remaining"] -= COSTS[spec.name]

        async def after(*_):
            pass

        async def complete(*_):
            return json.dumps({"action": "SUBMIT", "value": TOTAL})

        async def alternative(state, record, tool, complete):
            await tool(mode, {"sql": TOTAL})

        def capture(*, sql, tool_context):
            seen.append(sql)
            tool_context.state["task_done"] = True
            return "captured"

        tools = SimpleNamespace(get_schema=lambda **_: SCHEMA, get_all_column_meanings=lambda **_: json.dumps(MEANINGS),
                                get_all_knowledge_definitions=lambda **_: "[]", submit_sql=capture, execute_sql=capture)
        callbacks = SimpleNamespace(TOOL_COSTS=COSTS, before_tool_callback=before, after_tool_callback=after)
        modules = {"system_agent": SimpleNamespace(callbacks=callbacks, tools=tools),
                   "system_agent.server": SimpleNamespace(SessionInitRequest=object, SessionRunRequest=object),
                   "fastapi": SimpleNamespace(FastAPI=lambda **_: Transport(), HTTPException=RuntimeError)}
        with patch.dict(sys.modules, modules):
            app = build_service(catalog, complete, episode_runner=alternative if mode.endswith("_sql") else None)
            await app["/init_session"](request)
            if mode == "valid":
                first = await app["/run_session"](request)
                self.assertIs(first, await app["/run_session"](request))
                self.assertEqual([TOTAL], seen)
            else:
                with self.assertRaises(PermissionError):
                    await app["/run_session"](request)
                with self.assertRaises(RuntimeError):
                    await app["/run_session"](request)
                self.assertFalse(seen)

    async def test_untrusted_runner_and_changed_callback(self):
        for mode in ("valid", "submit_sql", "execute_sql", "sql", "context", "rotated"):
            with self.subTest(mode=mode):
                await self.exercise(mode)

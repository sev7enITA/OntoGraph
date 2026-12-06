# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import importlib.util
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from examples.sql_benchmark.bird_first_precision import exact_decimal_casts, wrap_first_submission


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "SQL benchmark dependencies required")
class FirstPrecisionTests(unittest.IsolatedAsyncioTestCase):
    def test_only_scalar_cast_tokens_change(self):
        sql = """SELECT a::REAL + b::float4, 'text::real', "name::real", c::real[], d::float8 /* ::real */"""
        self.assertEqual(exact_decimal_casts(sql, ""), sql.replace("a::REAL + b::float4", "a::numeric + b::numeric"))
        self.assertEqual(exact_decimal_casts(sql, "Return the result as single-precision."), sql)

    async def test_only_first_admitted_phase_one_submit(self):
        callback = wrap_first_submission(AsyncMock(return_value=None))
        ctx = SimpleNamespace(state={"current_phase": 1})
        tool = SimpleNamespace(name="submit_sql")
        for expected in ["numeric", "real"]:
            args = {"sql": "SELECT 1::real"}
            await callback(tool, args, ctx)
            self.assertEqual(args["sql"], "SELECT 1::" + expected)
        for state in ({"current_phase": 2}, {"current_phase": 1, "tool_trajectory": [{"tool":"submit_sql"}]}):
            args = {"sql":"SELECT 1::real"}
            await callback(tool, args, SimpleNamespace(state=state))
            self.assertEqual(args["sql"], "SELECT 1::real")
        args = {"sql":"SELECT 1::real"}
        ctx = SimpleNamespace(state={"current_phase": 1})
        self.assertEqual(await wrap_first_submission(AsyncMock(return_value={"error":"blocked"}))(tool,args,ctx), {"error":"blocked"})
        self.assertEqual(args["sql"], "SELECT 1::real")
        self.assertNotIn("ontograph_first_precision_checked", ctx.state)

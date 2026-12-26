# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from examples.sql_benchmark.bird_p1_compact_driver import (
    Authorization, PilotHold, RateCard, ReservationLedger, ServedCompletion, official_simulator_answer,
    run_frozen_pilot,
)
from examples.sql_benchmark.bird_p1_compact_preflight import FREEZE_SHA256, load_freeze
from examples.sql_benchmark.bird_p1_compact_runtime import rate_cards


class CompactDriverTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.freeze = load_freeze()
        self.expiry = datetime.now(timezone.utc) + timedelta(hours=1)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = Path(self.temp.name) / "journal.jsonl"
        self.grant = Authorization(FREEZE_SHA256, 10_000_000_000, "test-approval", self.journal, self.expiry,
                                   "synthetic-certification")
        self.route = self.freeze["route"]["simulator"]
        self.rate = RateCard(self.route["model"], self.route["openrouter_route"], "test-rate", self.expiry,
                             1_000_000_000, 2_000_000_000, 1_000_000)
        handle = self.journal.open("x", encoding="utf-8")
        self.addCleanup(handle.close)
        self.ledger = ReservationLedger(self.freeze, self.grant, handle)
        self.response = {"id": "test-provider-id", "provider": self.route["expected_serving_provider"],
                         "model": self.route["model"],
                         "choices": [{"finish_reason": "stop", "message": {"content": "Current year"}}],
                         "usage": {"cost": "0.00101", "prompt_tokens": 70, "completion_tokens": 9}}
        self.request_args = dict(rate=self.rate, response_format=None, input_bound=lambda *_: 100)

    async def request(self, send):
        return await self.ledger.request("simulator", "test-task", "A", [{"role": "user", "content": "Year?"}],
                                         send=send, **self.request_args)

    async def test_reservation_is_durable_before_the_provider_call(self):
        async def send(role, payload):
            self.assertIn('"event":"reserve"', self.journal.read_text())
            self.assertEqual(role, "simulator")
            self.assertFalse(payload["provider"]["allow_fallbacks"])
            self.assertEqual(payload["max_tokens"], 500)
            return ServedCompletion(self.response, self.route["openrouter_route"])
        await self.request(send)
        self.assertEqual(self.ledger.committed, 1_010_000)
        self.assertIn('"event":"settle"', self.journal.read_text())

    async def test_cap_blocks_before_external_dispatch(self):
        send = AsyncMock()
        self.ledger.committed = 9_999_999_999
        with self.assertRaisesRegex(PilotHold, "frozen spending cap"):
            await self.request(send)
        send.assert_not_called()
        self.assertEqual(self.journal.read_text(), "")

    async def test_unknown_receipt_charge_keeps_the_reservation_and_stops(self):
        self.response["usage"].pop("cost")
        send = AsyncMock(return_value=ServedCompletion(self.response, self.route["openrouter_route"]))
        with self.assertRaisesRegex(PilotHold, "no verified charge"):
            await self.request(send)
        reserved = self.rate.ceiling(self.route["pilot_stage_prompt_token_caps"][0], 500)
        self.assertEqual(self.ledger.committed, reserved)
        self.assertNotIn('"event":"settle"', self.journal.read_text())
        with self.assertRaises(PilotHold):
            await self.request(send)
        send.assert_awaited_once()

    async def test_route_mismatch_holds_even_with_a_paid_receipt(self):
        send = AsyncMock(return_value=ServedCompletion(self.response, "fallback"))
        with self.assertRaisesRegex(PilotHold, "Serving route"):
            await self.request(send)
        self.assertGreater(self.ledger.committed, 0)
        self.assertNotIn('"event":"settle"', self.journal.read_text())

    async def test_in_flight_timeout_keeps_reservation_open(self):
        send = AsyncMock(side_effect=TimeoutError())
        with self.assertRaisesRegex(PilotHold, "without a receipt"):
            await self.request(send)
        self.assertGreater(self.ledger.committed, 0)
        self.assertNotIn('"event":"settle"', self.journal.read_text())

    async def test_tariff_window_covers_the_frozen_operational_deadline(self):
        async def get(url):
            route, = (self.freeze["route"][role] for role in ("actor", "simulator")
                      if f"/{self.freeze['route'][role]['model']}/" in url)
            reply = {"data": {"endpoints": [{"tag": route["openrouter_route"],
                       "provider_name": route["expected_serving_provider"],
                       "pricing": {"prompt": "0.000001", "completion": "0.000002"}}]}}
            return SimpleNamespace(status_code=200, json=lambda **_: reply)

        deadline = datetime.now(timezone.utc) + timedelta(minutes=self.freeze["limits"]["operational_deadline_minutes"])
        rates = await rate_cards(SimpleNamespace(get=get), self.freeze)
        self.assertTrue(all(rate.expires_at > deadline for rate in rates.values()))

    async def test_driver_requires_separate_matching_authorization_before_accessing_inputs(self):
        missing = Path(self.temp.name) / "missing"
        with self.assertRaisesRegex(PilotHold, "Missing explicit"):
            await run_frozen_pilot(missing, missing, missing, grant=None, rates={}, services=None,
                                   response_format=None)
        self.assertFalse(missing.exists())

    async def test_official_pipeline_runs_both_stages_through_the_metered_callback(self):
        module = ModuleType("simulator_fixture")
        exec("""
def _call_llm(prompt, max_tokens):
    raise RuntimeError('unmetered transport must never run')

def _parse_action(state, question):
    return _call_llm(question, max_tokens=500)

def _generate_response(state, question, action):
    return _call_llm(action, max_tokens=1024)

def _ask_sync(state, question):
    return _generate_response(state, question, _parse_action(state, question))
""", vars(module))
        completion = AsyncMock(side_effect=("AMB", "Use active records."))
        self.assertEqual(await official_simulator_answer(module, {}, "Which records?", completion),
                         "Use active records.")
        self.assertEqual([call.args for call in completion.await_args_list], [("Which records?", 500), ("AMB", 1024)])

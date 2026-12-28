# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT

import unittest
from unittest.mock import patch

from examples.sql_benchmark.bird_obligation_recovery import clarification_received
from examples.sql_benchmark.bird_simulator_evidence import (
    STATUS_HEADER, UNVERIFIED, ask_simulator, delivery_status,
)


class SimulatorDeliveryTests(unittest.TestCase):
    def test_require_both_expected_stages_and_measured_finish(self):
        parser = (500, "stop", '<s>labeled("region")</s>')
        reply = (1024, "stop", "<s>Use North.</s>")
        self.assertEqual(delivery_status([parser, reply]), "complete")
        self.assertEqual(delivery_status([parser]), UNVERIFIED)
        self.assertEqual(delivery_status([reply, parser]), UNVERIFIED)
        self.assertEqual(delivery_status([parser, (1024, None, reply[2])]), UNVERIFIED)
        self.assertEqual(delivery_status([parser, (1024, "length", "<s>Use South")]), "reply_truncated")
        self.assertEqual(delivery_status([(500, "length", "<think>thinking"), reply]), "parser_truncated")

    def test_actual_ask_adapter_requires_status_for_each_response(self):
        import httpx

        responses = iter(("reply_truncated", "complete", None, "invalid_header_value"))
        calls = []

        def send(request):
            calls.append(request)
            status = next(responses)
            return httpx.Response(200, json={"answer": "Use North."},
                                  headers={STATUS_HEADER: status} if status else {})

        real_client = httpx.Client
        client = lambda **kwargs: real_client(transport=httpx.MockTransport(send), **kwargs)
        state = {"task_id": "test"}
        with patch("httpx.Client", side_effect=client):
            replies = [ask_simulator("http://127.0.0.1/ask", state, "Which region?") for _ in range(4)]
        self.assertEqual([reply.evidence_status for reply in replies],
                         ["reply_truncated", "complete", UNVERIFIED, UNVERIFIED])
        self.assertEqual([clarification_received("Which region?", reply) for reply in replies],
                         [False, True, False, False])
        self.assertEqual(len(state["dialogue_history"]), 8)
        self.assertTrue(all(call.url.path == "/ask" for call in calls))

# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import unittest
from unittest.mock import AsyncMock, Mock, patch

from examples.sql_benchmark import bird_p1_compact_transport as transport
from ontograph.model import digest


def provider_reply(content, finish_reason, **message_fields):
    return {"choices": [{"finish_reason": finish_reason,
                         "message": {"content": content, **message_fields}}]}


class CompactPilotTransportTests(unittest.IsolatedAsyncioTestCase):
    def test_action_text_is_preserved_when_provider_reports_length(self):
        raw = '{"action":"SUBMIT","value":"SELECT 1"}'
        reply = transport.completion_text(provider_reply(raw, "length"))
        self.assertEqual(reply, raw)
        self.assertEqual(reply.finish_reason, "length")
        self.assertIsNone(transport.completion_text(provider_reply(None, None)).finish_reason)
        with self.assertRaises(transport.CheckpointMismatch):
            transport.completion_text(provider_reply(None, "length", refusal="Unavailable"))

    async def test_opens_live_slot_only_after_matching_prefix_and_wallet(self):
        state = {"current_phase": 1, "budget_remaining": 12}
        observation = "the archived schema"
        prefix = (
            transport.PrefixTool("get_schema", {}, digest(observation), 12, 11),
            transport.PrefixCompletion(transport.message_digest("system", "prompt"),
                                       provider_reply(None, "length")),
        )
        on_checkpoint = Mock()
        live_tool = AsyncMock(return_value="Phase 1 correct! Moving to Phase 2.")
        fetch = AsyncMock(return_value=provider_reply("retry", "stop"))

        async def replay_tool(name, arguments):
            state["budget_remaining"] = 11
            return observation

        async def controller(state, record, tool, complete, *, p1_truncation_pilot):
            self.assertEqual(await tool("get_schema", {}), observation)
            self.assertEqual((await complete("system", "prompt")).finish_reason, "length")
            fetch.assert_not_called()
            live_tool.assert_not_called()
            state["model_turns"] = 2
            state["p1_truncation_pilot"] = {"arm": p1_truncation_pilot, "trigger": "length",
                                           "slot": "existing_format_retry", "trigger_turn": 1,
                                           "retry_turn": 2}
            self.assertEqual(await complete("compact", "prompt"), "retry")
            await tool("submit_sql", {"sql": "SELECT 1"})

        with patch.object(transport, "run_recovery_contract", controller):
            await transport.run_paired_p1_arm(state, {}, arm="compact", prefix=prefix,
                                              replay_tool=replay_tool, live_tool=live_tool,
                                              fetch_completion=fetch, on_checkpoint=on_checkpoint)
        on_checkpoint.assert_called_once()
        fetch.assert_awaited_once_with("compact", "prompt")
        live_tool.assert_awaited_once_with("submit_sql", {"sql": "SELECT 1"})
        self.assertTrue(state["task_done"])

    async def test_mismatched_prompt_or_dispatchable_action_cannot_use_live_callbacks(self):
        prefix = (transport.PrefixCompletion(transport.message_digest("system", "prompt"),
                                             provider_reply('{"action":"ASK","value":"Which status?"}',
                                                            "length")),)
        for prompt in ("changed", "prompt"):
            with self.subTest(prompt=prompt):
                live_tool, fetch, replay_tool, on_checkpoint = AsyncMock(), AsyncMock(), AsyncMock(), Mock()

                async def controller(state, record, tool, complete, *, p1_truncation_pilot):
                    await complete("system", prompt)
                    await tool("ask_user", {"question": "Which status?"})

                with patch.object(transport, "run_recovery_contract", controller):
                    with self.assertRaises(transport.CheckpointMismatch):
                        await transport.run_paired_p1_arm(
                            {"current_phase": 1}, {}, arm="generic", prefix=prefix,
                            replay_tool=replay_tool, live_tool=live_tool,
                            fetch_completion=fetch, on_checkpoint=on_checkpoint)
                fetch.assert_not_called()
                live_tool.assert_not_called()
                replay_tool.assert_not_called()
                on_checkpoint.assert_not_called()

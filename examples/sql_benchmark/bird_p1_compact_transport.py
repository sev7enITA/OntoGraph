# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Side-effect-free transport helpers for the paired first-truncation pilot.

Importing this module never opens an endpoint. A future runner supplies the
budgeted completions and evaluator, and a separate tool replay for the common
prefix; the pilot does not invoke an actor or a user simulator during replay.
"""
from collections.abc import Mapping
from dataclasses import dataclass

from ontograph.model import digest

from .bird_contract_agent import P1TruncationPilotAbort, run_recovery_contract


ARMS = {"generic", "compact"}
SLOT = "existing_format_retry"


class CheckpointMismatch(P1TruncationPilotAbort):
    """The frozen prefix or completion metadata does not match the trial."""


class CompletionText(str):
    """Text compatible with existing complete callbacks, with provider provenance."""

    def __new__(cls, content, finish_reason):
        result = super().__new__(cls, content)
        result.finish_reason = finish_reason
        return result


def completion_text(response):
    """Preserve even partial provider text; never infer a finish reason from it."""
    choices = response.get("choices") if isinstance(response, Mapping) else None
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], Mapping):
        raise CheckpointMismatch("Expected one provider completion choice")
    choice = choices[0]
    message = choice.get("message")
    reason = choice.get("finish_reason")
    if (not isinstance(message, Mapping) or (reason is not None and not isinstance(reason, str))
            or message.get("tool_calls") or message.get("function_call")):
        raise CheckpointMismatch("Expected one text-format assistant completion")
    content = message.get("content")
    if content is not None and not isinstance(content, str):
        raise CheckpointMismatch("Provider completion content must be text")
    if message.get("refusal") and reason == "length":
        raise CheckpointMismatch("A provider refusal is not an eligible truncation")
    return CompletionText(content or "", reason)


@dataclass(frozen=True)
class PrefixCompletion:
    messages_sha256: str
    response: Mapping


@dataclass(frozen=True)
class PrefixTool:
    name: str
    arguments: Mapping
    observation_sha256: str
    coins_before: float
    coins_after: float


def message_digest(system, prompt):
    """Digest used by the frozen provider trace, before any treatment starts."""
    return digest([{"role": "system", "content": system}, {"role": "user", "content": prompt}])


async def run_paired_p1_arm(
    state,
    record,
    *,
    arm,
    prefix,
    replay_tool,
    live_tool,
    fetch_completion,
    on_checkpoint,
    tool_costs=None,
):
    """Drive one arm from the original session state through a verified prefix.

    The caller pins the actor, simulator, coin and model budgets and restores
    a separate evaluator per arm. `prefix` is the recorded sequence of
    PrefixTool / PrefixCompletion events through the triggering completion,
    inclusive. `replay_tool(name, arguments)` applies the recorded
    observation to the caller's restored evaluator and controller state,
    including budget and dialogue changes, with no simulator inference call.
    `fetch_completion(system, prompt)` returns the complete provider envelope.
    It and `live_tool` may run only after the eligibility checkpoint has been
    confirmed; the caller owns the frozen live-call envelope and receipts.
    `on_checkpoint(state)` records or rejects the measured slot.
    """
    if arm not in ARMS:
        raise ValueError("The pilot arm must be generic or compact")
    if state.get("current_phase") != 1 or state.get("task_done") or "p1_truncation_pilot" in state:
        raise CheckpointMismatch("The replay requires an unused Phase 1 session")
    prefix = tuple(prefix)
    if not prefix or not isinstance(prefix[-1], PrefixCompletion):
        raise CheckpointMismatch("The prefix must end at the triggering provider completion")
    if completion_text(prefix[-1].response).finish_reason != "length":
        raise CheckpointMismatch("The checkpoint is not a provider-confirmed truncation")
    cursor = 0
    opened = False

    async def complete(system, prompt):
        nonlocal cursor, opened
        if cursor < len(prefix):
            event = prefix[cursor]
            if not isinstance(event, PrefixCompletion) or message_digest(system, prompt) != event.messages_sha256:
                raise CheckpointMismatch("Actor prompt or event order differs from the frozen prefix")
            value = completion_text(event.response)
            cursor += 1
            return value
        if not opened:
            audit = state.get("p1_truncation_pilot")
            if (state["current_phase"] != 1 or not audit or audit.get("arm") != arm
                    or audit.get("trigger") != "length" or audit.get("slot") != SLOT
                    or audit.get("retry_turn") != state["model_turns"]
                    or audit.get("trigger_turn") != state["model_turns"] - 1):
                raise CheckpointMismatch("The prefix did not open the existing P1 format retry")
            on_checkpoint(state)
            opened = True
        try:
            response = await fetch_completion(system, prompt)
        except P1TruncationPilotAbort:
            raise
        except Exception as error:
            raise P1TruncationPilotAbort("The pilot completion could not be collected") from error
        return completion_text(response)

    async def tool(name, arguments):
        nonlocal cursor
        if cursor < len(prefix):
            event = prefix[cursor]
            if (not isinstance(event, PrefixTool) or (name, arguments) != (event.name, event.arguments)
                    or state["budget_remaining"] != event.coins_before):
                raise CheckpointMismatch("Tool call or coin balance differs from the frozen prefix")
            observation = await replay_tool(name, arguments)
            if (digest(observation) != event.observation_sha256
                    or state["budget_remaining"] != event.coins_after):
                raise CheckpointMismatch("Recorded tool observation or resulting coin balance differs")
            cursor += 1
            return observation
        if not opened:
            raise CheckpointMismatch("The purported truncation actually dispatched a tool action")
        observation = await live_tool(name, arguments)
        if name == "submit_sql" and observation.startswith("Phase 1 correct!"):
            state["task_done"] = True  # This is a P1-only pilot.
        return observation

    options = {} if tool_costs is None else {"tool_costs": tool_costs}
    await run_recovery_contract(state, record, tool, complete, p1_truncation_pilot=arm, **options)
    if not opened:
        raise CheckpointMismatch("The episode never reached the measured retry slot")

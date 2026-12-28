# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Carry delivery status on the same response as a BIRD simulator answer."""

import re


STATUS_HEADER = "X-OnToGraPh-Clarification-Status"
UNVERIFIED = "delivery_unverified"
_STATUSES = frozenset({"complete", "parser_truncated", "parser_invalid", "reply_truncated", UNVERIFIED})


_TAGGED = re.compile(r"<s>\s*(.*?)\s*</s>", re.S)
_SIMULATOR_ACTION = re.compile(r'(?:labeled|unlabeled)\(\s*["\'].*["\']\s*\)|unanswerable\(\)', re.S)


class ClarificationObservation(str):
    """Keep the original reply and attach an adapter's delivery status."""

    def __new__(cls, reply, status):
        observation = super().__new__(cls, reply)
        observation.evidence_status = status
        return observation


def simulator_clarification_status(stages):
    """Keep the pinned simulator behavior while withholding incomplete replies as semantic evidence."""
    ((parser_finish, parser), (reply_finish, reply)) = stages
    tag = _TAGGED.search(parser)
    if tag is None and parser_finish == "length":
        return "parser_truncated"
    first_line = parser.partition("\n")[0].removesuffix("</s>").strip()
    if not _SIMULATOR_ACTION.fullmatch(tag[1] if tag else first_line):
        return "parser_invalid"
    if reply_finish == "length" and not _TAGGED.search(reply):
        return "reply_truncated"
    return "complete"


def delivery_status(stages):
    """Classify the two observed simulator calls, without inferring missing metadata."""
    if tuple(limit for limit, _, _ in stages) != (500, 1024):
        return UNVERIFIED
    if any(finish not in {"stop", "length"} or not isinstance(text, str) or not text.strip()
           for _, finish, text in stages):
        return UNVERIFIED
    return simulator_clarification_status(tuple((finish, text) for _, finish, text in stages))


def clarification_observation(answer, status):
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Missing simulator answer")
    if status not in _STATUSES:
        status = UNVERIFIED
    return ClarificationObservation(answer, status)


def ask_simulator(url, state, question):
    """Use the stock /ask exchange and retain its per-response status in the actor."""
    import httpx

    with httpx.Client(timeout=60.0, trust_env=False) as client:
        response = client.post(url, json={"task_id": state["task_id"], "question": question})
        response.raise_for_status()
    reply = clarification_observation(response.json().get("answer"), response.headers.get(STATUS_HEADER))
    # Keep the original reply in the evaluator dialogue for audit. The controller
    # decides whether it may be shown to the actor or bound as evidence.
    state.setdefault("dialogue_history", []).extend((
        {"role": "agent", "content": question},
        {"role": "user", "content": str(reply)},
    ))
    return reply

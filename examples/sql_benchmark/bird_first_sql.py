# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""First-submission policy layered on the deposited BIRD Query adapter."""

import argparse
import re
from pathlib import Path

from . import bird_interact

GROUP = re.compile(r"\b(each|per|by|grouped|breakdown|list|rank|show all)\b", re.I)
ORDER = re.compile(r"\b(order(?:ed)?|sort(?:ed)?|ties?|descending|ascending|top|bottom|highest|lowest|rank(?:ed|ing)?)\b", re.I)
METRIC = re.compile(r"\b(rate|share|ratio|index|score|adjusted|factor|metric|efficiency|eligible|weighted|yield)\b", re.I)


def first_sql_guidance(state):
    if state.get("current_phase") != 1 or any(
        event.get("tool") == "submit_sql" for event in state.get("tool_trajectory", ())
    ):
        return ""
    question = state.get("user_query", "")
    notes = []
    if GROUP.search(question):
        notes.append("Identify the exact entity or combination represented by one output row. "
                     "Preserve requested empty groups. Aggregate each many-side at that grain before joining. "
                     "Project only the requested keys and measures.")
    if METRIC.search(question):
        notes.append("Trace each requested metric to its full business definition, including component "
                     "formulas, eligible population and denominator. For an unfamiliar named rule, look up "
                     "the specific available definition. If a necessary term is still undefined, ask the user "
                     "one question naming the missing component before writing SQL. Never invent its formula.")
    if ORDER.search(question):
        notes.append("Translate each requested sort key, direction and tie rule into the final outer ORDER BY. "
                     "Apply any limit after ordering. Distinguish returning all ties from returning exactly N rows.")
    if not notes:
        return ""
    return "\nBefore the first submission, plan silently. " + " ".join(notes) + (
        " Use the schema, visible definitions and actual replies. Reserve the cost of submission. "
        "When ready, call submit_sql."
    )


def install_first_sql_policy(catalog, *, clarify_grounded_miss=False):
    from system_agent import agent

    bird_interact.install_adapter(catalog)
    deposited_build = agent.build_agent

    def build(mode="a-interact"):
        model = deposited_build(mode)
        original = model.instruction

        def instruction(context):
            return original + first_sql_guidance(context.state)

        model.instruction = instruction
        if clarify_grounded_miss:
            from .bird_missing_formula import add_formula_clarification

            add_formula_clarification(model)
        return model

    agent.build_agent = build


def main():
    import uvicorn
    from shared.config import settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--clarify-grounded-miss", action="store_true")
    args = parser.parse_args()
    install_first_sql_policy(bird_interact.load_catalog(args.catalog), clarify_grounded_miss=args.clarify_grounded_miss)
    uvicorn.run("system_agent.server:app", host="127.0.0.1", port=settings.system_agent_port)


if __name__ == "__main__":
    main()

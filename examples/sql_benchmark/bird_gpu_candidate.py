# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Fresh Qwen candidate for BIRD Query. Only charged observations enter a prompt."""

async def run_candidate(state, record, tool, complete, *, use_glossary=True):
    """The legacy proposal profile cannot select an unguarded executor."""
    from .bird_contract_agent import run_contract

    return await run_contract(state, record, tool, complete)

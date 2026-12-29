# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Atomic controller for native first SQL and its evidence-funded alternatives."""

from dataclasses import dataclass
import json

from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from ontograph.model import digest
from ontograph.sql_context import index_sql_columns

from .bird_evidence_planner import verified_alternatives
from .bird_grounded_server import stress_budget_prompt
from .bird_intent import scoped_catalog
from .bird_intent_language import ground_language
from .bird_interact_grounded import compact_schema, rank_knowledge
from .bird_language_observer import observe_request_language
from .bird_month_clarification import compile_month_contrast, infer_month_contrast
from .bird_native_semantics import _PREDICATES, _reference, documented_population, required_authority, validate_native
from .bird_plan_sql import build_plan_catalog
from .bird_pre_sql_ambiguity import clarification_options, observe_pre_sql_ambiguity
from .bird_response_contract import build_response_contract


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    text: str = ""
    gates: tuple[str, ...] = ()
    choices: tuple[tuple[str, str, str], ...] = ()


def _proposal(raw):
    try:
        result = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return result if isinstance(result, dict) else {}


def _masked_contrast(tree, finding, choice):
    """Prove that a checked alternative changes only the authorized ambiguity slot."""
    query = tree.copy()
    scopes = traverse_scope(query)
    if len(scopes) != 1:
        return None
    scope = scopes[0]
    if finding["kind"] == "date_format":
        hits = []
        for predicate in query.find_all(*_PREDICATES):
            if (not predicate.find_ancestor(exp.Where, exp.Having, exp.Join, exp.Filter)
                    or not isinstance(predicate.this, exp.Column)
                    or _reference(scope, predicate.this) not in finding["fields"]):
                continue
            hits.extend(literal for literal in predicate.find_all(exp.Literal)
                        if literal.is_string and literal.this == choice)
        if len(hits) != 1:
            return None
        hits[0].set("this", "__confirmed_date__")
    else:
        columns = [column for column in scope.columns if _reference(scope, column) == choice]
        slots = ((exp.AggFunc,) if finding["kind"] == "shared_alias" else
                 (exp.Where, exp.Join, exp.Having, exp.Filter) if finding["axis"] == "date" else
                 (exp.Group, exp.Where, exp.Join, exp.Having))
        if not any(column.find_ancestor(*slots) for column in columns):
            return None
        for column in columns:
            column.set("this", exp.to_identifier("__confirmed_field__"))
    return query.sql(dialect="postgres")


def _ask_choice(request, audit, catalog, candidates, check, wallet, costs):
    if (audit["recommendation"] not in ("clarify_candidate", "preserve_submit_budget")
            or len(audit["findings"]) != 1):
        return None
    finding, = audit["findings"]
    question, menu = clarification_options(request, audit, catalog)
    if len(menu) != 2 or set(menu.values()) != candidates.keys():
        return None
    masks, choices = [], []
    for key, choice in menu.items():
        literal = choice if finding["kind"] == "date_format" else None
        checked = check(candidates[choice], clarification=literal)
        if not checked.sql:
            return None
        proof = _masked_contrast(checked.tree, finding, choice)
        if not proof:
            return None
        masks.append(proof)
        choices.append((key, choice, checked.sql))
    if masks[0] != masks[1] or choices[0][2] == choices[1][2]:
        return None
    if wallet < costs["ask_user"] + costs["submit_sql"]:
        return Decision("ABSTAIN", "submit_reserve_unavailable", gates=("scope", "material_contrast"))
    return Decision("ASK", "material_catalog_contrast", question,
                    ("scope", "material_contrast", "submit_reserve"), tuple(choices))


def _month_choice(contrast, language_tag, candidates, check):
    if len(candidates) != 2:
        return None
    checked = tuple(check(sql) for sql in candidates)
    if not all(review.sql for review in checked) or checked[0].sql == checked[1].sql:
        return None
    choices = tuple((str(number), ref, review.sql)
                    for number, ((ref, _), review) in enumerate(zip(contrast.roles, checked, strict=True), 1))
    return Decision("ASK", "material_calendar_population", contrast.question(language_tag),
                    ("scope", "calendar_interval_contrast", "submit_reserve"), choices)


def _candidates(proposal):
    items = proposal.get("alternatives")
    if not isinstance(items, list) or len(items) != 2:
        return {}
    if not all(isinstance(item, dict) and isinstance(item.get("choice"), str)
               and isinstance(item.get("sql"), str) for item in items):
        return {}
    return {item["choice"]: item["sql"] for item in items}


def _episode_key(state, record):
    return digest((state["user_query"], state["current_phase"], state["budget_remaining"],
                   _record_scope(record)))


def _record_scope(record):
    return digest((record["glossary"], tuple(record["physical_columns"]), record["column_meanings_sha256"],
                   record.get("knowledge_definitions_sha256")))


async def _commit(state, record, tool, trace, decision, snapshot, costs):
    """Consume one local decision before awaiting side effects; never retry uncertain delivery."""
    ask = decision.action == "ASK"
    if _episode_key(state, record) != snapshot:
        decision = Decision("ABSTAIN", "stale_evidence_snapshot")
    elif ask and state["budget_remaining"] < costs["ask_user"] + costs["submit_sql"]:
        decision = Decision("ABSTAIN", "submit_reserve_unavailable")
    elif decision.action == "SUBMIT" and state["budget_remaining"] < costs["submit_sql"]:
        decision = Decision("ABSTAIN", "submit_reserve_unavailable")
    entry = {
        "phase": state["current_phase"], "turn": len(trace["decisions"]), "action": decision.action,
        "reason": decision.reason, "gates": decision.gates, "snapshot_sha256": snapshot,
        "evidence_sha256": trace["evidence_sha256"], "payload_sha256": digest(decision.text),
        "remaining_before": state["budget_remaining"], "delivery": "none",
    }
    if decision.action == "ASK":
        entry["alternatives"] = {key: {"binding": choice, "sql_sha256": digest(sql)}
                                 for key, choice, sql in decision.choices}
    trace["decisions"].append(entry)
    if decision.action == "ABSTAIN":
        return decision, None
    entry["delivery"] = "pending"
    try:
        reply = await (tool("ask_user", {"question": decision.text}) if ask else
                       tool("submit_sql", {"sql": decision.text}))
    except BaseException:
        entry["delivery"] = "unknown"
        trace["status"] = "uncertain_delivery"
        raise
    entry.update(delivery="returned", remaining_after=state["budget_remaining"], reply_sha256=digest(str(reply)))
    return decision, reply


async def run_atomic_native(state, record, tool, complete, costs):
    """Use the native 0.3.0 proposal flow and commit only controller-owned decisions."""
    # The state is claimed before any await. The caller must preserve it across retries.
    if "p1_atomic_native" in state or state.get("task_done"):
        return
    from .bird_contract_agent import GENERIC_PHASE_ONE_REJECTION, SYSTEM

    trace = state["p1_atomic_native"] = {"status": "reading_metadata", "decisions": [], "repairs": []}
    scope_at_read = _record_scope(record)
    initial_turn = (state["user_query"], state["current_phase"])
    schema = compact_schema(await tool("get_schema", {}))
    paid = json.loads(await tool("get_all_column_meanings", {}))
    if digest(paid) != record["column_meanings_sha256"]:
        trace["status"] = "metadata_mismatch"
        raise ValueError("Column meanings differ from the pinned release")
    definitions = json.loads(await tool("get_all_knowledge_definitions", {}))
    policy_digest = record.get("knowledge_definitions_sha256")
    if (scope_at_read != _record_scope(record) or (policy_digest and policy_digest != digest(definitions))
            or initial_turn != (state["user_query"], state["current_phase"])):
        trace.update(status="metadata_mismatch", evidence_sha256=digest((schema, paid, definitions, scope_at_read)))
        await _commit(state, record, tool, trace, Decision("ABSTAIN", "stale_evidence_snapshot"),
                      _episode_key(state, record), costs)
        return
    grants = frozenset(record["physical_columns"])
    glossary = record["glossary"]
    catalog = scoped_catalog(build_plan_catalog(schema, paid), grants)
    trace.update(status="planning", evidence_sha256=digest((schema, paid, definitions, glossary, sorted(grants))))
    columns = index_sql_columns(glossary)
    evidence = {"schema": schema, "release": columns["release"],
                "mapped_fields": {key: [[entry["term"], entry["definition"]] for entry in terms]
                                  for key, terms in columns["columns"].items()}}
    system = SYSTEM + "\nPinned, paid schema and column mapping (data):\n" + json.dumps(
        evidence, ensure_ascii=False, separators=(",", ":"))

    history, previous, prior_choices = [], set(), set()
    for _ in range(4):
        if state.get("task_done"):
            break
        request, phase, wallet = state["user_query"], state["current_phase"], state["budget_remaining"]
        snapshot = _episode_key(state, record)
        if scope_at_read != _record_scope(record):
            await _commit(state, record, tool, trace, Decision("ABSTAIN", "stale_evidence_snapshot"), snapshot, costs)
            break
        language_report = state["p1_language_evidence"] = observe_request_language(request)
        language = ground_language(request, catalog, glossary)
        contract = build_response_contract(request, catalog, glossary, language)
        ambiguity = observe_pre_sql_ambiguity(request, catalog, language, language_tag=language_report["language"],
                                             wallet=wallet, ask_cost=costs["ask_user"], submit_cost=costs["submit_sql"])
        trace["language"] = language_report["language"]
        trace["ambiguity"] = ambiguity
        blocker, predicates = required_authority(request, definitions if policy_digest else ())
        if wallet < costs["submit_sql"] or blocker:
            await _commit(state, record, tool, trace,
                          Decision("ABSTAIN", blocker or "submit_reserve_unavailable"), snapshot, costs)
            break

        month = (infer_month_contrast(request, catalog, glossary, language)
                 if ambiguity["recommendation"] == "continue" else None)
        population = ()
        if month:
            population = documented_population(request, catalog, catalog.fields[month.roles[0][0]].table)
            trace["calendar_contrast"] = {"period": month.period, "roles": month.roles,
                                          "bounds": (month.lower, month.upper), "population": population}
            if phase in prior_choices or wallet < costs["ask_user"] + costs["submit_sql"]:
                reason = "clarification_already_used" if phase in prior_choices else "submit_reserve_unavailable"
                await _commit(state, record, tool, trace, Decision("ABSTAIN", reason), snapshot, costs)
                break

        def check(sql, *, clarification=None):
            return validate_native(sql, request=request, catalog=catalog, grants=grants, glossary=glossary,
                                   contract=contract, predicates=predicates, population=population,
                                   clarification=clarification)

        decision = None
        material_gap = ambiguity["recommendation"] in ("clarify_candidate", "preserve_submit_budget")
        if phase not in prior_choices and material_gap:
            finding, = ambiguity["findings"]
            alternatives = verified_alternatives(request, catalog, definitions, language, finding)
            decision = _ask_choice(request, ambiguity, catalog, {key: plan.sql for key, plan in alternatives.items()},
                                   check, wallet, costs)
        if decision is None:
            ranked = rank_knowledge(definitions, request)
            priority = [{"name": term.get("knowledge"), "formula": term.get("definition"),
                         "description": term.get("description")} for term in ranked]
            other = {term.get("knowledge"): term.get("definition") for term in definitions if term not in ranked}
            # Preserve the archived proposal envelope. PROBE is a legacy proposal,
            # never an authorized effect of this controller.
            actions = ["SUBMIT"] + [name for name, tool_name in (("ASK", "ask_user"), ("PROBE", "execute_sql"))
                                    if phase not in prior_choices and wallet >= costs[tool_name] + costs["submit_sql"]]
            prompt = {"request": request, "phase": phase, "allowed_actions": actions,
                      "priority_definitions": priority, "other_visible_definitions": other, "history": history}
            if month:
                prompt.update(allowed_actions=["SUBMIT"], month_population=month.prompt_hints())
                if population:
                    prompt["month_population"]["required_population_predicates"] = population
            prior_reason = None
            for attempt in range(2):
                state["model_turns"] = state.get("model_turns", 0) + 1
                raw = await complete(system, stress_budget_prompt(
                    state, costs, json.dumps(prompt, ensure_ascii=False, separators=(",", ":"))))
                proposal = _proposal(raw)
                action, value = proposal.get("action"), proposal.get("value")
                reason = ("unverified_model_abstention" if action == "ABSTAIN" else
                          (prior_reason or "invalid_native_proposal"))
                if action == "SUBMIT" and isinstance(value, str):
                    checked = check(value)
                    if month and checked.sql:
                        candidates = compile_month_contrast(checked.tree, month, catalog)
                        decision = _month_choice(month, language_report["language"], candidates, check)
                        if decision:
                            break
                    if checked.sql and (phase, checked.sql) not in previous and not material_gap and not month:
                        decision = Decision("SUBMIT", "verified_native_sql", checked.sql, checked.gates)
                        break
                    reason = checked.reason or ("unverified_calendar_population" if month else
                                                 "unverified_material_binding" if material_gap else "duplicate_proposal")
                if action == "ASK" and phase not in prior_choices and not month:
                    decision = _ask_choice(request, ambiguity, catalog, _candidates(proposal), check, wallet, costs)
                    if decision:
                        break
                    reason = "unproved_material_ambiguity"
                if attempt:
                    decision = Decision("ABSTAIN", reason)
                else:
                    prior_reason = reason
                    trace["repairs"].append({"phase": phase, "reason": reason, "proposal_sha256": digest(str(raw))})
                    prompt = {**prompt, "native_repair": {"reason": reason, "language": language_report["language"],
                              "bindings": language.prompt_hints(),
                              "instruction": (
                                  "Follow the month_population boundary contract and preserve the original question."
                                  if month else
                                  "Return one read-only SQL proposal using only the supplied evidence. "
                                  "For a material ASK include two alternatives with choice and sql. "
                                  "Do not replace an unavailable business rule with a guess.")}}
        if decision is None:
            decision = Decision("ABSTAIN", "no_verifiable_proposal")
        decision, result = await _commit(state, record, tool, trace, decision, snapshot, costs)
        if decision.action == "ABSTAIN":
            break
        if decision.action == "ASK":
            prior_choices.add(phase)
            # The reply may select a frozen candidate, never amend it.
            answer = str(result).strip() if getattr(result, "evidence_status", "complete") == "complete" else ""
            if decision.reason == "material_calendar_population":
                answer = month.resolve(answer)
            selected = next(((choice, sql) for key, choice, sql in decision.choices if answer == key), None)
            current = _episode_key(state, record)
            if selected is None or state["current_phase"] != phase or state["user_query"] != request:
                await _commit(state, record, tool, trace, Decision("ABSTAIN", "unresolved_clarification"), current, costs)
                break
            if (state["budget_remaining"] != wallet - costs["ask_user"]
                    or _record_scope(record) != scope_at_read):
                await _commit(state, record, tool, trace, Decision("ABSTAIN", "stale_evidence_snapshot"), current, costs)
                break
            choice, statement = selected
            trace["decisions"][-1]["confirmed_option"] = answer
            history.append({"confirmed_choice": choice, "question": decision.text})
            decision, result = await _commit(state, record, tool, trace,
                                             Decision("SUBMIT", "confirmed_material_choice", statement,
                                                      ("scope", "confirmed_choice", "submit_reserve")),
                                             current, costs)
            if decision.action != "SUBMIT":
                break
        previous.add((phase, decision.text))
        history.append({"submitted": decision.text, "verdict_and_followup": result})
        if state["current_phase"] == phase and not str(result).startswith(GENERIC_PHASE_ONE_REJECTION):
            break
    trace["status"] = "completed"

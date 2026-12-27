# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import importlib.util
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from examples.sql_benchmark import bird_contract_agent as contract
from examples.sql_benchmark.bird_blind_retry import (
    BLIND_RETRY_REVIEW,
    HELD_SUBMISSION_NOTE,
    OUT_OF_SCOPE_REPLY,
    BlindRetryGuard,
)
from ontograph.model import digest


COSTS = dict(get_schema=1, get_all_column_meanings=1, get_all_knowledge_definitions=1,
             ask_user=2, execute_sql=1, submit_sql=3)
REJECTED = "SELECT region, COUNT(*) FROM accounts GROUP BY region"
CANDIDATE = "SELECT region, COUNT(*) FROM accounts WHERE active GROUP BY region"
THIRD = "SELECT region, COUNT(*) FROM accounts WHERE NOT active GROUP BY region"
REVISED = "SELECT region, CAST(COUNT(*) AS DECIMAL) FROM accounts GROUP BY region"
VALUES = "SELECT DISTINCT active FROM accounts"
SAMPLE = "region | count\n--------------\nNorth | 3"
FLAGS = "active\n------\nt\nf"
P1, P2 = "SQL failed Phase 1. Your SQL is not correct.", "SQL failed Phase 2. Your SQL is not correct."
MOVE, DONE = "Phase 1 correct! Moving to Phase 2.", "Phase 1 correct!"
ANSWER = "Count only active accounts."
QUESTION = "Which accounts qualify?"


def action(name, value):
    return json.dumps(dict(action=name, grain="", outputs="", measure="", value=value))


class GuardDecisionTests(unittest.TestCase):
    def setUp(self):
        self.guard = BlindRetryGuard(COSTS)

    def review(self, phase=1, candidate=CANDIDATE, budget=10, **options):
        return self.guard.review(phase, candidate, budget, **options)

    def test_first_submission_and_informative_verdicts_open_no_review(self):
        self.assertEqual(self.review().status, "no_pending_rejection")
        for verdict in ("SQL failed Phase 1. Error executing submitted SQL: syntax", MOVE, P2):
            with self.subTest(verdict=verdict):
                self.guard.submitted(1, REJECTED, verdict)
                self.assertEqual(self.review().status, "no_pending_rejection")

    def test_actions_keep_one_submission_affordable(self):
        self.guard.submitted(1, REJECTED, P1)
        self.assertEqual(self.review(budget=5).actions, ("ASK", "PROBE"))
        self.assertEqual(self.review(budget=4).actions, ("PROBE",))
        for options in ({"budget": 3}, {"turn_available": False}):
            with self.subTest(options=options):
                decision = self.review(**options)
                self.assertEqual((decision.status, decision.actions), ("no_reserve", ()))
        # The runner's own limits come first: its exploration cap and a protected clarification.
        self.assertEqual(self.review(allowed=["SUBMIT", "ASK"]).actions, ("ASK",))
        self.assertEqual(self.review(allowed=["SUBMIT", "ASK"], budget=4).status, "exploration_closed")
        self.assertEqual(self.review(allowed=["SUBMIT"]).status, "exploration_closed")

    def test_only_new_related_facts_support_a_change(self):
        guard = self.guard
        guard.asked(1, "Earlier question", ANSWER)
        guard.probed(1, VALUES, FLAGS)
        guard.submitted(1, REJECTED, P1)
        guard.sampled(SAMPLE[:20])
        weak = [
            guard.asked(1, QUESTION, OUT_OF_SCOPE_REPLY), guard.asked(1, QUESTION, " "),
            guard.asked(1, QUESTION, "Error: simulator unavailable"), guard.asked(1, QUESTION, ANSWER),
            guard.probed(1, "SELECT 1 FROM accounts", "SQL Error: relation missing"),
            guard.probed(1, REJECTED, "region | count\n--------------\nSouth | 1"),
            guard.probed(1, VALUES, "active\n------\nt"),
            guard.probed(1, "SELECT active FROM accounts GROUP BY active", FLAGS),
            guard.probed(1, "SELECT region, COUNT(*) FROM accounts GROUP BY 1", SAMPLE),
            guard.probed(1, "SELECT name FROM vendors", "name\n----\nAcme"),
        ]
        self.assertEqual(weak, ["ask_unanswered", "ask_unanswered", "ask_unanswered", "ask_repeat", "probe_error",
                                "probe_repeat", "probe_repeat", "probe_repeat", "probe_repeat", "probe"])
        decision = self.review()
        self.assertEqual(decision.status, "hold")
        self.assertEqual(decision.evidence[-1], "probe_unrelated")
        self.assertTrue(guard.known_question("  which ACCOUNTS qualify? "))
        self.assertTrue(guard.known_statement(VALUES))

        cases = (lambda: guard.asked(1, "Which rule?", "Use the newest record."),
                 lambda: guard.probed(1, "SELECT active, COUNT(*) FROM accounts GROUP BY 1", "active | count"),
                 lambda: guard.probed(1, "SELECT 1 FROM accounts WHERE region IS NULL",
                                      "Query executed, empty result set."),
                 lambda: guard.demonstrated(1, "verified_join_fanout"))
        for record in cases:
            guard.submitted(1, REJECTED, P1)
            kind = record()
            with self.subTest(kind=kind):
                self.assertEqual(self.review(), type(self.review())("supported", (kind,)))
        guard.submitted(1, REJECTED, P1)
        self.assertEqual(self.review(verified=("verified_revision_claim",)).status, "supported")

    def test_evidence_belongs_to_its_rejection_and_phase(self):
        guard = self.guard
        guard.submitted(1, REJECTED, P1)
        guard.asked(1, QUESTION, ANSWER)
        self.assertEqual(self.review().status, "supported")
        guard.submitted(1, CANDIDATE, P1)
        self.assertEqual(self.review(candidate=THIRD).status, "hold")
        guard.asked(1, "And the inactive ones?", "Exclude them.")
        guard.submitted(1, THIRD, MOVE)
        guard.submitted(2, REJECTED, P2)
        self.assertEqual(self.review(phase=2).status, "hold")
        self.assertEqual(self.review(phase=1).status, "no_pending_rejection")
        guard.spent.add(2)
        self.assertEqual(self.review(phase=2).status, "attempt_spent")


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "requires the benchmark SQL parser")
class RunnerGuardTests(unittest.IsolatedAsyncioTestCase):
    async def episode(self, replies, *, budget=20, verdicts=(P1, DONE), answers=(ANSWER,), failing=(),
                      revision=None, **options):
        state = dict(initial_budget=budget, budget_remaining=budget, current_phase=1,
                     user_query="Count qualifying accounts by region.", task_done=False)
        record = {"column_meanings_sha256": digest({}),
                  "physical_columns": ("accounts.region", "accounts.active"),
                  "glossary": {"release": "test", "terms": []}}
        fixed = {"get_schema": "CREATE TABLE accounts (region text, active boolean);",
                 "get_all_column_meanings": "{}", "get_all_knowledge_definitions": "[]"}
        responses, verdicts, answers = iter(replies), iter(verdicts), iter(answers)
        calls, prompts = [], []

        async def tool(name, args):
            calls.append((name, args))
            if name in failing:
                raise RuntimeError("tool unavailable")
            state["budget_remaining"] -= COSTS[name]
            self.assertGreaterEqual(state["budget_remaining"], 0)
            if name == "submit_sql":
                verdict = next(verdicts)
                if verdict == MOVE:
                    state["current_phase"] = 2
                elif verdict.startswith(("Phase 1 correct!", "Phase 2 correct!")):
                    state["task_done"] = True
                return verdict
            if name == "execute_sql":
                return FLAGS if args["sql"] == VALUES else SAMPLE
            return next(answers) if name == "ask_user" else fixed[name]

        async def complete(system, prompt):
            prompts.append((system, prompt))
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        async def inspect(state, question, sql, tool, costs, **_):
            return revision, {"observed_output_types": "bigint"}

        patches = [patch.dict(sys.modules, {"system_agent": SimpleNamespace(),
                                            "system_agent.callbacks": SimpleNamespace(TOOL_COSTS=COSTS)}),
                   patch.object(contract, "prepare_projection", return_value=None)]
        if revision:
            patches.append(patch.object(contract, "inspect_rejection", inspect))
        options.setdefault("p1_zero_shot", False)
        with patches[0], patches[1]:
            if revision:
                with patches[2]:
                    await contract.run_recovery_contract(state, record, tool, complete, **options)
            else:
                await contract.run_recovery_contract(state, record, tool, complete, **options)
        return state, calls, prompts

    @staticmethod
    def without_audit(run):
        state, calls, prompts = run
        return {key: value for key, value in state.items() if key != "blind_retry_guard"}, calls, prompts

    async def test_shadow_is_the_default_and_changes_no_prompt_call_or_coin(self):
        blind = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE)]
        scripts = (
            (blind, {}, [("hold", [])]),
            ([*blind, action("SUBMIT", THIRD)], {"verdicts": (P1, P1, DONE)}, [("hold", []), ("hold", [])]),
            ([blind[0], action("ASK", QUESTION), blind[1]], {}, [("supported", ["ask"])]),
            (blind[1:], {"verdicts": (DONE,)}, None),
            (blind, {"revision": REVISED, "verdicts": (P1, P1, DONE)}, [("hold", [])]),
        )
        for replies, options, expected in scripts:
            with self.subTest(replies=len(replies), options=options):
                control = await self.episode(replies, blind_retry_guard=None, **options)
                default = await self.episode(replies, **options)
                self.assertTrue(control[0]["task_done"])
                self.assertNotIn("blind_retry_guard", control[0])
                self.assertEqual(self.without_audit(default), control)
                self.assertEqual(await self.episode(replies, blind_retry_guard="shadow", **options), default)
                audit = default[0].get("blind_retry_guard")
                self.assertEqual(audit and [(entry["decision"], entry["evidence"]) for entry in audit], expected)

    async def test_held_retry_asks_first_and_the_model_then_decides(self):
        replies = [action("SUBMIT", REJECTED), action("SUBMIT", THIRD), action("ASK", QUESTION),
                   action("SUBMIT", CANDIDATE)]
        state, calls, prompts = await self.episode(replies, blind_retry_guard="intervene")
        self.assertEqual(calls[3:], [
            ("submit_sql", {"sql": REJECTED}), ("execute_sql", {"sql": REJECTED}),
            ("ask_user", {"question": QUESTION}), ("submit_sql", {"sql": CANDIDATE})])
        self.assertEqual((state["task_done"], state["budget_remaining"], state["model_turns"]), (True, 8, 4))
        wallet, payload = prompts[2][1].split("\n", 1)
        review = json.loads(payload)
        self.assertEqual(prompts[2][0], prompts[1][0])
        self.assertIn("13 of 20 bird-coins", wallet)
        self.assertEqual(review["allowed_actions"], ["ASK", "PROBE"])
        self.assertEqual(review["history"][-1], {"held_submission": THIRD, "revision": BLIND_RETRY_REVIEW})
        self.assertEqual(json.loads(prompts[1][1].split("\n", 1)[1])["history"], review["history"][:-1])
        final = json.loads(prompts[3][1].split("\n", 1)[1])
        self.assertEqual(final["allowed_actions"][0], "SUBMIT")
        self.assertEqual(final["history"][-2:], [{"asked": QUESTION, "user": ANSWER},
                                                {"held_submission": THIRD, "revision": HELD_SUBMISSION_NOTE}])
        self.assertEqual(state["blind_retry_guard"], [
            {"phase": 1, "turn": 2, "decision": "hold", "evidence": [], "actions": ["ASK", "PROBE"],
             "candidate_sha256": digest(THIRD), "outcome": "ask"},
            {"phase": 1, "turn": 4, "decision": "supported", "evidence": ["ask"], "actions": [],
             "candidate_sha256": digest(CANDIDATE)}])

    async def test_a_probe_of_stored_values_releases_the_same_candidate(self):
        replies = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE), action("PROBE", VALUES),
                   action("SUBMIT", CANDIDATE)]
        state, calls, _ = await self.episode(replies, budget=11, blind_retry_guard="intervene")
        self.assertEqual(calls[-2:], [("execute_sql", {"sql": VALUES}), ("submit_sql", {"sql": CANDIDATE})])
        self.assertEqual((state["task_done"], state["budget_remaining"]), (True, 0))
        self.assertEqual(state["blind_retry_guard"][0]["actions"], ["PROBE"])
        self.assertEqual(state["blind_retry_guard"][1]["evidence"], ["probe"])

    async def test_fallback_sends_the_held_candidate_without_another_coin(self):
        base = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE)]
        control = await self.episode(base, blind_retry_guard=None)
        weak = {"": "invalid_action", action("SUBMIT", THIRD): "invalid_action",
                action("PROBE", CANDIDATE): "invalid_action", action("PROBE", REJECTED): "invalid_action",
                action("PROBE", "DELETE FROM accounts"): "invalid_action",
                RuntimeError("provider unavailable"): "completion_error:RuntimeError"}
        for reply, outcome in weak.items():
            with self.subTest(outcome=outcome, reply=str(reply)[:60]):
                state, calls, prompts = await self.episode([*base, reply], blind_retry_guard="intervene")
                self.assertEqual(calls, control[1])
                self.assertEqual(prompts[:2], control[2])
                self.assertEqual(state["budget_remaining"], control[0]["budget_remaining"])
                self.assertEqual(state["model_turns"], control[0]["model_turns"] + 1)
                self.assertEqual(state["blind_retry_guard"][0]["outcome"], outcome)
                self.assertTrue(state["task_done"])

    async def test_a_question_already_asked_is_refused_before_any_coin_is_spent(self):
        replies = [action("ASK", QUESTION), action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE)]
        control = await self.episode(replies, blind_retry_guard=None)
        state, calls, _ = await self.episode([*replies, action("ASK", QUESTION)], blind_retry_guard="intervene")
        self.assertEqual(state["blind_retry_guard"][0]["outcome"], "invalid_action")
        self.assertEqual((calls, state["budget_remaining"]), (control[1], control[0]["budget_remaining"]))
        self.assertTrue(state["task_done"])

    async def test_an_unanswered_or_failed_action_keeps_the_reserved_submission(self):
        base = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE)]
        typed = {"revision": REVISED, "verdicts": (P1, P1, DONE)}
        cases = ((action("ASK", QUESTION), {"answers": (OUT_OF_SCOPE_REPLY,)}, "ask_unanswered"),
                 (action("ASK", QUESTION), {"answers": ("No response from user.",)}, "ask_unanswered"),
                 (action("ASK", QUESTION), {"failing": ("ask_user",)}, "tool_error:RuntimeError"),
                 (action("PROBE", VALUES), {"failing": ("execute_sql",), **typed}, "tool_error:RuntimeError"))
        for reply, options, outcome in cases:
            with self.subTest(outcome=outcome, options=sorted(options)):
                state, calls, _ = await self.episode([*base, reply], blind_retry_guard="intervene", **options)
                failing = options.get("failing", ())
                self.assertEqual(calls[-1], ("submit_sql", {"sql": CANDIDATE}))
                self.assertEqual(calls[-2][0], "execute_sql" if "execute_sql" in failing else "ask_user")
                self.assertTrue(state["task_done"])
                self.assertEqual(state["blind_retry_guard"][0]["outcome"], outcome)
                self.assertEqual(state["budget_remaining"],
                                 20 - sum(COSTS[name] for name, _ in calls if name not in failing))

    async def test_a_repeated_table_is_not_evidence_and_the_candidate_is_sent(self):
        # The probe is new as a statement, yet it returns the table the engine sampled from the rejected SQL.
        replies = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE),
                   action("PROBE", "SELECT region, COUNT(*) FROM accounts GROUP BY 1")]
        state, calls, _ = await self.episode(replies, blind_retry_guard="intervene")
        self.assertEqual(state["blind_retry_guard"][0]["outcome"], "probe_repeat")
        self.assertEqual(calls[-1], ("submit_sql", {"sql": CANDIDATE}))
        self.assertEqual((state["task_done"], state["budget_remaining"]), (True, 9))

    async def test_no_reserve_and_a_spent_attempt_leave_the_control_path(self):
        replies = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE), action("SUBMIT", THIRD)]
        short = await self.episode(replies[:2], blind_retry_guard="intervene", budget=10)
        self.assertEqual(self.without_audit(short), await self.episode(replies[:2], blind_retry_guard=None, budget=10))
        self.assertEqual([entry["decision"] for entry in short[0]["blind_retry_guard"]], ["no_reserve"])

        verdicts = (P1, P1, DONE)
        state, calls, prompts = await self.episode([*replies[:2], "", replies[2]], blind_retry_guard="intervene",
                                                   verdicts=verdicts)
        control = await self.episode(replies, blind_retry_guard=None, verdicts=verdicts)
        self.assertEqual(calls, control[1])
        self.assertEqual([entry["decision"] for entry in state["blind_retry_guard"]], ["hold", "attempt_spent"])
        self.assertEqual(len(prompts), len(control[2]) + 1)
        self.assertTrue(state["task_done"])

    async def test_exploration_cap_and_protected_ask_bound_the_offered_actions(self):
        capped = [action("ASK", QUESTION), action("PROBE", VALUES), action("SUBMIT", REJECTED),
                  action("SUBMIT", CANDIDATE)]
        held = await self.episode(capped, blind_retry_guard="intervene")
        self.assertEqual(self.without_audit(held), await self.episode(capped, blind_retry_guard=None))
        self.assertEqual([entry["decision"] for entry in held[0]["blind_retry_guard"]], ["exploration_closed"])
        self.assertTrue(held[0]["task_done"])

        protected = [action("ASK", QUESTION), action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE),
                     action("ASK", "What condition defines a qualifying account?"), action("SUBMIT", CANDIDATE)]
        state, calls, prompts = await self.episode(protected, blind_retry_guard="intervene",
                                                   clarification_grounding=False,
                                                   answers=(OUT_OF_SCOPE_REPLY, ANSWER))
        offered = json.loads(prompts[2][1].split("\n", 1)[1])["allowed_actions"]
        self.assertEqual(offered, ["SUBMIT", "ASK"])
        self.assertEqual(state["blind_retry_guard"][0]["actions"], ["ASK"])
        self.assertEqual(json.loads(prompts[3][1].split("\n", 1)[1])["allowed_actions"], ["ASK"])
        self.assertEqual([name for name, _ in calls[3:]], ["ask_user", "submit_sql", "execute_sql", "ask_user",
                                                          "submit_sql"])
        self.assertTrue(state["task_done"])

    async def test_the_coins_of_the_held_submission_are_never_spent_on_evidence(self):
        base = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE)]
        cases = ((12, action("ASK", QUESTION), (ANSWER,), ["ASK", "PROBE"], "ask"),
                 (12, action("ASK", QUESTION), (OUT_OF_SCOPE_REPLY,), ["ASK", "PROBE"], "ask_unanswered"),
                 (11, action("ASK", QUESTION), (ANSWER,), ["PROBE"], "invalid_action"),
                 (11, action("PROBE", VALUES), (), ["PROBE"], "probe"))
        for budget, reply, answers, offered, outcome in cases:
            with self.subTest(budget=budget, outcome=outcome):
                state, calls, _ = await self.episode([*base, reply, base[1]], budget=budget, answers=answers,
                                                     blind_retry_guard="intervene")
                entry = state["blind_retry_guard"][0]
                self.assertEqual((entry["actions"], entry["outcome"]), (offered, outcome))
                self.assertEqual(calls[-1], ("submit_sql", {"sql": CANDIDATE}))
                self.assertTrue(state["task_done"])
                self.assertEqual(state["budget_remaining"], 0 if outcome != "invalid_action" else 1)

    async def test_type_revision_is_sent_by_the_engine_and_supported_retries_pass_through(self):
        replies = [action("SUBMIT", REJECTED), action("PROBE", VALUES), action("SUBMIT", CANDIDATE)]
        for options in ({"revision": REVISED, "verdicts": (P1, P1, DONE)}, {}):
            with self.subTest(options=options):
                held = await self.episode(replies, blind_retry_guard="intervene", **options)
                self.assertEqual(self.without_audit(held),
                                 await self.episode(replies, blind_retry_guard=None, **options))
                self.assertEqual([(entry["decision"], entry["evidence"]) for entry in held[0]["blind_retry_guard"]],
                                 [("supported", ["probe"])])
                self.assertEqual(("submit_sql", {"sql": REVISED}) in held[1], bool(options))
                self.assertTrue(held[0]["task_done"])

    async def test_phase_two_has_its_own_attempt_and_ignores_phase_one_evidence(self):
        replies = [action("ASK", QUESTION), action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE),
                   action("SUBMIT", THIRD), action("ASK", "Should inactive accounts stay?"),
                   action("SUBMIT", REVISED)]
        state, calls, prompts = await self.episode(
            replies, budget=24, blind_retry_guard="intervene", verdicts=(MOVE, P2, "Phase 2 correct! Task finished."),
            answers=(ANSWER, "Keep every account."))
        self.assertTrue(state["task_done"])
        self.assertEqual([name for name, _ in calls[3:]], ["ask_user", "submit_sql", "submit_sql", "ask_user",
                                                          "submit_sql"])
        self.assertEqual(calls[-1], ("submit_sql", {"sql": REVISED}))
        self.assertEqual([(entry["phase"], entry["decision"]) for entry in state["blind_retry_guard"]],
                         [(2, "hold"), (2, "supported")])
        self.assertEqual(json.loads(prompts[4][1].split("\n", 1)[1])["phase"], 2)

    async def test_held_candidate_is_sent_when_the_run_would_end_without_a_submission(self):
        replies = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE), action("ASK", QUESTION), "", ""]
        state, calls, _ = await self.episode(replies, blind_retry_guard="intervene", action_recovery=False)
        self.assertEqual(calls[-2:], [("ask_user", {"question": QUESTION}), ("submit_sql", {"sql": CANDIDATE})])
        self.assertEqual(state["blind_retry_guard"][0]["released"], "held_submission_sent_at_exit")
        self.assertEqual((state["task_done"], state["budget_remaining"]), (True, 8))

    async def test_frozen_pilot_ignores_the_guard_and_unknown_modes_are_refused(self):
        replies = [action("SUBMIT", REJECTED), action("SUBMIT", CANDIDATE)]
        pilot = await self.episode(replies, p1_truncation_pilot="generic", blind_retry_guard="intervene")
        self.assertEqual(pilot, await self.episode(replies, p1_truncation_pilot="generic", blind_retry_guard=None))
        self.assertTrue(pilot[0]["task_done"])
        with self.assertRaisesRegex(ValueError, "blind_retry_guard"):
            await self.episode(replies, blind_retry_guard="enforce")


if __name__ == "__main__":
    unittest.main()

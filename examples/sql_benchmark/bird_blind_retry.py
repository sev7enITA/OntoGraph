# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Recognise a SQL resubmission that no clarification or data fact supports."""

from dataclasses import dataclass
import re

OUT_OF_SCOPE_REPLY = "Sorry, this question is out of scope, so I cannot answer your question."
BLIND_RETRY_REVIEW = (
    "The held submission changes a rejected SQL, and no clarification or data fact obtained since that rejection "
    "supports the change. Before it is sent, choose the one allowed action whose answer could change the SQL. "
    "Use ASK for an unresolved intent, formula, threshold or cohort, and request the authoritative rule in one "
    "neutral question. Use PROBE for one short read-only query about a schema fact, stored values, a type or the "
    "row grain. Do not repeat an earlier question or statement. The held submission is sent unchanged if this "
    "action is invalid or brings no answer."
)
HELD_SUBMISSION_NOTE = (
    "The held submission has not been sent. Revise it where the new evidence requires a change, "
    "or submit it unchanged when the evidence confirms it."
)

_EMPTY_RESULT = "Query executed, empty result set."
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SQL_WORDS = frozenset(
    "select from where join inner left right full outer cross lateral natural using group order having limit "
    "offset distinct union intersect except all any some exists between like ilike similar null true false "
    "case when then else end with recursive over partition rows range filter within asc desc nulls first last "
    "and not cast count sum avg min max coalesce nullif round lower upper trim btrim length text numeric "
    "integer bigint real double precision decimal boolean date timestamp interval public values".split()
)


def successful_observation(observation):
    """A result table or the explicit empty result. Errors and blank replies carry no fact."""
    return isinstance(observation, str) and bool(observation.strip()) and not observation.startswith(
        ("SQL Error:", "Error:", "Error calling DB environment:"))


def answered(reply):
    text = reply.strip() if isinstance(reply, str) else ""
    return bool(text) and text.casefold() != OUT_OF_SCOPE_REPLY.casefold() and not text.startswith(
        ("Error:", "No response from user."))


def _identifiers(sql):
    return {word for word in map(str.casefold, _WORD.findall(sql)) if len(word) > 2 and word not in _SQL_WORDS}


@dataclass(frozen=True)
class Decision:
    """The verdict for one candidate. Only "hold" asks for an evidence action."""
    status: str
    evidence: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()


class BlindRetryGuard:
    """Track what was learned since the latest generic rejection of each phase.

    Evidence belongs to the phase and rejection it followed. Repeated questions,
    statements and outputs are compared across the whole episode. A verdict is
    read only as the reply the runner already receives from its submission.
    """

    def __init__(self, costs):
        self.costs = costs
        self.pending = {}
        self.spent = set()
        self.statements = set()
        self.questions = set()
        self.outputs = set()
        self.samples = set()

    def submitted(self, phase, sql, verdict):
        """Open a pending rejection after the generic verdict, and close it after any other reply."""
        self.statements.add(sql)
        generic = isinstance(verdict, str) and verdict.partition("\n")[0] == (
            f"SQL failed Phase {phase}. Your SQL is not correct.")
        self.pending = {phase: {"sql": sql, "evidence": []}} if generic else {}

    def sampled(self, sample):
        """Remember the engine's own sample of a rejected SQL. It shows that result and no new fact."""
        self.samples.add(sample)

    def known_question(self, question):
        return " ".join(question.casefold().split()) in self.questions

    def known_statement(self, sql):
        return sql in self.statements

    def relevant_probe(self, sql, context):
        """Reject a repeated probe or a probe with no symbol in the recovery context."""
        return not self.known_statement(sql) and bool(_identifiers(sql) & _identifiers(context))

    def asked(self, phase, question, reply):
        self.questions.add(" ".join(question.casefold().split()))
        if not answered(reply):
            kind = "ask_unanswered"
        elif reply in self.outputs:
            kind = "ask_repeat"
        else:
            kind = "ask"
        self.outputs.add(reply)
        return self._record(phase, kind, None)

    def probed(self, phase, sql, observation):
        if not successful_observation(observation):
            kind = "probe_error"
        elif sql in self.statements or observation != _EMPTY_RESULT and (
                observation in self.outputs
                or any(observation[:len(sample)] == sample for sample in self.samples)):
            # An empty result from a new statement is a new fact. A repeated table is not.
            kind = "probe_repeat"
        else:
            kind = "probe"
        self.statements.add(sql)
        self.outputs.add(observation)
        return self._record(phase, kind, sql)

    def demonstrated(self, phase, kind):
        """Record a correction the engine has already verified against this rejection."""
        return self._record(phase, kind, None)

    def _record(self, phase, kind, sql):
        if phase in self.pending:
            self.pending[phase]["evidence"].append((kind, sql))
        return kind

    def _evidence(self, phase, candidate):
        """Label what followed the rejection. A probe counts when it reads something either SQL names."""
        pending = self.pending[phase]
        related = _identifiers(pending["sql"]) | _identifiers(candidate)
        return tuple("probe_unrelated" if kind == "probe" and not related & _identifiers(sql) else kind
                     for kind, sql in pending["evidence"])

    def material(self, phase, candidate, *, accept_ask=True):
        """Name the evidence since the rejection that can support changing it into the candidate."""
        if phase not in self.pending:
            return ()
        return tuple(kind for kind in self._evidence(phase, candidate)
                     if kind == "probe" or (accept_ask and kind == "ask") or kind.startswith("verified_"))

    def review(self, phase, candidate, budget, *, allowed=("ASK", "PROBE"), turn_available=True, verified=(),
               accept_ask=True):
        """Decide whether the candidate may be sent as it is.

        The evidence actions are those the runner already allows on this turn
        and that leave the coins of one submission untouched.
        """
        pending = self.pending.get(phase)
        if pending is None:
            return Decision("no_pending_rejection")
        evidence = (*self.material(phase, candidate, accept_ask=accept_ask), *verified)
        if evidence:
            return Decision("supported", evidence)
        seen = self._evidence(phase, candidate)
        if phase in self.spent:
            return Decision("attempt_spent", seen)
        reserve = self.costs["submit_sql"]
        affordable = tuple(name for name, price in (("ASK", "ask_user"), ("PROBE", "execute_sql"))
                           if budget >= self.costs[price] + reserve)
        if not affordable or not turn_available:
            return Decision("no_reserve", seen)
        actions = tuple(name for name in affordable if name in allowed)
        if not actions:
            return Decision("exploration_closed", seen)
        return Decision("hold", seen, actions)

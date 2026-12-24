# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import unittest
from decimal import Decimal

from examples.sql_benchmark.bird_retry_selection import RetrySelection, RetryWitness, select_verified_retry


class RetrySelectionTests(unittest.TestCase):
    def test_prefers_fully_verified_alternative_to_contradicted_standard(self):
        witnesses = (RetryWitness("equal_amounts", (Decimal("80"), 3)),
                     RetryWitness("nullable_amount", (None, 2)))
        observed = {
            ("equal_amounts", "standard"): [(40, 3)],
            ("equal_amounts", "per_aggregate"): [(80, 3)],
            ("nullable_amount", "standard"): [(None, 2)],
            ("nullable_amount", "per_aggregate"): [(None, 2)],
        }

        def verify():
            return select_verified_retry("standard", "per_aggregate", witnesses=witnesses,
                                         read=lambda name, sql: observed[(name, sql)])

        self.assertEqual(verify(), RetrySelection("per_aggregate", "only_per_aggregate_verified", 2))
        observed["nullable_amount", "per_aggregate"] = [(None, 1)]
        self.assertEqual(verify(), RetrySelection("standard", "neither_verified", 2))
        observed["equal_amounts", "standard"] = None
        self.assertEqual(verify(), RetrySelection("standard", "incomplete_witness", 0))

    def test_retains_verified_standard_on_tie_or_wrong_second_output(self):
        witness = RetryWitness("two_outputs", (80, 3))
        for alternate in ([(80, 3)], [(80, 2)], [(80, 3, 0)], [(80, 3), (80, 3)]):
            with self.subTest(alternate=alternate):
                result = select_verified_retry("standard", "per_aggregate", witnesses=(witness,),
                                               read=lambda _, sql: [(80, 3)] if sql == "standard" else alternate)
                self.assertEqual(result, RetrySelection("standard", "standard_verified", 1))

    def test_no_read_for_identical_statements_or_untrusted_witness(self):
        def unexpected(*_):
            self.fail("An unusable witness must not execute a query")

        self.assertEqual(select_verified_retry("same", "same", witnesses=(), read=unexpected).reason,
                         "same_submission")
        for witnesses in ((), (RetryWitness("", (1,)),), (RetryWitness("x", (Decimal("NaN"),)),),
                          (RetryWitness("x", (1,)), RetryWitness("x", (2,)))):
            self.assertEqual(select_verified_retry("a", "b", witnesses=witnesses, read=unexpected).reason,
                             "missing_or_invalid_witness")

    def test_boolean_does_not_match_integer_and_nonfinite_observation_abstains(self):
        witness = RetryWitness("typed", (1,))
        self.assertEqual(select_verified_retry("standard", "per_aggregate", witnesses=(witness,),
                         read=lambda _, sql: [(True,)] if sql == "standard" else [(1,)]).selected,
                         "per_aggregate")
        self.assertEqual(select_verified_retry("standard", "per_aggregate", witnesses=(witness,),
                         read=lambda _, sql: [(Decimal("NaN"),)] if sql == "standard" else [(1,)]).reason,
                         "incomplete_witness")

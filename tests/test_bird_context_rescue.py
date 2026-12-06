# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
import unittest

from examples.sql_benchmark.bird_context_rescue import concise_observations


class ContextRescueTests(unittest.TestCase):
    def test_only_paid_schema_can_enter_context(self):
        ddl = 'CREATE TABLE units (\nunit_id integer\n);\n'
        self.assertNotIn('secret', concise_observations('Count units.', [], full_paid_schema='secret'))
        paid = [{'tool':'get_schema','result':ddl}]
        result = concise_observations('Count units.', paid, full_paid_schema='unrelated secret')
        self.assertIn('unit_id integer', result)
        self.assertNotIn('secret', result)

    def test_preserves_paid_clarification_and_last_observation(self):
        history = [
            {'tool':'get_knowledge_definition','args':{'knowledge_name':'X'},'result':'old definition'},
            {'tool':'get_knowledge_definition','args':{'knowledge_name':'X'},'result':'current definition'},
            {'tool':'ask_user','args':{'question':'Which year?'},'result':'Use 2023.'},
        ]
        result = concise_observations('Count units.',history)
        self.assertIn('current definition',result)
        self.assertIn('Use 2023.',result)
        self.assertNotIn('old definition',result)
        with self.assertRaises(ValueError):
            concise_observations('Count units.',history + [{'tool':'submit_sql','result':'wrong'}])

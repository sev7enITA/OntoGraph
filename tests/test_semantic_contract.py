# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Offline cases for the semantic contract: binding, dimensions and selection."""

import copy
import json
import pickle
import random
import unittest
from dataclasses import FrozenInstanceError, asdict, replace
from itertools import combinations_with_replacement, permutations, product

from ontograph.semantic_contract import (
    AMBIGUOUS_ALTERNATIVES, ALTERNATIVE_VERIFIED, CONTRADICTED, NO_VERIFIED_ALTERNATIVE,
    PRIMARY_UNVERIFIED, PRIMARY_VERIFIED, REASONS, STATES, UNKNOWN, VERIFIED,
    Assessment, Contract, Selection, Witness, choose_candidate, evaluate_contract,
)

POPULATION = ("atom:order.status=shipped", "atom:order.region=emea")
GRAIN = {"revenue": ("region", "month"), "order_count": ("region",), "grand_total": ()}
CONTRACT = Contract(release="orders-2026.12", snapshot="snapshot-0042", scope="tenant/emea",
                    population=POPULATION, grain=GRAIN)
ALL_UNKNOWN = Assessment(UNKNOWN, UNKNOWN, UNKNOWN)
ALL_VERIFIED = Assessment(VERIFIED, VERIFIED, VERIFIED)


def witness(**changes):
    """Fully verifying evidence for CONTRACT, with selected fields replaced."""
    fields = {"release": CONTRACT.release, "snapshot": CONTRACT.snapshot, "scope": CONTRACT.scope,
              "source": "warehouse-probe", "population": POPULATION, "grain": GRAIN, "complete": True}
    return Witness(**{**fields, **changes})


def grain(**changes):
    return {**GRAIN, **changes}


# One witness per combination of dimension states, used by the exhaustive holdouts.
POPULATION_BY_STATE = {VERIFIED: POPULATION, CONTRADICTED: POPULATION[:1], UNKNOWN: None}
GRAIN_BY_STATE = {VERIFIED: GRAIN, CONTRADICTED: grain(revenue=("region",)),
                  UNKNOWN: {"revenue": ("region", "month"), "order_count": ("region",)}}
COMPLETE_BY_STATE = {VERIFIED: True, CONTRADICTED: False, UNKNOWN: None}
ORDERED_STATES = (VERIFIED, CONTRADICTED, UNKNOWN)
WITNESS_BY_STATES = {
    states: witness(population=POPULATION_BY_STATE[states[0]], grain=GRAIN_BY_STATE[states[1]],
                    complete=COMPLETE_BY_STATE[states[2]])
    for states in product(ORDERED_STATES, repeat=3)
}


class IdentityBindingTests(unittest.TestCase):
    def test_absent_witness_is_unknown(self):
        self.assertEqual(evaluate_contract(CONTRACT, None), ALL_UNKNOWN)

    def test_bound_complete_evidence_verifies_every_dimension(self):
        self.assertEqual(evaluate_contract(CONTRACT, witness()), ALL_VERIFIED)

    def test_stale_or_foreign_context_never_verifies_or_contradicts(self):
        mismatches = {
            "stale snapshot": {"snapshot": "snapshot-0041"},
            "newer snapshot": {"snapshot": "snapshot-0043"},
            "previous release": {"release": "orders-2026.11"},
            "other scope": {"scope": "tenant/apac"},
            "broader scope": {"scope": "tenant"},
            "release case": {"release": "Orders-2026.12"},
            "padded release": {"release": "orders-2026.12 "},
            "scope prefix": {"scope": "tenant/emea/it"},
            "empty snapshot": {"snapshot": ""},
            "swapped fields": {"release": CONTRACT.snapshot, "snapshot": CONTRACT.release},
        }
        for label, identity in mismatches.items():
            for states, evidence in WITNESS_BY_STATES.items():
                with self.subTest(label, states=states):
                    stale = replace(evidence, **identity)
                    self.assertEqual(evaluate_contract(CONTRACT, stale), ALL_UNKNOWN)

    def test_evidence_without_a_source_is_unknown(self):
        for source in ("", " ", "\t\n"):
            for states, evidence in WITNESS_BY_STATES.items():
                with self.subTest(source=source, states=states):
                    anonymous = replace(evidence, source=source)
                    self.assertEqual(evaluate_contract(CONTRACT, anonymous), ALL_UNKNOWN)

    def test_unbound_evidence_is_unknown_even_when_coverage_is_not_required(self):
        optional = replace(CONTRACT, requires_complete=False)
        self.assertEqual(evaluate_contract(optional, None), ALL_UNKNOWN)
        self.assertEqual(evaluate_contract(optional, witness(snapshot="snapshot-0041")), ALL_UNKNOWN)
        self.assertEqual(evaluate_contract(optional, witness(source="")), ALL_UNKNOWN)

    def test_unbound_evidence_is_unknown_even_when_the_contract_imposes_nothing(self):
        open_contract = replace(CONTRACT, population=(), grain={}, requires_complete=False)
        self.assertEqual(evaluate_contract(open_contract, None), ALL_UNKNOWN)
        for label, identity in {"stale snapshot": {"snapshot": "snapshot-0041"},
                                "other release": {"release": "orders-2026.11"},
                                "other scope": {"scope": "tenant/apac"},
                                "no source": {"source": " "}}.items():
            for evidence in (witness(), witness(population=None, grain=None, complete=None)):
                with self.subTest(label, attested=evidence.population is not None):
                    self.assertEqual(evaluate_contract(open_contract, replace(evidence, **identity)),
                                     ALL_UNKNOWN)
        bare = Witness(CONTRACT.release, CONTRACT.snapshot, CONTRACT.scope, "catalog")
        self.assertEqual(evaluate_contract(open_contract, bare), ALL_VERIFIED)


class PopulationTests(unittest.TestCase):
    def state(self, population, contract=CONTRACT):
        return evaluate_contract(contract, witness(population=population)).population

    def test_exact_set_is_verified_in_any_order(self):
        self.assertEqual(self.state(POPULATION), VERIFIED)
        self.assertEqual(self.state(POPULATION[::-1]), VERIFIED)
        self.assertEqual(self.state(POPULATION + POPULATION[:1]), VERIFIED)

    def test_missing_evidence_is_unknown(self):
        self.assertEqual(self.state(None), UNKNOWN)

    def test_a_different_attested_set_contradicts(self):
        cases = {
            "missing atom": POPULATION[:1],
            "extra atom": POPULATION + ("atom:order.channel=web",),
            "replaced atom": (POPULATION[0], "atom:order.region=apac"),
            "no predicate": (),
            "identifier case": tuple(atom.upper() for atom in POPULATION),
        }
        for label, population in cases.items():
            with self.subTest(label):
                self.assertEqual(self.state(population), CONTRADICTED)

    def test_empty_contract_population_imposes_no_requirement(self):
        unfiltered = replace(CONTRACT, population=())
        for attested in (None, (), POPULATION[:1], POPULATION):
            with self.subTest(attested=attested):
                self.assertEqual(self.state(attested, unfiltered), VERIFIED)
        self.assertEqual(evaluate_contract(unfiltered, witness(population=None, grain=None, complete=None)),
                         Assessment(VERIFIED, UNKNOWN, UNKNOWN))
        self.assertEqual(evaluate_contract(unfiltered, witness(population=None, complete=False)),
                         Assessment(VERIFIED, VERIFIED, CONTRADICTED))

    def test_population_does_not_leak_into_other_dimensions(self):
        self.assertEqual(evaluate_contract(CONTRACT, witness(population=())),
                         Assessment(CONTRADICTED, VERIFIED, VERIFIED))
        self.assertEqual(evaluate_contract(CONTRACT, witness(population=None)),
                         Assessment(UNKNOWN, VERIFIED, VERIFIED))


class GrainTests(unittest.TestCase):
    def state(self, attested, contract=CONTRACT):
        return evaluate_contract(contract, witness(grain=attested)).grain

    def test_every_required_output_must_match(self):
        self.assertEqual(self.state(GRAIN), VERIFIED)
        self.assertEqual(self.state(grain(revenue=("month", "region"))), VERIFIED)
        self.assertEqual(self.state(dict(reversed(GRAIN.items()))), VERIFIED)

    def test_missing_evidence_is_unknown(self):
        self.assertEqual(self.state(None), UNKNOWN)
        self.assertEqual(self.state({}), UNKNOWN)
        for output in GRAIN:
            with self.subTest(missing=output):
                self.assertEqual(self.state({name: keys for name, keys in GRAIN.items() if name != output}),
                                 UNKNOWN)

    def test_an_incompatible_key_contradicts(self):
        cases = {
            "different key": grain(order_count=("month",)),
            "extra key": grain(order_count=("region", "month")),
            "missing key": grain(revenue=("region",)),
            "key case": grain(order_count=("Region",)),
        }
        for label, attested in cases.items():
            with self.subTest(label):
                self.assertEqual(self.state(attested), CONTRADICTED)

    def test_a_contradicted_output_wins_over_a_missing_one(self):
        for missing, wrong in permutations(GRAIN, 2):
            attested = {name: keys for name, keys in GRAIN.items() if name != missing}
            attested[wrong] = ("customer",)
            with self.subTest(missing=missing, wrong=wrong):
                self.assertEqual(self.state(attested), CONTRADICTED)

    def test_scalar_unit_needs_an_explicit_attestation(self):
        self.assertEqual(self.state({name: keys for name, keys in GRAIN.items() if name != "grand_total"}),
                         UNKNOWN)
        self.assertEqual(self.state(grain(grand_total=("region",))), CONTRADICTED)
        self.assertEqual(self.state(grain(order_count=())), CONTRADICTED)
        scalar = replace(CONTRACT, grain={"grand_total": ()})
        self.assertEqual(self.state({"grand_total": ()}, scalar), VERIFIED)
        self.assertEqual(self.state({}, scalar), UNKNOWN)
        self.assertEqual(self.state(None, scalar), UNKNOWN)

    def test_different_aggregates_stay_distinct(self):
        renamed = {"revenue_sum": GRAIN["revenue"], "order_count": GRAIN["order_count"],
                   "grand_total": GRAIN["grand_total"]}
        self.assertEqual(self.state(renamed), UNKNOWN)
        self.assertEqual(self.state({name.upper(): keys for name, keys in GRAIN.items()}), UNKNOWN)
        swapped = grain(revenue=GRAIN["order_count"], order_count=GRAIN["revenue"])
        self.assertEqual(self.state(swapped), CONTRADICTED)
        same_keys = replace(CONTRACT, grain={"revenue": ("region",), "average_revenue": ("region",)})
        self.assertEqual(self.state({"revenue": ("region",)}, same_keys), UNKNOWN)
        self.assertEqual(self.state({"revenue": ("region",), "average_revenue": ("region",)}, same_keys),
                         VERIFIED)

    def test_outputs_outside_the_contract_are_not_evaluated(self):
        self.assertEqual(self.state(grain(margin=("customer",))), VERIFIED)

    def test_contract_without_outputs_imposes_no_requirement(self):
        no_outputs = replace(CONTRACT, grain={})
        for attested in (None, {}, GRAIN, {"margin": ("customer",)}):
            with self.subTest(attested=attested):
                self.assertEqual(self.state(attested, no_outputs), VERIFIED)
        self.assertEqual(evaluate_contract(no_outputs, witness(population=None, grain=None, complete=None)),
                         Assessment(UNKNOWN, VERIFIED, UNKNOWN))

    def test_declared_scalar_output_is_still_a_requirement(self):
        count = replace(CONTRACT, population=(), grain={"count": ()})
        self.assertEqual(self.state(None, count), UNKNOWN)
        self.assertEqual(self.state({}, count), UNKNOWN)
        self.assertEqual(self.state({"total": ()}, count), UNKNOWN)
        self.assertEqual(self.state({"count": ("region",)}, count), CONTRADICTED)
        self.assertEqual(self.state({"count": ()}, count), VERIFIED)
        self.assertEqual(evaluate_contract(count, witness(population=None, grain=None)),
                         Assessment(VERIFIED, UNKNOWN, VERIFIED))

    def test_grain_does_not_leak_into_other_dimensions(self):
        self.assertEqual(evaluate_contract(CONTRACT, witness(grain=grain(revenue=("region",)))),
                         Assessment(VERIFIED, CONTRADICTED, VERIFIED))


class CoverageTests(unittest.TestCase):
    def test_coverage_follows_the_attested_measurement(self):
        self.assertEqual(evaluate_contract(CONTRACT, witness(complete=True)).coverage, VERIFIED)
        self.assertEqual(evaluate_contract(CONTRACT, witness(complete=False)).coverage, CONTRADICTED)

    def test_void_coverage_is_unknown(self):
        self.assertEqual(evaluate_contract(CONTRACT, witness(complete=None)),
                         Assessment(VERIFIED, VERIFIED, UNKNOWN))
        self.assertEqual(evaluate_contract(CONTRACT, Witness(CONTRACT.release, CONTRACT.snapshot,
                                                             CONTRACT.scope, "catalog")), ALL_UNKNOWN)

    def test_optional_coverage_is_not_imposed(self):
        optional = replace(CONTRACT, requires_complete=False)
        for complete in (True, False, None):
            with self.subTest(complete=complete):
                self.assertEqual(evaluate_contract(optional, witness(complete=complete)), ALL_VERIFIED)
        self.assertEqual(evaluate_contract(optional, witness(complete=False, population=())),
                         Assessment(CONTRADICTED, VERIFIED, VERIFIED))

    def test_every_combination_of_dimension_states_is_independent(self):
        for states, evidence in WITNESS_BY_STATES.items():
            with self.subTest(states=states):
                assessment = evaluate_contract(CONTRACT, evidence)
                self.assertEqual(assessment, Assessment(*states))
                self.assertEqual(assessment.verified, set(states) == {VERIFIED})
                self.assertEqual(assessment.contradicted, CONTRADICTED in states)


def expected_selection(primary_states, alternatives):
    """Decision table written independently of the implementation."""
    if CONTRADICTED not in primary_states:
        verified = all(state == VERIFIED for state in primary_states)
        return "primary", PRIMARY_VERIFIED if verified else PRIMARY_UNVERIFIED
    verified = [name for name, states in alternatives.items() if all(state == VERIFIED for state in states)]
    if len(verified) == 1:
        return verified[0], ALTERNATIVE_VERIFIED
    return None, AMBIGUOUS_ALTERNATIVES if verified else NO_VERIFIED_ALTERNATIVE


class SelectionTests(unittest.TestCase):
    contradicted = witness(population=POPULATION[:1])

    def test_verified_primary_is_kept_despite_verified_alternatives(self):
        selection = choose_candidate("first", {"first": witness(), "retry": witness(), "other": witness()},
                                     CONTRACT)
        self.assertEqual((selection.selected, selection.reason), ("first", PRIMARY_VERIFIED))
        self.assertEqual(selection.assessments,
                         {name: ALL_VERIFIED for name in ("first", "retry", "other")})

    def test_unverified_primary_is_never_replaced(self):
        primaries = {
            "absent witness": None,
            "stale snapshot": witness(snapshot="snapshot-0041"),
            "stale and disagreeing": replace(self.contradicted, snapshot="snapshot-0041"),
            "other release": replace(self.contradicted, release="orders-2026.11"),
            "other scope": replace(self.contradicted, scope="tenant/apac"),
            "no source": replace(self.contradicted, source=""),
            "no population": witness(population=None),
            "partial grain": witness(grain={"revenue": GRAIN["revenue"]}),
            "void coverage": witness(complete=None),
            "identity only": Witness(CONTRACT.release, CONTRACT.snapshot, CONTRACT.scope, "catalog"),
        }
        for label, evidence in primaries.items():
            with self.subTest(label):
                selection = choose_candidate("first", {"first": evidence, "retry": witness()}, CONTRACT)
                self.assertEqual((selection.selected, selection.reason), ("first", PRIMARY_UNVERIFIED))
                self.assertFalse(selection.assessments["first"].contradicted)
                self.assertEqual(selection.assessments["retry"], ALL_VERIFIED)

    def test_primary_must_be_one_of_the_candidates(self):
        for candidates in ({}, {"retry": witness()}, {"retry": self.contradicted}, {"First": witness()},
                           {"first ": witness()}, {"retry": None}):
            with self.subTest(candidates=sorted(candidates)), self.assertRaises(ValueError):
                choose_candidate("first", candidates, CONTRACT)

    def test_primary_listed_without_a_witness_is_kept_unverified(self):
        for others in ({}, {"retry": witness()}, {"retry": witness(), "other": witness()},
                       {"retry": self.contradicted}, {"retry": None}):
            with self.subTest(others=sorted(others)):
                selection = choose_candidate("first", {"first": None, **others}, CONTRACT)
                self.assertEqual((selection.selected, selection.reason), ("first", PRIMARY_UNVERIFIED))
                self.assertEqual(selection.assessments["first"], ALL_UNKNOWN)
                self.assertEqual(set(selection.assessments), {"first", *others})

    def test_contract_without_requirements_verifies_bound_candidates_only(self):
        open_contract = replace(CONTRACT, population=(), grain={}, requires_complete=False)
        bare = Witness(CONTRACT.release, CONTRACT.snapshot, CONTRACT.scope, "catalog")
        stale = replace(bare, snapshot="snapshot-0041")
        self.assertEqual(choose_candidate("first", {"first": bare, "retry": stale}, open_contract).reason,
                         PRIMARY_VERIFIED)
        for label, primary in {"absent": None, "stale": stale}.items():
            with self.subTest(label):
                selection = choose_candidate("first", {"first": primary, "retry": bare}, open_contract)
                self.assertEqual((selection.selected, selection.reason), ("first", PRIMARY_UNVERIFIED))
        partly = replace(CONTRACT, population=(), grain={"count": ()})
        selection = choose_candidate("first", {
            "first": replace(bare, grain={"count": ("region",)}), "implicit": replace(bare, complete=True),
            "retry": replace(bare, grain={"count": ()}, complete=True)}, partly)
        self.assertEqual((selection.selected, selection.reason), ("retry", ALTERNATIVE_VERIFIED))
        self.assertEqual(selection.assessments["implicit"], Assessment(VERIFIED, UNKNOWN, VERIFIED))

    def test_contradicted_primary_yields_to_the_single_verified_alternative(self):
        for label, primary in {"population": self.contradicted, "coverage": witness(complete=False),
                               "grain": witness(grain=grain(grand_total=("region",)))}.items():
            with self.subTest(label):
                selection = choose_candidate("first", {
                    "first": primary, "retry": witness(source="catalog-lineage"),
                    "stale": witness(snapshot="snapshot-0041"), "partial": witness(complete=None),
                    "wrong": witness(population=()), "absent": None,
                }, CONTRACT)
                self.assertEqual((selection.selected, selection.reason), ("retry", ALTERNATIVE_VERIFIED))

    def test_contradicted_primary_without_a_verified_alternative_selects_nothing(self):
        alternatives = {
            "none": {},
            "absent": {"retry": None},
            "stale": {"retry": witness(snapshot="snapshot-0041")},
            "other release": {"retry": witness(release="orders-2026.11")},
            "other scope": {"retry": witness(scope="tenant/apac")},
            "no source": {"retry": witness(source="")},
            "void coverage": {"retry": witness(complete=None)},
            "missing output": {"retry": witness(grain={"revenue": GRAIN["revenue"]})},
            "no population": {"retry": witness(population=None)},
            "contradicted": {"retry": witness(complete=False)},
            "several insufficient": {"a": witness(complete=None), "b": witness(population=None), "c": None},
        }
        for label, others in alternatives.items():
            with self.subTest(label):
                selection = choose_candidate("first", {"first": self.contradicted, **others}, CONTRACT)
                self.assertEqual((selection.selected, selection.reason), (None, NO_VERIFIED_ALTERNATIVE))

    def test_several_verified_alternatives_are_ambiguous(self):
        selection = choose_candidate("first", {
            "first": self.contradicted, "retry": witness(), "other": witness(source="catalog-lineage"),
            "partial": witness(complete=None),
        }, CONTRACT)
        self.assertEqual((selection.selected, selection.reason), (None, AMBIGUOUS_ALTERNATIVES))
        self.assertEqual(selection.assessments["first"], Assessment(CONTRADICTED, VERIFIED, VERIFIED))

    def test_optional_coverage_changes_which_alternative_is_verified(self):
        candidates = {"first": self.contradicted, "retry": witness(complete=None)}
        self.assertEqual(choose_candidate("first", candidates, CONTRACT).selected, None)
        selection = choose_candidate("first", candidates, replace(CONTRACT, requires_complete=False))
        self.assertEqual((selection.selected, selection.reason), ("retry", ALTERNATIVE_VERIFIED))

    def test_exhaustive_decision_table(self):
        states = list(WITNESS_BY_STATES)
        alternative_sets = [(), *((one,) for one in states), *combinations_with_replacement(states, 2)]
        checked = 0
        for primary_states in states:
            for chosen in alternative_sets:
                alternatives = {f"alternative-{index}": value for index, value in enumerate(chosen)}
                candidates = {"primary": WITNESS_BY_STATES[primary_states],
                              **{name: WITNESS_BY_STATES[value] for name, value in alternatives.items()}}
                selection = choose_candidate("primary", candidates, CONTRACT)
                self.assertEqual((selection.selected, selection.reason),
                                 expected_selection(primary_states, alternatives),
                                 (primary_states, chosen))
                self.assertIn(selection.selected, {None, *candidates})
                self.assertIn(selection.reason, REASONS)
                self.assertEqual(selection.assessments, {
                    "primary": Assessment(*primary_states),
                    **{name: Assessment(*value) for name, value in alternatives.items()}})
                checked += 1
        self.assertEqual(checked, 27 * (1 + 27 + 378))

    def test_three_verified_alternatives_stay_ambiguous(self):
        candidates = {"first": self.contradicted, **{name: witness() for name in "abc"}}
        self.assertEqual(choose_candidate("first", candidates, CONTRACT).reason, AMBIGUOUS_ALTERNATIVES)


class OrderingHoldoutTests(unittest.TestCase):
    def test_candidate_order_never_changes_the_selection(self):
        scenarios = {
            ALTERNATIVE_VERIFIED: {"first": witness(complete=False), "retry": witness(),
                                   "stale": witness(snapshot="snapshot-0041"), "absent": None},
            AMBIGUOUS_ALTERNATIVES: {"first": witness(complete=False), "retry": witness(),
                                     "other": witness(), "absent": None},
            NO_VERIFIED_ALTERNATIVE: {"first": witness(complete=False), "retry": witness(complete=None),
                                      "other": witness(population=()), "absent": None},
            PRIMARY_UNVERIFIED: {"first": None, "retry": witness(), "other": witness(), "absent": None},
            PRIMARY_VERIFIED: {"first": witness(), "retry": witness(), "other": witness(complete=False),
                               "absent": None},
        }
        for reason, candidates in scenarios.items():
            reference = choose_candidate("first", candidates, CONTRACT)
            self.assertEqual(reference.reason, reason)
            for order in permutations(candidates):
                with self.subTest(reason=reason, order=order):
                    reordered = {name: candidates[name] for name in order}
                    selection = choose_candidate("first", reordered, CONTRACT)
                    self.assertEqual(selection, reference)
                    self.assertEqual(list(selection.assessments), sorted(candidates))
                    self.assertEqual(hash(selection), hash(reference))

    def test_shuffled_declarations_and_evidence_assess_identically(self):
        shuffle = random.Random(20261226).shuffle
        atoms = [f"atom:{index:02d}" for index in range(12)]
        outputs = {f"measure_{index}": [f"key_{key}" for key in range(index % 4)] for index in range(8)}
        reference_contract = replace(CONTRACT, population=tuple(atoms),
                                     grain={name: tuple(keys) for name, keys in outputs.items()})
        for trial in range(200):
            def shuffled():
                population = list(atoms)
                shuffle(population)
                names = list(outputs)
                shuffle(names)
                keyed = {}
                for name in names:
                    keys = list(outputs[name])
                    shuffle(keys)
                    keyed[name] = tuple(keys)
                return tuple(population), keyed

            declared_population, declared_grain = shuffled()
            attested_population, attested_grain = shuffled()
            contract = replace(CONTRACT, population=declared_population, grain=declared_grain)
            with self.subTest(trial=trial):
                self.assertEqual(contract, reference_contract)
                self.assertEqual(hash(contract), hash(reference_contract))
                self.assertEqual(evaluate_contract(
                    contract, witness(population=attested_population, grain=attested_grain)), ALL_VERIFIED)
                self.assertEqual(evaluate_contract(contract, witness(
                    population=attested_population[1:], grain=attested_grain)).population, CONTRADICTED)

    def test_sets_lists_and_tuples_declare_the_same_contract(self):
        for collection in (tuple, list, set, frozenset):
            with self.subTest(collection=collection.__name__):
                contract = replace(CONTRACT, population=collection(POPULATION),
                                   grain={name: collection(keys) for name, keys in GRAIN.items()})
                evidence = witness(population=collection(POPULATION),
                                   grain={name: collection(keys) for name, keys in GRAIN.items()})
                self.assertEqual(contract, CONTRACT)
                self.assertEqual(evidence, witness())
                self.assertEqual(evaluate_contract(contract, evidence), ALL_VERIFIED)
                self.assertIs(type(contract.population), tuple)
                self.assertIs(type(evidence.grain["revenue"]), tuple)


class ImmutabilityTests(unittest.TestCase):
    def test_records_are_frozen(self):
        records = {
            CONTRACT: ("population", ()),
            witness(): ("complete", False),
            ALL_UNKNOWN: ("population", VERIFIED),
            choose_candidate("first", {"first": None}, CONTRACT): ("selected", "retry"),
        }
        for record, (field, value) in records.items():
            with self.subTest(type(record).__name__), self.assertRaises(FrozenInstanceError):
                setattr(record, field, value)

    def test_nested_mappings_reject_every_mutation(self):
        selection = choose_candidate("first", {"first": witness()}, CONTRACT)
        for mapping, key, value in ((CONTRACT.grain, "revenue", ()), (witness().grain, "revenue", ()),
                                    (selection.assessments, "first", ALL_UNKNOWN)):
            before = dict(mapping)
            mutations = [
                lambda: mapping.__setitem__(key, value), lambda: mapping.__delitem__(key),
                lambda: mapping.update({key: value}), lambda: mapping.pop(key), mapping.popitem,
                mapping.clear, lambda: mapping.setdefault("added", value),
                lambda: mapping.__ior__({key: value}),
            ]
            for index, mutate in enumerate(mutations):
                with self.subTest(type(mapping).__name__, mutation=index), self.assertRaises(TypeError):
                    mutate()
            self.assertEqual(mapping, before)

    def test_later_changes_to_caller_data_do_not_reach_the_records(self):
        population = list(POPULATION)
        keys = list(GRAIN["revenue"])
        declared = {**GRAIN, "revenue": keys}
        attested = {name: list(value) for name, value in GRAIN.items()}
        contract = replace(CONTRACT, population=population, grain=declared)
        evidence = witness(population=population, grain=attested)
        candidates = {"first": witness(complete=False), "retry": evidence}
        selection = choose_candidate("first", candidates, contract)

        population.append("atom:order.channel=web")
        keys.clear()
        declared["margin"] = ("customer",)
        attested["revenue"].append("customer")
        del attested["grand_total"]
        candidates["other"] = witness()
        candidates["first"] = witness()

        self.assertEqual(contract, CONTRACT)
        self.assertEqual(evidence, witness())
        self.assertEqual(evaluate_contract(contract, evidence), ALL_VERIFIED)
        self.assertEqual((selection.selected, selection.reason), ("retry", ALTERNATIVE_VERIFIED))
        self.assertEqual(set(selection.assessments), {"first", "retry"})
        self.assertEqual(selection.assessments["first"], Assessment(VERIFIED, VERIFIED, CONTRADICTED))

    def test_evaluation_leaves_its_inputs_untouched(self):
        evidence = witness(complete=False)
        candidates = {"first": evidence, "retry": witness(), "absent": None}
        snapshot = (copy.deepcopy(CONTRACT), copy.deepcopy(evidence), dict(candidates))
        first = choose_candidate("first", candidates, CONTRACT)
        second = choose_candidate("first", candidates, CONTRACT)
        self.assertEqual(first, second)
        self.assertEqual((CONTRACT, evidence, candidates), snapshot)

    def test_records_hash_copy_pickle_and_serialize(self):
        selection = choose_candidate("first", {"first": witness(complete=False), "retry": witness()},
                                     CONTRACT)
        for record in (CONTRACT, witness(), ALL_VERIFIED, selection):
            with self.subTest(type(record).__name__):
                self.assertEqual({record: 1}[copy.deepcopy(record)], 1)
                self.assertEqual(pickle.loads(pickle.dumps(record)), record)
                json.dumps(asdict(record), sort_keys=True)
        self.assertEqual(asdict(selection)["assessments"]["retry"],
                         {"population": VERIFIED, "grain": VERIFIED, "coverage": VERIFIED})
        self.assertEqual(json.loads(json.dumps(asdict(CONTRACT)))["grain"]["grand_total"], [])
        with self.assertRaises(TypeError):
            pickle.loads(pickle.dumps(CONTRACT)).grain["revenue"] = ()


class MalformedInputTests(unittest.TestCase):
    def test_contract_rejects_invalid_declarations(self):
        cases = {
            "empty release": {"release": ""},
            "blank snapshot": {"snapshot": "  "},
            "missing scope": {"scope": None},
            "population as text": {"population": "atom:order.status=shipped"},
            "population missing": {"population": None},
            "empty atom": {"population": ("",)},
            "padded atom": {"population": (" atom:order.status=shipped",)},
            "numeric atom": {"population": (7,)},
            "grain as sequence": {"grain": (("revenue", ("region",)),)},
            "grain missing": {"grain": None},
            "keys as text": {"grain": {"revenue": "region"}},
            "keys missing": {"grain": {"revenue": None}},
            "empty key": {"grain": {"revenue": ("",)}},
            "empty output": {"grain": {"": ("region",)}},
            "numeric output": {"grain": {3: ("region",)}},
            "truthy completeness": {"requires_complete": 1},
        }
        for label, change in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                replace(CONTRACT, **change)

    def test_witness_rejects_invalid_evidence(self):
        cases = {
            "missing release": {"release": None},
            "numeric snapshot": {"snapshot": 42},
            "missing source": {"source": None},
            "population as text": {"population": "atom:order.status=shipped"},
            "empty atom": {"population": ("",)},
            "nested atoms": {"population": (POPULATION,)},
            "grain as sequence": {"grain": ["revenue"]},
            "keys as text": {"grain": {"revenue": "region"}},
            "keys missing": {"grain": {"revenue": None}},
            "truthy completeness": {"complete": 1},
            "text completeness": {"complete": "true"},
        }
        for label, change in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                witness(**change)

    def test_assessment_and_selection_reject_invalid_values(self):
        self.assertEqual(STATES, {VERIFIED, CONTRADICTED, UNKNOWN})
        for states in (("valid", UNKNOWN, UNKNOWN), (UNKNOWN, None, UNKNOWN), (UNKNOWN, UNKNOWN, True)):
            with self.subTest(states=states), self.assertRaises(ValueError):
                Assessment(*states)
        for arguments in ((7, PRIMARY_VERIFIED, {}), ("first", "", {}), ("first", PRIMARY_VERIFIED, None),
                          ("first", PRIMARY_VERIFIED, {"first": VERIFIED}),
                          ("first", PRIMARY_VERIFIED, {1: ALL_VERIFIED})):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                Selection(*arguments)

    def test_functions_reject_objects_that_are_not_contracts_or_witnesses(self):
        evidence = asdict(witness())
        calls = {
            "contract as mapping": lambda: evaluate_contract(asdict(CONTRACT), witness()),
            "witness as mapping": lambda: evaluate_contract(CONTRACT, evidence),
            "candidate as mapping": lambda: choose_candidate("first", {"first": evidence}, CONTRACT),
            "candidates as sequence": lambda: choose_candidate("first", [("first", witness())], CONTRACT),
            "empty primary": lambda: choose_candidate("", {"": witness()}, CONTRACT),
            "missing primary": lambda: choose_candidate(None, {}, CONTRACT),
            "numeric candidate": lambda: choose_candidate("first", {1: witness()}, CONTRACT),
            "missing contract": lambda: choose_candidate("first", {"first": None}, None),
        }
        for label, call in calls.items():
            with self.subTest(label), self.assertRaises(ValueError):
                call()


if __name__ == "__main__":
    unittest.main()

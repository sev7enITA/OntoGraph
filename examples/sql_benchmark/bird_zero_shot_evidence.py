# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Evidence checks for metrics whose population or definition may be incomplete."""

from dataclasses import dataclass
import re

from sqlglot import exp

from ontograph.semantic_contract import UNKNOWN, VERIFIED
from .bird_p1_semantic_contract import _declared_links, _definition, _field, _join_edges, _live_scopes
from .bird_zero_shot import ZeroShotCheck, _average, _conjuncts, _nonnull_values, _paired_average_check

MATCH = ("transplant_matching", "match_rec_registry")
STATUS = ("transplant_matching", "match_status")
METHOD = ("logistics", "trans_method")
EGS = ("risk_evaluation", "egs_val")
OBSERVED_COLD = ("function_and_recovery", "org_isch_time")
EXPECTED_COLD = ("compatibility_metrics", "exp_isch_time")
EXPECTED_TRANSPORT = ("compatibility_metrics", "exp_time")
TRANSPLANT_LINKS = (
    (("logistics", "log_match_registry"), MATCH),
    (("compatibility_metrics", "match_comp_registry"), MATCH),
    (("risk_evaluation", "risk_eval_registry"), MATCH),
    (("function_and_recovery", "recov_don_registry"), ("transplant_matching", "donor_ref_reg")),
)
BREAK_RATE = ("transportation", "delivery_metrics", "vehicle_metrics", "break_rate")
ACCESS = ("disasterevents", "impact_summary", "communication_and_transport", "transport_access")
EVENT_LINK = (("transportation", "transportdistref"), ("disasterevents", "distregistry"))
ENCOUNTER_FACILITY = ("encounters", "fac_id")
CLINICIAN_FACILITY = ("clinicians", "fac_connect")
FACILITY_ID = ("facilities", "fac_key")
ASSESSMENT_LINK = (("encounters", "ab_ref"), ("assessmentbasics", "ab_key"))


@dataclass(frozen=True)
class EvidenceContract:
    kind: str
    guidance: tuple[tuple[str, str], ...]
    clarification: str | None

    def prompt(self):
        return {"metric": self.kind, **dict(self.guidance)}


def compile_evidence_contract(request, fields, meaning, definitions):
    text = request.casefold()
    if (re.search(r"\b(?:completed|finished) transplants?\b", text)
            and all(word in text for word in ("transport", "average ischemia", "average graft survival"))
            and all(meaning(fields, path) for path in (STATUS, METHOD, EGS, OBSERVED_COLD, EXPECTED_COLD,
                                                     EXPECTED_TRANSPORT))
            and "completed" in meaning(fields, STATUS).casefold()
            and _declared_links(fields, TRANSPLANT_LINKS, {TRANSPLANT_LINKS[-1]: "demographics"})):
        formula = _definition(definitions, "Total Ischemia Time")
        return EvidenceContract("paired_transplant_outcomes", (
            ("time_sources", "; ".join(f"{'.'.join(path)}: {meaning(fields, path)}" for path in
                                       (OBSERVED_COLD, EXPECTED_COLD, EXPECTED_TRANSPORT))),
            ("total_formula", formula or "Unresolved. Recovery-to-transplant cold time may already cover transport. "
             "Keep the expected cold, observed cold and expected transport measures distinct."),
            ("cohort", "One contribution per completed matching record, grouped by the documented transport method. "
             "Compute both averages on the same records with a known method and both required measures present."),
            ("outputs", "Transport method, average ischemia duration in minutes, average expected graft survival."),
        ), None if formula else "Which ischemia interval is intended, and does it already include transport?")
    breakdown = _definition(definitions, "Average Vehicle Breakdown Rate")
    access = meaning(fields, ACCESS)
    if (re.search(r"\baverage vehicle (?:failure|breakdown) rate\b", text) and breakdown
            and meaning(fields, BREAK_RATE) and access and _declared_links(fields, (EVENT_LINK,), {})):
        labels = re.search(r"possible values:\s*([^.]*)", access, re.I)
        documented = tuple(label.strip() for label in labels[1].split(",")) if labels else ()
        named = any(re.search(rf"\b{re.escape(label)}\b", text, re.I) for label in documented if label)
        return EvidenceContract("vehicle_breakdown_population", (
            ("measure", f"{breakdown} Use {'.'.join(BREAK_RATE)}."),
            ("event_link", "Use the declared transportation.transportdistref to disasterevents.distregistry link "
             "for conditions defined on the disaster."),
            ("possible_transport_access", f"If the intended difficulty is route access, see {'.'.join(ACCESS)}. {access}"),
            ("population", "Use the category or categories established by the question. A vague severity adjective "
             "leaves the category boundary unresolved. Operation severity is a different field."),
        ), None if named else "Which transport-access categories qualify for the population?")
    gap = _definition(definitions, "Resource-Demand Differential")
    attrition = _definition(definitions, "Facility Attrition Risk Indicator")
    strain = _definition(definitions, "Systemically Stressed Facility Environment")
    if (re.search(r"\bfacilit(?:y|ies)\b", text) and "system strain" in text and "gap score" in text
            and gap and attrition and all(meaning(fields, path) for path in
                                         (ENCOUNTER_FACILITY, CLINICIAN_FACILITY, FACILITY_ID))
            and _declared_links(fields, (ASSESSMENT_LINK,), {})):
        return EvidenceContract("facility_strain_population", (
            ("grain", "Use one result per facility. Distinguish the encounter location from primary practice. "
             "If attribution is by encounter, prove that its local identifier aligns with the facility key."),
            ("gap_definition", gap),
            ("related_attrition_definition", attrition),
            ("population", strain or "Serious system strain remains unresolved. The paid attrition rule "
             "establishes one related indicator. The full composite and cutoff require their own source."),
            ("outputs", "Facility identifier and requested gap score. Apply only a grounded numeric limit."),
        ), None if strain else "What composite conditions qualify as serious system strain?")
    return None


def _transplant_checks(statement, scope):
    averages = [pair for item in statement.selects if (pair := _average(item)) is not None]
    where = statement.args.get("where")
    predicate = where.this if where is not None else None
    where_nonnull = tuple(_nonnull_values(predicate))
    egs = next((value for value, _ in averages if _field(value, scope) == EGS), None)
    time = next((value for value, _ in averages if egs is not None and value != egs), None)
    inputs = {_field(node, scope) for node in time.find_all(exp.Column)} if time is not None else set()
    group = statement.args.get("group")
    method = group.expressions[0] if group is not None and len(group.expressions) == 1 else None
    completed = any(isinstance(item, exp.EQ) and any(
        _field(left, scope) == STATUS and isinstance(right, exp.Literal) and right.is_string
        and right.this == "Completed" for left, right in ((item.left, item.right), (item.right, item.left)))
        for item in _conjuncts(predicate))
    paired = (_field(method, scope) == METHOD and method in where_nonnull and completed
              and _paired_average_check(statement).status == VERIFIED)
    return (
        ZeroShotCheck("transplant_time_formula", UNKNOWN,
                      "Draft uses expected cold time only. Total ischemia needs its own interval definition."
                      if inputs == {EXPECTED_COLD} else "Check time composition, units and overlap against the definition."),
        ZeroShotCheck("transplant_paired_coverage", VERIFIED if paired else UNKNOWN,
                      "Check a shared complete-case mask for the two AVG inputs and known transport on completed matches."),
        ZeroShotCheck("transplant_match_grain", UNKNOWN,
                      "Match-level multiplicity must be established separately from the common NULL mask."),
    )


def evidence_checks(contract, statement, scope, json_path):
    if contract.kind == "paired_transplant_outcomes":
        return _transplant_checks(statement, scope)
    scopes = _live_scopes(scope)
    edges = _join_edges(scopes)
    if contract.kind == "vehicle_breakdown_population":
        where = statement.args.get("where")
        access = where is not None and any(json_path(node, scope) == ACCESS for node in where.walk())
        metric = any((pair := _average(item)) is not None and json_path(pair[0], scope) == BREAK_RATE
                     for item in statement.selects)
        return (
            ZeroShotCheck("breakdown_measure_path", VERIFIED if metric else UNKNOWN,
                          "Check that the average uses the documented JSON percentage."),
            ZeroShotCheck("breakdown_event_link", VERIFIED if frozenset(EVENT_LINK) in edges else UNKNOWN,
                          "Check the declared direct link between the breakdown observation and its disaster."),
            ZeroShotCheck("breakdown_access_boundary", UNKNOWN,
                          "Access-domain predicate seen; category selection needs a source." if access
                          else "The draft has no direct transport-access restriction; verify the intended population."),
        )
    primary_practice = any(CLINICIAN_FACILITY in edge and FACILITY_ID in edge for edge in edges)
    encounter_attribution = any(ENCOUNTER_FACILITY in edge and FACILITY_ID in edge for edge in edges)
    return (
        ZeroShotCheck("facility_encounter_attribution", UNKNOWN,
                      "The draft uses primary practice for attribution. Confirm whether encounter site is intended "
                      "and whether its local ID matches the facility key." if primary_practice and not encounter_attribution
                      else "Verify the encounter-location attribution, key mapping and coverage."),
        ZeroShotCheck("facility_strain_criteria", UNKNOWN,
                      "The related attrition indicator only supplies its own criteria. Verify the stress composite, "
                      "its component definitions, and any requested numeric limit separately."),
    )

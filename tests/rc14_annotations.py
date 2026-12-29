# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Request-side annotations only. Independent review scenarios plus local extensions.
No proposal SQL, runtime parser, AST, or grading data is used to construct these records.
"""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Meaning:
    request: str
    population: str = "observations"
    metric: str = "observations.weight"
    aggregate: str = "sum"
    unit: str = "kg"
    projection: tuple = ()
    grain: tuple = ("labs.city",)
    predicates: tuple = (("observations.status", "eq", "open", "text"),
                         ("observations.weight", "ge", "3", "number"))
    relations: tuple = (("observations.lab_id", "labs.lab_id", "many_to_one"),)
    order: tuple = ()
    limit: int | None = None
    ties: str = "none"


JOIN = Meaning("Show total weight by city where status = 'open' and weight >= 3 kg")
MISSING = Meaning("List status, obs_id where weight is null", metric="observations.status", aggregate="", unit="",
                  projection=("observations.status", "observations.obs_id"), grain=("observations.obs_id",),
                  predicates=(("observations.weight", "is", "null", "null"),), relations=())
CITY = ("labs.city", False, False)
SUM = ("sum:observations.weight", True, True)
IDENTITY = ("observations.obs_id", False, False)
# The reviewer supplies the scenarios and expected behavior. This is a manual typed transcription.
REVIEW = {
    "join": JOIN,
    "ordered": replace(JOIN, request=JOIN.request + " order by city", order=(CITY,)),
    "meaning": replace(JOIN, request=JOIN.request.replace("total weight", "total measured mass in kilograms")),
    "null": MISSING,
    "absent": replace(MISSING, request=MISSING.request.replace("null", "absent")),
}
EXTENSIONS = {
    "descending": replace(JOIN, request=JOIN.request + ". Sort by city descending", order=(("labs.city", True, True),)),
    "nulls": replace(JOIN, request=JOIN.request + " order by city desc nulls last", order=(("labs.city", True, False),)),
    "limit": replace(JOIN, request=JOIN.request + " order by city limit 2", order=(CITY,), limit=2, ties="exact"),
    "secondary": replace(JOIN, request=JOIN.request + " order by total weight descending, then city limit 2",
                         order=(SUM, CITY), limit=2, ties="exact"),
    "ties": replace(JOIN, request=JOIN.request + " order by total weight desc limit 2 with ties",
                    order=(SUM,), limit=2, ties="include"),
    "projection": replace(MISSING, request=MISSING.request + " order by obs_id limit 2",
                          order=(IDENTITY,), limit=2, ties="exact"),
    "present": replace(MISSING, request=MISSING.request.replace("is null", "is not absent"),
                       predicates=(("observations.weight", "not", "null", "null"),)),
    "quoted": replace(MISSING, request="List status, obs_id where status = 'absent order by city limit 5'",
                      predicates=(("observations.status", "eq", "absent order by city limit 5", "text"),)),
}
UNRESOLVED = (
    JOIN.request + " limit 2", JOIN.request + " order by total weight desc limit 2",
    JOIN.request + " order by unknown", JOIN.request + " order by city limit 0",
    JOIN.request + " order by city limit 2 offset 1", JOIN.request + " order by city sideways",
    JOIN.request.replace("total weight", "total adjusted measured mass in kilograms"),
    JOIN.request.replace("total weight", "total measured mass in pounds"),
    MISSING.request.replace("is null", "is approximately absent"),
    MISSING.request + " order by status limit 1",
)

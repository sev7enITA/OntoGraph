# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Bind the authenticated Studio account to a private pilot registry."""
import base64
import json
from pathlib import Path

from ontograph.model import identifier, require, validate
from ontograph.store import Registry
from ontograph.workbook import read_xlsx

PILOTS = {"source-aurora-21": "aurora-21", "journey-personal-library": "personal-library"}
PORTAL_ROLES = {
    "viewer": {"auditor"},
    "editor": {"auditor", "author"},
    "reviewer": {"auditor", "reviewer"},
    "admin": {"auditor", "author", "reviewer"},
}
ACTIONS = {
    "source_compare": None, "source_list": None, "source_draft": None,
    "source_stage": "author", "source_promote": "author", "source_reject": "reviewer",
    "source_candidate_review": "reviewer", "import_workbook": None,
}
MAX_WORKBOOK = 3_500_000


class Forbidden(ValueError):
    pass


def memberships(directory: Path, user: str, portal_role: str):
    allowed = PORTAL_ROLES.get(portal_role, set())
    if allowed:
        for workspace in PILOTS:
            config = directory / (workspace + ".json")
            database = directory / (workspace + ".sqlite")
            if config.is_file() and database.is_file():
                members = json.loads(config.read_text())
                entry = members.get(user)
                if entry and entry["role"] in allowed:
                    yield workspace, database, entry, members


def bootstrap(directory, user, portal_role, workspace):
    available = list(memberships(directory, user, portal_role))
    return {
        "workspaces": [key for key, *_ in available],
        "role": next((entry["role"] for key, _, entry, _ in available if key == workspace), None),
    }


def baseline(directory, user, portal_role, workspace):
    for key, database, entry, _ in memberships(directory, user, portal_role):
        if key == workspace:
            return Registry(database).source_baseline(entry["token"])
    return None


def handle(directory, user, portal_role, workspace, payload):
    match = next((row for row in memberships(directory, user, portal_role) if row[0] == workspace), None)
    if match is None:
        raise Forbidden("You do not have access to this source review pilot.")
    _, database, entry, members = match
    action, arguments = payload["action"], payload["arguments"]
    require(isinstance(action, str) and action in ACTIONS and type(arguments) is dict, "Unknown source review operation")
    if ACTIONS[action] and entry["role"] != ACTIONS[action]:
        raise Forbidden("Your pilot role does not allow this operation.")
    registry, token = Registry(database), entry["token"]
    if action == "import_workbook":
        workbook = arguments["workbook"]
        require(isinstance(workbook, str) and len(workbook) <= 4 * ((MAX_WORKBOOK + 2) // 3), "Workbook is too large")
        data = base64.b64decode(workbook, validate=True)
        require(len(data) <= MAX_WORKBOOK, "Workbook is too large")
        return validate(read_xlsx(data))
    reviewers = sorted(member["principal"] for member in members.values() if member["role"] == "reviewer")
    if action == "source_list":
        queue = registry.source_list(token, include_candidate_reviews=True)
        queue["principal"] = identifier(entry["principal"])
        queue["reviewers"] = reviewers
        return queue
    if action == "source_promote":
        require(type(arguments.get("reviewers")) is list
                and all(reviewer in reviewers for reviewer in arguments["reviewers"]),
                "Choose enrolled pilot reviewers for this candidate")
    return getattr(registry, action)(token, **arguments)

# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Provision one synthetic source review pilot with explicit Studio account bindings."""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from ontograph.model import identifier, require, validate
from ontograph.store import Registry
from source_pilots import PILOTS


def store_private_json(path, data):
    with NamedTemporaryFile(mode="w", dir=path.parent) as output:
        json.dump(data, output)
        output.flush()
        os.link(output.name, path)


def provision(directory, workspace, model, accounts):
    require(workspace in PILOTS, "Unknown source review pilot")
    validate(model)
    require(type(accounts) is dict and accounts, "Provide explicit Studio account bindings")
    for user, entry in accounts.items():
        require(isinstance(user, str) and user.strip() and len(user) <= 150, "Invalid Studio user ID")
        require(entry["role"] in {"author", "reviewer", "auditor"}, "Invalid pilot role")
        identifier(entry["principal"])
    principals = [entry["principal"] for entry in accounts.values()]
    require(len(set(principals)) == len(principals) and not any(p.startswith("seed-") for p in principals),
            "Pilot principals must be unique and must not use the seed prefix")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = directory / (workspace + ".sqlite")
    config = directory / (workspace + ".json")
    require(not config.exists(), "Pilot configuration already exists")
    with database.open("xb"):
        pass
    database.chmod(0o600)
    registry = Registry(database)
    admin = registry.initialize(model["domain"], "seed-admin")
    custody = directory / ".registry-operators"
    custody.mkdir(mode=0o700, exist_ok=True)
    store_private_json(custody / (workspace + ".json"), {"token": admin})
    seed = {role: registry.add_principal(admin, "seed-" + role, role) for role in ("author", "reviewer", "publisher")}
    candidate = registry.propose(seed["author"], model, 0, ["seed-reviewer"], 1, "Synthetic pilot baseline")
    registry.review(seed["reviewer"], candidate, "approve", "Synthetic pilot approval")
    activation = registry.publish(seed["publisher"], candidate, 0)
    members = {user: {**entry, "token": registry.add_principal(admin, entry["principal"], entry["role"])}
               for user, entry in accounts.items()}
    for role in ("author", "publisher"):
        registry.disable_principal(admin, "seed-" + role)
    # The seed approval must retain its active reviewer. Its secret is discarded.
    store_private_json(config, members)
    return {"workspace": workspace, "activation": activation, "release": candidate}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("workspace", choices=PILOTS)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(provision(args.directory, args.workspace, json.loads(args.model.read_text()), json.load(sys.stdin))))

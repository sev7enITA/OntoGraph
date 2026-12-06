# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Synthetic order-to-cash warehouse and two reviewed semantic releases."""

import random
import sqlite3
from contextlib import closing

from ontograph.model import text_digest
from ontograph.store import Registry

DOMAIN = "order-analytics"
NOW = "2026-11-30T10:00:00Z"
SNAPSHOTS = (271, 293, 319)
MARKETS = ("North", "South", "West")
SCHEMA = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY, market TEXT CHECK (market IN ('North', 'South', 'West')),
    active INTEGER CHECK (active IN (0, 1))
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id),
    channel TEXT CHECK (channel IN ('Online', 'Store')),
    state TEXT CHECK (state IN ('open', 'complete', 'canceled')),
    subtotal_cents INTEGER
);
CREATE TABLE invoices (
    id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id),
    status TEXT CHECK (status IN ('posted', 'draft', 'void')),
    gross_cents INTEGER, tax_cents INTEGER
);
CREATE TABLE payments (
    id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id),
    status TEXT CHECK (status IN ('captured', 'pending', 'refunded')),
    amount_cents INTEGER
);
CREATE TABLE returns (
    id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id),
    status TEXT CHECK (status IN ('requested', 'received', 'rejected')),
    requested_units INTEGER, received_units INTEGER
);
"""

STABLE = [
    ("gross-order-value", "Gross order value", ["GOV"],
     "Sum the order subtotal for orders in either open or complete state, excluding canceled orders.",
     ["orders.state", "orders.subtotal_cents"]),
    ("invoice-backlog", "Invoice backlog", ["billing backlog"],
     "Count invoice records in draft status. The unit counted is the invoice, including separate drafts for one order.",
     ["invoices.status", "invoices.id"]),
]

HISTORICAL = [
    ("booked-revenue", "Booked revenue", ["BR"],
     "Use the amount of captured payments and sum it. Ignore invoice records.",
     ["payments.status", "payments.amount_cents"]),
    ("returned-units", "Returned units", ["return volume"],
     "Sum requested units for all return records except those with rejected status.",
     ["returns.status", "returns.requested_units"]),
    ("trading-customers", "Trading customers", ["trading accounts"],
     "Count distinct customers whose active flag is 1. Customer orders and invoice status are irrelevant.",
     ["customers.id", "customers.active"]),
]

CURRENT = [
    ("booked-revenue", "Booked revenue", ["BR"],
     "Use invoices in posted status. Sum each posted invoice's gross amount less its tax, in cents. "
     "Include every posted invoice and disregard payments and order state.",
     ["invoices.status", "invoices.gross_cents", "invoices.tax_cents"]),
    ("returned-units", "Returned units", ["return volume"],
     "Sum the received quantity on return records in received status. Requested quantity does not count.",
     ["returns.status", "returns.received_units"]),
    ("trading-customers", "Trading customers", ["trading accounts"],
     "Count each customer once if at least one invoice for their orders is posted. "
     "Join invoices to orders by order ID and orders to customers by customer ID. Ignore the active flag.",
     ["customers.id", "orders.id", "orders.customer_id", "invoices.order_id", "invoices.status"]),
]


def create_warehouse(path, seed):
    rng = random.Random(seed)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        customer_count = rng.randrange(23, 38)
        for customer in range(1, customer_count + 1):
            market = MARKETS[customer - 1] if customer <= len(MARKETS) else rng.choice(MARKETS)
            db.execute("INSERT INTO customers VALUES (?, ?, ?)", (customer, market, rng.randrange(2)))
        for order in range(1, rng.randrange(75, 104)):
            customer = rng.randrange(1, customer_count + 1)
            channel = rng.choice(("Online", "Store"))
            state = rng.choice(("open", "complete", "canceled"))
            db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
                       (order, customer, channel, state, rng.randrange(1500, 25000)))
            for i in range(rng.randrange(3)):
                row_id = order * 10 + i
                status = rng.choice(("posted", "draft", "void"))
                db.execute("INSERT INTO invoices VALUES (?, ?, ?, ?, ?)",
                           (row_id, order, status, rng.randrange(2000, 22000), rng.randrange(100, 1900)))
                status = rng.choice(("captured", "pending", "refunded"))
                db.execute("INSERT INTO payments VALUES (?, ?, ?, ?)",
                           (row_id, order, status, rng.randrange(500, 18000)))
            for i in range(rng.randrange(3)):
                status = rng.choice(("received", "requested", "rejected"))
                requested = rng.randrange(1, 10)
                received = rng.randrange(1, requested + 1) if status == "received" else 0
                db.execute("INSERT INTO returns VALUES (?, ?, ?, ?, ?)",
                           (order * 10 + i, order, status, requested, received))


def release_payload(current):
    day = 24 if current else 10
    effective = f"2026-11-{day}T09:00:00Z"
    concepts = CURRENT + STABLE if current else HISTORICAL + STABLE
    owner = "Synthetic Finance stewardship"
    excerpt = "The steward approves release-bound analytics definitions for this synthetic warehouse."
    nodes = []
    edges = []
    field_ids = {}

    def node(key, kind, label, definition):
        item = {"id": key, "kind": kind, "label": label, "definition": definition, "owner": owner}
        nodes.append(item)
        return item

    for key, term, aliases, definition, columns in concepts:
        node(key, "concept", term, definition)["aliases"] = aliases
        for column in columns:
            if column not in field_ids:
                field_ids[column] = column.replace(".", "-").replace("_", "-")
                node(field_ids[column], "field", column, f"Physical warehouse field {column}.")
            edges.append({"source": field_ids[column], "predicate": "mapsTo", "target": key})
    node("verified-source", "field", "Verified source", "Whether this glossary passed steward review.")
    node("publish-glossary", "control", "Publish glossary", "Allow a verified glossary to be published.")
    node("analytics-contract", "contract", "Analytics contract", "Publishes a version of the glossary.")
    node("analytics", "application", "Analytics", "Consumes the glossary release.")
    edges.extend([{"source": "publish-glossary", "predicate": "implements", "target": "analytics-contract"},
                  {"source": "analytics", "predicate": "consumes", "target": "analytics-contract"}])
    return {"format": "ontograph.release/1", "domain": DOMAIN, "owner": owner,
            "purpose": "Record versioned business terms for order analytics.",
            "scope": "Synthetic warehouse for the SQL glossary benchmark.", "effective_at": effective,
            "nodes": nodes, "edges": edges,
            "evidence": [{"id": "signoff", "uri": f"urn:ontograph:sql-pilot:{day}", "excerpt": excerpt,
                          "sha256": text_digest(excerpt), "observed_at": effective,
                          "status": "confirmed", "applicability": "Synthetic benchmark only"}],
            "rules": [{"id": "verified", "control": "publish-glossary", "evidence": "signoff",
                       "applies": {}, "requires": {"verified-source": True}}],
            "probes": [{"id": outcome, "application": "analytics", "rule": "verified",
                        "facts": {"verified-source": outcome == "allow"}, "expected": outcome}
                       for outcome in ("allow", "hold")]}


def release_pair(path):
    """Create a historical release and a current release through the real registry."""
    registry = Registry(path, clock=lambda: NOW)
    admin = registry.initialize(DOMAIN, "admin")
    roles = ("author", "reviewer", "publisher", "consumer", "supervisor", "observer", "auditor")
    tokens = {role: registry.add_principal(admin, f"pilot-{role}", role,
                                          "analytics" if role == "consumer" else None) for role in roles}

    def publish(current, base):
        payload = release_payload(current)
        release_id = registry.propose(tokens["author"], payload, base, ["pilot-reviewer"], 1,
                                      "Synthetic order analytics pilot glossary")
        registry.review(tokens["reviewer"], release_id, "approve", "Synthetic stewardship review")
        return registry.publish(tokens["publisher"], release_id, base)

    old_activation = publish(False, 0)
    historical = registry.status(tokens["auditor"])["release"]
    registry.withdraw(tokens["supervisor"], old_activation, "Replace the glossary for the synthetic pilot")
    registry.acknowledge(tokens["consumer"], old_activation, "withdraw", None)
    registry.observe(tokens["observer"], old_activation, "analytics", "withdraw", "withdrawal", None,
                     "inactive", NOW, "urn:ontograph:sql-pilot:simulated-withdrawal", text_digest("inactive"))
    publish(True, old_activation)
    current = registry.status(tokens["auditor"])["release"]
    return {"current": registry.export(tokens["auditor"], current),
            "historical": registry.export(tokens["auditor"], historical)}

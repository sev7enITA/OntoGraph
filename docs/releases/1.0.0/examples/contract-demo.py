# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Standalone synthetic teaching example using installed Zion 1.0.0.
The fixture supplies witness fields directly. The engine is not an SQL parser,
does not recover human intent and is not auditing a live database.
"""

from dataclasses import asdict
import json
from ontograph.semantic_contract import Contract, Witness, evaluate_contract, choose_candidate

release, snapshot, scope = "demo:jan-inbound", "synthetic-base", "EUR-Jan-2027"
invoices = {"I1": 10000, "I2": 5000}
receipts = {"R0": 2000, "R1": 10000, "R2": 3000}
contract = Contract(release, snapshot, scope, tuple(receipts), {"cash": ("receipt_id",)}, True)
# Each witness attests completeness of the selected candidate's own input in this toy fixture.
# Coverage is a supplied dimension; wrong population/grain still contradict the contract.
invoice_witness = Witness(
    release, snapshot, scope, "synthetic-invoice-fixture", tuple(invoices), {"cash": ("invoice_id",)}, True
)
cash_witness = Witness(
    release, snapshot, scope, "synthetic-receipt-fixture", tuple(receipts), {"cash": ("receipt_id",)}, True
)
selection = choose_candidate("invoice", {"invoice": invoice_witness, "cash": cash_witness}, contract)
report = {
    "classification": "synthetic teaching example with explicit, supplied witnesses; not a benchmark",
    "base_eur": {"invoiced": sum(invoices.values()) / 100, "collected": sum(receipts.values()) / 100},
    "discriminator_eur": {
        "invoiced": sum(invoices.values()) / 100,
        "collected_after_R2_moves_to_february": (sum(receipts.values()) - receipts["R2"]) / 100,
    },
    "invoice_witness": asdict(evaluate_contract(contract, invoice_witness)),
    "cash_witness": asdict(evaluate_contract(contract, cash_witness)),
    "missing_witness": asdict(evaluate_contract(contract, None)),
    "selection": asdict(selection),
    "caveat": "The caller supplies evidence; selection does not authorize SQL execution. The engine does not establish evidence authenticity or SQL equivalence.",
}
print(json.dumps(report, indent=2))

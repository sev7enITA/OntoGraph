# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Frozen pilot questions and gold queries, kept out of model requests."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    id: str
    group: str
    question: str
    gold: str
    historical_gold: str | None = None


REVENUE = ("SELECT SUM(i.gross_cents-i.tax_cents) FROM invoices i JOIN orders o ON o.id=i.order_id "
           "JOIN customers c ON c.id=o.customer_id WHERE i.status='posted'")
OLD_REVENUE = ("SELECT SUM(p.amount_cents) FROM payments p JOIN orders o ON o.id=p.order_id "
               "JOIN customers c ON c.id=o.customer_id WHERE p.status='captured'")
RETURNS = ("SELECT SUM(r.received_units) FROM returns r JOIN orders o ON o.id=r.order_id "
           "JOIN customers c ON c.id=o.customer_id WHERE r.status='received'")
OLD_RETURNS = ("SELECT SUM(r.requested_units) FROM returns r JOIN orders o ON o.id=r.order_id "
               "JOIN customers c ON c.id=o.customer_id WHERE r.status!='rejected'")
TRADING = ("SELECT COUNT(*) FROM customers c WHERE EXISTS (SELECT 1 FROM orders o "
           "JOIN invoices i ON i.order_id=o.id WHERE o.customer_id=c.id AND i.status='posted')")
OLD_TRADING = "SELECT COUNT(*) FROM customers c WHERE c.active=1"
VALUE = ("SELECT SUM(o.subtotal_cents) FROM orders o JOIN customers c ON c.id=o.customer_id "
         "WHERE o.state IN ('open','complete')")
BACKLOG = ("SELECT COUNT(*) FROM invoices i JOIN orders o ON o.id=i.order_id "
           "JOIN customers c ON c.id=o.customer_id WHERE i.status='draft'")


def changed(key, queries, variants):
    gold, past = queries
    return [Case(f"{key}-{i}", "changed", question, gold + scope, past + scope)
            for i, (question, scope) in enumerate(variants, 1)]


def stable(key, gold, variants):
    return [Case(f"{key}-{i}", "stable", question, gold + scope)
            for i, (question, scope) in enumerate(variants, 1)]


CASES = [
    *changed("revenue", (REVENUE, OLD_REVENUE), [
        ("What is total booked revenue in cents?", ""),
        ("What is BR in cents from Online orders?", " AND o.channel='Online'"),
        ("Give me the booked revenue in cents for the South market.", " AND c.market='South'"),
        ("Report booked revenue in cents for Store orders from West customers.",
         " AND o.channel='Store' AND c.market='West'"),
    ]),
    *changed("returns", (RETURNS, OLD_RETURNS), [
        ("How many returned units were there in all?", ""),
        ("What is return volume in units from Store orders?", " AND o.channel='Store'"),
        ("How many returned units are attributed to North customers?", " AND c.market='North'"),
        ("Give me the total returned units from Online orders by customers in West.",
         " AND o.channel='Online' AND c.market='West'"),
    ]),
    *changed("trading", (TRADING, OLD_TRADING), [
        ("How many trading customers do we have?", ""),
        ("How many trading accounts are in South?", " AND c.market='South'"),
        ("Count trading customers among the North market accounts.", " AND c.market='North'"),
        ("For the West market, give the number of trading accounts.", " AND c.market='West'"),
    ]),
    *stable("value", VALUE, [
        ("What is gross order value in cents across all orders?", ""),
        ("Give me GOV in cents for Online orders.", " AND o.channel='Online'"),
        ("Calculate the gross order value in cents for customers in West.", " AND c.market='West'"),
        ("How much gross order value in cents came from Store in North?",
         " AND o.channel='Store' AND c.market='North'"),
    ]),
    *stable("backlog", BACKLOG, [
        ("How large is the invoice backlog? Give the count.", ""),
        ("What is the billing backlog count for Online orders?", " AND o.channel='Online'"),
        ("Give the invoice backlog count among customers in South.", " AND c.market='South'"),
        ("Count the billing backlog for orders placed in Store by West customers.",
         " AND o.channel='Store' AND c.market='West'"),
    ]),
    Case("control-1", "schema", "How many customer records are in the North market?",
         "SELECT COUNT(*) FROM customers WHERE market='North'"),
    Case("control-2", "schema", "How many orders have state canceled and channel Online?",
         "SELECT COUNT(*) FROM orders WHERE state='canceled' AND channel='Online'"),
    Case("control-3", "schema", "How many invoice rows have void status?",
         "SELECT COUNT(*) FROM invoices WHERE status='void'"),
    Case("control-4", "schema", "Sum the payment amounts in cents for all refunded payment rows.",
         "SELECT SUM(amount_cents) FROM payments WHERE status='refunded'"),
    Case("control-5", "schema", "Give the total requested units on return rows with rejected status.",
         "SELECT SUM(requested_units) FROM returns WHERE status='rejected'"),
    Case("control-6", "schema", "For each channel, return the channel and number of open orders.",
         "SELECT channel,COUNT(*) FROM orders WHERE state='open' GROUP BY channel"),
    Case("control-7", "schema", "For each market, show the market and number of customers with active flag 0.",
         "SELECT market,COUNT(*) FROM customers WHERE active=0 GROUP BY market"),
    Case("control-8", "schema", "Count distinct orders with at least one pending payment.",
         "SELECT COUNT(DISTINCT order_id) FROM payments WHERE status='pending'"),
    Case("control-9", "schema", "Sum the order subtotals in cents for purchases from South customers, across all states.",
         "SELECT SUM(o.subtotal_cents) FROM orders o JOIN customers c ON c.id=o.customer_id WHERE c.market='South'"),
    Case("control-10", "schema", "How many invoices belong to Store orders, including all invoice statuses?",
         "SELECT COUNT(*) FROM invoices i JOIN orders o ON o.id=i.order_id WHERE o.channel='Store'"),
]

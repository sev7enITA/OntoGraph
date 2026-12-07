import hashlib
import json
import re
import subprocess
from unittest.mock import patch

import pytest

from ontograph.exchange import verify_release
from ontograph.store import verify_events

from . import scenario
from .run import run


def test_replay_with_real_acs_and_registry(tmp_path):
    output = tmp_path / "evidence"
    with (
        patch.object(scenario, "get_sales_total", wraps=scenario.get_sales_total) as invoke,
        patch.object(scenario, "observe", wraps=scenario.observe) as observe,
    ):
        summary = run(output)
    rows = summary["results"]
    assert invoke.call_count == observe.call_count == 4
    assert [(r["acs_verdict"], r["tool_total"], r["registry_adoption"], r["verification"], r["released_total"])
            for r in rows] == [
        ("deny", None, "unproven", "not_run", None),
        ("allow", 100, "unproven", "unproven", None),
        ("allow", 125, "mismatch", "mismatch", None),
        ("allow", 100, "verified", "verified", 100),
        ("allow", 100, "unproven", "unproven", None),
    ]
    denied, unavailable, stale, verified, later_outage = rows
    assert denied["tool_executed"] is False
    assert denied["agent_id"] == "guest" and denied["tool_args"] == {"agent_id": "analyst"}
    assert denied["acs_reason"] == "sales_report_not_authorised"
    assert denied["observation"] is None
    assert stale["observation"]["total"] == 125
    assert verified["observation"]["total"] == 100
    assert verified["observation"]["negative_control_total"] == scenario.CONTROL_TOTAL
    assert len({(row["release"], row["receipt_seq"]) for row in rows}) == 1
    assert len({row["input_identity"] for row in rows}) == len(rows)
    for row in rows:
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", row["enforced_identity"])
        assert row["input_identity"] == row["enforced_identity"]
    for row in (unavailable, later_outage):
        assert row["observation"]["reason"] == "source_open_failed"
        status = json.loads((output / f"{row['case']}-status.json").read_text())
        assert {probe["result"] for probe in status["applications"][0]["probes"]} == {"inconclusive"}
    verify_release(json.loads((output / "release-v2.json").read_text()), verified["release"])
    events = json.loads((output / "events.json").read_text())
    assert verify_events(events, summary["audit_tip"]) == summary["audit_tip"]
    observations = [event["payload"] for event in events if event["kind"] == "application.observed"]
    assert len(observations) == 8
    for row, digest, outcomes, index in (
        (unavailable, None, ["unobservable", "unobservable"], 0),
        (stale, None, ["hold", "hold"], 2),
        (verified, verified["delivery_sha256"], ["allow", "hold"], 4),
        (later_outage, None, ["unobservable", "unobservable"], 6),
    ):
        artifact = (output / f"{row['case']}-observation.json").read_bytes()
        assert json.loads(artifact)["input_identity"] == row["input_identity"]
        assert [event["actual_digest"] for event in observations[index:index + 2]] == [digest, digest]
        assert [event["actual_outcome"] for event in observations[index:index + 2]] == outcomes
        assert {event["artifact_sha256"] for event in observations[index:index + 2]} == {
            hashlib.sha256(artifact).hexdigest(),
        }


def test_same_number_from_unapproved_definition_is_withheld(tmp_path):
    equivalent_view = scenario.APPROVED_VIEW.replace(" GROUP BY", " AND 1=1 GROUP BY")
    case = scenario.Case("equivalent-unapproved", "analyst", equivalent_view, True)
    row, = run(tmp_path / "evidence", (case,))["results"]
    assert row["tool_total"] == row["observation"]["total"] == scenario.APPROVED_TOTAL
    assert row["registry_adoption"] == row["verification"] == "mismatch"
    assert row["released_total"] is None


def test_registry_adoption_does_not_verify_disagreeing_tool_output(tmp_path):
    case = scenario.Case("result-disagrees", "analyst", scenario.APPROVED_VIEW, True)
    with patch.object(scenario, "get_sales_total", return_value=scenario.APPROVED_TOTAL + 1):
        row, = run(tmp_path / "evidence", (case,))["results"]
    assert row["observation"]["total"] == scenario.APPROVED_TOTAL
    assert row["registry_adoption"] == "verified"
    assert row["verification"] == "mismatch"
    assert row["released_total"] is None


def test_observer_query_failure_is_distinct_from_unavailable_source(tmp_path):
    database = tmp_path / "fixture.sqlite"
    scenario.seed(database)
    # The DB exists, but the worker's view query fails because nothing is installed.
    with pytest.raises(subprocess.CalledProcessError):
        scenario.observe(database)
